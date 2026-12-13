"""Secure-storage abstraction and local development implementation.

The WhatsApp media downloader will pass downloaded bytes to this interface.
This module does not call WhatsApp or expose public download URLs.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class StoredObject:
    storage_key: str
    sha256: str
    size_bytes: int


class FileStorage(Protocol):
    def put(self, key: str, content: bytes) -> StoredObject:
        ...

    def get(self, key: str) -> bytes:
        ...


class LocalFileStorage:
    """Private local storage for development; production should use private object storage."""

    def __init__(self, root: str = "./private_uploads", max_file_bytes: int = 25 * 1024 * 1024):
        self.root = Path(root).resolve()
        self.max_file_bytes = max_file_bytes
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        if not key or key.startswith("/") or "\\" in key:
            raise ValueError("Storage key must be a relative path.")
        candidate = (self.root / key).resolve()
        if self.root not in candidate.parents:
            raise ValueError("Invalid storage key.")
        return candidate

    def put(self, key: str, content: bytes) -> StoredObject:
        if not isinstance(content, bytes):
            raise TypeError("File content must be bytes.")
        if len(content) > self.max_file_bytes:
            raise ValueError("File exceeds configured maximum size.")
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return StoredObject(
            storage_key=key,
            sha256=hashlib.sha256(content).hexdigest(),
            size_bytes=len(content),
        )

    def get(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()
