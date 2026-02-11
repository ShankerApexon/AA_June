"""
Fetch application configuration from PostgreSQL database.
This module retrieves the flattened configuration from the app_config table
and reconstructs it into a nested dictionary matching the original app.setting.json structure.
"""

import psycopg2
import json
from typing import Dict, Any

def get_db_connection():
    """Establish connection to PostgreSQL database."""
    try:
        conn = psycopg2.connect(
            host="localhost",
            database="postgres",
            user="postgres",
            password="1234",
            port=5432
        )
        return conn
    except Exception as e:
        print(f"Error connecting to PostgreSQL: {e}")
        raise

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
        
        # Reconstruct nested dictionary
        config_dict = {}
        
        for config_key, config_value, config_type in rows:
            # Split the key by dots to recreate nested structure
            keys = config_key.split('.')
            
            # Parse value based on type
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
            
            # Navigate/create nested structure
            current = config_dict
            for key in keys[:-1]:
                if key not in current:
                    current[key] = {}
                current = current[key]
            
            # Set the final value
            current[keys[-1]] = value
        
        return config_dict
        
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
