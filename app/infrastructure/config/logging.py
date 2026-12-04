"""Secret-safe structured JSON logging and correlation ID context propagation."""

import logging
import sys
from collections.abc import Iterable, MutableMapping
from contextvars import ContextVar, Token
from typing import Any

import structlog

_CORRELATION_ID: ContextVar[str | None] = ContextVar("correlation_id", default=None)

_SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "x-api-key",
    "x_api_key",
    "authorization",
    "secret",
    "token",
    "password",
    "credential",
)

_REDACTED = "[REDACTED]"
_REGISTERED_SECRETS: set[str] = set()


def get_correlation_id() -> str | None:
    """Return the active request correlation ID from contextvars."""
    return _CORRELATION_ID.get()


def set_correlation_id(correlation_id: str | None) -> Token[str | None]:
    """Bind a correlation ID into the active async context and return its reset token."""
    return _CORRELATION_ID.set(correlation_id)


def reset_correlation_id(token: Token[str | None]) -> None:
    """Restore the previous correlation ID context value."""
    _CORRELATION_ID.reset(token)


def register_secrets(secrets: Iterable[str]) -> None:
    """Register secret values (e.g., API keys) so they are scrubbed from log output."""
    _REGISTERED_SECRETS.clear()
    for secret in secrets:
        cleaned = secret.strip()
        if cleaned:
            _REGISTERED_SECRETS.add(cleaned)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(token in lowered for token in _SENSITIVE_KEY_TOKENS)


def _scrub_value(value: Any) -> Any:
    if isinstance(value, str):
        scrubbed = value
        for secret in _REGISTERED_SECRETS:
            if secret in scrubbed:
                scrubbed = scrubbed.replace(secret, _REDACTED)
        return scrubbed
    if isinstance(value, dict):
        return {
            k: _REDACTED if _is_sensitive_key(str(k)) else _scrub_value(v) for k, v in value.items()
        }
    if isinstance(value, list):
        return [_scrub_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub_value(item) for item in value)
    return value


def _inject_correlation_id(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    if "correlation_id" not in event_dict:
        cid = _CORRELATION_ID.get()
        if cid is not None:
            event_dict["correlation_id"] = cid
    return event_dict


def _scrub_secrets(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    for key in list(event_dict.keys()):
        if _is_sensitive_key(str(key)):
            event_dict[key] = _REDACTED
        else:
            event_dict[key] = _scrub_value(event_dict[key])
    return event_dict


def configure_logging(
    *,
    log_level: str = "INFO",
    secrets_to_scrub: Iterable[str] = (),
) -> None:
    """Configure stdlib and structlog for structured JSON output with secret scrubbing."""
    register_secrets(secrets_to_scrub)
    level = getattr(logging, log_level.upper(), logging.INFO)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=level,
        force=True,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
            _inject_correlation_id,
            _scrub_secrets,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a bound structlog logger."""
    if name:
        return structlog.get_logger(name)
    return structlog.get_logger()
