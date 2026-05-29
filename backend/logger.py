import json
import logging
import os
import uuid
from contextvars import ContextVar
from datetime import datetime
from logging.handlers import RotatingFileHandler

_session_id = None
_log_file_path = None
_log_handlers = {}
BASE_LOGS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")


def _ensure_logs_dir():
    os.makedirs(BASE_LOGS_DIR, exist_ok=True)


_ensure_logs_dir()
SENSITIVE_KEYS = [
    "password",
    "pwd",
    "pass",
    "passwd",
    "passwd_hash",
    "token",
    "access_token",
    "refresh_token",
    "auth_token",
    "api_token",
    "api_key",
    "apikey",
    "apiKey",
    "api_key_id",
    "api_secret",
    "secret",
    "secret_key",
    "private_key",
    "private_key_id",
    "credential",
    "credentials",
    "credential_id",
    "authorization",
    "authorization_token",
    "bearer_token",
    "session_key",
    "session_secret",
    "session_token",
    "jira_api_token",
    "jira_api_key",
    "azure_api_key",
    "azure_endpoint_key",
    "aws_secret_access_key",
    "aws_access_key_id",
    "openai_api_key",
    "openai_key",
]
_loggers = set()
_shared_file_handler = None

_logging_enabled: bool = os.environ.get("LOGGING_ENABLED", "true").strip().lower() not in ("false", "0")

_correlation_id: ContextVar[str] = ContextVar("correlation_id", default="-")

_tab_session_id: ContextVar[str] = ContextVar("tab_session_id", default="-")


def is_logging_enabled() -> bool:
    return _logging_enabled


def set_logging_enabled(enabled: bool) -> None:
    global _logging_enabled
    _logging_enabled = bool(enabled)
    formatter = _get_formatter()
    for logger in _loggers:
        if not _logging_enabled:
            logger.handlers.clear()
            logger.addHandler(logging.NullHandler())
        else:
            logger.handlers = [h for h in logger.handlers if not isinstance(h, logging.NullHandler)]
            has_shared = any(h == _shared_file_handler for h in logger.handlers)
            if not has_shared and _shared_file_handler:
                logger.addHandler(_shared_file_handler)
            has_console = any(
                isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler)
                for h in logger.handlers
            )
            if not has_console:
                console_handler = logging.StreamHandler()
                console_handler.setLevel(logger.level)
                console_handler.setFormatter(formatter)
                logger.addHandler(console_handler)


def get_session_id():
    global _session_id
    if _session_id is None:
        _session_id = str(uuid.uuid4())[:8]
    return _session_id


def get_correlation_id() -> str:
    return _correlation_id.get()


def set_correlation_id(cid: str):
    return _correlation_id.set(cid)


def reset_correlation_id(token) -> None:
    _correlation_id.reset(token)


def get_tab_session_id() -> str:
    return _tab_session_id.get()


def set_tab_session_id(sid: str):
    return _tab_session_id.set(sid)


def reset_tab_session_id(token) -> None:
    _tab_session_id.reset(token)


