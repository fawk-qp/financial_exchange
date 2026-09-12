"""
Secure token storage module for personal use.
Uses encryption for storing sensitive tokens safely.
"""

import os
import json
import base64
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import logging

logger = logging.getLogger(__name__)

class SecureTokenStorage:
    """
    Secure storage for API tokens using encryption.
    For personal use - stores tokens encrypted on disk.
    """
    
    def __init__(self, storage_path=".secure_tokens.json"):
        self.storage_path = storage_path
        self.key = None
        self.cipher = None
        self._init_storage()
    
    def _init_storage(self):
        """Initialize or load existing storage"""
        if not os.path.exists(self.storage_path):
            # Create new storage with generated key
            self.key = Fernet.generate_key()
            self.cipher = Fernet(self.key)
            self._save_storage({"tokens": {}, "key": self.key.decode()})
            logger.info("Created new secure storage")
        else:
            # Load existing storage
            try:
                with open(self.storage_path, 'r') as f:
                    data = json.load(f)
                self.key = data.get("key").encode()
                self.cipher = Fernet(self.key)
                logger.info("Loaded existing secure storage")
            except Exception as e:
                logger.error(f"Failed to load storage: {e}")
                raise
    
    def _save_storage(self, data):
        """Save storage to disk"""
        try:
            with open(self.storage_path, 'w') as f:
                json.dump(data, f, indent=2)
            # Set restrictive permissions (Unix-like systems)
            try:
                os.chmod(self.storage_path, 0o600)
            except:
                pass  # Windows might not support this
        except Exception as e:
            logger.error(f"Failed to save storage: {e}")
            raise
    
    def _load_storage(self):
        """Load storage from disk"""
        try:
            with open(self.storage_path, 'r') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Failed to load storage: {e}")
            return None
    
    def store_token(self, token_name, token_value):
        """
        Store a token securely encrypted.
        
        Args:
            token_name: Name/identifier for the token (e.g., 'TELEGRAM_BOT_TOKEN')
            token_value: The actual token string
        """
        try:
            # Encrypt the token
            encrypted_token = self.cipher.encrypt(token_value.encode())
            # Store as base64 for JSON compatibility
            encrypted_b64 = base64.b64encode(encrypted_token).decode()
            
            data = self._load_storage()
            if "tokens" not in data:
                data["tokens"] = {}
            
            data["tokens"][token_name] = encrypted_b64
            self._save_storage(data)
            
            logger.info(f"Token '{token_name}' stored securely")
            return True
        except Exception as e:
            logger.error(f"Failed to store token '{token_name}': {e}")
            return False
    
    def get_token(self, token_name):
        """
        Retrieve and decrypt a token.
        
        Args:
            token_name: Name/identifier for the token
            
        Returns:
            Decrypted token string or None if not found
        """
        try:
            data = self._load_storage()
            if "tokens" not in data or token_name not in data["tokens"]:
                logger.warning(f"Token '{token_name}' not found in storage")
                return None
            
            encrypted_b64 = data["tokens"][token_name]
            encrypted_token = base64.b64decode(encrypted_b64)
            decrypted_token = self.cipher.decrypt(encrypted_token).decode()
            
            logger.info(f"Token '{token_name}' retrieved successfully")
            return decrypted_token
        except Exception as e:
            logger.error(f"Failed to retrieve token '{token_name}': {e}")
            return None
    
    def delete_token(self, token_name):
        """Delete a token from storage"""
        try:
            data = self._load_storage()
            if "tokens" in data and token_name in data["tokens"]:
                del data["tokens"][token_name]
                self._save_storage(data)
                logger.info(f"Token '{token_name}' deleted from storage")
                return True
            return False
        except Exception as e:
            logger.error(f"Failed to delete token '{token_name}': {e}")
            return False
    
    def list_tokens(self):
        """List all stored token names (without values)"""
        try:
            data = self._load_storage()
            return list(data.get("tokens", {}).keys())
        except Exception as e:
            logger.error(f"Failed to list tokens: {e}")
            return []


# Convenience functions for easy access
_storage_instance = None

def get_secure_storage():
    """Get the singleton storage instance"""
    global _storage_instance
    if _storage_instance is None:
        _storage_instance = SecureTokenStorage()
    return _storage_instance

def store_token(token_name, token_value):
    """Store a token securely"""
    return get_secure_storage().store_token(token_name, token_value)

def get_token(token_name):
    """Retrieve a token securely"""
    return get_secure_storage().get_token(token_name)

def init_tokens_from_env():
    """
    Initialize tokens from environment variables if storage is empty.
    This is a one-time migration from .env to secure storage.
    """
    storage = get_secure_storage()
    
    # Check if storage is empty
    if storage.list_tokens():
        logger.info("Storage already contains tokens, skipping migration")
        return
    
    # Migrate from environment
    env_tokens = {
        'TELEGRAM_BOT_TOKEN': os.getenv('TELEGRAM_BOT_TOKEN') or os.getenv('TG_BOT_TOKEN'),
        'TINKOFF_TOKEN': os.getenv('TINKOFF_TOKEN') or os.getenv('T_INVEST_TOKEN'),
        'TG_CHAT_ID': os.getenv('TG_CHAT_ID')
    }
    
    migrated = 0
    for token_name, token_value in env_tokens.items():
        if token_value:
            if storage.store_token(token_name, token_value):
                migrated += 1
    
    if migrated > 0:
        logger.info(f"Migrated {migrated} tokens from environment to secure storage")
    else:
        logger.warning("No tokens found in environment to migrate")