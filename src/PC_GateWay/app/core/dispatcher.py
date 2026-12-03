import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)
EventHandler = Callable[[Any], None]


class Dispatcher:
    """
    Central event router connecting Pipeline outputs to core domain services.
    """

    def __init__(self) -> None:
        self._handlers: dict[str, list[EventHandler]] = {}

    def register(self, event_name: str, handler: EventHandler) -> None:
        handlers = self._handlers.setdefault(event_name, [])
        if handler not in handlers:
            handlers.append(handler)
            logger.debug("Dispatcher bound '%s' -> %s", event_name, handler.__qualname__)

    def dispatch(self, event_name: str, payload: Any) -> None:
        handlers = self._handlers.get(event_name, [])
        if not handlers:
            logger.debug("No handler registered for event '%s'", event_name)
            return

        for handler in handlers:
            try:
                # Cần xem xét vấn đề ko chung tham số   - tạm để đây
                handler(payload)
            except Exception:
                logger.exception(
                    "Handler %s failed while processing '%s'",
                    handler.__qualname__,
                    event_name,
                )