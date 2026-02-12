"""
Write/update application configuration into PostgreSQL database.

This module provides helpers to upsert (insert or update) flattened
configuration keys for the `app_config`, `jira_config`, and `system_settings` tables.
It intentionally reuses the `get_db_connection` helper defined in `fetch_config.py`.
"""

import json
from typing import Any, Dict, List, Tuple

from postgresDB.fetch_config import get_db_connection


def _flatten_config(prefix: str, value: Any, out: List[Tuple[str, str, str]]):
    """Flatten nested config into list of (key, value_str, type).

    - JSON objects -> flattened with dot notation
    - Arrays of objects -> flattened with index (e.g., instances.0.id, instances.0.name)
    - Arrays of primitives -> stored as JSON string
    - booleans -> type 'boolean' and value 'true'/'false'
    - integers -> type 'integer' and string value
    - others -> type 'text'
    """
    if isinstance(value, dict):
        for k, v in value.items():
            new_prefix = f"{prefix}.{k}" if prefix else k
            _flatten_config(new_prefix, v, out)
    elif isinstance(value, list):
        if value and isinstance(value[0], dict):
            for idx, item in enumerate(value):
                new_prefix = f"{prefix}.{idx}" if prefix else str(idx)
                _flatten_config(new_prefix, item, out)
        else:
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


def upsert_app_config(config: Dict[str, Any]) -> bool:
    """Upsert the given nested `config` into the `app_config` table.

    Returns True on success, raises on failure.
    """
    entries: List[Tuple[str, str, str]] = []
    _flatten_config("", config, entries)

    if not entries:
        return True

    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor()

        sql = (
            "INSERT INTO app_config (config_key, config_value, config_type)"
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


def upsert_jira_config(config: Dict[str, Any]) -> bool:
    """Upsert the given nested `config` into normalized jira tables.

    Returns True on success, raises on failure.
    """
    conn = None
    cur = None
    
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        instances = config.get("instances", [])
        active_instance_id = config.get("active_instance_id")
        
        instance_ids_in_config = {inst.get("id") for inst in instances if inst.get("id")}
        
        cur.execute("SELECT id FROM jira_instances")
        existing_ids = {row[0] for row in cur.fetchall()}
        
        ids_to_delete = existing_ids - instance_ids_in_config
        if ids_to_delete:
            for instance_id_to_delete in ids_to_delete:
                cur.execute("DELETE FROM jira_instances WHERE id = %s", (instance_id_to_delete,))
        
        cur.execute("""
            UPDATE jira_instances SET is_active = FALSE
        """)
        
        for instance in instances:
            instance_id = instance.get("id")
            if not instance_id:
                continue
            
            is_active = False
            if active_instance_id and instance_id == active_instance_id:
                is_active = True
            elif not active_instance_id and instance.get("is_active", False):
                is_active = True
            
            created_at = None
            updated_at = None
            
            if instance.get("created_at"):
                try:
                    from datetime import datetime
                    created_at = datetime.fromisoformat(instance["created_at"].replace("Z", "+00:00"))
                except:
                    pass
            
            if instance.get("updated_at"):
                try:
                    from datetime import datetime
                    updated_at = datetime.fromisoformat(instance["updated_at"].replace("Z", "+00:00"))
                except:
                    pass
            
            instance_name = instance.get("name", "")
            instance_description = instance.get("description")
            instance_config = instance.get("config", {})
            
            cur.execute("""
                INSERT INTO jira_instances (id, name, description, is_active, config, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    name = EXCLUDED.name,
                    description = EXCLUDED.description,
                    is_active = EXCLUDED.is_active,
                    config = EXCLUDED.config,
                    updated_at = EXCLUDED.updated_at
            """, (
                instance_id,
                instance_name,
                instance_description,
                is_active,
                json.dumps(instance_config),
                created_at,
                updated_at
            ))
        
        conn.commit()
        return True
    except Exception as e:
        if conn:
            conn.rollback()
        raise Exception(f"Failed to upsert jira config: {str(e)}")
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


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
