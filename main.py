import asyncio
import hmac
import json
import os
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.responses import FileResponse
from fpdf import FPDF
import httpx
import psycopg
from pydantic import BaseModel
from analytics import analyze_draw

DB_PATH = os.getenv("DB_PATH", "49ja_draws.db")
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
FEED_URL = "https://kurosofthub.com/api/49ja-draws"

sync_status = {
    "last_sync_utc": None,
    "last_error": None,
    "last_neon_sync_utc": None,
    "neon_error": None,
}


def init_db():
    if os.path.dirname(DB_PATH):
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS draws (
            draw_id TEXT PRIMARY KEY,
            balls TEXT NOT NULL,
            ball_colors TEXT NOT NULL,
            total_sum INTEGER NOT NULL,
            hilo TEXT NOT NULL,
            color_counts TEXT NOT NULL,
            winning_color TEXT NOT NULL,
            even_count INTEGER NOT NULL,
            odd_count INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()


def load_from_neon():
    if not DATABASE_URL:
        return
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS draws (
                    draw_id TEXT PRIMARY KEY,
                    balls TEXT NOT NULL,
                    ball_colors TEXT NOT NULL,
                    total_sum INTEGER NOT NULL,
                    hilo TEXT NOT NULL,
                    color_counts TEXT NOT NULL,
                    winning_color TEXT NOT NULL,
                    even_count INTEGER NOT NULL,
                    odd_count INTEGER NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()
            rows = conn.execute("""
                SELECT draw_id, balls, ball_colors, total_sum, hilo, color_counts, winning_color, even_count, odd_count
                FROM draws
                ORDER BY CAST(draw_id AS INTEGER) DESC
                LIMIT 50000
            """).fetchall()

        if rows:
            local = sqlite3.connect(DB_PATH, timeout=30.0)
            local.executemany("""
                INSERT OR IGNORE INTO draws
                (draw_id, balls, ball_colors, total_sum, hilo, color_counts, winning_color, even_count, odd_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, rows)
            local.commit()
            local.close()

        sync_status["last_neon_sync_utc"] = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
        sync_status["neon_error"] = None
    except Exception as err:
        sync_status["neon_error"] = str(err)
        print(f"Neon load error: {err}")


def push_to_neon(rows: list[dict]) -> bool:
    if not DATABASE_URL or not rows:
        return False
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=15) as conn:
            for data in rows:
                conn.execute("""
                    INSERT INTO draws
                    (draw_id, balls, ball_colors, total_sum, hilo, color_counts, winning_color, even_count, odd_count)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (draw_id) DO NOTHING
                """, (
                    data["draw_id"],
                    json.dumps(data["balls"]),
                    json.dumps(data["ball_colors"]),
                    data["sum"],
                    data["hilo"],
                    json.dumps(data["color_counts"]),
                    data["winning_color"],
                    data["even_count"],
                    data["odd_count"],
                ))
            conn.commit()
        sync_status["last_neon_sync_utc"] = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
        sync_status["neon_error"] = None
        return True
    except Exception as err:
        sync_status["neon_error"] = str(err)
        print(f"Neon push error: {err}")
        return False


def get_latest_draw_id() -> int:
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    row = conn.execute(
        "SELECT MAX(CAST(draw_id AS INTEGER)) FROM draws"
    ).fetchone()
    conn.close()
    return row[0] if row and row[0] is not None else 0


def save_draw_local(data: dict):
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.execute("""
        INSERT OR IGNORE INTO draws
        (draw_id, balls, ball_colors, total_sum, hilo, color_counts, winning_color, even_count, odd_count)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        data["draw_id"],
        json.dumps(data["balls"]),
        json.dumps(data["ball_colors"]),
        data["sum"],
        data["hilo"],
        json.dumps(data["color_counts"]),
        data["winning_color"],
        data["even_count"],
        data["odd_count"],
    ))
    conn.commit()
    conn.close()


async def extractor_loop():
    headers = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
        "Accept": "application/json",
    }
    pending_neon: list[dict] = []
    last_neon_push = 0.0

    while True:
        try:
            since_id = get_latest_draw_id()
            async with httpx.AsyncClient(timeout=20.0, headers=headers) as client:
                resp = await client.get(f"{FEED_URL}?since={since_id}")

            if resp.status_code == 200:
                payload = resp.json()
                draws = payload.get("draws", [])
                if draws:
                    for d in sorted(draws, key=lambda x: int(x["id"])):
                        draw_id = str(d["id"])
                        balls = [int(n) for n in d["numbers"]]
                        if len(balls) == 6:
                            analyzed = analyze_draw(draw_id, balls)
                            save_draw_local(analyzed)
                            pending_neon.append(analyzed)
                sync_status["last_sync_utc"] = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
                sync_status["last_error"] = None
            else:
                sync_status["last_error"] = f"HTTP {resp.status_code}"
        except Exception as err:
            sync_status["last_error"] = str(err)
            print(f"Sync error: {err}")

        if DATABASE_URL and pending_neon and (last_neon_push == 0.0 or (time.monotonic() - last_neon_push) >= 900):
            ok = await asyncio.to_thread(push_to_neon, list(pending_neon))
            if ok:
                pending_neon.clear()
                last_neon_push = time.monotonic()

        await asyncio.sleep(45)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    await asyncio.to_thread(load_from_neon)
    task = asyncio.create_task(extractor_loop())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/api/health")
