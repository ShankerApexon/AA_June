import os
import threading

from cachetools import TTLCache

_DEFAULT_TTL = int(os.environ.get("CACHE_TTL_SECONDS", "120"))
_DEFAULT_MAXSIZE = int(os.environ.get("CACHE_MAXSIZE", "500"))

_cache = TTLCache(maxsize=_DEFAULT_MAXSIZE, ttl=_DEFAULT_TTL)
_lock = threading.RLock()


def get(key):
    with _lock:
        return _cache.get(key)


def set(key, value):
    with _lock:
        _cache[key] = value


def delete(key):
    with _lock:
        if key in _cache:
            del _cache[key]


def clear_pattern(prefix):
    with _lock:
        keys_to_delete = [k for k in _cache.keys() if k.startswith(prefix)]
        for k in keys_to_delete:
            del _cache[k]


def get_ttl():
    return _DEFAULT_TTL


def get_maxsize():
    return _DEFAULT_MAXSIZE
