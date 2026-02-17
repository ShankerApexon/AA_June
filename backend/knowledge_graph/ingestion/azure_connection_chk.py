from neo4j import GraphDatabase
import time

print("=" * 60)
print("NEO4J REMOTE CONNECTION TEST")
print("=" * 60)

# CHANGE THIS to your remote server's IP/hostname
# From earlier: aa_user@assurealpha-db (the Linux server where Docker is running)
remote_host = "assurealpha-db"  # or use IP like "192.168.x.x"
password = "Assurealpha@123"  # The password from Docker setup

print(f"\nAttempting to connect:")
print(f"  URI: bolt://{remote_host}:7687")
print(f"  User: neo4j")
print(f"  Password: {password}")

# Retry connection with longer timeout
max_retries = 3
for attempt in range(1, max_retries + 1):
    print(f"\nAttempt {attempt}/{max_retries}...")
    try:
        driver = GraphDatabase.driver(
            f"bolt://{remote_host}:7687",
            auth=("neo4j", password),
            connection_timeout=15.0
        )
        driver.verify_connectivity()
        print("✓ Connection successful!")
        
        with driver.session() as session:
            result = session.run("RETURN 'Neo4j is working!' as message")
            for record in result:
                print(f"✓ {record['message']}")
        
        driver.close()
        exit(0)
    except Exception as e:
        print(f"✗ Failed: {str(e)[:100]}")
        if attempt < max_retries:
            print("Waiting 5 seconds before retry...")
            time.sleep(5)

print("\n" + "=" * 60)
print("Connection failed")
print("=" * 60)
print("\nIMPORTANT:")
print(f"1. Verify the remote host: {remote_host}")
print(f"2. Verify port 7687 is accessible from your Windows machine")
print(f"3. Verify the password is correct: {password}")
print(f"\nIf hostname is wrong, update 'remote_host' variable above")




