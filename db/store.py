"""
db/store.py — Thread-safe SQLite persistence layer.

Features:
  - WAL journal mode for concurrent read/write safety
  - Upsert with ON CONFLICT for idempotent saves
  - Auto-purge of records older than N days
  - Index on fetchDate for efficient purge queries
"""

import sqlite3
import json
import logging
import threading
import datetime
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


class Store:
    def __init__(self, db_path: str = "results.db"):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _init_db(self):
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                # WAL mode — readers never block writers (critical for
                # concurrent scheduler threads)
                conn.execute("PRAGMA journal_mode=WAL")

                conn.execute('''
                    CREATE TABLE IF NOT EXISTS results (
                        assetId      TEXT,
                        quarterName  TEXT,
                        fetchDate    TEXT,
                        raw_data     TEXT,
                        createdAt    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updatedAt    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (assetId, quarterName, fetchDate)
                    )
                ''')

                # Index for efficient purge and date lookups
                conn.execute('''
                    CREATE INDEX IF NOT EXISTS idx_results_fetch_date
                    ON results (fetchDate)
                ''')

                # Migrate older DB that lacks the fetchDate column
                try:
                    conn.execute("ALTER TABLE results ADD COLUMN fetchDate TEXT DEFAULT ''")
                except Exception:
                    pass  # Column already exists — fine

                conn.commit()

    # ── Read ──────────────────────────────────────────────────────────────────

    def get_result(
        self,
        asset_id: str,
        quarter_name: str,
        fetch_date: Optional[datetime.date] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Return the stored result for a given asset + quarter (+ optional date).
        If fetch_date is None, returns the most-recently stored row for that pair.
        """
        date_str = str(fetch_date) if fetch_date else None
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                if date_str:
                    row = conn.execute(
                        "SELECT raw_data FROM results "
                        "WHERE assetId=? AND quarterName=? AND fetchDate=?",
                        (asset_id, quarter_name, date_str),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT raw_data FROM results "
                        "WHERE assetId=? AND quarterName=? "
                        "ORDER BY updatedAt DESC LIMIT 1",
                        (asset_id, quarter_name),
                    ).fetchone()
                return json.loads(row[0]) if row else None

    # ── Write ─────────────────────────────────────────────────────────────────

    def save_result(
        self,
        asset_id: str,
        quarter_name: str,
        data: Dict[str, Any],
        fetch_date: Optional[datetime.date] = None,
    ):
        """Upsert a result. fetch_date defaults to today."""
        date_str = str(fetch_date) if fetch_date else str(datetime.date.today())
        raw_data = json.dumps(data)
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    '''
                    INSERT INTO results (assetId, quarterName, fetchDate, raw_data)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(assetId, quarterName, fetchDate)
                    DO UPDATE SET raw_data  = excluded.raw_data,
                                  updatedAt = CURRENT_TIMESTAMP
                    ''',
                    (asset_id, quarter_name, date_str, raw_data),
                )
                conn.commit()

    # ── Maintenance ───────────────────────────────────────────────────────────

    def purge_old(self, keep_days: int = 90) -> int:
        """
        Delete records with fetchDate older than `keep_days` days ago.
        Returns the number of rows deleted.
        """
        cutoff = str(datetime.date.today() - datetime.timedelta(days=keep_days))
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    "DELETE FROM results WHERE fetchDate < ? AND fetchDate != ''",
                    (cutoff,),
                )
                deleted = cursor.rowcount
                if deleted > 0:
                    conn.execute("PRAGMA optimize")
                conn.commit()
                return deleted

    def count(self) -> int:
        """Total rows stored."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                return conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]