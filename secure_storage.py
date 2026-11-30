"""
Secure token storage module for personal use.
Uses encryption for storing sensitive tokens safely.
"""

import os
import json
import base64
import ctypes
from ctypes import wintypes
from cryptography.fernet import Fernet
import logging

logger = logging.getLogger(__name__)


class SecureTokenStorage:
    def __init__(self, storage_path=".secure_tokens.json"):
        self.storage_path = storage_path
        self.key = None
        self.cipher = None
        self._init_storage()

    @staticmethod
    def _protect_with_windows_dpapi(data, protect):
        class DataBlob(ctypes.Structure):
            _fields_ = [
                ("cbData", wintypes.DWORD),
                ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
            ]

        input_buffer = ctypes.create_string_buffer(data)
        input_blob = DataBlob(
            len(data),
            ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_ubyte)),
        )
        output_blob = DataBlob()
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)

        if protect:
            transform = crypt32.CryptProtectData
            transform.argtypes = [
                ctypes.POINTER(DataBlob), wintypes.LPCWSTR,
                ctypes.POINTER(DataBlob), ctypes.c_void_p,
                ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
            ]
            success = transform(
                ctypes.byref(input_blob), "Financial Exchange token key",
                None, None, None, 0, ctypes.byref(output_blob),
            )
        else:
            transform = crypt32.CryptUnprotectData
            transform.argtypes = [
                ctypes.POINTER(DataBlob), ctypes.POINTER(wintypes.LPWSTR),
                ctypes.POINTER(DataBlob), ctypes.c_void_p,
                ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
            ]
            success = transform(
                ctypes.byref(input_blob), None, None, None, None, 0,
                ctypes.byref(output_blob),
            )

        if not success:
            raise ctypes.WinError(ctypes.get_last_error())

        try:
            return ctypes.string_at(output_blob.pbData, output_blob.cbData)
        finally:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.LocalFree.argtypes = [ctypes.c_void_p]
            kernel32.LocalFree.restype = ctypes.c_void_p
            kernel32.LocalFree(output_blob.pbData)

    @staticmethod
    def _key_from_environment():
        key = os.getenv("TOKEN_STORAGE_KEY")
        if not key:
            raise RuntimeError(
                "Set TOKEN_STORAGE_KEY to a Fernet key before using token storage "
                "outside Windows."
            )
        Fernet(key.encode())
        return key.encode()

    def _new_key(self):
        if os.name == "nt":
            return Fernet.generate_key()
        return self._key_from_environment()

    def _stored_key(self):
        if os.name != "nt":
            return {}
        protected_key = self._protect_with_windows_dpapi(self.key, protect=True)
        return {"protected_key": base64.b64encode(protected_key).decode("ascii")}

    def _init_storage(self):
        if not os.path.exists(self.storage_path):
            self.key = self._new_key()
            self.cipher = Fernet(self.key)
            self._save_storage({"tokens": {}, **self._stored_key()})
            logger.info("Created token storage")
            return

        data = self._load_storage()
        if "protected_key" in data:
            if os.name != "nt":
                raise RuntimeError(
                    "This token file is protected by Windows DPAPI and cannot be "
                    "opened on this platform."
                )
            protected_key = base64.b64decode(data["protected_key"], validate=True)
            self.key = self._protect_with_windows_dpapi(protected_key, protect=False)
            self.cipher = Fernet(self.key)
        elif "key" in data:
            self._migrate_legacy_storage(data)
        elif "tokens" in data:
            self.key = self._key_from_environment()
            self.cipher = Fernet(self.key)
        else:
            raise ValueError("Token storage is missing its encryption key.")

        logger.info("Loaded token storage")

    def _migrate_legacy_storage(self, data):
        legacy_cipher = Fernet(data["key"].encode())
        plaintext_tokens = {
            name: legacy_cipher.decrypt(
                base64.b64decode(value, validate=True)
            )
            for name, value in data.get("tokens", {}).items()
        }

        self.key = self._new_key()
        self.cipher = Fernet(self.key)
        tokens = {
            name: base64.b64encode(self.cipher.encrypt(value)).decode("ascii")
            for name, value in plaintext_tokens.items()
        }
        self._save_storage({"tokens": tokens, **self._stored_key()})

    def _save_storage(self, data):
        try:
            with open(self.storage_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            if os.name != "nt":
                os.chmod(self.storage_path, 0o600)
        except OSError:
            logger.exception("Failed to save token storage")
            raise
        except Exception as e:
            logger.error(f"Failed to save token storage: {e}")
            raise

    def _load_storage(self):
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Failed to load token storage: {e}")
            raise

    def store_token(self, token_name, token_value):
        try:
            encrypted_token = self.cipher.encrypt(token_value.encode())
            encrypted_b64 = base64.b64encode(encrypted_token).decode()

            data = self._load_storage()
            data.setdefault("tokens", {})
            data["tokens"][token_name] = encrypted_b64
            self._save_storage(data)

            logger.info(f"Token '{token_name}' stored securely")
            return True
        except Exception as e:
            logger.error(f"Failed to store token '{token_name}': {e}")
            return False

    def get_token(self, token_name):
        try:
            data = self._load_storage()
            if token_name not in data.get("tokens", {}):
                logger.warning(f"Token '{token_name}' not found in storage")
                return None

            encrypted_b64 = data["tokens"][token_name]
            encrypted_token = base64.b64decode(encrypted_b64, validate=True)
            decrypted_token = self.cipher.decrypt(encrypted_token).decode()

            logger.info(f"Token '{token_name}' retrieved successfully")
            return decrypted_token
        except Exception as e:
            logger.error(f"Failed to retrieve token '{token_name}': {e}")
            return None

    def delete_token(self, token_name):
        try:
            data = self._load_storage()
            if token_name in data.get("tokens", {}):
                del data["tokens"][token_name]
                self._save_storage(data)
                logger.info(f"Token '{token_name}' deleted from storage")
                return True
            return False
        except Exception as e:
            logger.error(f"Failed to delete token '{token_name}': {e}")
            return False

    def list_tokens(self):
        try:
            data = self._load_storage()
            return list(data.get("tokens", {}).keys())
        except Exception as e:
            logger.error(f"Failed to list tokens: {e}")
            return []

_storage_instance = None


def get_secure_storage():
    global _storage_instance
    if _storage_instance is None:
        _storage_instance = SecureTokenStorage()
    return _storage_instance


def store_token(token_name, token_value):
    return get_secure_storage().store_token(token_name, token_value)


def get_token(token_name):
    return get_secure_storage().get_token(token_name)


def init_tokens_from_env():
    storage = get_secure_storage()

    if storage.list_tokens():
        logger.info("Storage already contains tokens, skipping migration")
        return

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