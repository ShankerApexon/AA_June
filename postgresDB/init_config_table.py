"""
Initialize PostgreSQL configuration table and insert app settings.
This script creates a table to store all configuration values from app.setting.json
and populates it with the necessary configuration entries.
"""

import psycopg2
import json
import os
from pathlib import Path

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

def load_app_settings():
    """Load app.setting.json configuration file."""
    # Get the root directory and navigate to config folder
    root_dir = os.path.dirname(os.path.abspath(__file__))
    config_file = os.path.join("config", "app.setting.json")
    
    try:
        with open(config_file, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading app.setting.json: {e}")
        raise

def load_aws_settings():
    """Load aws_app.setting.json configuration file."""
    config_file = os.path.join("config", "aws_app.setting.json")
    
    try:
        with open(config_file, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading aws_app.setting.json: {e}")
        raise

def load_jira_instances():
    """Load jira_instances.json configuration file."""
    config_file = os.path.join("config", "jira_instances.json")
    
    try:
        with open(config_file, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading jira_instances.json: {e}")
        raise

def load_system_settings():
    """Load system_settings.json configuration file."""
    config_file = os.path.join("config", "system_settings.json")
    
    try:
        with open(config_file, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading system_settings.json: {e}")
        raise

def create_config_table(conn):
    """Create the config table in PostgreSQL."""
    cur = conn.cursor()
    
    try:
        # Create table
        cur.execute("""
            CREATE TABLE IF NOT EXISTS app_config (
                id SERIAL PRIMARY KEY,
                config_key VARCHAR(255) NOT NULL UNIQUE,
                config_value TEXT NOT NULL,
                config_type VARCHAR(50),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        print("Config table created successfully.")
        conn.commit()
        
    except Exception as e:
        print(f"Error creating config table: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def create_aws_config_table(conn):
    """Create the aws_config table in PostgreSQL."""
    cur = conn.cursor()
    
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS aws_config (
                id SERIAL PRIMARY KEY,
                config_key VARCHAR(255) NOT NULL UNIQUE,
                config_value TEXT NOT NULL,
                config_type VARCHAR(50),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        print("AWS Config table created successfully.")
        conn.commit()
        
    except Exception as e:
        print(f"Error creating aws_config table: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def create_jira_config_table(conn):
    """Create the jira_config table in PostgreSQL."""
    cur = conn.cursor()
    
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS jira_config (
                id SERIAL PRIMARY KEY,
                config_key VARCHAR(255) NOT NULL UNIQUE,
                config_value TEXT NOT NULL,
                config_type VARCHAR(50),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        print("Jira Config table created successfully.")
        conn.commit()
        
    except Exception as e:
        print(f"Error creating jira_config table: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def create_system_settings_table(conn):
    """Create the system_settings table in PostgreSQL."""
    cur = conn.cursor()
    
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS system_settings (
                id SERIAL PRIMARY KEY,
                config_key VARCHAR(255) NOT NULL UNIQUE,
                config_value TEXT NOT NULL,
                config_type VARCHAR(50),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        print("System Settings table created successfully.")
        conn.commit()
        
    except Exception as e:
        print(f"Error creating system_settings table: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def flatten_config(config_dict, parent_key=''):
    """
    Flatten nested configuration dictionary into key-value pairs.
    Example: {"Openai": {"API_Type": "azure"}} -> {"Openai.API_Type": "azure"}
    """
    items = []
    
    for key, value in config_dict.items():
        new_key = f"{parent_key}.{key}" if parent_key else key
        
        if isinstance(value, dict):
            items.extend(flatten_config(value, new_key).items())
        elif isinstance(value, (list, dict)):
            # Store complex types as JSON strings
            items.append((new_key, json.dumps(value)))
        else:
            items.append((new_key, str(value)))
    
    return dict(items)

def insert_config_values(conn, config_dict):
    """Insert flattened configuration into the database."""
    cur = conn.cursor()
    
    try:
        # Flatten the nested config
        flat_config = flatten_config(config_dict)
        
        # Determine config type
        for key, value in flat_config.items():
            config_type = "string"
            try:
                json.loads(value)
                config_type = "json"
            except (json.JSONDecodeError, TypeError):
                if value.isdigit():
                    config_type = "integer"
                elif value.lower() in ['true', 'false']:
                    config_type = "boolean"
            
            # Insert or update the config
            cur.execute("""
                INSERT INTO app_config (config_key, config_value, config_type)
                VALUES (%s, %s, %s)
                ON CONFLICT (config_key) DO UPDATE SET
                    config_value = EXCLUDED.config_value,
                    config_type = EXCLUDED.config_type,
                    updated_at = CURRENT_TIMESTAMP
            """, (key, value, config_type))
        
        conn.commit()
        print(f"Inserted/Updated {len(flat_config)} configuration entries successfully.")
        
    except Exception as e:
        print(f"Error inserting config values: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def insert_aws_config_values(conn, config_dict):
    """Insert flattened AWS configuration into the database."""
    cur = conn.cursor()
    
    try:
        flat_config = flatten_config(config_dict)
        
        for key, value in flat_config.items():
            config_type = "string"
            try:
                json.loads(value)
                config_type = "json"
            except (json.JSONDecodeError, TypeError):
                if value.isdigit():
                    config_type = "integer"
                elif value.lower() in ['true', 'false']:
                    config_type = "boolean"
            
            cur.execute("""
                INSERT INTO aws_config (config_key, config_value, config_type)
                VALUES (%s, %s, %s)
                ON CONFLICT (config_key) DO UPDATE SET
                    config_value = EXCLUDED.config_value,
                    config_type = EXCLUDED.config_type,
                    updated_at = CURRENT_TIMESTAMP
            """, (key, value, config_type))
        
        conn.commit()
        print(f"Inserted/Updated {len(flat_config)} AWS configuration entries successfully.")
        
    except Exception as e:
        print(f"Error inserting AWS config values: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def insert_jira_config_values(conn, config_dict):
    """Insert flattened Jira configuration into the database."""
    cur = conn.cursor()
    
    try:
        flat_config = flatten_config(config_dict)
        
        for key, value in flat_config.items():
            config_type = "string"
            try:
                json.loads(value)
                config_type = "json"
            except (json.JSONDecodeError, TypeError):
                if value.isdigit():
                    config_type = "integer"
                elif value.lower() in ['true', 'false']:
                    config_type = "boolean"
            
            cur.execute("""
                INSERT INTO jira_config (config_key, config_value, config_type)
                VALUES (%s, %s, %s)
                ON CONFLICT (config_key) DO UPDATE SET
                    config_value = EXCLUDED.config_value,
                    config_type = EXCLUDED.config_type,
                    updated_at = CURRENT_TIMESTAMP
            """, (key, value, config_type))
        
        conn.commit()
        print(f"Inserted/Updated {len(flat_config)} Jira configuration entries successfully.")
        
    except Exception as e:
        print(f"Error inserting Jira config values: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def insert_system_settings_values(conn, config_dict):
    """Insert flattened system settings into the database."""
    cur = conn.cursor()
    
    try:
        flat_config = flatten_config(config_dict)
        
        for key, value in flat_config.items():
            config_type = "string"
            try:
                json.loads(value)
                config_type = "json"
            except (json.JSONDecodeError, TypeError):
                if value.isdigit():
                    config_type = "integer"
                elif value.lower() in ['true', 'false']:
                    config_type = "boolean"
            
            cur.execute("""
                INSERT INTO system_settings (config_key, config_value, config_type)
                VALUES (%s, %s, %s)
                ON CONFLICT (config_key) DO UPDATE SET
                    config_value = EXCLUDED.config_value,
                    config_type = EXCLUDED.config_type,
                    updated_at = CURRENT_TIMESTAMP
            """, (key, value, config_type))
        
        conn.commit()
        print(f"Inserted/Updated {len(flat_config)} system settings entries successfully.")
        
    except Exception as e:
        print(f"Error inserting system settings values: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def initialize_config_db():
    """
    Main function to initialize the config table and populate it with app settings.
    """
    print("Starting PostgreSQL config initialization...")
    
    conn = None
    try:
        # Connect to database
        conn = get_db_connection()
        print("Connected to PostgreSQL.")
        
        # Create all tables
        print("\n--- Creating tables ---")
        # create_config_table(conn)
        create_aws_config_table(conn)
        create_jira_config_table(conn)
        create_system_settings_table(conn)
        
        # Load and insert all configurations
        print("\n--- Loading and inserting configurations ---")
        
        # App Config
        # app_settings = load_app_settings()
        # print("Loaded app settings from app.setting.json.")
        # insert_config_values(conn, app_settings)
        
        # AWS Config
        aws_settings = load_aws_settings()
        print("Loaded AWS settings from aws_app.setting.json.")
        insert_aws_config_values(conn, aws_settings)
        
        # Jira Config
        jira_instances = load_jira_instances()
        print("Loaded Jira instances from jira_instances.json.")
        insert_jira_config_values(conn, jira_instances)
        
        # System Settings
        system_settings = load_system_settings()
        print("Loaded system settings from system_settings.json.")
        insert_system_settings_values(conn, system_settings)
        
        print("\nPostgreSQL config initialization completed successfully!")
        
    except Exception as e:
        print(f"Failed to initialize config database: {e}")
        raise
    finally:
        if conn:
            conn.close()
            print("Database connection closed.")

if __name__ == "__main__":
    initialize_config_db()