def health():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    total = conn.execute("SELECT COUNT(*) FROM draws").fetchone()[0]
    conn.close()
    return {
        "status": "ok",
        "total_draws": total,
        "latest_draw_id": get_latest_draw_id(),
        "last_sync_utc": sync_status["last_sync_utc"],
        "last_error": sync_status["last_error"],
        "neon_connected": bool(DATABASE_URL),
        "last_neon_sync_utc": sync_status["last_neon_sync_utc"],
        "neon_error": sync_status["neon_error"],
    }


@app.get("/api/draws")
def get_draws(limit: int = 50):
    limit = min(max(1, limit), 50000)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM draws ORDER BY CAST(draw_id AS INTEGER) DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()

    results = []
    for r in rows:
        item = dict(r)
        item["balls"] = json.loads(item["balls"])
        item["ball_colors"] = json.loads(item["ball_colors"])
        item["color_counts"] = json.loads(item["color_counts"])
        results.append(item)
    return results


@app.get("/api/stats")
def get_stats(window: int = 100):
    draws = get_draws(limit=window)
    freq = {n: 0 for n in range(1, 50)}
    last_seen = {n: None for n in range(1, 50)}
    hilo_counts = {"Hi": 0, "Mid": 0, "Lo": 0}
    win_colors = {"Red": 0, "Blue": 0, "Green": 0, "Draw": 0}

    for idx, d in enumerate(draws):
        hilo_counts[d["hilo"]] += 1
        wc = d["winning_color"]
        if wc in win_colors:
            win_colors[wc] += 1
        for b in d["balls"]:
            freq[b] += 1
            if last_seen[b] is None:
                last_seen[b] = idx

    hot = sorted(freq.items(), key=lambda x: x[1], reverse=True)[:5]
    droughts = sorted(
        [(n, last_seen[n] if last_seen[n] is not None else window) for n in range(1, 50)],
        key=lambda x: x[1],
        reverse=True,
    )[:5]

    return {
        "sample_size": len(draws),
        "hilo_counts": hilo_counts,
        "win_colors": win_colors,
        "hot_numbers": hot,
        "longest_droughts": droughts,
    }


DASHBOARD_PIN = os.getenv("DASHBOARD_PIN", "1234").strip()


def ensure_control_table():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS control_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            active_strategy_id TEXT NOT NULL DEFAULT 'dragon_cold_colour_15',
            staking_mode TEXT NOT NULL DEFAULT 'turbo',
            start_bankroll REAL NOT NULL DEFAULT 30000.0,
            base_unit REAL NOT NULL DEFAULT 100.0,
            stop_loss_pct REAL NOT NULL DEFAULT 0.50,
            take_profit_amt REAL NOT NULL DEFAULT 3000.0,
            session_locked INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.execute("INSERT OR IGNORE INTO control_settings (id) VALUES (1)")
    conn.commit()
    conn.close()


