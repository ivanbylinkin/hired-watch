"""Location autocomplete via Photon (komoot's OSM-based geocoder) — no API
key, purpose-built for as-you-type. Best-effort: any network/parse failure
returns [], and the caller/UI falls back to a static city list, so a Photon
outage degrades to the old behavior rather than an error.

Results are normalized to short, job-board-friendly strings ("Austin, TX";
"Toronto, Ontario, Canada") and lightly cached, since city names are stable
and users backspace/retype the same prefixes.
"""
import logging
from functools import lru_cache

import requests

from ..container import config

log = logging.getLogger("jobwatch.infrastructure.photon_location")

_TIMEOUT = 4  # seconds — this sits in the keystroke path, so fail fast
_UA = f"HiredWatch/1.0 ({config.APP_BASE_URL or 'https://hiredwatch.app'})"

# Full state/territory name -> USPS abbreviation, so US results read
# "Austin, TX" (matching the static fallback list) rather than
# "Austin, Texas, United States".
_US_STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR",
    "California": "CA", "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE",
    "District of Columbia": "DC", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN",
    "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA",
    "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA", "Michigan": "MI",
    "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ",
    "New Mexico": "NM", "New York": "NY", "North Carolina": "NC",
    "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR",
    "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
    "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT",
    "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
    "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
    "Puerto Rico": "PR",
}


def _format(props: dict) -> str | None:
    """One Photon feature's properties -> a short location label, or None if
    it has no usable place name."""
    name = props.get("name") or props.get("city")
    if not name:
        return None
    state = props.get("state") or ""
    country = props.get("country") or ""
    if (props.get("countrycode") or "").upper() == "US":
        st = _US_STATES.get(state, state)
        return f"{name}, {st}" if st else name
    parts = [name]
    if state and state != name:
        parts.append(state)
    if country:
        parts.append(country)
    return ", ".join(parts)


@lru_cache(maxsize=512)
def _lookup(query: str) -> tuple[str, ...]:
    """Cached Photon call. Returns a tuple (hashable, so lru_cache works);
    empty on any failure."""
    try:
        resp = requests.get(config.PHOTON_URL,
                            params={"q": query, "limit": 8, "lang": "en"},
                            headers={"User-Agent": _UA}, timeout=_TIMEOUT)
        resp.raise_for_status()
        features = resp.json().get("features", [])
    except Exception:
        log.warning("photon lookup failed for %r", query, exc_info=True)
        return ()
    out: list[str] = []
    seen: set[str] = set()
    for f in features:
        label = _format(f.get("properties", {}))
        if label and label.lower() not in seen:
            seen.add(label.lower())
            out.append(label)
    return tuple(out)


class PhotonLocationSearch:
    """Implements domain.gateways.LocationSearch against Photon."""

    def search(self, query: str) -> list[str]:
        if not config.LOCATION_AUTOCOMPLETE:
            return []
        q = query.strip()
        if len(q) < 2:
            return []
        return list(_lookup(q))
