"""Uvicorn entry point alternative to `jobwatch.app:app` — same object.

Run: uvicorn jobwatch.main:app --host 0.0.0.0 --port 8080
"""
from jobwatch.app import app

__all__ = ["app"]