def verify_pin(x_pin: str | None):
    if not x_pin or not hmac.compare_digest(x_pin.strip(), DASHBOARD_PIN):
        raise HTTPException(status_code=401, detail="Wrong PIN")


class ControlUpdate(BaseModel):
    active_strategy_id: str | None = None
    staking_mode: str | None = None
    start_bankroll: float | None = None
    base_unit: float | None = None
    session_locked: bool | None = None


class DrawImportItem(BaseModel):
    draw_id: str
    balls: list[int]


class DrawImportPayload(BaseModel):
    draws: list[DrawImportItem]


@app.post("/api/pin/verify")
def check_pin(x_pin: str | None = Header(default=None)):
    verify_pin(x_pin)
    return {"unlocked": True}


@app.get("/api/controls")
def read_controls():
    ensure_control_table()
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM control_settings WHERE id = 1").fetchone()
    conn.close()
    data = dict(row)
    data["session_locked"] = bool(data["session_locked"])
    data["stop_loss_floor"] = round(data["start_bankroll"] * (1.0 - data["stop_loss_pct"]), 2)
    return data


@app.post("/api/controls")
def save_controls(payload: ControlUpdate, x_pin: str | None = Header(default=None)):
    verify_pin(x_pin)
    ensure_control_table()
    updates = {k: v for k, v in payload.model_dump().items() if v is not None}
    if "session_locked" in updates:
        updates["session_locked"] = int(updates["session_locked"])
    if updates:
        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        conn = sqlite3.connect(DB_PATH, timeout=30.0)
        conn.execute(f"UPDATE control_settings SET {set_clause} WHERE id = 1", list(updates.values()))
        conn.commit()
        conn.close()
    return read_controls()


@app.post("/api/draws/import")
def import_draws(payload: DrawImportPayload, x_pin: str | None = Header(default=None)):
    verify_pin(x_pin)
    init_db()

    imported: list[dict] = []
    errors: list[str] = []

    for item in payload.draws:
        draw_id = str(item.draw_id).strip()
        try:
            balls = [int(b) for b in item.balls]
            if not draw_id or len(balls) != 6 or any(b < 1 or b > 49 for b in balls):
                errors.append(f"Invalid draw {draw_id}: need draw_id and 6 balls from 1 to 49")
                continue
            analyzed = analyze_draw(draw_id, balls)
            save_draw_local(analyzed)
            imported.append(analyzed)
        except Exception as exc:
            errors.append(f"Draw {draw_id}: {exc}")

    neon_pushed = False
    if imported and DATABASE_URL:
        neon_pushed = push_to_neon(imported)

    return {
        "imported_count": len(imported),
        "neon_pushed": neon_pushed,
        "errors": errors,
    }


