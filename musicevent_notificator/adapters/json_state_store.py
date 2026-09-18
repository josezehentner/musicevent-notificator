import logging
from datetime import UTC, datetime
from pathlib import Path

from musicevent_notificator.domain.models import State

logger = logging.getLogger(__name__)


class JsonStateStore:
    """Reads/writes the whole `State` as a single JSON file. No locking -
    this is a single daily run, there are no concurrent writers.
    """

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> State:
        if not self._path.exists():
            return State()

        try:
            state = State.model_validate_json(self._path.read_text())
        except ValueError as exc:
            raise ValueError(f"Corrupt state file at {self._path}: {exc}") from exc

        return _prune_expired(state)

    def save(self, state: State) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(state.model_dump_json(indent=2))


def _prune_expired(state: State) -> State:
    now = datetime.now(UTC)
    kept = {
        event_id: event_date
        for event_id, event_date in state.notified_events.items()
        if _as_aware(event_date) >= now
    }
    if len(kept) != len(state.notified_events):
        logger.info(
            "pruned %d expired notified-event entries",
            len(state.notified_events) - len(kept),
        )
    return state.model_copy(update={"notified_events": kept})


def _as_aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
