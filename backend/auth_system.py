import base64
import hashlib
import json
import logging
import os
import secrets
from typing import Dict, Optional, Tuple

from dotenv import load_dotenv

env_paths = [
    os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env"),
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"),
]
LOADED_ENV_PATH = None
for env_path in env_paths:
    if os.path.exists(env_path):
        load_dotenv(env_path, override=True)
        LOADED_ENV_PATH = env_path
        break

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

try:
    import bcrypt
    BCRYPT_AVAILABLE = True
except ImportError:
    BCRYPT_AVAILABLE = False
    logger.warning("bcrypt not available, using SHA256 hashing")


class AuthSystem:

    ENV_PREFIX = "ASSUREALPHA_AUTH_"
    
    def __init__(self):
        self._cached_credentials = None
    
    def _hash_password(self, password: str) -> str:
        if BCRYPT_AVAILABLE:
            salt = bcrypt.gensalt(rounds=12)
            hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
            return hashed.decode('utf-8')
        else:
            salt = secrets.token_hex(16)
            hashed = hashlib.pbkdf2_hmac(
                'sha256',
                password.encode('utf-8'),
                salt.encode('utf-8'),
                100000
            )
            return f"sha256${salt}${base64.b64encode(hashed).decode('utf-8')}"
    
    def _verify_password(self, password: str, hashed_password: str) -> bool:
        try:
            if hashed_password.startswith('sha256$'):
                parts = hashed_password.split('$')
                if len(parts) != 3:
                    return False
                salt = parts[1]
                stored_hash = base64.b64decode(parts[2])
                computed_hash = hashlib.pbkdf2_hmac(
                    'sha256',
                    password.encode('utf-8'),
                    salt.encode('utf-8'),
                    100000
                )
                return secrets.compare_digest(computed_hash, stored_hash)
            elif BCRYPT_AVAILABLE:
                return bcrypt.checkpw(
                    password.encode('utf-8'),
                    hashed_password.encode('utf-8')
                )
            else:
                return False
        except Exception as e:
            logger.error(f"Error verifying password: {e}")
            return False
    
    def _get_env_credentials(self) -> Dict[str, Dict]:
        credentials = {}
        
        admin_username = os.getenv(f"{self.ENV_PREFIX}ADMIN_USERNAME")
        admin_password_hash = os.getenv(f"{self.ENV_PREFIX}ADMIN_PASSWORD_HASH")
        admin_email = os.getenv(f"{self.ENV_PREFIX}ADMIN_EMAIL", "")
        admin_role = os.getenv(f"{self.ENV_PREFIX}ADMIN_ROLE", "admin")
        
        if admin_username and admin_password_hash:
            credentials[admin_username] = {
                "username": admin_username,
                "password_hash": admin_password_hash,
                "role": admin_role,
                "email": admin_email,
                "source": "static_env"
            }
        
        json_users_str = os.getenv(f"{self.ENV_PREFIX}USERS_JSON", "{}")
        try:
            if json_users_str:
                json_users = json.loads(json_users_str)
                for username, data in json_users.items():
                    if username not in credentials:
                        data["source"] = "json_env"
                        credentials[username] = data
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse users JSON from env: {e}")
            
        return credentials

    def _load_credentials(self) -> Dict[str, Dict]:
        return self._get_env_credentials()
    
    def _save_credentials(self, credentials: Dict[str, Dict]) -> bool:
        if not LOADED_ENV_PATH:
            logger.error("No .env file found to write to")
            return False
            
        try:
            users_to_save = {}
            for username, data in credentials.items():
                if data.get("source") != "static_env":
                     clean_data = data.copy()
                     if "source" in clean_data:
                         del clean_data["source"]
                     users_to_save[username] = clean_data
            
            json_str = json.dumps(users_to_save)
            
            with open(LOADED_ENV_PATH, "r") as f:
                lines = f.readlines()
            
            new_lines = []
            json_key = f"{self.ENV_PREFIX}USERS_JSON="
            found = False
            
            for line in lines:
                if line.startswith(json_key):
                    new_lines.append(f"{json_key}{json_str}\n")
                    found = True
                else:
                    new_lines.append(line)
            
            if not found:
                if new_lines and not new_lines[-1].endswith('\n'):
                    new_lines[-1] += '\n'
                new_lines.append(f"{json_key}{json_str}\n")
            
            with open(LOADED_ENV_PATH, "w") as f:
                f.writelines(new_lines)
            
            load_dotenv(LOADED_ENV_PATH, override=True)
            
            logger.info("Credentials saved to .env file successfully")
            return True
            
        except Exception as e:
            logger.error(f"Error saving to .env file: {e}")
            return False

    def verify_credentials(self, username: str, password: str) -> Tuple[bool, any]:
        try:
            credentials = self._load_credentials()
            
            if not credentials:
                return (False, "No credentials found.")
            
            if username not in credentials:
                return (False, "Invalid username or password")
            
            user_data = credentials[username]
            stored_hash = user_data.get("password_hash", "")
            
            if not stored_hash:
                return (False, "Invalid username or password")
            
            if self._verify_password(password, stored_hash):
                user_info = {
                    "username": username,
                    "role": user_data.get("role", "user"),
                    "email": user_data.get("email", ""),
                }
                return (True, user_info)
            else:
                return (False, "Invalid username or password")
                
        except Exception as e:
            logger.error(f"Error verifying credentials: {e}", exc_info=True)
            return (False, f"Authentication error: {str(e)}")
    
    def add_user(self, username: str, password: str, role: str = "user", email: str = "") -> Tuple[bool, str]:
        try:
            credentials = self._load_credentials()
            
            if username in credentials:
                return (False, "User already exists")
            
            password_hash = self._hash_password(password)
            
            new_user = {
                "username": username,
                "password_hash": password_hash,
                "role": role,
                "email": email,
                "source": "json_env"
            }
            
            credentials[username] = new_user
            
            if self._save_credentials(credentials):
                return (True, "User added successfully")
            else:
                return (False, "Failed to save credentials")
                
        except Exception as e:
            logger.error(f"Error adding user: {e}")
            return (False, f"Error adding user: {str(e)}")
            
    def update_user(self, username: str, password: str = None, role: str = None, email: str = None) -> Tuple[bool, str]:
        try:
            credentials = self._load_credentials()
            
            if username not in credentials:
                return (False, "User not found")

            if credentials[username].get("source") == "static_env":
                 return (False, "Cannot update environment-defined users via API")
            
            if password:
                credentials[username]["password_hash"] = self._hash_password(password)
            
            if role:
                credentials[username]["role"] = role
            
            if email is not None:
                credentials[username]["email"] = email
            
            if self._save_credentials(credentials):
                return (True, "User updated successfully")
            else:
                return (False, "Failed to save credentials")
                
        except Exception as e:
            logger.error(f"Error updating user: {e}")
            return (False, f"Error updating user: {str(e)}")
    
    def delete_user(self, username: str) -> Tuple[bool, str]:
        try:
            credentials = self._load_credentials()
            
            if username not in credentials:
                return (False, "User not found")
                
            if credentials[username].get("source") == "static_env":
                 return (False, "Cannot delete environment-defined users")
            
            del credentials[username]
            
            if self._save_credentials(credentials):
                return (True, "User deleted successfully")
            else:
                return (False, "Failed to save credentials")
                
        except Exception as e:
            logger.error(f"Error deleting user: {e}")
            return (False, f"Error deleting user: {str(e)}")
    
    def list_users(self):
        try:
            credentials = self._load_credentials()
            users = []
            for username, user_data in credentials.items():
                users.append({
                    "username": username,
                    "role": user_data.get("role", "user"),
                    "email": user_data.get("email", ""),
                })
            return users
        except Exception as e:
            logger.error(f"Error listing users: {e}")
            return []
    
    def reload_from_environment(self): return True
    def create_default_credentials(self) -> bool: return False
    def load_credentials(self) -> Dict: return self._load_credentials()
    def save_credentials(self, credentials: Dict) -> bool: return self._save_credentials(credentials)


_auth_instance = None

def get_auth_system() -> AuthSystem:
    global _auth_instance
    if _auth_instance is None:
        _auth_instance = AuthSystem()
    return _auth_instance
