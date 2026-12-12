"""Cifra dos tokens das lojas (ADR-0023 §2): AES-256-GCM com a chave da plataforma.

Formato gravado: nonce (12 bytes) + texto cifrado com a etiqueta. O dado associado liga o
token à empresa e ao campo: um token copiado para outra empresa ou outro campo não abre.
"""

import base64
import binascii
import os
import uuid

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_BYTES = 12


class CipherError(Exception):
    """Chave errada ou dado adulterado. Nunca carrega o conteúdo."""


class TokenCipher:
    def __init__(self, key_b64: str, key_id: str) -> None:
        try:
            key = base64.urlsafe_b64decode(key_b64.encode() + b"=" * (-len(key_b64) % 4))
        except (binascii.Error, ValueError):
            raise ValueError("API_PAYMENTS_KEY não é base64 válido") from None
        if len(key) != 32:
            raise ValueError("API_PAYMENTS_KEY precisa ter 32 bytes (AES-256)")
        self._aes = AESGCM(key)
        self.key_id = key_id

    @staticmethod
    def _aad(tenant_id: uuid.UUID, field: str) -> bytes:
        return f"{tenant_id}:{field}".encode()

    def encrypt(self, tenant_id: uuid.UUID, field: str, value: str) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        return nonce + self._aes.encrypt(nonce, value.encode(), self._aad(tenant_id, field))

    def decrypt(self, tenant_id: uuid.UUID, field: str, blob: bytes) -> str:
        nonce, data = blob[:NONCE_BYTES], blob[NONCE_BYTES:]
        try:
            return self._aes.decrypt(nonce, data, self._aad(tenant_id, field)).decode()
        except InvalidTag:
            raise CipherError("token não confere com a chave ou a empresa") from None
