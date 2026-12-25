"""Lightweight SQLite storage and TTL cache for Arc Browser."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from arc.utils.config import get_settings


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS search_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    query TEXT NOT NULL,
    providers TEXT NOT NULL,
    result_count INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS research_jobs (
    id TEXT PRIMARY KEY,
    query TEXT NOT NULL,
    depth TEXT NOT NULL DEFAULT 'basic',
    status TEXT NOT NULL DEFAULT 'pending',
    summary TEXT,
    error TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    completed_at REAL
);

CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    research_id TEXT NOT NULL,
    url TEXT NOT NULL,
    normalized_url TEXT NOT NULL,
    title TEXT,
    provider TEXT,
    snippet TEXT,
    relevance_score REAL DEFAULT 0.0,
    content_hash TEXT,
    is_duplicate INTEGER DEFAULT 0,
    fetched_at REAL NOT NULL,
    FOREIGN KEY (research_id) REFERENCES research_jobs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS extracted_pages (
    normalized_url TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    title TEXT,
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    metadata_json TEXT,
    char_count INTEGER NOT NULL,
    fetched_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS pdf_metadata (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_url TEXT NOT NULL,
    title TEXT,
    author TEXT,
    page_count INTEGER NOT NULL,
    extracted_pages INTEGER NOT NULL,
    metadata_json TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS research_results (
    research_id TEXT PRIMARY KEY,
    result_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    FOREIGN KEY (research_id) REFERENCES research_jobs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    research_id TEXT NOT NULL,
    format TEXT NOT NULL,
    file_path TEXT,
    content TEXT NOT NULL,
    created_at REAL NOT NULL,
    FOREIGN KEY (research_id) REFERENCES research_jobs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    namespace TEXT NOT NULL,
    value_json TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sources_research ON sources(research_id);
CREATE INDEX IF NOT EXISTS idx_cache_expires ON cache(expires_at);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON research_jobs(created_at DESC);
"""


