"""Encrypted private Git backup envelopes for Qiju 1.0 (stdlib + cryptography)."""

from __future__ import annotations

import getpass
import secrets
import sys
import warnings

MAGIC = b"QIJU-ENC-1\x00"
_MIN_LEN = 12
_SALT_LEN, _NONCE_LEN, _KEY_LEN = 16, 12, 32
_TAG_LEN = 16
_N, _R, _P = 1 << 16, 8, 1
_MIN_BLOB = len(MAGIC) + _SALT_LEN + _NONCE_LEN + _TAG_LEN
_ERR_INPUT = "invalid input"
_ERR_TAMPER = "invalid or tampered backup"


def _crypto():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    except ImportError as exc:
        raise RuntimeError("install qiju[encryption] for hosted backups") from exc
    return AESGCM, Scrypt


def _derive(scrypt, passphrase: str, salt: bytes) -> bytes:
    kdf = scrypt(salt=salt, length=_KEY_LEN, n=_N, r=_R, p=_P)
    return kdf.derive(passphrase.encode("utf-8"))


def _bytes(value, name: str) -> bytes:
    if not isinstance(value, bytes):
        raise ValueError(f"{name} must be bytes ({_ERR_INPUT})")
    return value


def _read_passphrase(confirm: bool, prompt: str) -> str:
    if not sys.stdin.isatty():
        raise ValueError(f"passphrase required; run interactively ({_ERR_INPUT})")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            first = getpass.getpass(prompt)
            second = getpass.getpass("Confirm new passphrase: ") if confirm else first
    except Exception as exc:
        raise ValueError(f"cannot read passphrase ({_ERR_INPUT})") from exc
    if len(first) < _MIN_LEN:
        raise ValueError(f"passphrase must be at least {_MIN_LEN} characters")
    if confirm and first != second:
        raise ValueError("passphrase confirmation does not match")
    return first


def seal(data: bytes) -> bytes:
    aesgcm, scrypt = _crypto()
    payload = _bytes(data, "data")
    secret = _read_passphrase(True, "New backup passphrase: ")
    salt, nonce = secrets.token_bytes(_SALT_LEN), secrets.token_bytes(_NONCE_LEN)
    aad = MAGIC + salt + nonce
    return aad + aesgcm(_derive(scrypt, secret, salt)).encrypt(nonce, payload, aad)


def unseal(blob: bytes) -> bytes:
    aesgcm, scrypt = _crypto()
    envelope = _bytes(blob, "blob")
    if not envelope.startswith(MAGIC):
        raise ValueError(_ERR_TAMPER)
    if len(envelope) < _MIN_BLOB:
        raise ValueError(_ERR_TAMPER)
    salt = envelope[len(MAGIC) : len(MAGIC) + _SALT_LEN]
    nonce = envelope[len(MAGIC) + _SALT_LEN : len(MAGIC) + _SALT_LEN + _NONCE_LEN]
    aad = envelope[: len(MAGIC) + _SALT_LEN + _NONCE_LEN]
    body = envelope[len(aad) :]
    secret = _read_passphrase(False, "Backup passphrase: ")
    try:
        return aesgcm(_derive(scrypt, secret, salt)).decrypt(nonce, body, aad)
    except Exception as exc:
        raise ValueError(_ERR_TAMPER) from exc
