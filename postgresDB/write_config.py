"""
Write/update application configuration into PostgreSQL database.

This module provides helpers to upsert (insert or update) flattened
configuration keys for the `system_settings` table. It intentionally
reuses the `get_db_connection` helper defined in `fetch_config.py`.
"""

import json
from typing import Any, Dict, List, Tuple

from postgresDB.fetch_config import get_db_connection


def _flatten_config(prefix: str, value: Any, out: List[Tuple[str, str, str]]):
    """Flatten nested config into list of (key, value_str, type).

    - JSON objects/arrays -> type 'json' and value is JSON string
    - booleans -> type 'boolean' and value 'true'/'false'
    - integers -> type 'integer' and string value
    - others -> type 'text'
    """
    if isinstance(value, dict):
        for k, v in value.items():
            new_prefix = f"{prefix}.{k}" if prefix else k
            _flatten_config(new_prefix, v, out)
    elif isinstance(value, list):
        # Lists are stored as json
        out.append((prefix, json.dumps(value), "json"))
    elif isinstance(value, bool):
        out.append((prefix, "true" if value else "false", "boolean"))
    elif isinstance(value, int):
        out.append((prefix, str(value), "integer"))
    elif value is None:
        out.append((prefix, "", "text"))
    else:
        # fallback to text
        out.append((prefix, str(value), "text"))


def upsert_system_settings(config: Dict[str, Any]) -> bool:
    """Upsert the given nested `config` into the `system_settings` table.

    Returns True on success, raises on failure.
    """
    entries: List[Tuple[str, str, str]] = []
    _flatten_config("", config, entries)

    if not entries:
        # nothing to write
        return True

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        sql = (
            "INSERT INTO system_settings (config_key, config_value, config_type)"
            " VALUES (%s, %s, %s)"
            " ON CONFLICT (config_key) DO UPDATE SET config_value = EXCLUDED.config_value, config_type = EXCLUDED.config_type"
        )

        cur.executemany(sql, entries)
        conn.commit()
        return True
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()
