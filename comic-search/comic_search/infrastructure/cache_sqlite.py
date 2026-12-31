"""Persistent local cache in SQLite (WAL + FTS5) for catalogs and search results."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from ..config import CACHE_DB_PATH
from ..domain.models import Comic, SearchOutcome
from ..domain.textutils import (
    best_match_rank,
    normalize_concat,
    normalize_text,
    normalize_tokens,
)


def _fts_query_from_variants(queries: list[str]) -> str | None:
    """Build a safe FTS5 query expression with quoted prefix tokens."""
    clauses: list[str] = []
    seen: set[str] = set()
    for q in queries:
        toks = normalize_tokens(q)
        if not toks:
            continue
        clause = " AND ".join(f'"{t}"*' for t in toks)
        if clause not in seen:
            seen.add(clause)
            clauses.append(f"({clause})")
    if not clauses:
        return None
    return " OR ".join(clauses)


class SQLiteCache:
    """CachePort implementation backed by SQLite WAL + FTS5 BM25."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = Path(db_path) if db_path is not None else CACHE_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        cur.execute("PRAGMA journal_mode = WAL;")
        cur.execute("PRAGMA synchronous = NORMAL;")
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS catalog_meta (
                source_key TEXT PRIMARY KEY,
                updated_at REAL NOT NULL,
                item_count INTEGER NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS catalog_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_key TEXT NOT NULL,
                external_id TEXT NOT NULL,
                title TEXT NOT NULL,
                norm_title TEXT NOT NULL,
                concat_title TEXT NOT NULL,
                link TEXT NOT NULL,
                year TEXT
            )
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_catalog_source_concat
            ON catalog_items(source_key, concat_title)
            """
        )
        cur.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS catalog_fts USING fts5(
                title,
                norm_title,
                content='catalog_items',
                content_rowid='id',
                tokenize='unicode61 remove_diacritics 2'
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS search_cache (
                cache_key TEXT PRIMARY KEY,
                source_key TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            )
            """
        )
        self._conn.commit()

    # -- Optional catalog index ----------------------------------------------

    def is_catalog_fresh(self, source_key: str, ttl_s: float) -> bool:
        row = self._conn.execute(
            "SELECT updated_at, item_count FROM catalog_meta WHERE source_key = ?",
            (source_key,),
        ).fetchone()
        if row is None or int(row["item_count"]) <= 0:
            return False
        return (time.time() - float(row["updated_at"])) < ttl_s

    def replace_catalog(self, source_key: str, rows: list[dict]) -> int:
        now = time.time()
        with self._conn:
            self._conn.execute(
                "DELETE FROM catalog_items WHERE source_key = ?", (source_key,)
            )
            batch = [
                (
                    source_key,
                    str(r.get("id", "")),
                    str(r.get("name") or "Untitled"),
                    normalize_text(str(r.get("name") or "")),
                    normalize_concat(str(r.get("name") or "")),
                    str(r.get("link") or ""),
                    r.get("year"),
                )
                for r in rows
            ]
            self._conn.executemany(
                """
                INSERT INTO catalog_items
                    (source_key, external_id, title, norm_title, concat_title, link, year)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                batch,
            )
            self._conn.execute("INSERT INTO catalog_fts(catalog_fts) VALUES('rebuild')")
            self._conn.execute(
                """
                INSERT INTO catalog_meta(source_key, updated_at, item_count)
                VALUES (?, ?, ?)
                ON CONFLICT(source_key) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    item_count = excluded.item_count
                """,
                (source_key, now, len(batch)),
            )
        return len(batch)

    def search_catalog(
        self, source_key: str, queries: list[str], limit: int
    ) -> list[dict]:
        candidates: dict[str, dict] = {}
        fts_expr = _fts_query_from_variants(queries)
        candidate_cap = max(limit * 20, 200)

        if fts_expr:
            try:
                rows = self._conn.execute(
                    """
                    SELECT ci.external_id, ci.title, ci.link, ci.year
                    FROM catalog_fts fts
                    JOIN catalog_items ci ON ci.id = fts.rowid
                    WHERE ci.source_key = ? AND catalog_fts MATCH ?
                    ORDER BY bm25(catalog_fts)
                    LIMIT ?
                    """,
                    (source_key, fts_expr, candidate_cap),
                ).fetchall()
                for r in rows:
                    candidates[r["external_id"]] = {
                        "id": r["external_id"],
                        "name": r["title"],
                        "link": r["link"],
                        "year": r["year"],
                    }
            except sqlite3.OperationalError:
                pass

        # Handle joined spellings (e.g. "spiderman" -> "Spider-Man")
        concat_terms = list(
            dict.fromkeys(
                c for c in (normalize_concat(q) for q in queries) if len(c) >= 4
            )
        )
        for cterm in concat_terms:
            rows = self._conn.execute(
                """
                SELECT external_id, title, link, year
                FROM catalog_items
                WHERE source_key = ? AND concat_title LIKE ?
                LIMIT ?
                """,
                (source_key, f"%{cterm}%", candidate_cap),
            ).fetchall()
            for r in rows:
                candidates.setdefault(
                    r["external_id"],
                    {
                        "id": r["external_id"],
                        "name": r["title"],
                        "link": r["link"],
                        "year": r["year"],
                    },
                )

        ranked: list[tuple[int, str, dict]] = []
        for item in candidates.values():
            rank = best_match_rank(item["name"], queries)
            if rank is not None:
                ranked.append((rank, item["name"].lower(), item))
        ranked.sort(key=lambda t: (t[0], t[1]))
        return [item for _rank, _name, item in ranked[:limit]]

    # -- Per-source search cache ---------------------------------------------

    @staticmethod
    def _make_search_key(
        source_key: str, term: str, limit: int, expand: bool
    ) -> str:
        norm = normalize_text(term)
        return f"{source_key}|v2|{norm}|limit={limit}|expand={int(expand)}"

    def get_search_cache(
        self, source_key: str, term: str, limit: int, expand: bool, ttl_s: float
    ) -> SearchOutcome | None:
        key = self._make_search_key(source_key, term, limit, expand)
        row = self._conn.execute(
            "SELECT payload_json, updated_at FROM search_cache WHERE cache_key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return None
        if (time.time() - float(row["updated_at"])) >= ttl_s:
            return None
        try:
            data = json.loads(row["payload_json"])
        except json.JSONDecodeError:
            return None
        items = [
            Comic(
                source=c["source"],
                title=c["title"],
                link=c["link"],
                year=c.get("year"),
                external_id=c.get("external_id"),
            )
            for c in data.get("items", [])
        ]
        return SearchOutcome(
            items=items,
            queries=list(data.get("queries", [])),
            aliases=list(data.get("aliases", [])),
            cached=True,
            elapsed_s=0.0,
        )

    def set_search_cache(
        self,
        source_key: str,
        term: str,
        limit: int,
        expand: bool,
        outcome: SearchOutcome,
    ) -> None:
        key = self._make_search_key(source_key, term, limit, expand)
        payload = {
            "items": [
                {
                    "source": c.source,
                    "title": c.title,
                    "link": c.link,
                    "year": c.year,
                    "external_id": c.external_id,
                }
                for c in outcome.items
            ],
            "queries": outcome.queries,
            "aliases": outcome.aliases,
        }
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO search_cache(cache_key, source_key, payload_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    updated_at = excluded.updated_at
                """,
                (key, source_key, json.dumps(payload, ensure_ascii=False), time.time()),
            )

    def stats(self) -> dict:
        catalogs = [
            {
                "source_key": r["source_key"],
                "item_count": int(r["item_count"]),
                "age_s": round(max(0.0, time.time() - float(r["updated_at"])), 1),
            }
            for r in self._conn.execute(
                "SELECT source_key, updated_at, item_count FROM catalog_meta ORDER BY source_key"
            ).fetchall()
        ]
        search_entries = int(
            self._conn.execute("SELECT COUNT(*) FROM search_cache").fetchone()[0]
        )
        size_kb = (
            round(self.db_path.stat().st_size / 1024.0, 1)
            if self.db_path.is_file()
            else 0.0
        )
        return {
            "db_path": str(self.db_path),
            "size_kb": size_kb,
            "catalogs": catalogs,
            "search_cache_entries": search_entries,
        }

    def clear(self) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM search_cache")
            self._conn.execute("DELETE FROM catalog_items")
            self._conn.execute("DELETE FROM catalog_meta")
            self._conn.execute("INSERT INTO catalog_fts(catalog_fts) VALUES('rebuild')")
