import requests
import time

print("=" * 60)
print("CHROMADB AZURE CONNECTION TEST")
print("=" * 60)

# Azure VM details
azure_host = "4.240.103.6"
chromadb_port = 8000
chromadb_url = f"http://{azure_host}:{chromadb_port}"

print(f"\nConnection Details:")
print(f"  Host: {azure_host}")
print(f"  Port: {chromadb_port}")
print(f"  URL: {chromadb_url}")

print("\n" + "=" * 60)
print("Attempting to connect...")
print("=" * 60)

# Try to connect multiple times
max_retries = 5
for attempt in range(1, max_retries + 1):
    try:
        print(f"\n[Attempt {attempt}/{max_retries}] Connecting...")
        
        # Test ChromaDB endpoints
        endpoints = [
            (f"{chromadb_url}/docs", "Swagger UI"),
            (f"{chromadb_url}/openapi.json", "OpenAPI spec"),
            (f"{chromadb_url}/", "Root"),
        ]
        
        response = None
        working_endpoint = None
        for endpoint, name in endpoints:
            try:
                print(f"  Trying: {name} ({endpoint})")
                response = requests.get(endpoint, timeout=10, allow_redirects=False)
                if response.status_code in [200, 303]:  # 303 is redirect which means endpoint exists
                    working_endpoint = endpoint
                    print(f"    ✓ Found: {response.status_code}")
                    break
            except Exception as e:
                print(f"    ✗ Failed: {str(e)[:50]}")
                continue
        
        if working_endpoint:
            print(f"\n✓ Connection successful to ChromaDB!")
            print(f"✓ Working endpoint: {working_endpoint}")
            print(f"✓ Status code: {response.status_code}")
            
            print("\n" + "=" * 60)
            print("SUCCESS! ChromaDB is accessible from Windows")
            print("=" * 60)
            print(f"\nChromaDB Server Details:")
            print(f"  URL: {chromadb_url}")
            print(f"  Swagger UI: {chromadb_url}/docs")
            print(f"  Port: {chromadb_port}")
            print(f"\nYou can now connect using Python ChromaDB client:")
            print(f"  from chromadb import HttpClient")
            print(f"  client = HttpClient(host='4.240.103.6', port=8000)")
            exit(0)
        else:
            print(f"\n✗ No valid endpoint found")
            
    except requests.exceptions.Timeout:
        print(f"✗ Connection timeout")
        if attempt < max_retries:
            wait_time = 3
            print(f"Retrying in {wait_time} seconds...")
            time.sleep(wait_time)
    except requests.exceptions.ConnectionError:
        print(f"✗ Connection refused/failed")
        if attempt < max_retries:
            wait_time = 3
            print(f"Retrying in {wait_time} seconds...")
            time.sleep(wait_time)
    except Exception as e:
        print(f"✗ Failed: {str(e)[:80]}")
        if attempt < max_retries:
            wait_time = 3
            print(f"Retrying in {wait_time} seconds...")
            time.sleep(wait_time)

print("\n" + "=" * 60)
print("FAILED - Could not connect to ChromaDB")
print("=" * 60)
print("\nTroubleshooting:")
print("1. Verify the setup script ran successfully on Azure VM")
print("2. SSH and check: sudo docker logs chromadb")
print("3. Check if Azure firewall allows port 8000 inbound")
print("4. Verify 4.240.103.6 is correct and reachable")
