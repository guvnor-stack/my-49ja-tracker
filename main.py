import asyncio
import csv
import io
import json
import os
import re
import sqlite3
import ssl
import threading
import urllib.request
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import analytics

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

DATA_DIR = Path(os.environ.get("DATA_DIR", str(BASE_DIR)))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.environ.get("DB_PATH", str(DATA_DIR / "49ja_strategy.db")))

DEFAULT_CONTROLS: Dict[str, Any] = {
    "active_strategy_id": "auto_best",
    "auto_trader_enabled": False,
    "session_locked": False,
    "lock_reason": "",
    "start_bankroll": 30000.0,
    "current_bankroll": 30000.0,
    "peak_bankroll": 30000.0,
    "base_unit": 100.0,
    "staking_mode": "auto",
    "drawdown_enabled": True,
    "drawdown_from_peak": True,
    "stop_loss_pct": 0.285,
    "take_profit_enabled": False,
    "take_profit_pct": 0.50,
    "loss_streak_enabled": False,
    "max_consecutive_losses": 5,
    "consecutive_losses": 0,
    "max_stake_enabled": True,
    "max_stake_amt": 2500.0,
    "max_stake_pct": 0.25,
    "discord_webhook_url": os.environ.get("DISCORD_WEBHOOK_URL", ""),
    "custom_strategy": {
        "market": "Rainbow 2+",
        "window_short": 6,
        "max_short": 8,
        "min_gap": 3,
    },
}


def _extract_draw_num(draw_id: str) -> int:
    digits = re.sub(r"\D+", "", str(draw_id or ""))
    return int(digits) if digits else 0


def _parse_balls_value(val: Any) -> Optional[List[int]]:
    if val is None:
        return None
    if isinstance(val, (list, tuple)):
        return list(val)
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("["):
            try:
                loaded = json.loads(s)
                if isinstance(loaded, list):
                    return loaded
            except Exception:
                pass
        nums = [int(x) for x in re.findall(r"\d+", s)]
        if len(nums) == 6:
            return nums
    return None


