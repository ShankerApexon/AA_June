from neo4j import GraphDatabase
import time

print("=" * 60)
print("NEO4J AZURE CONNECTION TEST")
print("=" * 60)

# Azure VM details
azure_host = "4.240.103.6"
neo4j_user = "neo4j"
neo4j_password = "Assurealpha@123"
neo4j_port = 7687

print(f"\nConnection Details:")
print(f"  Host: {azure_host}")
print(f"  Port: {neo4j_port}")
print(f"  User: {neo4j_user}")
print(f"  Password: {neo4j_password}")

print("\n" + "=" * 60)
print("Attempting to connect...")
print("=" * 60)

# Try to connect multiple times
max_retries = 5
for attempt in range(1, max_retries + 1):
    try:
        print(f"\n[Attempt {attempt}/{max_retries}] Connecting...")
        
        driver = GraphDatabase.driver(
            f"bolt://{azure_host}:{neo4j_port}",
            auth=(neo4j_user, neo4j_password),
            connection_timeout=10.0
        )
        
        driver.verify_connectivity()
        print("✓ Connection successful!")
        
        # Test a simple query
        with driver.session() as session:
            result = session.run("RETURN 'Neo4j is working!' as message")
            for record in result:
                print(f"✓ Query result: {record['message']}")
        
        driver.close()
        print("\n" + "=" * 60)
        print("SUCCESS! Neo4j is accessible from Windows")
        print("=" * 60)
        exit(0)
        
    except Exception as e:
        print(f"✗ Failed: {str(e)[:80]}")
        if attempt < max_retries:
            wait_time = 3
            print(f"Retrying in {wait_time} seconds...")
            time.sleep(wait_time)

print("\n" + "=" * 60)
print("FAILED - Could not connect to Neo4j")
print("=" * 60)
print("\nTroubleshooting:")
print("1. Verify the setup script ran successfully on Azure VM")
print("2. Check if Azure firewall allows port 7687 inbound")
print("3. Verify 4.240.103.6 is correct and reachable")
print("4. SSH into Azure VM and run: sudo docker logs neo4j")
