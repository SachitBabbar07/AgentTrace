import re
from collections.abc import Mapping
from itertools import islice
from math import isfinite
from typing import Any

MASK = "[REDACTED]"
_SENSITIVE_PARTS = (
    "password",
    "passwd",
    "secret",
    "apikey",
    "apitoken",
    "authorization",
    "cookie",
    "accesstoken",
    "refreshtoken",
    "privatekey",
    "credential",
    "creditcard",
    "socialsecurity",
)
_SENSITIVE_FIELDS = {"ssn", "email", "pin", "token"}
_PATTERNS = re.compile(
    r"\bBearer\s+[A-Za-z0-9._~+/=-]+"
    r"|\b(?:sk[_-]|gh[pousr]_|github_pat_|xox[bpars]-|AKIA)[A-Za-z0-9_-]{12,}"
    r"|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
    r"|(?<![A-Za-z0-9.!#$%&'*+/=?^_`{|}~-])[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"
    r"|\b(?:password|client[_ -]?secret|api[_ -]?key|access[_ -]?token)\s*[:=]\s*\S+",
    re.IGNORECASE,
)


class Redactor:
    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def text(self, value: str, limit: int = 4096) -> str:
        value = value[: limit + len(self._api_key) + 256]
        value = value.replace(self._api_key, MASK).replace("\x00", "")
        value = _PATTERNS.sub(MASK, value)
        return value[:limit].encode("utf-8", errors="replace").decode("utf-8")

    def value(self, value: Any) -> Any:
        remaining = 200

        def clean(item: Any, depth: int) -> Any:
            nonlocal remaining
            remaining -= 1
            if remaining < 0 or depth > 5:
                return "[TRUNCATED]"
            if isinstance(item, str):
                return self.text(item)
            if item is None or isinstance(item, bool):
                return item
            if isinstance(item, int):
                return item if item.bit_length() <= 63 else "[INTEGER OUT OF RANGE]"
            if isinstance(item, float):
                return item if isfinite(item) else None
            if isinstance(item, Mapping):
                result = {}
                for key, child in islice(item.items(), 40):
                    if not isinstance(key, str):
                        continue
                    normalized = re.sub(r"[^a-z0-9]", "", key[:128].lower())
                    sensitive = normalized in _SENSITIVE_FIELDS or any(
                        part in normalized for part in _SENSITIVE_PARTS
                    )
                    result[self.text(key, 96)] = MASK if sensitive else clean(child, depth + 1)
                return result
            if isinstance(item, (tuple, list)):
                return [clean(child, depth + 1) for child in islice(item, 40)]
            return "[UNSUPPORTED VALUE]"

        return clean(value, 0)
