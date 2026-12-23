"""Live startup readiness guard (task 040)."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.orm import Session

from travelos.core.config import Settings
from travelos.pilot.service import PilotService


def assert_live_ready(
    session_factory: Callable[[], Session],
    settings: Settings,
) -> None:
    """Refuse live startup unless every recorded go-live gate passes.

    ``session_factory`` returns a session context manager; production passes
    ``app.state.session_factory`` and tests can bind an existing transaction.
    """

    with session_factory() as db:
        PilotService(db, settings=settings).assert_live_ready()
