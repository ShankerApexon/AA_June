"""
Fetch application configuration from PostgreSQL database.
This module retrieves the flattened configuration from the app_config table
and reconstructs it into a nested dictionary matching the original app.setting.json structure.
"""

import json
import os
from typing import Any, Dict

import psycopg2

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)
_DB_CONFIG_PATH = os.path.join(_PROJECT_ROOT, "config", "db_config.json")
_db_config_cache: Dict[str, Any] = {}


def get_db_config() -> Dict[str, Any]:
    if not _db_config_cache:
        with open(_DB_CONFIG_PATH, "r", encoding="utf-8") as f:
            _db_config_cache.update(json.load(f))
    return _db_config_cache.copy()


def get_db_connection():
    """Establish connection to PostgreSQL database."""
    db_config = get_db_config()
    schema = db_config.get("schema", "assurealpha")
    try:
        conn = psycopg2.connect(
            host=db_config.get("host", "localhost"),
            database=db_config.get("database", "AssureAlpha"),
            user=db_config.get("user", "postgres"),
            password=db_config.get("password", ""),
            port=int(db_config.get("port", 5432)),
            options=f"-c search_path={schema}",
        )
        return conn
    except Exception as e:
        print(f"Error connecting to PostgreSQL: {e}")
        raise


def _reconstruct_nested_dict(rows):
    """Reconstruct nested dictionary from flattened key-value pairs.
    Handles numeric indices for array reconstruction (e.g., instances.0.id -> instances[0].id).
    """
    config_dict = {}
    
    for config_key, config_value, config_type in rows:
        keys = config_key.split('.')
        
        if config_type == 'json':
            try:
                value = json.loads(config_value)
            except json.JSONDecodeError:
                value = config_value
        elif config_type == 'integer':
            value = int(config_value)
        elif config_type == 'boolean':
            value = config_value.lower() == 'true'
        else:
            value = config_value
        
        current = config_dict
        i = 0
        while i < len(keys) - 1:
            key = keys[i]
            
            if i + 1 < len(keys) and keys[i + 1].isdigit():
                if key not in current:
                    current[key] = []
                elif isinstance(current[key], dict):
                    current[key] = []
                
                if not isinstance(current[key], list):
                    current[key] = []
                
                arr_idx = int(keys[i + 1])
                while arr_idx >= len(current[key]):
                    current[key].append({})
                
                if not isinstance(current[key][arr_idx], dict):
                    current[key][arr_idx] = {}
                
                current = current[key][arr_idx]
                i += 2
            else:
                if isinstance(current, list):
                    if len(current) == 0:
                        current.append({})
                    if isinstance(current[-1], dict):
                        current = current[-1]
                    else:
                        current.append({})
                        current = current[-1]
                
                if key not in current:
                    current[key] = {}
                elif isinstance(current[key], list):
                    if i + 1 < len(keys) and keys[i + 1].isdigit():
                        pass
                    else:
                        current[key] = {}
                current = current[key]
                i += 1
        
        if isinstance(current, list):
            if len(current) == 0:
                current.append({})
            if isinstance(current[-1], dict):
                current = current[-1]
            else:
                current.append({})
                current = current[-1]
        
        final_key = keys[-1]
        current[final_key] = value
    
    return config_dict

def fetch_app_config_from_db() -> Dict[str, Any]:
    """
    Fetch all configuration from the app_config table and reconstruct into nested dict.
    
    Returns:
        dict: Nested configuration dictionary matching app.setting.json structure
    """
    conn = None
    cur = None
    
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        # Fetch all config entries
        cur.execute("""
            SELECT config_key, config_value, config_type
            FROM app_config
            ORDER BY config_key
        """)
        
        rows = cur.fetchall()
        
        if not rows:
            print("Warning: No configuration found in database.")
            return {}
        
        return _reconstruct_nested_dict(rows)
        
    except Exception as e:
        print(f"Error fetching config from database: {e}")
        raise
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# ===== AWS Config Functions =====

def fetch_aws_config_from_db() -> Dict[str, Any]:
    """
    Fetch all AWS configuration from the aws_config table and reconstruct into nested dict.
    
    Returns:
        dict: Nested AWS configuration dictionary
    """
    conn = None
    cur = None
    
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("""
            SELECT config_key, config_value, config_type
            FROM aws_config
            ORDER BY config_key
        """)
        
        rows = cur.fetchall()
        
        if not rows:
            print("Warning: No AWS configuration found in database.")
            return {}
        
        config_dict = {}
        
        for config_key, config_value, config_type in rows:
            keys = config_key.split('.')
            
            if config_type == 'json':
                try:
                    value = json.loads(config_value)
                except json.JSONDecodeError:
                    value = config_value
            elif config_type == 'integer':
                value = int(config_value)
            elif config_type == 'boolean':
                value = config_value.lower() == 'true'
            else:
                value = config_value
            
            current = config_dict
            for key in keys[:-1]:
                if key not in current:
                    current[key] = {}
                current = current[key]
            
            current[keys[-1]] = value
        
        return config_dict
        
    except Exception as e:
        print(f"Error fetching AWS config from database: {e}")
        raise
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# ===== Jira Config Functions =====

def fetch_jira_config_from_db() -> Dict[str, Any]:
    """
    Fetch all Jira configuration from the jira_config table and reconstruct into nested dict.
    
    Returns:
        dict: Nested Jira configuration dictionary
    """
    conn = None
    cur = None
    
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("""
            SELECT config_key, config_value, config_type
            FROM jira_config
            ORDER BY config_key
        """)
        
        rows = cur.fetchall()
        
        if not rows:
            print("Warning: No Jira configuration found in database.")
            return {}
        
        config_dict = {}
        
        for config_key, config_value, config_type in rows:
            keys = config_key.split('.')
            
            if config_type == 'json':
                try:
                    value = json.loads(config_value)
                except json.JSONDecodeError:
                    value = config_value
            elif config_type == 'integer':
                value = int(config_value)
            elif config_type == 'boolean':
                value = config_value.lower() == 'true'
            else:
                value = config_value
            
            current = config_dict
            for key in keys[:-1]:
                if key not in current:
                    current[key] = {}
                current = current[key]
            
            current[keys[-1]] = value
        
        return config_dict
        
    except Exception as e:
        print(f"Error fetching Jira config from database: {e}")
        raise
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

# ===== System Settings Functions =====

def fetch_system_settings_from_db() -> Dict[str, Any]:
    """
    Fetch all system settings from the system_settings table and reconstruct into nested dict.
    
    Returns:
        dict: Nested system settings dictionary
    """
    conn = None
    cur = None
    
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("""
            SELECT config_key, config_value, config_type
            FROM system_settings
            ORDER BY config_key
        """)
        
        rows = cur.fetchall()
        
        if not rows:
            print("Warning: No system settings found in database.")
            return {}
        
        return _reconstruct_nested_dict(rows)
        
    except Exception as e:
        print(f"Error fetching system settings from database: {e}")
        raise
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


# ===== Public API Methods =====

def get_aws_config() -> Dict[str, Any]:
    """Public method to get AWS configuration from PostgreSQL."""
    return fetch_aws_config_from_db()

def get_jira_config() -> Dict[str, Any]:
    """Public method to get Jira configuration from PostgreSQL."""
    return fetch_jira_config_from_db()

APP_CONFIG = fetch_app_config_from_db()
AWS_CONFIG = fetch_aws_config_from_db()
JIRA_CONFIG = fetch_jira_config_from_db()
SYSTEM_SETTINGS = fetch_system_settings_from_db()

print(SYSTEM_SETTINGS["module_models"])
