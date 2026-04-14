import sqlite3
import json
import threading
import datetime
from typing import Dict, Any, Optional, List, Tuple


class Store:
    def __init__(self, db_path: str = "results.db"):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _init_db(self):
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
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

    def get_all_results(self) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
        """Returns all results keyed by (assetId, quarterName, fetchDate)."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    "SELECT assetId, quarterName, fetchDate, raw_data FROM results"
                ).fetchall()
                return {(r[0], r[1], r[2]): json.loads(r[3]) for r in rows}

    def get_all_asset_ids(self) -> List[Tuple[str, str]]:
        """Returns all distinct (assetId, quarterName) pairs."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                rows = conn.execute(
                    "SELECT DISTINCT assetId, quarterName FROM results"
                ).fetchall()
                return [(r[0], r[1]) for r in rows]

    def was_date_fetched(self, fetch_date: datetime.date) -> bool:
        """Returns True if ANY result was already stored for this date."""
        date_str = str(fetch_date)
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                row = conn.execute(
                    "SELECT 1 FROM results WHERE fetchDate=? LIMIT 1",
                    (date_str,),
                ).fetchone()
                return row is not None

    def count_for_date(self, fetch_date: datetime.date) -> int:
        """Returns how many results are stored for a given date."""
        date_str = str(fetch_date)
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                return conn.execute(
                    "SELECT COUNT(*) FROM results WHERE fetchDate=?",
                    (date_str,),
                ).fetchone()[0]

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

    # ── Misc ──────────────────────────────────────────────────────────────────

    def count(self) -> int:
        """Total rows stored."""
        with self._lock:
            with sqlite3.connect(self.db_path) as conn:
                return conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]