def _safe_ident(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Unsafe SQL identifier: {name}")
    return f'"{name}"'


def send_discord_notification(webhook_url: str, message: str) -> bool:
    url = (webhook_url or "").strip()
    if not url:
        return False
    try:
        payload = json.dumps({"content": message[:1950]}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "49jaStrategyLab/2.1"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def _decorate_controls(data: Dict[str, Any]) -> Dict[str, Any]:
    ref = (
        float(data.get("peak_bankroll") or data.get("current_bankroll") or 30000.0)
        if data.get("drawdown_from_peak")
        else float(data.get("start_bankroll") or 30000.0)
    )
    stop_pct = float(data.get("stop_loss_pct") or 0.285)
    data["stop_loss_floor"] = round(ref * (1.0 - stop_pct), 2)
    return data


def _merge_controls_patch(current: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in patch.items():
        if v is not None:
            if k == "custom_strategy" and isinstance(v, dict):
                merged_cs = dict(current.get("custom_strategy") or DEFAULT_CONTROLS["custom_strategy"])
                merged_cs.update(v)
                current["custom_strategy"] = merged_cs
            else:
                current[k] = v

    if "current_bankroll" in patch and patch["current_bankroll"] is not None:
        curr_b = float(current["current_bankroll"])
        peak_b = float(current.get("peak_bankroll") or curr_b)
        if curr_b > peak_b:
            current["peak_bankroll"] = curr_b

    if patch.get("session_locked") is False and not patch.get("lock_reason"):
        current["lock_reason"] = ""
        current["consecutive_losses"] = 0

    current.pop("stop_loss_floor", None)
    return current


class SQLiteStore:
    backend_name = "sqlite"

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._lock = threading.Lock()
        self.last_fetch_info: Dict[str, Any] = {
            "url": os.environ.get("KUROSOFT_URL", ""),
            "ok": None,
            "parsed_count": 0,
            "error": None,
            "checked_at": None,
        }
        self.legacy_sync_info: Dict[str, Any] = {"status": "not_applicable_sqlite"}
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS draws (
                    draw_id TEXT PRIMARY KEY,
                    draw_num INTEGER,
                    balls_json TEXT NOT NULL,
                    sum_val INTEGER NOT NULL,
                    hilo TEXT NOT NULL,
                    winning_color TEXT NOT NULL,
                    color_counts_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_draws_num ON draws(draw_num)")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS controls (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    json_data TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    draw_id TEXT NOT NULL,
                    strategy_id TEXT NOT NULL,
                    market TEXT NOT NULL,
                    selection TEXT NOT NULL,
                    stake REAL NOT NULL,
                    payout REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'OPEN',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    settled_at TEXT
                )
                """
            )
            row = conn.execute("SELECT json_data FROM controls WHERE id = 1").fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO controls (id, json_data, updated_at) VALUES (1, ?, ?)",
                    (json.dumps(dict(DEFAULT_CONTROLS)), datetime.now(timezone.utc).isoformat()),
                )
            conn.commit()

    def _row_to_draw(self, r: sqlite3.Row) -> Dict[str, Any]:
        balls = json.loads(r["balls_json"])
        cc = json.loads(r["color_counts_json"])
        return {
            "draw_id": r["draw_id"],
            "balls": balls,
            "ball_colors": [analytics.get_ball_color(b) for b in balls],
            "sum": r["sum_val"],
            "hilo": r["hilo"],
            "color_counts": cc,
            "winning_color": r["winning_color"],
        }

    def upsert_draws(self, incoming_analyzed: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not incoming_analyzed:
            return []
        now_iso = datetime.now(timezone.utc).isoformat()
        inserted_draws: List[Dict[str, Any]] = []
        with self._lock, self._connect() as conn:
            for item in incoming_analyzed:
                did = str(item["draw_id"])
                dnum = _extract_draw_num(did)
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO draws
                        (draw_id, draw_num, balls_json, sum_val, hilo, winning_color, color_counts_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        did,
                        dnum,
                        json.dumps(item["balls"]),
                        int(item["sum"]),
                        str(item["hilo"]),
                        str(item["winning_color"]),
                        json.dumps(item["color_counts"]),
                        now_iso,
                    ),
                )
                if cur.rowcount and cur.rowcount > 0:
                    inserted_draws.append(item)
            conn.commit()
        inserted_draws.sort(key=lambda d: (_extract_draw_num(d["draw_id"]), str(d["draw_id"])))
        return inserted_draws

    def get_draws_chrono(self, limit: int = 50000, since_id: Optional[str] = None) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 50000), 200000))
        with self._lock, self._connect() as conn:
            if since_id:
                since_num = _extract_draw_num(since_id)
                rows = conn.execute(
                    """
                    SELECT draw_id, balls_json, sum_val, hilo, winning_color, color_counts_json
                    FROM draws
                    WHERE draw_num > ?
                    ORDER BY draw_num ASC, draw_id ASC
                    LIMIT ?
                    """,
                    (since_num, safe_limit),
                ).fetchall()
                return [self._row_to_draw(r) for r in rows]

            rows = conn.execute(
                """
                SELECT draw_id, balls_json, sum_val, hilo, winning_color, color_counts_json
                FROM draws
                ORDER BY draw_num DESC, draw_id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        out = [self._row_to_draw(r) for r in rows]
        out.reverse()
        return out

    def count_draws(self) -> int:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM draws").fetchone()
            return int(row["cnt"]) if row else 0

    def get_controls(self) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT json_data FROM controls WHERE id = 1").fetchone()
        data = dict(DEFAULT_CONTROLS)
        if row and row["json_data"]:
            try:
                loaded = json.loads(row["json_data"])
                if isinstance(loaded, dict):
                    data.update(loaded)
                    if isinstance(loaded.get("custom_strategy"), dict):
                        merged_cs = dict(DEFAULT_CONTROLS["custom_strategy"])
                        merged_cs.update(loaded["custom_strategy"])
                        data["custom_strategy"] = merged_cs
            except json.JSONDecodeError:
                pass
        return _decorate_controls(data)

    def save_controls(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        current = _merge_controls_patch(self.get_controls(), patch)
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE controls SET json_data = ?, updated_at = ? WHERE id = 1",
                (json.dumps(current), datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
        return self.get_controls()

    def create_ticket(self, ticket_info: Dict[str, Any]) -> Dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO tickets
                    (draw_id, strategy_id, market, selection, stake, payout, status, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, 0, 'OPEN', ?, ?)
                """,
                (
                    str(ticket_info["draw_id"]),
                    str(ticket_info["strategy_id"]),
                    str(ticket_info["market"]),
                    str(ticket_info["selection"]),
                    float(ticket_info["stake"]),
                    json.dumps(ticket_info.get("payload") or {}),
                    now_iso,
                ),
            )
            conn.commit()
            tid = cur.lastrowid
        return {**ticket_info, "id": tid, "payout": 0.0, "status": "OPEN", "created_at": now_iso}

    def list_tickets(self, limit: int = 25) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 25), 200))
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM tickets ORDER BY id DESC LIMIT ?", (safe_limit,)).fetchall()
        return [
            {
                "id": r["id"],
                "draw_id": r["draw_id"],
                "strategy_id": r["strategy_id"],
                "market": r["market"],
                "selection": r["selection"],
                "stake": r["stake"],
                "payout": r["payout"],
                "status": r["status"],
                "payload": json.loads(r["payload_json"] or "{}"),
                "created_at": r["created_at"],
                "settled_at": r["settled_at"],
            }
            for r in rows
        ]

    def settle_matching_open_tickets(self, new_draws: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], float]:
        if not new_draws:
            return [], 0.0
        now_iso = datetime.now(timezone.utc).isoformat()
        draws_by_id = {str(d["draw_id"]): d for d in new_draws}
        latest_draw = new_draws[-1]
        settled_summary: List[Dict[str, Any]] = []
        bank_delta = 0.0
        controls = self.get_controls()
        consecutive_losses = int(controls.get("consecutive_losses") or 0)

        with self._lock, self._connect() as conn:
            open_rows = conn.execute("SELECT * FROM tickets WHERE status = 'OPEN' ORDER BY id ASC").fetchall()
            for r in open_rows:
                payload = json.loads(r["payload_json"] or "{}")
                target_draw = draws_by_id.get(str(r["draw_id"]))
                if target_draw is None and payload.get("test"):
                    target_draw = latest_draw
                if target_draw is None:
                    continue

                t_dict = {
                    "id": r["id"],
                    "draw_id": target_draw["draw_id"],
                    "strategy_id": r["strategy_id"],
                    "market": r["market"],
                    "selection": r["selection"],
                    "stake": float(r["stake"]),
                    "payload": payload,
                }
                status, payout = analytics.settle_ticket_against_draw(t_dict, target_draw)
                net = payout - float(r["stake"])
                bank_delta += net
                consecutive_losses = 0 if status == "WON" else (consecutive_losses + 1)

                conn.execute(
                    "UPDATE tickets SET status = ?, payout = ?, settled_at = ? WHERE id = ?",
                    (status, payout, now_iso, r["id"]),
                )
                settled_summary.append({**t_dict, "status": status, "payout": payout, "net": net})
            conn.commit()

        if settled_summary:
            self._apply_settlement_controls(controls, bank_delta, consecutive_losses)
        return settled_summary, bank_delta

    def _apply_settlement_controls(self, controls: Dict[str, Any], bank_delta: float, consecutive_losses: int) -> None:
        new_bank = max(0.0, float(controls.get("current_bankroll") or 0.0) + bank_delta)
        new_peak = max(float(controls.get("peak_bankroll") or new_bank), new_bank)
        patch: Dict[str, Any] = {
            "current_bankroll": round(new_bank, 2),
            "peak_bankroll": round(new_peak, 2),
            "consecutive_losses": consecutive_losses,
        }
        if controls.get("drawdown_enabled"):
            ref = new_peak if controls.get("drawdown_from_peak") else float(controls.get("start_bankroll") or new_bank)
            floor = ref * (1.0 - float(controls.get("stop_loss_pct") or 0.285))
            if new_bank <= floor:
                patch["session_locked"] = True
                patch["lock_reason"] = f"Drawdown limit hit (₦{new_bank:,.0f} <= ₦{floor:,.0f})"
        elif controls.get("loss_streak_enabled") and consecutive_losses >= int(controls.get("max_consecutive_losses") or 5):
            patch["session_locked"] = True
            patch["lock_reason"] = f"Max consecutive losses ({consecutive_losses}) reached"
        self.save_controls(patch)


class PostgresStore:
    backend_name = "postgres"

    def __init__(self, dsn: str):
        if psycopg is None:
            raise RuntimeError("psycopg[binary] is required when DATABASE_URL is set")
        if dsn.startswith("postgres://"):
            dsn = "postgresql://" + dsn[len("postgres://") :]
        self.dsn = dsn
        self._lock = threading.Lock()
        self._conn = None
        self.last_fetch_info: Dict[str, Any] = {
            "url": os.environ.get("KUROSOFT_URL", ""),
            "ok": None,
            "parsed_count": 0,
            "error": None,
            "checked_at": None,
        }
        self.legacy_sync_info: Dict[str, Any] = {"status": "pending"}
        self._init_db()

    def _ensure_conn(self):
        if self._conn is None or self._conn.closed:
            self._conn = psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=15)
        return self._conn

    def _run(self, fn):
        with self._lock:
            last_exc = None
            for attempt in range(2):
                try:
                    conn = self._ensure_conn()
                    res = fn(conn)
                    conn.commit()
                    return res
                except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
                    last_exc = exc
                    try:
                        if self._conn is not None:
                            self._conn.close()
                    except Exception:
                        pass
                    self._conn = None
                except Exception:
                    try:
                        if self._conn is not None and not self._conn.closed:
                            self._conn.rollback()
                    except Exception:
                        pass
                    raise
            raise last_exc

    def _init_db(self) -> None:
        def _setup(conn):
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS lab_draws (
                    draw_id TEXT PRIMARY KEY,
                    draw_num BIGINT NOT NULL,
                    balls_json TEXT NOT NULL,
                    sum_val INTEGER NOT NULL,
                    hilo TEXT NOT NULL,
                    winning_color TEXT NOT NULL,
                    color_counts_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_lab_draws_num ON lab_draws(draw_num)")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS lab_controls (
                    id INTEGER PRIMARY KEY,
                    json_data TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS lab_tickets (
                    id SERIAL PRIMARY KEY,
                    draw_id TEXT NOT NULL,
                    strategy_id TEXT NOT NULL,
                    market TEXT NOT NULL,
                    selection TEXT NOT NULL,
                    stake DOUBLE PRECISION NOT NULL,
                    payout DOUBLE PRECISION NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'OPEN',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    settled_at TEXT
                )
                """
            )
            row = conn.execute("SELECT json_data FROM lab_controls WHERE id = 1").fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO lab_controls (id, json_data, updated_at) VALUES (1, %s, %s)",
                    (json.dumps(dict(DEFAULT_CONTROLS)), datetime.now(timezone.utc).isoformat()),
                )

        self._run(_setup)
        self.sync_legacy_tables(force=False)

    def sync_legacy_tables(self, force: bool = False) -> Dict[str, Any]:
        def _sync(conn) -> Dict[str, Any]:
            existing_cnt = int(conn.execute("SELECT COUNT(*) AS cnt FROM lab_draws").fetchone()["cnt"])
            if existing_cnt > 0 and not force:
                return {"status": "skipped_non_empty", "lab_draws_count": existing_cnt}

            tables = [
                r["table_name"]
                for r in conn.execute(
                    """
                    SELECT table_name FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                    """
                ).fetchall()
                if r["table_name"] not in ("lab_draws", "lab_controls", "lab_tickets")
            ]

            total_imported = 0
            sources: List[Dict[str, Any]] = []
            now_iso = datetime.now(timezone.utc).isoformat()

            for tbl in tables:
                cols = [
                    r["column_name"]
                    for r in conn.execute(
                        """
                        SELECT column_name FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = %s
                        ORDER BY ordinal_position
                        """,
                        (tbl,),
                    ).fetchall()
                ]
                col_map = {c.lower(): c for c in cols}

                id_col = next(
                    (col_map[k] for k in ("draw_id", "draw_no", "draw_number", "round_id", "draw", "id") if k in col_map),
                    None,
                )
                balls_col = next(
                    (col_map[k] for k in ("balls_json", "balls", "numbers", "winning_numbers", "ball_list") if k in col_map),
                    None,
                )

                six_cols: Optional[List[str]] = None
                if not balls_col:
                    for prefix in ("ball_", "ball", "b", "n", "num_", "num"):
                        candidate = [col_map.get(f"{prefix}{i}") for i in range(1, 7)]
                        if all(candidate):
                            six_cols = candidate  # type: ignore[assignment]
                            break

                if not id_col or (not balls_col and not six_cols):
                    continue

                tbl_q = _safe_ident(tbl)
                id_q = _safe_ident(id_col)
                if balls_col:
                    select_sql = f"SELECT {id_q} AS did, {_safe_ident(balls_col)} AS balls_val FROM {tbl_q}"
                else:
                    b_exprs = ", ".join(_safe_ident(c) for c in six_cols)  # type: ignore[arg-type]
                    select_sql = f"SELECT {id_q} AS did, {b_exprs} FROM {tbl_q}"

                imported_from_tbl = 0
                with conn.cursor() as read_cur:
                    read_cur.execute(select_sql)
                    while True:
                        chunk = read_cur.fetchmany(2000)
                        if not chunk:
                            break
                        batch_params = []
                        for row in chunk:
                            if balls_col:
                                balls = _parse_balls_value(row["balls_val"])
                            else:
                                balls = [row[c] for c in six_cols]  # type: ignore[index]
                            analyzed = analytics.analyze_draw(row["did"], balls or [])
                            if not analyzed:
                                continue
                            did = analyzed["draw_id"]
                            batch_params.append(
                                (
                                    did,
                                    _extract_draw_num(did),
                                    json.dumps(analyzed["balls"]),
                                    int(analyzed["sum"]),
                                    str(analyzed["hilo"]),
                                    str(analyzed["winning_color"]),
                                    json.dumps(analyzed["color_counts"]),
                                    now_iso,
                                )
                            )
                        if batch_params:
                            with conn.cursor() as write_cur:
                                write_cur.executemany(
                                    """
                                    INSERT INTO lab_draws
                                        (draw_id, draw_num, balls_json, sum_val, hilo, winning_color, color_counts_json, created_at)
                                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                                    ON CONFLICT (draw_id) DO NOTHING
                                    """,
                                    batch_params,
                                )
                            imported_from_tbl += len(batch_params)

                if imported_from_tbl > 0:
                    total_imported += imported_from_tbl
                    sources.append({"table": tbl, "parsed_rows": imported_from_tbl})

            final_cnt = int(conn.execute("SELECT COUNT(*) AS cnt FROM lab_draws").fetchone()["cnt"])
            return {
                "status": "ok",
                "scanned_tables": tables,
                "sources": sources,
                "imported_rows_processed": total_imported,
                "lab_draws_count": final_cnt,
            }

        try:
            self.legacy_sync_info = self._run(_sync)
        except Exception as exc:
            self.legacy_sync_info = {"status": "error", "error": str(exc)[:250]}
        return self.legacy_sync_info

    def _row_to_draw(self, r: Dict[str, Any]) -> Dict[str, Any]:
        balls = json.loads(r["balls_json"])
        cc = json.loads(r["color_counts_json"])
        return {
            "draw_id": r["draw_id"],
            "balls": balls,
            "ball_colors": [analytics.get_ball_color(b) for b in balls],
            "sum": r["sum_val"],
            "hilo": r["hilo"],
            "color_counts": cc,
            "winning_color": r["winning_color"],
        }

    def upsert_draws(self, incoming_analyzed: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not incoming_analyzed:
            return []
        now_iso = datetime.now(timezone.utc).isoformat()

        def _work(conn) -> List[Dict[str, Any]]:
            inserted_draws: List[Dict[str, Any]] = []
            if len(incoming_analyzed) <= 200:
                for item in incoming_analyzed:
                    did = str(item["draw_id"])
                    row = conn.execute(
                        """
                        INSERT INTO lab_draws
                            (draw_id, draw_num, balls_json, sum_val, hilo, winning_color, color_counts_json, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (draw_id) DO NOTHING
                        RETURNING draw_id
                        """,
                        (
                            did,
                            _extract_draw_num(did),
                            json.dumps(item["balls"]),
                            int(item["sum"]),
                            str(item["hilo"]),
                            str(item["winning_color"]),
                            json.dumps(item["color_counts"]),
                            now_iso,
                        ),
                    ).fetchone()
                    if row:
                        inserted_draws.append(item)
            else:
                batch_params = [
                    (
                        str(item["draw_id"]),
                        _extract_draw_num(str(item["draw_id"])),
                        json.dumps(item["balls"]),
                        int(item["sum"]),
                        str(item["hilo"]),
                        str(item["winning_color"]),
                        json.dumps(item["color_counts"]),
                        now_iso,
                    )
                    for item in incoming_analyzed
                ]
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO lab_draws
                            (draw_id, draw_num, balls_json, sum_val, hilo, winning_color, color_counts_json, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (draw_id) DO NOTHING
                        """,
                        batch_params,
                    )
                inserted_draws = list(incoming_analyzed)

            inserted_draws.sort(key=lambda d: (_extract_draw_num(d["draw_id"]), str(d["draw_id"])))
            return inserted_draws

        return self._run(_work)

    def get_draws_chrono(self, limit: int = 50000, since_id: Optional[str] = None) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 50000), 200000))

        def _work(conn) -> List[Dict[str, Any]]:
            if since_id:
                since_num = _extract_draw_num(since_id)
                rows = conn.execute(
                    """
                    SELECT draw_id, balls_json, sum_val, hilo, winning_color, color_counts_json
                    FROM lab_draws
                    WHERE draw_num > %s
                    ORDER BY draw_num ASC, draw_id ASC
                    LIMIT %s
                    """,
                    (since_num, safe_limit),
                ).fetchall()
                return [self._row_to_draw(r) for r in rows]

            rows = conn.execute(
                """
                SELECT draw_id, balls_json, sum_val, hilo, winning_color, color_counts_json
                FROM lab_draws
                ORDER BY draw_num DESC, draw_id DESC
                LIMIT %s
                """,
                (safe_limit,),
            ).fetchall()
            out = [self._row_to_draw(r) for r in rows]
            out.reverse()
            return out

        return self._run(_work)

    def count_draws(self) -> int:
        return self._run(lambda conn: int(conn.execute("SELECT COUNT(*) AS cnt FROM lab_draws").fetchone()["cnt"]))

    def get_controls(self) -> Dict[str, Any]:
        row = self._run(lambda conn: conn.execute("SELECT json_data FROM lab_controls WHERE id = 1").fetchone())
        data = dict(DEFAULT_CONTROLS)
        if row and row["json_data"]:
            try:
                loaded = json.loads(row["json_data"])
                if isinstance(loaded, dict):
                    data.update(loaded)
                    if isinstance(loaded.get("custom_strategy"), dict):
                        merged_cs = dict(DEFAULT_CONTROLS["custom_strategy"])
                        merged_cs.update(loaded["custom_strategy"])
                        data["custom_strategy"] = merged_cs
            except json.JSONDecodeError:
                pass
        return _decorate_controls(data)

    def save_controls(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        current = _merge_controls_patch(self.get_controls(), patch)
        self._run(
            lambda conn: conn.execute(
                "UPDATE lab_controls SET json_data = %s, updated_at = %s WHERE id = 1",
                (json.dumps(current), datetime.now(timezone.utc).isoformat()),
            )
        )
        return self.get_controls()

    def create_ticket(self, ticket_info: Dict[str, Any]) -> Dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        row = self._run(
            lambda conn: conn.execute(
                """
                INSERT INTO lab_tickets
                    (draw_id, strategy_id, market, selection, stake, payout, status, payload_json, created_at)
                VALUES (%s, %s, %s, %s, %s, 0, 'OPEN', %s, %s)
                RETURNING id
                """,
                (
                    str(ticket_info["draw_id"]),
                    str(ticket_info["strategy_id"]),
                    str(ticket_info["market"]),
                    str(ticket_info["selection"]),
                    float(ticket_info["stake"]),
                    json.dumps(ticket_info.get("payload") or {}),
                    now_iso,
                ),
            ).fetchone()
        )
        return {**ticket_info, "id": row["id"], "payout": 0.0, "status": "OPEN", "created_at": now_iso}

    def list_tickets(self, limit: int = 25) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 25), 200))
        rows = self._run(
            lambda conn: conn.execute("SELECT * FROM lab_tickets ORDER BY id DESC LIMIT %s", (safe_limit,)).fetchall()
        )
        return [
            {
                "id": r["id"],
                "draw_id": r["draw_id"],
                "strategy_id": r["strategy_id"],
                "market": r["market"],
                "selection": r["selection"],
                "stake": r["stake"],
                "payout": r["payout"],
                "status": r["status"],
                "payload": json.loads(r["payload_json"] or "{}"),
                "created_at": r["created_at"],
                "settled_at": r["settled_at"],
            }
            for r in rows
        ]

    def settle_matching_open_tickets(self, new_draws: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], float]:
        if not new_draws:
            return [], 0.0
        now_iso = datetime.now(timezone.utc).isoformat()
        draws_by_id = {str(d["draw_id"]): d for d in new_draws}
        latest_draw = new_draws[-1]
        controls = self.get_controls()
        consecutive_losses = int(controls.get("consecutive_losses") or 0)

        def _work(conn) -> Tuple[List[Dict[str, Any]], float, int]:
            settled_summary: List[Dict[str, Any]] = []
            bank_delta = 0.0
            losses_cnt = consecutive_losses
            open_rows = conn.execute("SELECT * FROM lab_tickets WHERE status = 'OPEN' ORDER BY id ASC").fetchall()
            for r in open_rows:
                payload = json.loads(r["payload_json"] or "{}")
                target_draw = draws_by_id.get(str(r["draw_id"]))
                if target_draw is None and payload.get("test"):
                    target_draw = latest_draw
                if target_draw is None:
                    continue

                t_dict = {
                    "id": r["id"],
                    "draw_id": target_draw["draw_id"],
                    "strategy_id": r["strategy_id"],
                    "market": r["market"],
                    "selection": r["selection"],
                    "stake": float(r["stake"]),
                    "payload": payload,
                }
                status, payout = analytics.settle_ticket_against_draw(t_dict, target_draw)
                net = payout - float(r["stake"])
                bank_delta += net
                losses_cnt = 0 if status == "WON" else (losses_cnt + 1)

                conn.execute(
                    "UPDATE lab_tickets SET status = %s, payout = %s, settled_at = %s WHERE id = %s",
                    (status, payout, now_iso, r["id"]),
                )
                settled_summary.append({**t_dict, "status": status, "payout": payout, "net": net})
            return settled_summary, bank_delta, losses_cnt

        settled_summary, bank_delta, consecutive_losses = self._run(_work)
        if settled_summary:
            new_bank = max(0.0, float(controls.get("current_bankroll") or 0.0) + bank_delta)
            new_peak = max(float(controls.get("peak_bankroll") or new_bank), new_bank)
            patch: Dict[str, Any] = {
                "current_bankroll": round(new_bank, 2),
                "peak_bankroll": round(new_peak, 2),
                "consecutive_losses": consecutive_losses,
            }
            if controls.get("drawdown_enabled"):
                ref = new_peak if controls.get("drawdown_from_peak") else float(controls.get("start_bankroll") or new_bank)
                floor = ref * (1.0 - float(controls.get("stop_loss_pct") or 0.285))
                if new_bank <= floor:
                    patch["session_locked"] = True
                    patch["lock_reason"] = f"Drawdown limit hit (₦{new_bank:,.0f} <= ₦{floor:,.0f})"
            elif controls.get("loss_streak_enabled") and consecutive_losses >= int(controls.get("max_consecutive_losses") or 5):
                patch["session_locked"] = True
                patch["lock_reason"] = f"Max consecutive losses ({consecutive_losses}) reached"
            self.save_controls(patch)

        return settled_summary, bank_delta


DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://") or DATABASE_URL.startswith("postgresql://"):
    store: Any = PostgresStore(DATABASE_URL)
else:
    store = SQLiteStore(DB_PATH)


def parse_draws_from_text(raw_text: str) -> List[Dict[str, Any]]:
    trimmed = (raw_text or "").strip()
    if not trimmed:
        return []
    parsed: List[Dict[str, Any]] = []

    if trimmed.startswith("[") or trimmed.startswith("{"):
        try:
            data = json.loads(trimmed)
            items = data if isinstance(data, list) else (data.get("draws") or data.get("data") or data.get("results") or [])
            if isinstance(items, dict):
                items = [items]
            for item in items:
                if not isinstance(item, dict):
                    continue
                did = item.get("draw_id") or item.get("id") or item.get("draw") or item.get("drawNo")
                balls = _parse_balls_value(item.get("balls") or item.get("numbers") or item.get("winning_numbers"))
                if not balls and all(f"b{i}" in item for i in range(1, 7)):
                    balls = [item[f"b{i}"] for i in range(1, 7)]
                a = analytics.analyze_draw(did, balls or [])
                if a:
                    parsed.append(a)
            if parsed:
                return parsed
        except Exception:
            pass

    reader = csv.reader(io.StringIO(trimmed))
    for row in reader:
        if not row:
            continue
        nums = [int(x) for x in re.findall(r"\d+", " ".join(row))]
        if len(nums) >= 7:
            a = analytics.analyze_draw(nums[0], nums[1:7])
            if a:
                parsed.append(a)
        elif len(nums) == 6:
            a = analytics.analyze_draw(len(parsed) + 1, nums)
            if a:
                parsed.append(a)
    return parsed


def _extract_draws_from_payload(body: str) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add(did: Any, balls_raw: Any) -> None:
        balls = _parse_balls_value(balls_raw)
        a = analytics.analyze_draw(did, balls or [])
        if a and a["draw_id"] not in seen_ids:
            seen_ids.add(a["draw_id"])
            found.append(a)

    trimmed = (body or "").strip()
    if not trimmed:
        return found

    if trimmed.startswith("{") or trimmed.startswith("["):
        try:
            data = json.loads(trimmed)
            items = data if isinstance(data, list) else (data.get("draws") or data.get("data") or data.get("results") or data.get("history") or [data])
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        did = item.get("draw_id") or item.get("id") or item.get("draw") or item.get("drawNo")
                        balls = item.get("balls") or item.get("numbers") or item.get("winning_numbers")
                        _add(did, balls)
            if found:
                return found
        except Exception:
            pass

    for line in trimmed.splitlines():
        if line.startswith("data:"):
            chunk = line[5:].strip()
            if chunk.startswith("{") or chunk.startswith("["):
                try:
                    data = json.loads(chunk)
                    items = data if isinstance(data, list) else [data]
                    for item in items:
                        if isinstance(item, dict):
                            did = item.get("draw_id") or item.get("id") or item.get("draw") or item.get("drawNo")
                            balls = item.get("balls") or item.get("numbers") or item.get("winning_numbers")
                            _add(did, balls)
                except Exception:
                    pass
    if found:
        return found

    explicit_pattern = re.compile(
        r"(?:#|draw\s*#?|no\.?\s*)(\d{4,10})(?:<[^>]+>|[^\d\r\n]){1,140}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,40}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,40}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,40}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,40}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,40}"
        r"(\d{1,2})",
        flags=re.I,
    )
    for m in explicit_pattern.finditer(trimmed):
        _add(m.group(1), [int(m.group(i)) for i in range(2, 8)])

    return found


def fetch_remote_draws() -> List[Dict[str, Any]]:
    url = os.environ.get("KUROSOFT_URL", "").strip()
    now_iso = datetime.now(timezone.utc).isoformat()
    if not url:
        store.last_fetch_info = {
            "url": None,
            "ok": None,
            "status_code": None,
            "error": "KUROSOFT_URL not set (running in DB/CSV/API import mode)",
            "parsed_count": 0,
            "checked_at": now_iso,
        }
        return []

    allow_insecure = os.environ.get("KUROSOFT_INSECURE_SSL", "0").strip().lower() in ("1", "true", "yes")
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; 49jaStrategyLab/2.1)",
        "Accept": "application/json,text/event-stream,text/html;q=0.9,*/*;q=0.8",
    }

    def _do_request(insecure: bool) -> Tuple[int, str]:
        ctx = ssl.create_default_context()
        if insecure:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            return getattr(resp, "status", 200), resp.read(2_000_000).decode("utf-8", errors="ignore")

    try:
        try:
            status_code, body = _do_request(insecure=False)
        except Exception as exc:
            if allow_insecure and ("SSL" in str(exc) or "CERTIFICATE" in str(exc)):
                status_code, body = _do_request(insecure=True)
            else:
                raise
    except Exception as exc:
        store.last_fetch_info = {
            "url": url,
            "ok": False,
            "status_code": None,
            "error": str(exc)[:200],
            "parsed_count": 0,
            "checked_at": now_iso,
        }
        return []

    found = _extract_draws_from_payload(body)
    store.last_fetch_info = {
        "url": url,
        "ok": True,
        "status_code": status_code,
        "error": None if found else f"No JSON/SSE/draw pattern matched (body_len={len(body)}). SPAs require their JSON API URL, not the HTML homepage.",
        "parsed_count": len(found),
        "checked_at": now_iso,
    }
    return found


def process_new_draws(new_draws: List[Dict[str, Any]]) -> None:
    if new_draws:
        settled, bank_delta = store.settle_matching_open_tickets(new_draws)
        controls = store.get_controls()
        if settled and controls.get("discord_webhook_url"):
            latest = new_draws[-1]
            lines = [f"49ja Draw #{latest['draw_id']} Settled ({latest['balls']}):"]
            for s in settled:
                lines.append(f"- {s['selection']} ({s['status']}): Stake ₦{s['stake']:,.0f}, Payout ₦{s['payout']:,.0f}")
            lines.append(f"Bankroll: ₦{float(controls.get('current_bankroll') or 0):,.0f} ({bank_delta:+,.0f})")
            send_discord_notification(controls["discord_webhook_url"], "\n".join(lines))

    controls = store.get_controls()
    draws_chrono = store.get_draws_chrono(limit=50000)
    if controls.get("auto_trader_enabled") and not controls.get("session_locked") and draws_chrono:
        strat_id = controls.get("active_strategy_id") or "auto_best"
        sig = analytics.evaluate_strategy(strat_id, draws_chrono, controls.get("custom_strategy"))
        if sig.get("status") == "BET":
            ok, stake, reason = analytics.compute_bot_stake(controls, sig)
            if ok and stake >= 50.0:
                next_num = _extract_draw_num(str(draws_chrono[-1]["draw_id"])) + 1
                next_draw_id = str(next_num) if next_num > 1 else "NEXT"
                resolved_id = sig.get("strategy_id") or strat_id

                existing = store.list_tickets(limit=15)
                already_created = any(
                    t["draw_id"] == next_draw_id and t["strategy_id"] == resolved_id and t["selection"] == sig["pick"]
                    for t in existing
                )
                if not already_created:
                    store.create_ticket(
                        {
                            "draw_id": next_draw_id,
                            "strategy_id": resolved_id,
                            "market": sig.get("market") or "",
                            "selection": sig.get("pick") or "",
                            "stake": stake,
                            "payload": {
                                "colour": sig.get("colour"),
                                "balls": sig.get("balls") or [],
                                "reason": reason,
                            },
                        }
                    )
                    if controls.get("discord_webhook_url"):
                        msg = (
                            f"49ja Signal for Draw #{next_draw_id}\n"
                            f"Strategy: {sig.get('strategy_name') or resolved_id}\n"
                            f"Market: {sig.get('market')} | Pick: {sig.get('pick')}\n"
                            f"Stake: ₦{stake:,.0f}"
                        )
                        send_discord_notification(controls["discord_webhook_url"], msg)


def run_tick_cycle() -> None:
    fetched = fetch_remote_draws()
    inserted_draws = store.upsert_draws(fetched)
    if inserted_draws or store.get_controls().get("auto_trader_enabled"):
        process_new_draws(inserted_draws)


def require_admin(
    x_admin_key: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> None:
    expected = os.environ.get("ADMIN_API_KEY", "").strip()
    if not expected:
        return
    token = (x_admin_key or "").strip()
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if token != expected:
        raise HTTPException(status_code=403, detail="Invalid or missing X-Admin-Key")


class ControlsPatch(BaseModel):
    active_strategy_id: Optional[str] = None
    auto_trader_enabled: Optional[bool] = None
    session_locked: Optional[bool] = None
    lock_reason: Optional[str] = None
    start_bankroll: Optional[float] = Field(default=None, ge=0)
    current_bankroll: Optional[float] = Field(default=None, ge=0)
    peak_bankroll: Optional[float] = Field(default=None, ge=0)
    base_unit: Optional[float] = Field(default=None, ge=0)
    staking_mode: Optional[str] = None
    drawdown_enabled: Optional[bool] = None
    drawdown_from_peak: Optional[bool] = None
    stop_loss_pct: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    take_profit_enabled: Optional[bool] = None
    take_profit_pct: Optional[float] = Field(default=None, ge=0.01, le=50.0)
    loss_streak_enabled: Optional[bool] = None
    max_consecutive_losses: Optional[int] = Field(default=None, ge=1, le=50)
    max_stake_enabled: Optional[bool] = None
    max_stake_amt: Optional[float] = Field(default=None, ge=0)
    max_stake_pct: Optional[float] = Field(default=None, ge=0.01, le=1.0)
    discord_webhook_url: Optional[str] = None
    custom_strategy: Optional[Dict[str, Any]] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop_event = asyncio.Event()

    async def _loop() -> None:
        while not stop_event.is_set():
            try:
                await asyncio.to_thread(run_tick_cycle)
            except Exception:
                pass
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=15)
            except asyncio.TimeoutError:
                pass

    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        stop_event.set()
        task.cancel()


app = FastAPI(title="49ja Strategy Lab & Auto Trader", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
async def serve_index() -> Any:
    index_file = BASE_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file, media_type="text/html")
    return HTMLResponse("<h1>49ja Strategy Lab</h1><p>Place index.html next to main.py</p>")


@app.get("/trader", response_class=HTMLResponse)
async def serve_trader() -> Any:
    trader_file = BASE_DIR / "trader.html"
    if trader_file.exists():
        return FileResponse(trader_file, media_type="text/html")
    return HTMLResponse("<h1>49ja Auto Trader</h1><p>Place trader.html next to main.py</p>")


@app.get("/api/health")
async def api_health() -> Dict[str, Any]:
    draws_chrono = store.get_draws_chrono(limit=1)
    latest_id = draws_chrono[-1]["draw_id"] if draws_chrono else None
    return {
        "status": "ok",
        "db_backend": store.backend_name,
        "total_draws": store.count_draws(),
        "latest_draw_id": latest_id,
        "admin_auth_enabled": bool(os.environ.get("ADMIN_API_KEY", "").strip()),
        "legacy_sync": store.legacy_sync_info,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "fetch": store.last_fetch_info,
    }


@app.post("/api/admin/sync-legacy", dependencies=[Depends(require_admin)])
async def api_sync_legacy(force: bool = Query(default=True)) -> Dict[str, Any]:
    if hasattr(store, "sync_legacy_tables"):
        return await asyncio.to_thread(store.sync_legacy_tables, force)
    return {"status": "not_postgres"}


@app.get("/api/strategies")
async def api_strategies() -> Dict[str, Any]:
    return {"strategies": analytics.STRATEGIES}


@app.get("/api/draws")
async def api_draws(
    limit: int = Query(default=5000, ge=1, le=200000),
    since_id: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    draws_chrono = store.get_draws_chrono(limit=limit, since_id=since_id)
    draws_desc = list(reversed(draws_chrono))
    return {"total": len(draws_desc), "draws": draws_desc}


@app.post("/api/draws/import", dependencies=[Depends(require_admin)])
async def api_draws_import(
    request: Request,
    file: Optional[UploadFile] = File(default=None),
) -> Dict[str, Any]:
    analyzed: List[Dict[str, Any]] = []
    if file is not None:
        content = (await file.read()).decode("utf-8", errors="ignore")
        analyzed = parse_draws_from_text(content)
    else:
        try:
            body = await request.json()
            if isinstance(body, dict):
                if isinstance(body.get("draws"), list):
                    for item in body["draws"]:
                        if isinstance(item, dict):
                            balls = _parse_balls_value(item.get("balls") or item.get("numbers"))
                            a = analytics.analyze_draw(item.get("draw_id") or item.get("id"), balls or [])
                            if a:
                                analyzed.append(a)
                if body.get("raw_text"):
                    analyzed.extend(parse_draws_from_text(str(body["raw_text"])))
        except Exception:
            raw_body = (await request.body()).decode("utf-8", errors="ignore")
            analyzed = parse_draws_from_text(raw_body)

    inserted_draws = store.upsert_draws(analyzed)
    if inserted_draws and len(inserted_draws) <= 200:
        await asyncio.to_thread(process_new_draws, inserted_draws)

    latest_inserted_id = inserted_draws[-1]["draw_id"] if inserted_draws else None
    return {
        "parsed": len(analyzed),
        "inserted": len(inserted_draws),
        "total_draws": store.count_draws(),
        "latest_inserted_id": latest_inserted_id,
    }


@app.get("/api/controls")
async def api_get_controls() -> Dict[str, Any]:
    data = store.get_controls()
    if data.get("discord_webhook_url"):
        data["discord_webhook_configured"] = True
        data["discord_webhook_url"] = ""
    else:
        data["discord_webhook_configured"] = False
    return data


@app.post("/api/controls", dependencies=[Depends(require_admin)])
async def api_save_controls(patch: ControlsPatch) -> Dict[str, Any]:
    payload = patch.model_dump(exclude_none=True) if hasattr(patch, "model_dump") else patch.dict(exclude_none=True)
    if payload.get("discord_webhook_url") == "":
        payload.pop("discord_webhook_url", None)
    saved = store.save_controls(payload)
    if saved.get("discord_webhook_url"):
        saved["discord_webhook_configured"] = True
        saved["discord_webhook_url"] = ""
    return saved


@app.get("/api/trader/preview")
async def api_trader_preview() -> Dict[str, Any]:
    controls = store.get_controls()
    draws_chrono = store.get_draws_chrono(limit=50000)
    latest_id = draws_chrono[-1]["draw_id"] if draws_chrono else None
    next_num = _extract_draw_num(str(latest_id)) + 1 if latest_id else 0
    next_draw_id = str(next_num) if next_num > 1 else "NEXT"

    strat_id = controls.get("active_strategy_id") or "auto_best"
    sig = analytics.evaluate_strategy(strat_id, draws_chrono, controls.get("custom_strategy"))

    if sig.get("status") == "BET":
        ok, stake, reason = analytics.compute_bot_stake({**controls, "auto_trader_enabled": True}, sig)
        if not ok:
            stake = 0.0
    else:
        stake = 0.0
        reason = sig.get("near") or "Waiting for signal"

    return {
        "latest_draw_id": latest_id,
        "next_draw_id": next_draw_id,
        "active_strategy_id": strat_id,
        "signal": sig,
        "recommended_stake": stake,
        "reason": reason,
    }


@app.get("/api/trader/tickets")
async def api_trader_tickets(limit: int = Query(default=25, ge=1, le=200)) -> Dict[str, Any]:
    return {"tickets": store.list_tickets(limit=limit)}


@app.post("/api/trader/test-ticket", dependencies=[Depends(require_admin)])
async def api_trader_test_ticket() -> Dict[str, Any]:
    controls = store.get_controls()
    draws_chrono = store.get_draws_chrono(limit=50000)
    latest_id = draws_chrono[-1]["draw_id"] if draws_chrono else "TEST"
    next_num = _extract_draw_num(str(latest_id)) + 1 if latest_id != "TEST" else 0
    next_draw_id = str(next_num) if next_num > 1 else "TEST-1"

    strat_id = controls.get("active_strategy_id") or "auto_best"
    sig = analytics.evaluate_strategy(strat_id, draws_chrono, controls.get("custom_strategy"))
    market = sig.get("market") if sig.get("status") == "BET" else "Rainbow 2+"
    selection = sig.get("pick") if sig.get("status") == "BET" else "Test Signal RB2+ RED"
    stake = max(50.0, float(controls.get("base_unit") or 100.0))

    ticket = store.create_ticket(
        {
            "draw_id": next_draw_id,
            "strategy_id": sig.get("strategy_id") or strat_id,
            "market": market,
            "selection": selection,
            "stake": stake,
            "payload": {"test": True, "colour": sig.get("colour") or "Red", "balls": sig.get("balls") or []},
        }
    )

    sent = False
    if controls.get("discord_webhook_url"):
        sent = send_discord_notification(
            controls["discord_webhook_url"],
            f"[TEST TICKET] Draw #{next_draw_id} | {market} | {selection} | Stake: ₦{stake:,.0f}",
        )

    return {"sent": sent, "ticket": ticket}


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
