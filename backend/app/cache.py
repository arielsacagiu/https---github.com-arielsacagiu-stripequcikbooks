import os
import json
import time
from typing import Any, Optional

try:
    import redis  # type: ignore
except Exception:  # pragma: no cover
    redis = None  # type: ignore


class _LocalCache:
    def __init__(self) -> None:
        self._store: dict[str, tuple[float, str]] = {}

    def get(self, key: str) -> Optional[str]:
        now = time.time()
        item = self._store.get(key)
        if not item:
            return None
        exp, val = item
        if exp and exp < now:
            try:
                del self._store[key]
            except Exception:
                pass
            return None
        return val

    def set(self, key: str, value: str, ex: int) -> None:
        exp = time.time() + ex if ex else float("inf")
        self._store[key] = (exp, value)

    def delete(self, key: str) -> None:
        try:
            if key in self._store:
                del self._store[key]
        except Exception:
            pass


class Cache:
    def __init__(self) -> None:
        self._client = None
        url = os.getenv("REDIS_URL")
        if redis and url:
            try:
                self._client = redis.Redis.from_url(url, decode_responses=True)
                # ping to verify
                self._client.ping()
            except Exception:
                self._client = None
        if not self._client:
            self._client = _LocalCache()

    def get_json(self, key: str) -> Any:
        try:
            raw = self._client.get(key)  # type: ignore[attr-defined]
            if raw is None:
                return None
            return json.loads(raw)
        except Exception:
            return None

    def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        try:
            raw = json.dumps(value, separators=(",", ":"))
            self._client.set(key, raw, ex=ttl_seconds)  # type: ignore[attr-defined]
        except Exception:
            pass

    def delete(self, key: str) -> None:
        try:
            if hasattr(self._client, "delete"):
                self._client.delete(key)  # type: ignore[attr-defined]
            else:
                # local cache
                self._client.delete(key)  # type: ignore[attr-defined]
        except Exception:
            pass


cache = Cache()

__all__ = ["cache"]
