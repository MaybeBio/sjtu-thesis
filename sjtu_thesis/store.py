"""SQLite-backed local library: thesis metadata plus per-thesis download state."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from .models import ThesisRecord

THESIS_FIELDS = (
    "paperid",
    "title_zh",
    "title_en",
    "keywords",
    "author",
    "department",
    "major",
    "mentor",
    "degree",
    "year",
    "abstract",
    "link_type",
    "has_fulltext",
)
DOWNLOAD_FIELDS = (
    "status",
    "attempts",
    "pages_total",
    "pages_done",
    "missing_pages",
    "incomplete",
    "fid",
    "store_prefix",
    "pdf_path",
    "sha256",
    "bytes",
    "last_error",
)
SCHEMA_VERSION = 1
STATUSES = ("pending", "resolving", "downloading", "assembling", "done", "failed", "embargoed")

SCHEMA = """
CREATE TABLE IF NOT EXISTS theses (
  paperid       TEXT PRIMARY KEY,
  title_zh      TEXT NOT NULL DEFAULT '',
  title_norm    TEXT NOT NULL DEFAULT '',
  title_en      TEXT NOT NULL DEFAULT '',
  keywords      TEXT NOT NULL DEFAULT '',
  author        TEXT NOT NULL DEFAULT '',
  department    TEXT NOT NULL DEFAULT '',
  major         TEXT NOT NULL DEFAULT '',
  mentor        TEXT NOT NULL DEFAULT '',
  degree        TEXT NOT NULL DEFAULT '',
  year          TEXT NOT NULL DEFAULT '',
  abstract      TEXT NOT NULL DEFAULT '',
  link_type     TEXT NOT NULL DEFAULT '',
  has_fulltext  INTEGER NOT NULL DEFAULT 1,
  discovered_at TEXT NOT NULL DEFAULT '',
  updated_at    TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS downloads (
  paperid       TEXT PRIMARY KEY REFERENCES theses(paperid),
  status        TEXT NOT NULL DEFAULT 'pending',
  attempts      INTEGER NOT NULL DEFAULT 0,
  pages_total   INTEGER,
  pages_done    INTEGER,
  missing_pages TEXT,
  incomplete    INTEGER NOT NULL DEFAULT 0,
  fid           TEXT,
  store_prefix  TEXT,
  pdf_path      TEXT,
  sha256        TEXT,
  bytes         INTEGER,
  last_error    TEXT,
  updated_at    TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_downloads_status ON downloads(status);

CREATE VIRTUAL TABLE IF NOT EXISTS theses_fts USING fts5(
  title_zh, title_en, keywords, author, mentor, abstract,
  content='theses', content_rowid='rowid', tokenize='trigram'
);

CREATE TRIGGER IF NOT EXISTS theses_fts_ai AFTER INSERT ON theses BEGIN
  INSERT INTO theses_fts(rowid, title_zh, title_en, keywords, author, mentor, abstract)
  VALUES (new.rowid, new.title_zh, new.title_en, new.keywords, new.author,
          new.mentor, new.abstract);
END;

CREATE TRIGGER IF NOT EXISTS theses_fts_ad AFTER DELETE ON theses BEGIN
  INSERT INTO theses_fts(theses_fts, rowid, title_zh, title_en, keywords, author, mentor, abstract)
  VALUES ('delete', old.rowid, old.title_zh, old.title_en, old.keywords, old.author,
          old.mentor, old.abstract);
END;

CREATE TRIGGER IF NOT EXISTS theses_fts_au AFTER UPDATE ON theses BEGIN
  INSERT INTO theses_fts(theses_fts, rowid, title_zh, title_en, keywords, author, mentor, abstract)
  VALUES ('delete', old.rowid, old.title_zh, old.title_en, old.keywords, old.author,
          old.mentor, old.abstract);
  INSERT INTO theses_fts(rowid, title_zh, title_en, keywords, author, mentor, abstract)
  VALUES (new.rowid, new.title_zh, new.title_en, new.keywords, new.author,
          new.mentor, new.abstract);
END;
"""

_STRIP = re.compile(r"[\s　]+")
_PUNCT = re.compile(r"[，。、；：？！“”‘’（）《》〈〉【】…—·,.;:?!'\"()\[\]{}<>-]")


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def normalise_title(title: str) -> str:
    """Compare titles by content only: no spaces, no punctuation differences."""
    return _PUNCT.sub("", _STRIP.sub("", title or ""))


class Store:
    """SQLite library.

    Downloads run in a thread pool, and SQLite connections may only be used
    from the thread that created them — so each thread gets its own
    connection. WAL plus a generous busy timeout keeps concurrent writers
    from failing outright.
    """

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._local = threading.local()
        self._lock = threading.Lock()
        self._connections: list[sqlite3.Connection] = []

    # -- plumbing ----------------------------------------------------------
    @property
    def conn(self) -> sqlite3.Connection:
        existing = getattr(self._local, "conn", None)
        if existing is not None:
            return existing
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        self._local.conn = conn
        with self._lock:
            self._connections.append(conn)
        return conn

    def close(self) -> None:
        with self._lock:
            connections, self._connections = self._connections, []
        for conn in connections:
            try:
                conn.close()
            except sqlite3.Error:
                pass
        self._local = threading.local()

    def migrate(self) -> None:
        self.conn.executescript(SCHEMA)
        self.conn.commit()
        self._sync_index()

    def _sync_index(self) -> None:
        """Keep the FTS index aligned with the content table.

        Rows written before the triggers existed have no index entry, and
        FTS5 reports deleting one of those as "database disk image is
        malformed". Rebuilding is cheap for a personal library and makes the
        upgrade path safe.
        """
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        theses = self.conn.execute("SELECT COUNT(*) FROM theses").fetchone()[0]
        # COUNT(*) on the FTS table reads the content table, so it can never
        # reveal a gap; the docsize shadow table counts real index entries.
        indexed = self.conn.execute("SELECT COUNT(*) FROM theses_fts_docsize").fetchone()[0]
        if version < SCHEMA_VERSION or theses != indexed:
            self.conn.execute("INSERT INTO theses_fts(theses_fts) VALUES('rebuild')")
            self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self.conn.commit()

    # -- theses ------------------------------------------------------------
    def upsert_thesis(self, rec: ThesisRecord) -> None:
        now = _now()
        values = {
            "paperid": rec.paperid,
            "title_zh": rec.title_zh,
            "title_norm": normalise_title(rec.title_zh),
            "title_en": rec.title_en,
            "keywords": rec.keywords,
            "author": rec.author,
            "department": rec.department,
            "major": rec.major,
            "mentor": rec.mentor,
            "degree": rec.degree,
            "year": rec.year,
            "abstract": rec.abstract,
            "link_type": rec.link_type,
            "has_fulltext": int(rec.has_fulltext),
            "discovered_at": now,
            "updated_at": now,
        }
        columns = ", ".join(values)
        placeholders = ", ".join(f":{c}" for c in values)
        updates = ", ".join(
            f"{c}=excluded.{c}" for c in values if c not in ("paperid", "discovered_at")
        )
        self.conn.execute(
            f"INSERT INTO theses ({columns}) VALUES ({placeholders}) "
            f"ON CONFLICT(paperid) DO UPDATE SET {updates}",
            values,
        )
        self.conn.commit()

    def get_thesis(self, paperid: str) -> ThesisRecord | None:
        row = self.conn.execute(
            "SELECT * FROM theses WHERE paperid = ?", (paperid,)
        ).fetchone()
        return self._row_to_record(row) if row else None

    def by_title(self, title: str) -> list[ThesisRecord]:
        rows = self.conn.execute(
            "SELECT * FROM theses WHERE title_norm = ? ORDER BY year DESC, author",
            (normalise_title(title),),
        ).fetchall()
        return [self._row_to_record(r) for r in rows]

    def search(self, q: str, limit: int = 20) -> list[ThesisRecord]:
        """Substring search over the metadata.

        FTS5's trigram tokenizer needs at least three characters, while very
        common Chinese terms are two — those go through LIKE on the short
        columns instead of returning nothing.
        """
        query = (q or "").strip()
        if not query:
            return []
        if len(query) >= 3:
            rows = self._search_fts(query, limit)
            if rows is not None:
                return rows
        return self._search_like(query, limit)

    def _search_fts(self, query: str, limit: int) -> list[ThesisRecord] | None:
        escaped = query.replace('"', '""')
        try:
            rows = self.conn.execute(
                "SELECT t.* FROM theses_fts f JOIN theses t ON t.rowid = f.rowid "
                "WHERE theses_fts MATCH ? ORDER BY t.year DESC, t.author LIMIT ?",
                (f'"{escaped}"', limit),
            ).fetchall()
        except sqlite3.OperationalError:
            return None
        return [self._row_to_record(r) for r in rows]

    def _search_like(self, query: str, limit: int) -> list[ThesisRecord]:
        pattern = f"%{query}%"
        rows = self.conn.execute(
            "SELECT * FROM theses WHERE title_zh LIKE ? OR title_en LIKE ? "
            "OR keywords LIKE ? OR author LIKE ? OR mentor LIKE ? "
            "ORDER BY year DESC, author LIMIT ?",
            (pattern, pattern, pattern, pattern, pattern, limit),
        ).fetchall()
        return [self._row_to_record(r) for r in rows]

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> ThesisRecord:
        return ThesisRecord(
            paperid=row["paperid"],
            title_zh=row["title_zh"],
            author=row["author"],
            year=row["year"],
            degree=row["degree"],
            department=row["department"],
            major=row["major"],
            mentor=row["mentor"],
            link_type=row["link_type"],
            title_en=row["title_en"],
            keywords=row["keywords"],
            abstract=row["abstract"],
            has_fulltext=bool(row["has_fulltext"]),
        )

    # -- downloads ---------------------------------------------------------
    def set_download(self, paperid: str, **fields) -> None:
        unknown = set(fields) - set(DOWNLOAD_FIELDS) - {"status"}
        if unknown:
            raise ValueError(f"unknown download field(s): {sorted(unknown)}")
        payload = dict(fields)
        if "missing_pages" in payload and not isinstance(payload["missing_pages"], str):
            payload["missing_pages"] = json.dumps(payload["missing_pages"])
        payload["updated_at"] = _now()
        self.conn.execute(
            "INSERT INTO downloads (paperid) VALUES (?) ON CONFLICT(paperid) DO NOTHING",
            (paperid,),
        )
        assignments = ", ".join(f"{k} = :{k}" for k in payload)
        payload["paperid"] = paperid
        self.conn.execute(
            f"UPDATE downloads SET {assignments} WHERE paperid = :paperid", payload
        )
        self.conn.commit()

    def ensure_download(self, paperid: str, status: str = "pending") -> None:
        """Queue a thesis without disturbing an existing record."""
        row = self.conn.execute(
            "SELECT 1 FROM downloads WHERE paperid = ?", (paperid,)
        ).fetchone()
        if row is None:
            self.set_download(paperid, status=status)

    def get_download(self, paperid: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM downloads WHERE paperid = ?", (paperid,)
        ).fetchone()
        if row is None:
            return None
        data = dict(row)
        if data.get("missing_pages"):
            data["missing_pages"] = json.loads(data["missing_pages"])
        return data

    def list_downloads(self, status: str | None = None, limit: int = 50) -> list[dict]:
        if status:
            rows = self.conn.execute(
                "SELECT d.*, t.title_zh, t.author, t.year FROM downloads d "
                "LEFT JOIN theses t ON t.paperid = d.paperid "
                "WHERE d.status = ? ORDER BY d.updated_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT d.*, t.title_zh, t.author, t.year FROM downloads d "
                "LEFT JOIN theses t ON t.paperid = d.paperid "
                "ORDER BY d.updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for row in rows:
            data = dict(row)
            if data.get("missing_pages"):
                data["missing_pages"] = json.loads(data["missing_pages"])
            out.append(data)
        return out

    def stats(self) -> dict:
        theses = self.conn.execute("SELECT COUNT(*) FROM theses").fetchone()[0]
        by_status = {
            row["status"]: row["n"]
            for row in self.conn.execute(
                "SELECT status, COUNT(*) AS n FROM downloads GROUP BY status"
            )
        }
        total_bytes = self.conn.execute(
            "SELECT COALESCE(SUM(bytes), 0) FROM downloads WHERE status = 'done'"
        ).fetchone()[0]
        return {"theses": theses, "downloads": by_status, "bytes": total_bytes}

    def list_theses_with_downloads(
        self, status: str | None = None, limit: int = 100000
    ) -> list[dict]:
        """Theses joined with their download row (LEFT JOIN: metadata-only rows count)."""
        where = "WHERE d.status = ?" if status else ""
        params: tuple = (status, limit) if status else (limit,)
        rows = self.conn.execute(
            "SELECT t.*, d.status AS status, d.pdf_path, d.pages_total, d.pages_done, "
            "d.incomplete, d.missing_pages, d.bytes, d.sha256 "
            "FROM theses t LEFT JOIN downloads d ON d.paperid = t.paperid "
            f"{where} ORDER BY t.year DESC, t.author LIMIT ?",
            params,
        ).fetchall()
        return [dict(r) for r in rows]