class ArcStorage:
    """Manages SQLite persistence and TTL caching."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        settings = get_settings()
        self.db_path = Path(db_path) if db_path else settings.db_path
        self.max_page_chars = settings.arc_max_page_content_chars
        self.default_ttl = settings.arc_cache_ttl_seconds
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(SCHEMA_SQL)

    def health_check(self) -> bool:
        with self._conn() as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
            return bool(row and row["ok"] == 1)

    # --- Search History ---
    def record_search(self, query: str, providers: list[str], result_count: int) -> None:
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO search_history (query, providers, result_count, created_at) VALUES (?, ?, ?, ?)",
                (query, json.dumps(providers), result_count, time.time()),
            )

    # --- Research Jobs & Results ---
    def create_job(self, query: str, depth: str = "basic") -> str:
        job_id = uuid.uuid4().hex[:12]
        now = time.time()
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO research_jobs (id, query, depth, status, created_at, updated_at)
                   VALUES (?, ?, ?, 'running', ?, ?)""",
                (job_id, query, depth, now, now),
            )
        return job_id

    def update_job(
        self,
        job_id: str,
        status: str,
        summary: str | None = None,
        error: str | None = None,
    ) -> None:
        now = time.time()
        completed = now if status in ("completed", "failed") else None
        with self._conn() as conn:
            conn.execute(
                """UPDATE research_jobs
                   SET status = ?, summary = COALESCE(?, summary), error = COALESCE(?, error),
                       updated_at = ?, completed_at = COALESCE(?, completed_at)
                   WHERE id = ?""",
                (status, summary, error, now, completed, job_id),
            )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM research_jobs WHERE id = ?", (job_id,)).fetchone()
            return dict(row) if row else None

    def list_jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM research_jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def save_sources(self, research_id: str, sources: list[dict[str, Any]]) -> None:
        now = time.time()
        with self._conn() as conn:
            for src in sources:
                conn.execute(
                    """INSERT INTO sources
                       (research_id, url, normalized_url, title, provider, snippet,
                        relevance_score, content_hash, is_duplicate, fetched_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        research_id,
                        src.get("url", ""),
                        src.get("normalized_url", src.get("url", "")),
                        src.get("title", ""),
                        src.get("provider", ""),
                        src.get("snippet", ""),
                        float(src.get("relevance_score", 0.0)),
                        src.get("content_hash", ""),
                        1 if src.get("is_duplicate") else 0,
                        now,
                    ),
                )

    def get_sources(self, research_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM sources WHERE research_id = ? ORDER BY relevance_score DESC",
                (research_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def save_research_result(self, research_id: str, result: dict[str, Any]) -> None:
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO research_results (research_id, result_json, created_at)
                   VALUES (?, ?, ?)""",
                (research_id, json.dumps(result, ensure_ascii=False), time.time()),
            )

    def get_research_result(self, research_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT result_json FROM research_results WHERE research_id = ?",
                (research_id,),
            ).fetchone()
            return json.loads(row["result_json"]) if row else None

    # --- Extracted Pages (bounded storage) ---
    def save_extracted_page(
        self,
        url: str,
        normalized_url: str,
        title: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        bounded = content[: self.max_page_chars]
        content_hash = hashlib.sha256(bounded.encode("utf-8", errors="ignore")).hexdigest()[:16]
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO extracted_pages
                   (normalized_url, url, title, content, content_hash, metadata_json, char_count, fetched_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    normalized_url,
                    url,
                    title,
                    bounded,
                    content_hash,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    len(bounded),
                    time.time(),
                ),
            )
        return content_hash

    def get_extracted_page(self, normalized_url: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM extracted_pages WHERE normalized_url = ?", (normalized_url,)
            ).fetchone()
            return dict(row) if row else None

    # --- PDF Metadata ---
    def save_pdf_metadata(
        self,
        source_url: str,
        title: str,
        author: str,
        page_count: int,
        extracted_pages: int,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO pdf_metadata
                   (source_url, title, author, page_count, extracted_pages, metadata_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    source_url,
                    title,
                    author,
                    page_count,
                    extracted_pages,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    time.time(),
                ),
            )

    # --- Reports ---
    def save_report(
        self, research_id: str, fmt: str, content: str, file_path: str | None = None
    ) -> str:
        report_id = f"{research_id}_{fmt}"
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO reports
                   (id, research_id, format, file_path, content, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (report_id, research_id, fmt, file_path, content, time.time()),
            )
        return report_id

    def get_report(self, research_id: str, fmt: str = "markdown") -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE research_id = ? AND format = ?",
                (research_id, fmt),
            ).fetchone()
            return dict(row) if row else None

    # --- TTL Cache ---
    def cache_set(
        self, key: str, value: Any, namespace: str = "default", ttl_seconds: int | None = None
    ) -> None:
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl
        now = time.time()
        payload = json.dumps(value, ensure_ascii=False)
        size_bytes = len(payload.encode("utf-8"))
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO cache
                   (key, namespace, value_json, size_bytes, created_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (f"{namespace}:{key}", namespace, payload, size_bytes, now, now + ttl),
            )

    def cache_get(self, key: str, namespace: str = "default") -> Any | None:
        now = time.time()
        full_key = f"{namespace}:{key}"
        with self._conn() as conn:
            row = conn.execute(
                "SELECT value_json, expires_at FROM cache WHERE key = ?", (full_key,)
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] < now:
                conn.execute("DELETE FROM cache WHERE key = ?", (full_key,))
                return None
            return json.loads(row["value_json"])

    def purge_expired_cache(self) -> int:
        with self._conn() as conn:
            cur = conn.execute("DELETE FROM cache WHERE expires_at < ?", (time.time(),))
            return cur.rowcount

    def clear_cache(self, include_pages: bool = False) -> dict[str, int]:
        with self._conn() as conn:
            c1 = conn.execute("DELETE FROM cache").rowcount
            c2 = 0
            if include_pages:
                c2 = conn.execute("DELETE FROM extracted_pages").rowcount
            return {"cache_entries_deleted": c1, "pages_deleted": c2}

    def cache_stats(self) -> dict[str, Any]:
        self.purge_expired_cache()
        with self._conn() as conn:
            cache_row = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(size_bytes), 0) AS bytes FROM cache"
            ).fetchone()
            pages_row = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(char_count), 0) AS chars FROM extracted_pages"
            ).fetchone()
            jobs_row = conn.execute("SELECT COUNT(*) AS cnt FROM research_jobs").fetchone()
            reports_row = conn.execute("SELECT COUNT(*) AS cnt FROM reports").fetchone()
        db_size = self.db_path.stat().st_size if self.db_path.exists() else 0
        return {
            "db_path": str(self.db_path),
            "db_size_bytes": db_size,
            "db_size_mb": round(db_size / (1024 * 1024), 3),
            "cache_entries": cache_row["cnt"],
            "cache_size_bytes": cache_row["bytes"],
            "extracted_pages": pages_row["cnt"],
            "extracted_chars": pages_row["chars"],
            "research_jobs": jobs_row["cnt"],
            "reports": reports_row["cnt"],
        }
