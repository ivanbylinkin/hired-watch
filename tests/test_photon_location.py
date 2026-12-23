"""Unit tests for the Photon location-autocomplete adapter — HTTP mocked, so
these pin the formatting/dedupe/fallback behavior, not the live service."""
import pytest
import responses

from jobwatch.container import config
from jobwatch.infrastructure import photon_location as pl


@pytest.fixture(autouse=True)
def _clear_cache():
    # _lookup is lru_cached; keep tests independent
    pl._lookup.cache_clear()
    yield
    pl._lookup.cache_clear()


def _feature(**props):
    return {"properties": props}


@responses.activate
def test_formats_us_and_foreign_and_dedupes():
    responses.add(responses.GET, config.PHOTON_URL, status=200, json={"features": [
        _feature(name="Austin", state="Texas", country="United States", countrycode="US"),
        _feature(name="Toronto", state="Ontario", country="Canada", countrycode="CA"),
        _feature(name="Austin", state="Texas", country="United States", countrycode="US"),
        _feature(country="Nowhere"),  # no name -> dropped
    ]})
    out = pl.PhotonLocationSearch().search("aus")
    assert out == ["Austin, TX", "Toronto, Ontario, Canada"]


@responses.activate
def test_unknown_us_state_falls_back_to_full_name():
    responses.add(responses.GET, config.PHOTON_URL, status=200, json={"features": [
        _feature(name="San Juan", state="", country="United States", countrycode="US"),
    ]})
    assert pl.PhotonLocationSearch().search("san juan") == ["San Juan"]


@responses.activate
def test_http_error_returns_empty():
    responses.add(responses.GET, config.PHOTON_URL, status=502)
    assert pl.PhotonLocationSearch().search("boom") == []


def test_short_query_skips_lookup():
    # no responses registered -> a real HTTP call would raise ConnectionError
    assert pl.PhotonLocationSearch().search("a") == []


def test_disabled_returns_empty(monkeypatch):
    monkeypatch.setattr(config, "LOCATION_AUTOCOMPLETE", False)
    assert pl.PhotonLocationSearch().search("austin") == []
