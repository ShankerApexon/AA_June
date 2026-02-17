import psycopg2
import json

# Your PostgreSQL config (already working)
PG_CONFIG = {
  "host": "4.240.103.6",
  "database": "AssureAlpha_UAT",
  "user": "AssureAlpha_UAT",
  "password": "admin123",
  "port": 5432,
  "schema": "assurealpha"
}

NEO4J_HOST = "4.240.103.6"
NEO4J_PORT = 7687
NEO4J_URI = f"bolt://{NEO4J_HOST}:{NEO4J_PORT}"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "Assurealpha@123"

# ChromaDB credentials (Azure VM)
AZURE_HOST = "4.240.103.6"
AZURE_PORT = 8000
AZURE_URL = f"http://{AZURE_HOST}:{AZURE_PORT}"
COLLECTION_NAME = "kg_nodes"

def get_postgres_connection():
    """Establish connection to PostgreSQL"""
    try:
        conn = psycopg2.connect(
            host=PG_CONFIG["host"],
            database=PG_CONFIG["database"],
            user=PG_CONFIG["user"],
            password=PG_CONFIG["password"],
            port=PG_CONFIG["port"],
            options=f"-c search_path={PG_CONFIG['schema']}"
        )
        return conn
    except Exception as e:
        print(f"❌ Connection failed: {e}")
        raise

def create_credentials_table(conn):
    """Create credentials table if it doesn't exist"""
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS service_credentials (
            id          SERIAL PRIMARY KEY,
            service_name VARCHAR(50) UNIQUE,
            credentials  JSONB,
            is_active    BOOLEAN DEFAULT TRUE,
            created_at   TIMESTAMP DEFAULT NOW(),
            updated_at   TIMESTAMP DEFAULT NOW()
        )
    """)
    conn.commit()
    print("✅ Table 'service_credentials' ready!")

def store_credentials(conn, service_name: str, credentials: dict):
    """Store or update credentials for a service"""
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO service_credentials (service_name, credentials)
        VALUES (%s, %s)
        ON CONFLICT (service_name)
        DO UPDATE SET
            credentials = EXCLUDED.credentials,
            updated_at  = NOW()
    """, (service_name, json.dumps(credentials)))
    
    conn.commit()
    print(f"✅ Stored credentials for: {service_name}")

def get_credentials(conn, service_name: str):
    """Fetch credentials for a service"""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT credentials
        FROM service_credentials
        WHERE service_name = %s AND is_active = TRUE
    """, (service_name,))
    
    result = cursor.fetchone()
    return result[0] if result else None

def setup():
    conn = get_postgres_connection()
    
    # Create table
    # create_credentials_table(conn)
    
    # Store Neo4j credentials
    store_credentials(conn, "neo4j", {
        "host":     NEO4J_HOST,
        "port":     NEO4J_PORT,
        "uri":      NEO4J_URI,
        "user":     NEO4J_USER,
        "password": NEO4J_PASSWORD
    })
    
    # Store ChromaDB credentials
    store_credentials(conn, "chromadb", {
        "host":            AZURE_HOST,
        "port":            AZURE_PORT,
        "url":             AZURE_URL,
        "collection_name": COLLECTION_NAME
    })
    
    # Verify stored credentials
    print("\n🔍 Verifying stored credentials...")
    
    neo4j_creds  = get_credentials(conn, "neo4j")
    chroma_creds = get_credentials(conn, "chromadb")
    
    print(f"\n📦 Neo4j credentials:")
    print(f"   host : {neo4j_creds['host']}")
    print(f"   port : {neo4j_creds['port']}")
    print(f"   uri  : {neo4j_creds['uri']}")
    print(f"   user : {neo4j_creds['user']}")
    
    print(f"\n📦 ChromaDB credentials:")
    print(f"   host            : {chroma_creds['host']}")
    print(f"   port            : {chroma_creds['port']}")
    print(f"   url             : {chroma_creds['url']}")
    print(f"   collection_name : {chroma_creds['collection_name']}")
    
    conn.close()
    print("\n✅ Setup complete!")

if __name__ == "__main__":
    setup()
