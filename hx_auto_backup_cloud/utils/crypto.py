"""Streaming, password based, authenticated encryption for backup files.

File layout (version 1)::

    MAGIC (8 bytes)  "ABCENC01"
    salt (16 bytes)  random, used to derive the key from the password
    nonce prefix (8 bytes)  random, combined with a chunk counter
    then, for each chunk:
        length (4 bytes, big endian) of the following ciphertext
        ciphertext = AES-256-GCM(plaintext chunk) + 16 bytes tag

Each chunk is authenticated together with its counter and a "last chunk" flag,
so a tampered, re-ordered or truncated file is rejected on decryption.
Only the chunk being processed is kept in memory, so arbitrary large files
can be encrypted and decrypted.
"""

import os
import struct

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

MAGIC = b"ABCENC01"
SALT_SIZE = 16
NONCE_PREFIX_SIZE = 8
CHUNK_SIZE = 4 * 1024 * 1024
TAG_SIZE = 16
PBKDF2_ITERATIONS = 400_000
ENCRYPTED_SUFFIX = ".enc"


class DecryptionError(Exception):
    """Wrong password, corrupted or truncated file."""


def derive_key(password, salt):
    if not password:
        raise ValueError("An encryption password is required")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    return kdf.derive(password.encode("utf-8"))


def _aad(counter, is_last):
    return struct.pack(">IB", counter, 1 if is_last else 0)


def _nonce(prefix, counter):
    return prefix + struct.pack(">I", counter)


def encrypt_stream(src, dst, password):
    """Encrypt the file-like object ``src`` into ``dst``."""
    salt = os.urandom(SALT_SIZE)
    prefix = os.urandom(NONCE_PREFIX_SIZE)
    aesgcm = AESGCM(derive_key(password, salt))
    dst.write(MAGIC + salt + prefix)
    counter = 0
    chunk = src.read(CHUNK_SIZE)
    while True:
        next_chunk = src.read(CHUNK_SIZE)
        is_last = not next_chunk
        ciphertext = aesgcm.encrypt(_nonce(prefix, counter), chunk, _aad(counter, is_last))
        dst.write(struct.pack(">I", len(ciphertext)))
        dst.write(ciphertext)
        if is_last:
            break
        counter += 1
        chunk = next_chunk


def decrypt_stream(src, dst, password):
    """Decrypt the file-like object ``src`` into ``dst``.

    Raises :class:`DecryptionError` on a wrong password or a damaged file.
    """
    header = src.read(len(MAGIC) + SALT_SIZE + NONCE_PREFIX_SIZE)
    if len(header) != len(MAGIC) + SALT_SIZE + NONCE_PREFIX_SIZE or not header.startswith(MAGIC):
        raise DecryptionError("Not an Auto Backup Cloud encrypted file")
    salt = header[len(MAGIC) : len(MAGIC) + SALT_SIZE]
    prefix = header[len(MAGIC) + SALT_SIZE :]
    aesgcm = AESGCM(derive_key(password, salt))
    counter = 0
    while True:
        raw_len = src.read(4)
        if len(raw_len) != 4:
            raise DecryptionError("Encrypted file is truncated")
        (length,) = struct.unpack(">I", raw_len)
        if length < TAG_SIZE or length > CHUNK_SIZE + TAG_SIZE:
            raise DecryptionError("Encrypted file is corrupted")
        ciphertext = src.read(length)
        if len(ciphertext) != length:
            raise DecryptionError("Encrypted file is truncated")
        peek = src.read(1)
        is_last = not peek
        try:
            plaintext = aesgcm.decrypt(_nonce(prefix, counter), ciphertext, _aad(counter, is_last))
        except InvalidTag as exc:
            raise DecryptionError("Wrong password or corrupted file") from exc
        dst.write(plaintext)
        if is_last:
            return
        src.seek(-1, os.SEEK_CUR)
        counter += 1


def encrypt_file(src_path, dst_path, password):
    with open(src_path, "rb") as src, open(dst_path, "wb") as dst:
        encrypt_stream(src, dst, password)


def decrypt_file(src_path, dst_path, password):
    with open(src_path, "rb") as src, open(dst_path, "wb") as dst:
        decrypt_stream(src, dst, password)


def is_encrypted_file(path):
    try:
        with open(path, "rb") as fh:
            return fh.read(len(MAGIC)) == MAGIC
    except OSError:
        return False
