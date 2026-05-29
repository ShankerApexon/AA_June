"""
Fetch application configuration from PostgreSQL database.
This module retrieves the flattened configuration from the app_config table
and reconstructs it into a nested dictionary matching the original app.setting.json structure.
"""

import json
import os
from typing import Any, Dict

from dotenv import load_dotenv

import psycopg2

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)
load_dotenv(os.path.join(_PROJECT_ROOT, ".env"))

_db_config_cache: Dict[str, Any] = {}


def get_db_config() -> Dict[str, Any]:
    if not _db_config_cache:
        _db_config_cache.update({
            "host": os.getenv("DB_HOST", "localhost"),
            "database": os.getenv("DB_NAME", "AssureAlpha"),
            "user": os.getenv("DB_USER", "postgres"),
            "password": os.getenv("DB_PASSWORD", ""),
            "port": int(os.getenv("DB_PORT", "5432")),
            "schema": os.getenv("DB_SCHEMA", "assurealpha"),
        })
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
    Fetch all Jira configuration from normalized tables.
    
    Returns:
        dict: Nested Jira configuration dictionary with instances and active_instance_id
    """
    conn = None
    cur = None
    
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("""
            SELECT id, name, description, is_active, config, created_at, updated_at
            FROM jira_instances
            ORDER BY created_at
        """)
        
        instances = []
        for row in cur.fetchall():
            instance = {
                "id": row[0],
                "name": row[1],
                "description": row[2],
                "is_active": row[3],
                "config": row[4]
            }
            
            if row[5]:
                instance["created_at"] = row[5].isoformat() + "Z"
            if row[6]:
                instance["updated_at"] = row[6].isoformat() + "Z"
            
            instances.append(instance)
        
        cur.execute("""
            SELECT id FROM jira_instances WHERE is_active = TRUE LIMIT 1
        """)
        
        row = cur.fetchone()
        active_instance_id = row[0] if row else None
        
        return {
            "instances": instances,
            "active_instance_id": active_instance_id,
        }
        
    except Exception as e:
        print(f"Error fetching Jira config from database: {e}")
        return {
            "instances": [],
            "active_instance_id": None,
        }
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
        return {}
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

def get_app_config_safe() -> Dict[str, Any]:
    try:
        cfg = fetch_app_config_from_db()
        try:
            aws = fetch_aws_config_from_db()
            for k, v in aws.items():
                if k not in cfg:
                    cfg[k] = v
                elif isinstance(v, dict) and isinstance(cfg.get(k), dict):
                    cfg[k] = {**v, **cfg[k]}
        except Exception:
            pass
        return cfg
    except Exception:
        return {}


def get_runtime_app_config() -> Dict[str, Any]:
    try:
        config = fetch_app_config_from_db()
    except Exception as e:
        print(f"Warning: Could not fetch app_config from DB: {e}. Using env-only config.")
        config = {}
    if not isinstance(config, dict):
        config = {}
    if not config:
        config = {
            "Openai": {},
            "Azure": {},
            "AzureCognitiveSearch": {},
            "AWS": {},
            "AWSOpenSearch": {},
            "AWSBedrock": {},
        }
    if "Openai" not in config:
        config["Openai"] = {}
    if "AzureCognitiveSearch" not in config:
        config["AzureCognitiveSearch"] = {}
    if "AWS" not in config:
        config["AWS"] = {}
    if "AWSOpenSearch" not in config:
        config["AWSOpenSearch"] = {}
    if "AWSBedrock" not in config:
        config["AWSBedrock"] = {}
    if "Azure" not in config:
        config["Azure"] = {}
    openai_cfg = config["Openai"]
    azure_gen_cfg = config["Azure"]
    azure_cfg = config["AzureCognitiveSearch"]
    aws_cfg = config["AWS"]
    aws_os_cfg = config["AWSOpenSearch"]
    aws_br_cfg = config["AWSBedrock"]
    openai_cfg["API_Type"] = os.getenv("OPENAI_API_TYPE") or openai_cfg.get("API_Type") or "azure"
    openai_cfg["API_Key"] = os.getenv("AZURE_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") or openai_cfg.get("API_Key") or ""
    openai_cfg["API_Base"] = os.getenv("AZURE_OPENAI_API_BASE") or os.getenv("AZURE_OPENAI_ENDPOINT") or openai_cfg.get("API_Base") or ""
    openai_cfg["API_Version"] = os.getenv("AZURE_OPENAI_API_VERSION") or openai_cfg.get("API_Version") or ""
    openai_cfg["Engine"] = os.getenv("AZURE_OPENAI_ENGINE") or openai_cfg.get("Engine") or ""
    azure_gen_cfg["AzureApiKey"] = openai_cfg["API_Key"] or azure_gen_cfg.get("AzureApiKey") or ""
    azure_gen_cfg["AzureEndpoint"] = openai_cfg["API_Base"] or azure_gen_cfg.get("AzureEndpoint") or ""
    azure_gen_cfg["EmbeddingModel"] = os.getenv("AZURE_EMBEDDING_MODEL") or azure_gen_cfg.get("EmbeddingModel") or "text-embedding-ada-002"
    search_endpoint = os.getenv("AZURE_SEARCH_ENDPOINT") or azure_cfg.get("SearchServiceEndpoint", "")
    search_service_name = azure_cfg.get("SearchServiceName", "")
    if search_endpoint:
        if search_endpoint.startswith("https://") and search_endpoint.endswith(".search.windows.net"):
            search_service_name = search_endpoint.replace("https://", "").replace(".search.windows.net", "")
            azure_cfg["SearchServiceEndpoint"] = search_endpoint
    azure_cfg["SearchServiceName"] = search_service_name or (search_endpoint.replace("https://", "").replace(".search.windows.net", "") if search_endpoint else "")
    azure_cfg["SearchAdminKey"] = os.getenv("AZURE_SEARCH_ADMIN_KEY") or azure_cfg.get("SearchAdminKey", "")
    azure_cfg["IndexName"] = os.getenv("AZURE_SEARCH_INDEX", azure_cfg.get("IndexName", ""))
    aws_cfg["AccessKey"] = os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY") or aws_cfg.get("AccessKey", "")
    aws_cfg["SecretKey"] = os.getenv("AWS_SECRET_ACCESS_KEY") or os.getenv("AWS_SECRET_KEY") or aws_cfg.get("SecretKey", "")
    aws_cfg["Region"] = os.getenv("AWS_DEFAULT_REGION", os.getenv("AWS_REGION", "ap-south-1"))
    aws_os_cfg["MasterPassword"] = os.getenv("AWS_OPENSEARCH_MASTER_PASSWORD", "")
    aws_br_cfg["ModelId"] = os.getenv("AWS_BEDROCK_MODEL_ID", "")
    return config


try:
    APP_CONFIG = fetch_app_config_from_db()
except Exception:
    APP_CONFIG = {}

try:
    AWS_CONFIG = fetch_aws_config_from_db()
except Exception:
    AWS_CONFIG = {}

try:
    JIRA_CONFIG = fetch_jira_config_from_db()
except Exception:
    JIRA_CONFIG = {"instances": [], "active_instance_id": None}

try:
    SYSTEM_SETTINGS = fetch_system_settings_from_db()
except Exception:
    SYSTEM_SETTINGS = {}
