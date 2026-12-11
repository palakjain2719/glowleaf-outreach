"""Storage: one tiny document store with two backends.

Collections: campaigns (one document per upload), suppress (emails that asked not to be contacted),
google (the Gmail token), lease (one per campaign, so two ticks never process the same campaign at once).
* FileStore     - one JSON file per collection under data/ (local runs, tests)
* SupabaseStore - one table `glowleaf_docs (collection, key, data jsonb)` via Supabase's REST API
                  (used when SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are set, e.g. on Vercel)
"""
from __future__ import annotations

import threading
from typing import Dict, Optional

import requests

from . import config
import datetime as dt

from .util import iso, load_json, save_json, utcnow

import os

# Table and collection prefix are configurable so this app can share an existing Supabase table safely:
# every collection is stored as "<prefix><name>", e.g. "glowleaf_campaigns", so nothing collides.
TABLE = os.environ.get("SUPABASE_TABLE") or "glowleaf_docs"
PREFIX = os.environ.get("COLLECTION_PREFIX") or ""


class FileStore:
    kind = "file"

    def __init__(self, root=None):
        self.root = root or config.DATA_DIR
        self.lock = threading.Lock()

    def _path(self, collection: str):
        return self.root / "store" / f"{collection}.json"

    def all(self, collection: str) -> Dict[str, dict]:
        return load_json(self._path(collection), {})

    def get(self, collection: str, key: str) -> Optional[dict]:
        return self.all(collection).get(key)

    def put(self, collection: str, key: str, data: dict) -> None:
        with self.lock:
            docs = self.all(collection)
            docs[key] = data
            save_json(self._path(collection), docs)

    def delete(self, collection: str, key: str) -> None:
        with self.lock:
            docs = self.all(collection)
            if docs.pop(key, None) is not None:
                save_json(self._path(collection), docs)

    def try_lease(self, key: str, seconds: int = 120) -> bool:
        with self.lock:
            docs = self.all("lease")
            now = utcnow()
            cur = docs.get(key, {}).get("until", "")
            if cur and cur > iso(now):
                return False
            docs[key] = {"until": iso(now + dt.timedelta(seconds=seconds))}
            save_json(self._path("lease"), docs)
            return True

    def release(self, key: str) -> None:
        self.put("lease", key, {"until": ""})


class SupabaseStore:
    kind = "supabase"

    def __init__(self, url: str, key: str, http=None):
        self.base = url.rstrip("/") + f"/rest/v1/{TABLE}"
        self.headers = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        self.http = http or requests

    def _check(self, r):
        if r.status_code >= 300:
            raise RuntimeError(f"Supabase error {r.status_code}: {r.text[:200]}")
        return r

    def all(self, collection: str) -> Dict[str, dict]:
        out, offset, page = {}, 0, 1000
        while True:
            r = self._check(self.http.get(self.base, headers={**self.headers, "Range": f"{offset}-{offset + page - 1}"},
                                          params={"collection": f"eq.{PREFIX}{collection}", "select": "key,data",
                                                  "order": "key"}, timeout=20))
            rows = r.json()
            out.update({row["key"]: row["data"] for row in rows})
            if len(rows) < page:
                return out
            offset += page

    def get(self, collection: str, key: str) -> Optional[dict]:
        r = self._check(self.http.get(self.base, headers=self.headers, timeout=20,
                                      params={"collection": f"eq.{PREFIX}{collection}", "key": f"eq.{key}", "select": "data"}))
        rows = r.json()
        return rows[0]["data"] if rows else None

    def put(self, collection: str, key: str, data: dict) -> None:
        self._check(self.http.post(self.base, headers={**self.headers, "Prefer": "resolution=merge-duplicates,return=minimal"},
                                   json=[{"collection": PREFIX + collection, "key": key, "data": data,
                                          "updated_at": utcnow().isoformat()}], timeout=20))

    def delete(self, collection: str, key: str) -> None:
        self._check(self.http.delete(self.base, headers=self.headers, timeout=20,
                                     params={"collection": f"eq.{PREFIX}{collection}", "key": f"eq.{key}"}))

    def try_lease(self, key: str, seconds: int = 120) -> bool:
        """Atomic compare-and-set in Postgres: only one caller turns an expired lease into a live one."""
        now = utcnow()
        if self.get("lease", key) is None:
            self._check(self.http.post(self.base, headers={**self.headers, "Prefer": "resolution=ignore-duplicates,return=minimal"},
                                       json=[{"collection": PREFIX + "lease", "key": key, "data": {"until": ""}}], timeout=20))
        r = self._check(self.http.patch(self.base, headers={**self.headers, "Prefer": "return=representation"},
                                        params={"collection": f"eq.{PREFIX}lease", "key": f"eq.{key}", "data->>until": f"lt.{iso(now)}"},
                                        json={"data": {"until": iso(now + dt.timedelta(seconds=seconds))},
                                              "updated_at": iso(now)}, timeout=20))
        return bool(r.json())

    def release(self, key: str) -> None:
        self.put("lease", key, {"until": ""})


class ResilientStore:
    """Supabase first. If Supabase cannot be reached at all (project paused, DNS gone, network down), switch this
    server instance to files in /tmp, so uploads, replies and the summary keep working in sandbox mode instead of
    failing. Supabase *errors* (bad query, 4xx/5xx) are still raised: only an unreachable database falls back."""

    def __init__(self, primary, fallback_root=None):
        self.primary = primary
        self.fallback_root = fallback_root
        self.fallback = None

    @property
    def kind(self):
        return "file-fallback" if self.fallback else self.primary.kind

    def _call(self, name, *a, **kw):
        if self.fallback is None:
            try:
                return getattr(self.primary, name)(*a, **kw)
            except (requests.ConnectionError, requests.Timeout) as e:
                print(f"[store] Supabase unreachable ({type(e).__name__}); using local files on this instance")
                self.fallback = FileStore(self.fallback_root or config.DATA_DIR)
        return getattr(self.fallback, name)(*a, **kw)

    def all(self, *a, **kw): return self._call("all", *a, **kw)
    def get(self, *a, **kw): return self._call("get", *a, **kw)
    def put(self, *a, **kw): return self._call("put", *a, **kw)
    def delete(self, *a, **kw): return self._call("delete", *a, **kw)
    def try_lease(self, *a, **kw): return self._call("try_lease", *a, **kw)
    def release(self, *a, **kw): return self._call("release", *a, **kw)


_STORE = None


def get_store():
    """Supabase when configured, else files under the current DATA_DIR."""
    global _STORE
    url, key = config.secret("SUPABASE_URL"), config.secret("SUPABASE_SERVICE_ROLE_KEY")
    if url and key:
        if not isinstance(_STORE, ResilientStore):
            _STORE = ResilientStore(SupabaseStore(url, key))
        return _STORE
    if not isinstance(_STORE, FileStore) or _STORE.root != config.DATA_DIR:
        _STORE = FileStore(config.DATA_DIR)
    return _STORE


def set_store(store) -> None:
    global _STORE
    _STORE = store


SCHEMA_SQL = f"""create table if not exists {TABLE} (
  collection text not null,
  key        text not null,
  data       jsonb not null,
  updated_at timestamptz not null default now(),
  primary key (collection, key)
);
alter table {TABLE} enable row level security;   -- no policies: only the service-role key (server side) can read/write
"""