@app.get("/api/export-csv")
def export_csv(limit: int = 50000):
    limit = min(max(1, limit), 50000)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    rows = conn.execute(
        """SELECT draw_id, balls, total_sum, hilo, color_counts, winning_color, even_count, odd_count
           FROM draws ORDER BY CAST(draw_id AS INTEGER) DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    conn.close()

    lines = ["Draw ID,Balls,Sum,Hi/Lo,Red,Blue,Green,Ball49,Win Colour,Even,Odd"]
    for draw_id, balls_j, total_sum, hilo, cc_j, win_col, evens, odds in rows:
        balls_str = " - ".join(str(b) for b in json.loads(balls_j))
        cc = json.loads(cc_j)
        lines.append(
            f"{draw_id},{balls_str},{total_sum},{hilo},{cc['Red']},{cc['Blue']},{cc['Green']},{cc.get('Special49', 0)},{win_col},{evens},{odds}"
        )

    csv_bytes = ("\n".join(lines)).encode("utf-8")
    filename = f"49ja_draws_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.csv"
    return Response(
        content=csv_bytes,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(csv_bytes)),
        },
    )


@app.get("/api/export-pdf")
def export_pdf(limit: int = 200):
    limit = min(max(1, limit), 50000)
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    rows = conn.execute(
        """SELECT draw_id, balls, total_sum, hilo, color_counts, winning_color, even_count, odd_count
           FROM draws ORDER BY CAST(draw_id AS INTEGER) DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    conn.close()

    hc = {"Hi": 0, "Mid": 0, "Lo": 0}
    wc = {"Red": 0, "Blue": 0, "Green": 0, "Draw": 0}
    freq = {n: 0 for n in range(1, 50)}

    parsed = []
    for draw_id, balls_j, total_sum, hilo, cc_j, win_col, evens, odds in rows:
        balls = json.loads(balls_j)
        cc = json.loads(cc_j)
        if hilo in hc:
            hc[hilo] += 1
        if win_col in wc:
            wc[win_col] += 1
        for b in balls:
            freq[b] = freq.get(b, 0) + 1
        parsed.append((draw_id, balls, total_sum, hilo, cc, win_col, evens, odds))
    del rows

    hot = sorted(freq.items(), key=lambda x: x[1], reverse=True)[:5]
    hot_txt = ", ".join(f"#{n}({c}x)" for n, c in hot)

    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 9, f"49ja Extracted Draws Report ({len(parsed)} Draws)", ln=True)
    pdf.set_font("Helvetica", size=9)
    pdf.cell(0, 6, f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}", ln=True)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(
        0,
        6,
        f"Hi/Mid/Lo: {hc['Hi']} / {hc['Mid']} / {hc['Lo']}   |   "
        f"Win Colours -> Red:{wc['Red']}  Blue:{wc['Blue']}  Green:{wc['Green']}  Draw:{wc['Draw']}",
        ln=True,
    )
    pdf.cell(0, 6, f"Hot Numbers: {hot_txt}", ln=True)
    pdf.ln(3)

    col_widths = [26, 56, 16, 18, 40, 28, 24, 38]
    headers = ["Draw ID", "6 Balls", "Sum", "Hi/Lo", "Colours (R/B/G)", "Win Colour", "Even/Odd", "Rainbow"]

    def draw_header():
        pdf.set_fill_color(30, 41, 59)
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 9)
        for w, h in zip(col_widths, headers):
            pdf.cell(w, 8, h, border=1, align="C", fill=True)
        pdf.ln()
        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Helvetica", size=9)

    draw_header()

    for idx, (draw_id, balls, total_sum, hilo, cc, win_col, evens, odds) in enumerate(parsed):
        if pdf.get_y() > 185:
            pdf.add_page()
            draw_header()

        fill = idx % 2 == 1
        if fill:
            pdf.set_fill_color(241, 245, 249)

        balls_str = " - ".join(str(b) for b in balls)
        colours_str = f"R:{cc['Red']} B:{cc['Blue']} G:{cc['Green']}"
        if cc.get("Special49", 0) > 0:
            colours_str += f" 49:{cc['Special49']}"

        main_vals = [cc["Red"], cc["Blue"], cc["Green"]]
        rainbow_tags = []
        if 0 in main_vals:
            rainbow_tags.append("Zero")
        if max(main_vals) >= 3:
            rainbow_tags.append(f"{max(main_vals)}+")
        rainbow_str = ", ".join(rainbow_tags) if rainbow_tags else "2+"

        row = [
            str(draw_id),
            balls_str,
            str(total_sum),
            hilo,
            colours_str,
            win_col,
            f"{evens}E / {odds}O",
            rainbow_str,
        ]

        for w, val in zip(col_widths, row):
            pdf.cell(w, 7, val, border=1, align="C", fill=fill)
        pdf.ln()

    del parsed
    pdf_bytes = bytes(pdf.output())
    filename = f"49ja_draws_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(pdf_bytes)),
        },
    )
