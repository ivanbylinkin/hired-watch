"""Backs GET /health. A real db round-trip, not a static "ok" — catches a
locked/corrupt sqlite file, a full disk, or the volume going away, none of
which a bare process-liveness check would notice."""
from ..domain.repositories import PollStateRepo


class HealthCheck:
    def __init__(self, poll_state: PollStateRepo):
        self._poll_state = poll_state

    def execute(self) -> None:
        """Write-probe the database. Raises on failure; the caller
        (presentation/http/public_routes.py) catches and returns 503."""
        self._poll_state.write_health_probe()
