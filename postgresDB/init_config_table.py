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
    from dotenv import load_dotenv
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_dotenv(os.path.join(project_root, ".env"))
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "database": os.getenv("DB_NAME", "AssureAlpha"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", ""),
        "port": int(os.getenv("DB_PORT", "5432")),
        "schema": os.getenv("DB_SCHEMA", "assurealpha"),
    }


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


def _load_json_if_exists(project_root, rel_path):
    p = os.path.join(project_root, rel_path)
    if os.path.exists(p):
        with open(p, 'r', encoding='utf-8') as f:
            return json.load(f)
    return None

def _build_app_settings_from_env():
    from dotenv import load_dotenv
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_dotenv(os.path.join(project_root, ".env"))
    return {
        "Openai": {
            "API_Type": os.getenv("OPENAI_API_TYPE", "azure"),
            "API_Base": os.getenv("AZURE_OPENAI_ENDPOINT", ""),
            "API_Key": os.getenv("AZURE_OPENAI_API_KEY", ""),
            "API_Version": os.getenv("AZURE_OPENAI_API_VERSION", ""),
            "Engine": os.getenv("AZURE_OPENAI_ENGINE", "gpt-4-32k"),
        },
        "Azure": {
            "AzureApiKey": os.getenv("AZURE_API_KEY", ""),
            "AzureEndpoint": os.getenv("AZURE_ENDPOINT", ""),
        },
        "AzureCognitiveSearch": {
            "SearchServiceName": os.getenv("AZURE_SEARCH_SERVICE", ""),
            "SearchAdminKey": os.getenv("AZURE_SEARCH_ADMIN_KEY", ""),
        },
    }

def load_app_settings():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = _load_json_if_exists(project_root, "config/app.setting.json")
    if cfg:
        return cfg
    return _build_app_settings_from_env()

def load_aws_settings():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = _load_json_if_exists(project_root, "config/aws_app.setting.json")
    if cfg:
        return cfg
    from dotenv import load_dotenv
    load_dotenv(os.path.join(project_root, ".env"))
    return {
        "AWS": {
            "AccessKey": os.getenv("AWS_ACCESS_KEY"),
            "SecretKey": os.getenv("AWS_SECRET_KEY"),
            "Region": os.getenv("AWS_REGION", "ap-south-1"),
            "OpenSearchEndpoint": os.getenv("AWS_OPENSEARCH_ENDPOINT", ""),
            "OpenSearchIndex": os.getenv("AWS_OPENSEARCH_INDEX", "test-cases-vector1"),
        },
        "AWSBedrock": {"Region": os.getenv("AWS_REGION", "ap-south-1"), "ModelId": os.getenv("AWS_BEDROCK_MODEL", "amazon.titan-embed-text-v2:0")},
        "AWSOpenSearch": {"Endpoint": os.getenv("AWS_OPENSEARCH_ENDPOINT", ""), "IndexName": os.getenv("AWS_OPENSEARCH_INDEX", "test-cases-vector1")},
    }

def load_jira_instances():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = _load_json_if_exists(project_root, "config/jira_instances.json")
    if cfg:
        return cfg
    return {"instances": [], "active_instance_id": None}

def load_system_settings():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = _load_json_if_exists(project_root, "config/system_settings.json")
    if cfg:
        return cfg
    return {}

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

def create_auth_table(conn):
    cur = conn.cursor()
    
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS auth_users (
                id SERIAL PRIMARY KEY,
                username VARCHAR(255) NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                email VARCHAR(255),
                role VARCHAR(50) DEFAULT 'user',
                is_active BOOLEAN DEFAULT TRUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_auth_users_username ON auth_users(username)
        """)
        
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_auth_users_active ON auth_users(is_active)
        """)
        
        print("Auth Users table created successfully.")
        conn.commit()
        
    except Exception as e:
        print(f"Error creating auth_users table: {e}")
        conn.rollback()
        raise
    finally:
        cur.close()

def migrate_auth_from_env(conn):
    from dotenv import load_dotenv
    import os
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.dirname(script_dir)
    env_path = os.path.join(project_root, ".env")
    
    if not os.path.exists(env_path):
        print(f"Warning: .env file not found at {env_path}")
        return
    
    load_dotenv(env_path, override=True)
    
    credentials = {}
    
    admin_username = os.getenv("ASSUREALPHA_AUTH_ADMIN_USERNAME")
    admin_password_hash = os.getenv("ASSUREALPHA_AUTH_ADMIN_PASSWORD_HASH")
    admin_email = os.getenv("ASSUREALPHA_AUTH_ADMIN_EMAIL", "")
    admin_role = os.getenv("ASSUREALPHA_AUTH_ADMIN_ROLE", "admin")
    
    if admin_username and admin_password_hash:
        credentials[admin_username] = {
            "username": admin_username,
            "password_hash": admin_password_hash,
            "role": admin_role,
            "email": admin_email
        }
    
    json_users_str = os.getenv("ASSUREALPHA_AUTH_USERS_JSON", "{}")
    try:
        if json_users_str:
            json_users = json.loads(json_users_str)
            for username, data in json_users.items():
                if username not in credentials:
                    credentials[username] = data
    except json.JSONDecodeError as e:
        print(f"Failed to parse users JSON from env: {e}")
    
    if not credentials:
        print("No credentials found in .env file to migrate.")
        return
    
    cur = conn.cursor()
    
    try:
        migrated_count = 0
        for username, data in credentials.items():
            cur.execute("""
                INSERT INTO auth_users (username, password_hash, email, role, is_active)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (username) DO UPDATE SET
                    password_hash = EXCLUDED.password_hash,
                    email = EXCLUDED.email,
                    role = EXCLUDED.role,
                    updated_at = CURRENT_TIMESTAMP
            """, (
                username,
                data.get("password_hash", ""),
                data.get("email", ""),
                data.get("role", "user"),
                True
            ))
            migrated_count += 1
        
        conn.commit()
        print(f"Successfully migrated {migrated_count} user(s) to PostgreSQL.")
        
    except Exception as e:
        print(f"Error migrating credentials: {e}")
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

def insert_jira_instances_data(conn, jira_data):
    """Insert Jira instances data into normalized tables."""
    cur = conn.cursor()
    
    try:
        instances = jira_data.get("instances", [])
        active_instance_id = jira_data.get("active_instance_id")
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
        create_jira_instances_table(conn)
        create_system_settings_table(conn)
        
        # Load and insert all configurations
        print("\n--- Loading and inserting configurations ---")
        
        # App Config
        app_settings = load_app_settings()
        print("Loaded app settings.")
        insert_config_values(conn, app_settings)
        
        # AWS Config
        aws_settings = load_aws_settings()
        print("Loaded AWS settings.")
        insert_aws_config_values(conn, aws_settings)
        
        # Jira Config - New normalized tables
        jira_instances = load_jira_instances()
        print("Loaded Jira instances.")
        insert_jira_instances_data(conn, jira_instances)
        
        # System Settings
        system_settings = load_system_settings()
        print("Loaded system settings.")
        insert_system_settings_values(conn, system_settings)
        
        print("\n--- Creating auth table and migrating credentials ---")
        create_auth_table(conn)
        migrate_auth_from_env(conn)
        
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
