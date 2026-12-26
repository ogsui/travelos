"""Public Python surface for the TravelOS package."""

from __future__ import annotations

from travelos.core.config import Mode, Settings, get_settings, reset_settings_cache
from travelos.resources import resolve_resource_path, resource_dir, resource_path

__version__ = "0.0.1"
__version_name__ = "Blueprint"

__all__ = [
    "Mode",
    "Settings",
    "TravelOSClient",
    "TravelOSClientError",
    "__version__",
    "__version_name__",
    "create_app",
    "get_settings",
    "reset_settings_cache",
    "resolve_resource_path",
    "resource_dir",
    "resource_path",
]


def __getattr__(name: str) -> object:
    # Lazy import keeps `import travelos` cheap for CLI/help and resource lookup.
    if name == "create_app":
        from travelos.api.app import create_app

        return create_app
    if name in {"TravelOSClient", "TravelOSClientError"}:
        from travelos import client

        return getattr(client, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
