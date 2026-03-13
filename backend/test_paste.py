import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"), override=True)

import requests

BASE = "http://localhost:9000"

def main():
    print("1. Logging in (admin/admin123)...")
    r = requests.post(f"{BASE}/api/login", json={"username": "admin", "password": "admin123"}, timeout=10)
    if r.status_code != 200:
        try:
            from utils.jwt_auth import create_token
            token = create_token("admin")
            print("   Using test token (login failed)")
        except Exception:
            print(f"   Login failed: {r.status_code} - {r.text}")
            return 1
    else:
        token = r.json().get("access_token")
    if not token:
        print("   No token")
        return 1
    print("   OK")

    print("2. Calling generate-from-paste...")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    payload = {
        "requirements": "As a user, I want to login with username and password so that I can access my account.",
        "context": "",
        "domain": None,
        "preset": "basic",
        "testCasesCount": "5",
    }
    r = requests.post(f"{BASE}/api/generate-from-paste", json=payload, headers=headers, timeout=120)
    print(f"   Status: {r.status_code}")

    if r.status_code != 200:
        print(f"   Error: {r.text[:600]}")
        return 1

    data = r.json()
    if "unique_id" in data:
        print(f"   Success - unique_id: {data.get('unique_id')}")
        return 0
    print(f"   Unexpected: {list(data.keys())}")
    return 1

if __name__ == "__main__":
    try:
        sys.exit(main())
    except requests.exceptions.ConnectionError:
        print("ERROR: Cannot connect. Is the server running on port 9000?")
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
