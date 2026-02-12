"""
Initialize PostgreSQL configuration table and insert app settings.
This script creates a table to store all configuration values from app.setting.json
and populates it with the necessary configuration entries.
"""

import json
import os

import psycopg2
from psycopg2 import sql


def get_db_config():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(script_dir)
    config_path = os.path.join(project_root, "config", "db_config.json")
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_db_connection():
    db_config = get_db_config()
    schema = db_config.get("schema", "assurealpha")
    return psycopg2.connect(
        host=db_config.get("host", "localhost"),
        database=db_config.get("database", "AssureAlpha"),
        user=db_config.get("user", "postgres"),
        password=db_config.get("password", ""),
        port=int(db_config.get("port", 5432)),
        options=f"-c search_path={schema}",
    )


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

def create_assurealpha_schema(conn):
    schema = get_db_config().get("schema", "assurealpha")
    cur = conn.cursor()
    try:
        cur.execute(
            sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema))
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()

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

def create_jira_instances_table(conn):
    """Create the jira_instances table in PostgreSQL."""
    cur = conn.cursor()
    
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS jira_instances (
                id VARCHAR(255) PRIMARY KEY,
                name VARCHAR(255) NOT NULL,
                description TEXT,
                is_active BOOLEAN DEFAULT FALSE,
                config JSONB NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_jira_instances_active ON jira_instances(is_active)
        """)
        
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_jira_instances_name ON jira_instances(name)
        """)
        
        print("Jira Instances table created successfully.")
        conn.commit()
        
    except Exception as e:
        print(f"Error creating jira_instances table: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def create_jira_settings_table(conn):
    """Create the jira_settings table in PostgreSQL."""
    cur = conn.cursor()
    
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS jira_settings (
                id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
                settings JSONB NOT NULL DEFAULT '{}'::jsonb,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        print("Jira Settings table created successfully.")
        conn.commit()
        
    except Exception as e:
        print(f"Error creating jira_settings table: {e}")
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
    Arrays of objects are flattened with index: instances.0.id, instances.0.name, etc.
    """
    items = []
    
    for key, value in config_dict.items():
        new_key = f"{parent_key}.{key}" if parent_key else key
        
        if isinstance(value, dict):
            items.extend(flatten_config(value, new_key).items())
        elif isinstance(value, list):
            if value and isinstance(value[0], dict):
                for idx, item in enumerate(value):
                    items.extend(flatten_config(item, f"{new_key}.{idx}").items())
            else:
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

def insert_jira_instances_data(conn, jira_data):
    """Insert Jira instances data into normalized tables."""
    cur = conn.cursor()
    
    try:
        instances = jira_data.get("instances", [])
        active_instance_id = jira_data.get("active_instance_id")
        settings = jira_data.get("settings", {})
        
        if active_instance_id:
            cur.execute("""
                UPDATE jira_instances SET is_active = FALSE
            """)
        
        for instance in instances:
            instance_id = instance.get("id")
            if not instance_id:
                print(f"Warning: Skipping instance without ID: {instance.get('name', 'Unknown')}")
                continue
            
            is_active = instance.get("is_active", False)
            if active_instance_id and instance_id == active_instance_id:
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
                instance.get("name", ""),
                instance.get("description"),
                is_active,
                json.dumps(instance.get("config", {})),
                created_at,
                updated_at
            ))
        
        cur.execute("""
            INSERT INTO jira_settings (id, settings)
            VALUES (1, %s::jsonb)
            ON CONFLICT (id) DO UPDATE SET
                settings = EXCLUDED.settings,
                updated_at = CURRENT_TIMESTAMP
        """, (json.dumps(settings),))
        
        conn.commit()
        print(f"Inserted/Updated {len(instances)} Jira instances successfully.")
        
    except Exception as e:
        print(f"Error inserting Jira instances data: {e}")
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
        print("\n--- Creating schema if not exists ---")
        create_assurealpha_schema(conn)
        print("\n--- Creating tables ---")
        create_config_table(conn)
        create_aws_config_table(conn)
        create_jira_config_table(conn)
        create_jira_instances_table(conn)
        create_jira_settings_table(conn)
        create_system_settings_table(conn)
        
        # Load and insert all configurations
        print("\n--- Loading and inserting configurations ---")
        
        # App Config
        app_settings = load_app_settings()
        print("Loaded app settings from app.setting.json.")
        insert_config_values(conn, app_settings)
        
        # AWS Config
        aws_settings = load_aws_settings()
        print("Loaded AWS settings from aws_app.setting.json.")
        insert_aws_config_values(conn, aws_settings)
        
        # Jira Config - New normalized tables
        jira_instances = load_jira_instances()
        print("Loaded Jira instances from jira_instances.json.")
        insert_jira_instances_data(conn, jira_instances)
        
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
