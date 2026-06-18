"""TraceLens HTTP API package.

FastAPI is an optional dependency. :func:`create_app` lazy-imports it so the
core install and non-API code paths never require it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tracelens.config import Settings

if TYPE_CHECKING:  # pragma: no cover
    from fastapi import FastAPI

__all__ = ["create_app"]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the FastAPI app, raising a clear error if FastAPI is missing."""
    try:
        from tracelens.api.app import create_app as _create_app
    except ImportError as exc:  # pragma: no cover - only without the extra
        from tracelens.errors import DependencyMissingError

        raise DependencyMissingError("The API service", "fastapi", "api") from exc
    return _create_app(settings)
