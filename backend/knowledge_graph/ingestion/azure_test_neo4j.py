"""
Neo4j Azure Connection Test
Tests connection to fresh Neo4j instance on Azure VM: 4.240.103.6:7687
"""

from neo4j import GraphDatabase
import time

print("=" * 60)
print("NEO4J AZURE CONNECTION TEST")
print("=" * 60)

# Azure VM details
azure_host = "4.240.103.6"
neo4j_port = 7687
neo4j_user = "neo4j"
neo4j_password = "Assurealpha@123"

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
        print(f"\n[Attempt {attempt}/{max_retries}] Connecting to Neo4j...")
        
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
        print(f"\nNeo4j Server Details:")
        print(f"  URL: bolt://{azure_host}:{neo4j_port}")
        print(f"  Browser: http://{azure_host}:7474/browser")
        print(f"  Username: {neo4j_user}")
        print(f"  Password: {neo4j_password}")
        exit(0)
        
    except Exception as e:
        error_msg = str(e)
        print(f"✗ Failed: {error_msg[:80]}")
        if attempt < max_retries:
            wait_time = 5
            print(f"Retrying in {wait_time} seconds...")
            time.sleep(wait_time)

print("\n" + "=" * 60)
print("FAILED - Could not connect to Neo4j")
print("=" * 60)
print("\nTroubleshooting:")
print("1. Verify the setup completed successfully on Azure VM")
print("2. Check if Azure firewall allows port 7687 inbound")
print("3. Verify 4.240.103.6 is correct and reachable")
print("4. SSH into Azure VM and run: sudo docker logs neo4j")
