"""Location autocomplete for the search-location field — logic behind
GET /api/locations. A thin passthrough to the LocationSearch gateway (which
is itself best-effort and returns [] on failure), kept as a use case so the
route depends on the application layer, not infrastructure directly.
"""
from ..domain.gateways import LocationSearch


class SearchLocations:
    def __init__(self, locations: LocationSearch):
        self._locations = locations

    def execute(self, query: str) -> list[str]:
        return self._locations.search(query)
