"""Atomic local archive writes and deterministic fingerprints."""
import hashlib
import json
import os
import tempfile
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def save(path, payload, immutable=False):
    if path.exists():
        if path.read_bytes() == payload:
            return
        if immutable:
            raise ValueError(f'changed capture {path.name}')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(payload)
    try:
        if immutable:
            os.link(f.name, path)
        else:
            os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)
