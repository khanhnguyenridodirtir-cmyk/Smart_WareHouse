import logging
from collections import defaultdict
from typing import Any, Callable

logger = logging.getLogger(__name__)
HookCallback = Callable[[Any], None]


class HookManager:
    """
    Lightweight publish-subscribe hook registry for optional extensions.
    """

    def __init__(self) -> None:
        self._hooks: dict[str, list[HookCallback]] = defaultdict(list)

    def register(self, event_name: str, callback: HookCallback) -> None:
        if callback not in self._hooks[event_name]:
            self._hooks[event_name].append(callback)
            logger.debug("Registered hook for event '%s'", event_name)

    def unregister(self, event_name: str, callback: HookCallback) -> None:
        if callback in self._hooks[event_name]:
            self._hooks[event_name].remove(callback)

    def trigger(self, event_name: str, payload: Any = None) -> None:
        for callback in list(self._hooks.get(event_name, [])):
            try:
                callback(payload)
            except Exception:
                logger.exception(
                    "Hook callback failed on event '%s'", event_name
                )