def reset_session():
    global _session_id, _log_file_path, _shared_file_handler
    _ensure_logs_dir()
    _session_id = str(uuid.uuid4())[:8]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_filename = f"session_{timestamp}_{_session_id}.log"
    _log_file_path = os.path.join(BASE_LOGS_DIR, log_filename)
    formatter = _get_formatter()
    new_handler = RotatingFileHandler(
        _log_file_path, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    new_handler.setLevel(logging.DEBUG)
    new_handler.setFormatter(formatter)
    if _shared_file_handler:
        try:
            _shared_file_handler.close()
        except:
            pass
    _shared_file_handler = new_handler
    for logger in _loggers:
        for h in list(logger.handlers):
            try:
                if isinstance(h, RotatingFileHandler):
                    logger.removeHandler(h)
            except:
                pass
        logger.addHandler(new_handler)
        has_console = any(
            (
                isinstance(h, logging.StreamHandler)
                and (not isinstance(h, RotatingFileHandler))
                for h in logger.handlers
            )
        )
        if not has_console:
            console_handler = logging.StreamHandler()
            console_handler.setLevel(logger.level)
            console_handler.setFormatter(formatter)
            logger.addHandler(console_handler)
    return (_session_id, _log_file_path)


def sanitize_log_data(data):
    if data is None:
        return None
    if isinstance(data, str):
        for key in SENSITIVE_KEYS:
            if key.lower() in data.lower():
                try:
                    parsed = json.loads(data)
                    return json.dumps(sanitize_log_data(parsed))
                except:
                    return "[REDACTED]"
        return data
    if isinstance(data, dict):
        sanitized = {}
        for k, v in data.items():
            key_lower = k.lower()
            if any((sensitive in key_lower for sensitive in SENSITIVE_KEYS)):
                sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = sanitize_log_data(v)
        return sanitized
    if isinstance(data, list):
        return [sanitize_log_data(item) for item in data]
    return data


class EnhancedFormatter(logging.Formatter):

    def format(self, record):
        source = "backend"
        filename = (
            os.path.basename(record.pathname)
            if hasattr(record, "pathname")
            else record.name
        )
        lineno = record.lineno if hasattr(record, "lineno") else 0
        session_id = get_session_id()
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        message = record.getMessage()
        if isinstance(message, str):
            try:
                if "{" in message or "[" in message:
                    sanitized = sanitize_log_data(message)
                    if sanitized != message:
                        message = sanitized
            except:
                pass
        correlation_id = get_correlation_id()
        log_format = f"[{timestamp}] [{source}] [SESSION:{session_id}] [CORR:{correlation_id}] [{record.levelname}] [{filename}:{lineno}] {message}"
        if record.exc_info:
            log_format += "\n" + self.formatException(record.exc_info)
        return log_format


class JSONFormatter(logging.Formatter):

    def format(self, record):
        log_obj = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
            "source": "backend",
            "level": record.levelname,
            "file": os.path.basename(record.pathname) if hasattr(record, "pathname") else record.name,
            "line": record.lineno if hasattr(record, "lineno") else 0,
            "session_id": get_session_id(),
            "correlation_id": get_correlation_id(),
            "message": record.getMessage(),
        }
        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_obj)


def _get_formatter() -> logging.Formatter:
    if os.environ.get("LOG_FORMAT", "").strip().lower() == "json":
        return JSONFormatter()
    return EnhancedFormatter()


def putlog(name=__file__, loglevel=logging.DEBUG):
    global _log_file_path, _shared_file_handler
    _ensure_logs_dir()
    if _log_file_path is None:
        reset_session()
    logger_name = os.path.basename(str(name))
    logger = logging.getLogger(logger_name)
    logger.setLevel(loglevel)
    _loggers.add(logger)
    if not _logging_enabled:
        logger.handlers.clear()
        logger.addHandler(logging.NullHandler())
        return logger
    formatter = _get_formatter()
    has_console = any(
        (
            isinstance(h, logging.StreamHandler)
            and (not isinstance(h, RotatingFileHandler))
            for h in logger.handlers
        )
    )
    if not has_console:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(loglevel)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
    has_shared = any((h == _shared_file_handler for h in logger.handlers))
    if not has_shared and _shared_file_handler:
        logger.addHandler(_shared_file_handler)
    return logger


def log_frontend_message(
    level, message, filename, lineno, extra_data=None, timestamp=None, correlation_id=None
):
    if not _logging_enabled:
        return
    global _log_file_path
    if _log_file_path is None:
        reset_session()
    _ensure_logs_dir()
    session_id = get_session_id()
    cid = correlation_id if correlation_id else get_correlation_id()
    if timestamp:
        try:
            dt = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            timestamp_str = dt.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        except:
            timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    else:
        timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    sanitized_message = sanitize_log_data(message)
    sanitized_extra = sanitize_log_data(extra_data) if extra_data else None
    log_entry = f"[{timestamp_str}] [frontend] [SESSION:{session_id}] [CORR:{cid}] [{level.upper()}] [{filename}:{lineno}] {sanitized_message}"
    if sanitized_extra:
        try:
            extra_json = json.dumps(sanitized_extra, indent=2)
            log_entry += f"\n{extra_json}"
        except:
            log_entry += f"\n{str(sanitized_extra)}"
    try:
        with open(_log_file_path, "a", encoding="utf-8") as f:
            f.write(log_entry + "\n")
    except Exception as e:
        print(f"Failed to write frontend log: {e}")
        print(log_entry)


reset_session()
