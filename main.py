import asyncio
import json
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI, Response
from fastapi.responses import FileResponse
from fpdf import FPDF
from playwright.async_api import async_playwright
from analytics import analyze_draw

DB_PATH = os.getenv("DB_PATH", "49ja_draws.db")


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True) if os.path.dirname(DB_PATH) else None
    conn = sqlite3.connect(DB_PATH)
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


def save_draw(data: dict):
    conn = sqlite3.connect(DB_PATH)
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
    # IMPORTANT: You must replace these 3 lines with the real page & labels (see Step 4!)
    TARGET_URL = "https://example.com/49ja-live-feed"
    DRAW_ID_SELECTOR = ".latest-draw-id"
    BALLS_SELECTOR = ".latest-draw-balls .ball"

    while True:
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.goto(TARGET_URL, wait_until="networkidle", timeout=60000)

                while True:
                    try:
                        draw_id_el = await page.query_selector(DRAW_ID_SELECTOR)
                        ball_els = await page.query_selector_all(BALLS_SELECTOR)

                        if draw_id_el and len(ball_els) == 6:
                            draw_id = (await draw_id_el.inner_text()).strip()
                            balls = [int((await b.inner_text()).strip()) for b in ball_els]
                            save_draw(analyze_draw(draw_id, balls))
                    except Exception as inner_err:
                        print(f"Read error: {inner_err}")

                    await asyncio.sleep(20)
        except Exception as outer_err:
            print(f"Browser error, retrying in 30s: {outer_err}")
            await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(extractor_loop())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/api/draws")
def get_draws(limit: int = 50):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM draws ORDER BY rowid DESC LIMIT ?", (limit,)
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

    for idx, d in enumerate(draws):
        hilo_counts[d["hilo"]] += 1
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
        "hot_numbers": hot,
        "longest_droughts": droughts,
    }


@app.get("/api/export-pdf")
def export_pdf(limit: int = 200):
    draws = get_draws(limit=limit)

    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=12)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 10, f"49ja Extracted Draws Report (Last {len(draws)} Draws)", ln=True)
    pdf.set_font("Helvetica", size=9)
    pdf.cell(0, 6, f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}", ln=True)
    pdf.ln(3)

    col_widths = [32, 68, 18, 22, 46, 36, 28]
    headers = ["Draw ID", "6 Balls", "Sum", "Hi/Lo", "Colours (R/B/G)", "Win Colour", "Even/Odd"]

    pdf.set_fill_color(30, 41, 59)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 9)
    for w, h in zip(col_widths, headers):
        pdf.cell(w, 8, h, border=1, align="C", fill=True)
    pdf.ln()

    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", size=9)

    for idx, d in enumerate(draws):
        if pdf.get_y() > 185:
            pdf.add_page()
            pdf.set_fill_color(30, 41, 59)
            pdf.set_text_color(255, 255, 255)
            pdf.set_font("Helvetica", "B", 9)
            for w, h in zip(col_widths, headers):
                pdf.cell(w, 8, h, border=1, align="C", fill=True)
            pdf.ln()
            pdf.set_text_color(0, 0, 0)
            pdf.set_font("Helvetica", size=9)

        fill = idx % 2 == 1
        if fill:
            pdf.set_fill_color(241, 245, 249)

        balls_str = " - ".join(str(b) for b in d["balls"])
        cc = d["color_counts"]
        colours_str = f"R:{cc['Red']} B:{cc['Blue']} G:{cc['Green']}"
        if cc.get("Special49", 0) > 0:
            colours_str += f" 49:{cc['Special49']}"

        row = [
            str(d["draw_id"]),
            balls_str,
            str(d["total_sum"]),
            d["hilo"],
            colours_str,
            d["winning_color"],
            f"{d['even_count']}E / {d['odd_count']}O",
        ]

        for w, val in zip(col_widths, row):
            pdf.cell(w, 7, val, border=1, align="C", fill=fill)
        pdf.ln()

    pdf_bytes = bytes(pdf.output())
    filename = f"49ja_draws_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
