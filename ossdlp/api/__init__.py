"""Admin API (FastAPI) that also serves the built dashboard."""

from .app import ApiDeps, create_app

__all__ = ["ApiDeps", "create_app"]
