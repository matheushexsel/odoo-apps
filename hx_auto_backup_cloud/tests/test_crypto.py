import io
import os

from odoo.tests import TransactionCase, tagged

from ..utils import crypto


@tagged("post_install", "-at_install")
class TestCrypto(TransactionCase):
    def _roundtrip(self, data, password="correct horse battery"):
        enc = io.BytesIO()
        crypto.encrypt_stream(io.BytesIO(data), enc, password)
        enc.seek(0)
        dec = io.BytesIO()
        crypto.decrypt_stream(enc, dec, password)
        return enc.getvalue(), dec.getvalue()

    def test_roundtrip_small_and_empty(self):
        for data in (b"", b"x", b"hello world" * 100):
            encrypted, decrypted = self._roundtrip(data)
            self.assertEqual(decrypted, data)
            self.assertTrue(encrypted.startswith(crypto.MAGIC))
            self.assertNotIn(b"hello", encrypted)

    def test_roundtrip_multi_chunk(self):
        data = os.urandom(crypto.CHUNK_SIZE * 2 + 12345)
        encrypted, decrypted = self._roundtrip(data)
        self.assertEqual(decrypted, data)
        # three chunks of ciphertext, each with its own tag
        self.assertGreater(len(encrypted), len(data) + 3 * crypto.TAG_SIZE)

    def test_wrong_password(self):
        enc = io.BytesIO()
        crypto.encrypt_stream(io.BytesIO(b"secret data"), enc, "password-one")
        enc.seek(0)
        with self.assertRaises(crypto.DecryptionError):
            crypto.decrypt_stream(enc, io.BytesIO(), "password-two")

    def test_truncated_and_tampered(self):
        data = os.urandom(crypto.CHUNK_SIZE + 10)
        enc = io.BytesIO()
        crypto.encrypt_stream(io.BytesIO(data), enc, "pw12345678")
        blob = enc.getvalue()
        # drop the last chunk entirely: must not be accepted as a shorter valid file
        header = len(crypto.MAGIC) + crypto.SALT_SIZE + crypto.NONCE_PREFIX_SIZE
        first_len = int.from_bytes(blob[header : header + 4], "big")
        truncated = blob[: header + 4 + first_len]
        with self.assertRaises(crypto.DecryptionError):
            crypto.decrypt_stream(io.BytesIO(truncated), io.BytesIO(), "pw12345678")
        # flip one byte in the ciphertext
        tampered = bytearray(blob)
        tampered[header + 10] ^= 0xFF
        with self.assertRaises(crypto.DecryptionError):
            crypto.decrypt_stream(io.BytesIO(bytes(tampered)), io.BytesIO(), "pw12345678")
        # garbage file
        with self.assertRaises(crypto.DecryptionError):
            crypto.decrypt_stream(io.BytesIO(b"PK\x03\x04 not encrypted"), io.BytesIO(), "pw12345678")

    def test_file_helpers(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "a.bin")
            enc = os.path.join(tmp, "a.bin.enc")
            dec = os.path.join(tmp, "a.dec")
            with open(src, "wb") as fh:
                fh.write(b"payload" * 1000)
            crypto.encrypt_file(src, enc, "pw12345678")
            self.assertTrue(crypto.is_encrypted_file(enc))
            self.assertFalse(crypto.is_encrypted_file(src))
            self.assertFalse(crypto.is_encrypted_file(os.path.join(tmp, "missing")))
            crypto.decrypt_file(enc, dec, "pw12345678")
            with open(dec, "rb") as fh:
                self.assertEqual(fh.read(), b"payload" * 1000)
