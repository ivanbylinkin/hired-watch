"""Presentation layer: FastAPI routers (presentation/http/) and HTML
renderers (presentation/html/). app.py wires these into the app object;
nothing outside this package should import module internals directly.

Dependency rule enforced here (see tests/test_architecture.py):
presentation may import application, domain, container.config,
container.wiring, fastapi, and stdlib. It may NOT import
jobwatch.infrastructure.* or any of the old top-level facades (db, notify,
emails, scrape, credit, llm, poller, score, tailor, cover, assist,
resume_import, auth — all deleted).

container.wiring is a deliberate exception to "presentation depends only on
application/domain": routers are plain functions registered on an APIRouter
at import time, not classes built by the composition root, so they can't
receive their use-case singletons via constructor injection the way
application-layer classes do. Reaching into wiring.<use_case>.execute(cmd)
at call time is the seam that makes that possible without every route
module hand-rolling its own singleton lookup. A router-factory pattern
(routers as classes/closures built by wiring.py, holding their use cases as
real attributes) would let this exception go away — worth doing if/when the
router surface grows enough to justify it, but not needed for the current
size of this codebase.
"""
