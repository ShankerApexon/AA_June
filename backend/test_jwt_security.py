import os
os.environ["JWT_SECRET"] = "test-secret-for-verification"
from utils.jwt_auth import create_token, verify_token

def test_jwt():
    token = create_token("testuser")
    assert token
    username = verify_token(token)
    assert username == "testuser"
    assert verify_token("invalid") is None
    print("JWT auth OK")

if __name__ == "__main__":
    test_jwt()
