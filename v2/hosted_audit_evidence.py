"""Read-only strict JSON envelopes and receipt diagnostics for offline audits."""
import hashlib
import json

from v2 import freeze_pipeline as core


class Gap(ValueError):
    """A missing or contradictory piece of evidence."""


def require(condition, reason):
    if not condition:
        raise Gap(reason)


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_JSON_KEY")
        result[key] = value
    return result


class Evidence:
    def __init__(self, root):
        self.root = root.resolve()
        self.files = {}

    def read(self, relative, expected=None):
        path = self.root / relative
        require(path.resolve().is_relative_to(self.root), "ARCHIVE_PATH_ESCAPE")
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            raise Gap(f"MISSING_RECEIPT {relative}") from None
        file_hash = hashlib.sha256(raw).hexdigest()
        old = self.files.setdefault(str(relative), file_hash)
        require(old == file_hash, f"RECEIPT_CHANGED {relative}")
        data = json.loads(raw, object_pairs_hook=unique_fields)
        body = data["body"]
        digest = core.digest(body)
        require(data["sha256"] == digest and expected in (None, digest),
                f"RECEIPT_HASH_MISMATCH {relative}")
        return body


ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError)


def fail_reason(exc):
    return str(exc) if isinstance(exc, Gap) else f"INVALID_RECEIPT {type(exc).__name__}: {exc}"
