"""Credential vault: secrets are encrypted at rest (Fernet/AES-128-GCM via
cryptography) with a key from the VAULT_KEY env var. Plaintext is never
logged, never returned by an API, and never put into a model prompt.
No VAULT_KEY -> the vault refuses to store anything (fail closed).
"""
import os

from cryptography.fernet import Fernet, InvalidToken

VAULT_KEY = os.getenv("VAULT_KEY")


def _fernet() -> Fernet:
    if not VAULT_KEY:
        raise RuntimeError(
            "VAULT_KEY is not set. Set a Fernet key (generate with "
            "python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')")
    return Fernet(VAULT_KEY.encode() if isinstance(VAULT_KEY, str) else VAULT_KEY)


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Vault decryption failed (wrong key or corrupt value)") from exc


def is_configured() -> bool:
    return bool(VAULT_KEY)
