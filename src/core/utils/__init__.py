import logging
import os
import typing as t

logger = logging.getLogger()
logger.setLevel(logging.INFO)
if os.getenv("OTEL_ENABLED") != "true":
    streamHandler = logging.StreamHandler()
    logger.addHandler(streamHandler)

logging.getLogger("httpx").setLevel(logging.WARNING)


class EndpointFilter(logging.Filter):
    def __init__(self, path: str, *args: t.Any, **kwargs: t.Any):
        super().__init__(*args, **kwargs)
        self._path = path

    def filter(self, record: logging.LogRecord) -> bool:
        return record.getMessage().find(self._path) == -1


__all__ = ["logger"]
