from cryptography.fernet import Fernet
import base64
import hashlib


def _get_fernet(key: str) -> Fernet:
    key_bytes = hashlib.sha256(key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def encrypt_credentials(plaintext: str, key: str) -> str:
    f = _get_fernet(key)
    return f.encrypt(plaintext.encode()).decode()


def decrypt_credentials(ciphertext: str, key: str) -> str:
    f = _get_fernet(key)
    return f.decrypt(ciphertext.encode()).decode()
