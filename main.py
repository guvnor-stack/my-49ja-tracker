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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", str(BASE_DIR)))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = Path(os.environ.get("DB_PATH", str(DATA_DIR / "49ja_strategy.db")))

COLS = ["Red", "Green", "Blue"]

STRATEGIES: List[Dict[str, Any]] = [
    {"id": "dragon_cold_colour_15", "num": 1, "name": "Dragon Cold 15 (1.5x-175x)", "category": "Dragon 15", "market": "Dragon 15", "odds": 1.5, "rec_pct": 0.5, "min_draws": 144},
    {"id": "dragon_4d_flash_15", "num": 2, "name": "Dragon 4d Flash (1.5x-175x)", "category": "Dragon 15", "market": "Dragon 15", "odds": 1.5, "rec_pct": 0.5, "min_draws": 89},
    {"id": "dragon_6d_surge_15", "num": 3, "name": "Dragon 7d Surge (1.5x-175x)", "category": "Dragon 15", "market": "Dragon 15", "odds": 1.5, "rec_pct": 0.35, "min_draws": 144},
    {"id": "dragon_12d_cycle_15", "num": 4, "name": "Dragon 9d Cycle (1.5x-175x)", "category": "Dragon 15", "market": "Dragon 15", "odds": 1.5, "rec_pct": 0.35, "min_draws": 144},
    {"id": "dragon_cold_shield_15", "num": 5, "name": "Dragon Shield 15 (1.5x-175x)", "category": "Dragon 15", "market": "Dragon 15", "odds": 1.5, "rec_pct": 0.5, "min_draws": 55},
    {"id": "dragon_quantum_vault_15", "num": 6, "name": "Dragon Quantum 15 (1.5x-175x)", "category": "Dragon 15", "market": "Dragon 15", "odds": 1.5, "rec_pct": 0.35, "min_draws": 89},
    {"id": "dragon_turbo_apex_15", "num": 7, "name": "Dragon Turbo Apex (1.5x-175x)", "category": "Dragon 15", "market": "Dragon 15", "odds": 1.5, "rec_pct": 0.35, "min_draws": 144},
    {"id": "wincol_cold_snap", "num": 8, "name": "Win Colour Snap (3.80x)", "category": "Total Colour", "market": "Total Colour Win", "odds": 3.8, "rec_pct": 1.0, "min_draws": 18},
    {"id": "rb0_hot_exhaust", "num": 9, "name": "Rainbow 0 Cold (12.00x)", "category": "Rainbow 0", "market": "Rainbow 0", "odds": 12.0, "rec_pct": 0.3, "min_draws": 12},
    {"id": "rb2_vault_sniper", "num": 10, "name": "RB2 Precision Vault (1.50x)", "category": "Rainbow 2+", "market": "Rainbow 2+", "odds": 1.5, "rec_pct": 2.0, "min_draws": 24},
    {"id": "rb2_daily_bank_pro", "num": 11, "name": "RB2 Daily Bank Pro (1.50x)", "category": "Rainbow 2+", "market": "Rainbow 2+", "odds": 1.5, "rec_pct": 2.0, "min_draws": 18},
    {"id": "rb4_hot_surge", "num": 12, "name": "RB4 Hot Surge (12.00x)", "category": "Rainbow 4+", "market": "Rainbow 4+", "odds": 12.0, "rec_pct": 0.3, "min_draws": 15},
    {"id": "betzero3_sum_fade", "num": 13, "name": "Bet Zero 3 Trio (1.45x)", "category": "Bet Zero 3", "market": "Bet Zero 3", "odds": 1.45, "rec_pct": 3.5, "min_draws": 89},
    {"id": "betzero2_dual_exhaust", "num": 14, "name": "Bet Zero 2 Vault (1.25x)", "category": "Bet Zero 2", "market": "Bet Zero 2", "odds": 1.25, "rec_pct": 5.0, "min_draws": 89},
    {"id": "betzero2_hotcol_exhaust", "num": 15, "name": "BZ2 Hot-Col Vault (1.25x)", "category": "Bet Zero 2", "market": "Bet Zero 2", "odds": 1.25, "rec_pct": 5.0, "min_draws": 55},
    {"id": "betzero4_quad_exhaust", "num": 16, "name": "Bet Zero 4 Quad (1.65x)", "category": "Bet Zero 4", "market": "Bet Zero 4", "odds": 1.65, "rec_pct": 3.5, "min_draws": 55},
    {"id": "betzero3_daytime_banker", "num": 17, "name": "BZ3 Daytime Bank (1.45x)", "category": "Bet Zero 3", "market": "Bet Zero 3", "odds": 1.45, "rec_pct": 4.0, "min_draws": 89},
    {"id": "betzero2_ultra_exhaust", "num": 18, "name": "BZ2 Ultra 90% (1.25x)", "category": "Bet Zero 2", "market": "Bet Zero 2", "odds": 1.25, "rec_pct": 12.0, "min_draws": 89},
]

STRATEGY_MAP: Dict[str, Dict[str, Any]] = {s["id"]: s for s in STRATEGIES}

DRAGON_PARAMS: Dict[str, Tuple[int, int, int, int, int, int, int, int]] = {
    "dragon_cold_colour_15": (8, 10, 24, 39, 5, 6, 1, 144),
    "dragon_4d_flash_15": (4, 4, 18, 29, 0, 6, 1, 89),
    "dragon_6d_surge_15": (7, 8, 21, 32, 4, 2, 1, 144),
    "dragon_12d_cycle_15": (9, 13, 21, 32, 3, 6, 1, 144),
    "dragon_cold_shield_15": (7, 8, 27, 44, 5, 6, 1, 55),
    "dragon_quantum_vault_15": (6, 7, 18, 27, 4, 3, 1, 89),
    "dragon_turbo_apex_15": (6, 6, 27, 44, 5, 2, 1, 144),
}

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
    "max_stake_enabled": True,
    "max_stake_amt": 2500.0,
    "discord_webhook_url": os.environ.get("DISCORD_WEBHOOK_URL", ""),
    "custom_strategy": {
        "market": "Rainbow 2+",
        "window_short": 6,
        "max_short": 8,
        "min_gap": 3,
    },
}


def get_ball_color(ball: int) -> str:
    if ball == 49:
        return "Special49"
    rem = ball % 3
    if rem == 1:
        return "Red"
    if rem == 2:
        return "Blue"
    return "Green"


def analyze_draw(draw_id: Any, balls: List[int]) -> Optional[Dict[str, Any]]:
    if not isinstance(balls, list) or len(balls) != 6:
        return None
    try:
        clean = [int(b) for b in balls]
    except (ValueError, TypeError):
        return None
    if any(b < 1 or b > 49 for b in clean):
        return None
    total_sum = sum(clean)
    if total_sum <= 148:
        hilo = "Lo"
    elif total_sum <= 151:
        hilo = "Mid"
    else:
        hilo = "Hi"

    colors = [get_ball_color(b) for b in clean]
    counts = {
        "Red": sum(1 for c in colors if c == "Red"),
        "Blue": sum(1 for c in colors if c == "Blue"),
        "Green": sum(1 for c in colors if c == "Green"),
        "Special49": sum(1 for c in colors if c == "Special49"),
    }
    main_cols = ["Red", "Blue", "Green"]
    max_c = max(counts[c] for c in main_cols)
    top_cols = [c for c in main_cols if counts[c] == max_c]
    winning_color = top_cols[0] if len(top_cols) == 1 else "Draw"

    return {
        "draw_id": str(draw_id),
        "balls": clean,
        "ball_colors": colors,
        "sum": total_sum,
        "hilo": hilo,
        "color_counts": counts,
        "winning_color": winning_color,
    }


def snap_nearest(x: float) -> float:
    if x < 62.5:
        return 50.0
    if x < 87.5:
        return 75.0
    if x < 125.0:
        return 100.0
    return max(100.0, round(x / 50.0) * 50.0)


def snap_floor(x: float) -> float:
    if x < 50.0:
        return 0.0
    if x < 75.0:
        return 50.0
    if x < 100.0:
        return 75.0
    return float(int(x // 50.0) * 50)


def dragon_payout_multiplier(hits: int) -> float:
    if hits >= 6:
        return 175.0
    if hits == 5:
        return 50.0
    if hits == 4:
        return 4.0
    if hits == 3:
        return 1.5
    return 0.0


def col_count(draw: Dict[str, Any], col: str) -> int:
    return int((draw.get("color_counts") or {}).get(col, 0))


def sum_col_win(draws: List[Dict[str, Any]], end: int, w: int, col: str) -> int:
    start = max(0, end - w)
    return sum(col_count(draws[i], col) for i in range(start, end))


def streak_tail(draws: List[Dict[str, Any]], end: int, pred) -> int:
    k = 0
    for i in range(end - 1, -1, -1):
        if pred(draws[i]):
            k += 1
        else:
            break
    return k


def ball_streak(draws: List[Dict[str, Any]], end: int, ball: int) -> int:
    k = 0
    for i in range(end - 1, -1, -1):
        if ball in draws[i]["balls"]:
            k += 1
        else:
            break
    return k


def ball_hits(draws: List[Dict[str, Any]], end: int, w: int, ball: int) -> int:
    start = max(0, end - w)
    return sum(1 for i in range(start, end) if ball in draws[i]["balls"])


def col_gap(draws: List[Dict[str, Any]], end: int, w: int, col: str) -> int:
    t = sum_col_win(draws, end, w, col)
    rivals = [sum_col_win(draws, end, w, o) for o in COLS if o != col]
    return min(rivals) - t


def dragon_15_pick(draws: List[Dict[str, Any]], end: int, col: str, drop_win: int, long_win: int) -> List[int]:
    rem = 1 if col == "Red" else (2 if col == "Blue" else 0)
    pool = [n for n in range(1, 49) if n % 3 == rem]
    c_drop = {b: ball_hits(draws, end, drop_win, b) for b in pool}
    c_long = {b: ball_hits(draws, end, long_win, b) for b in pool}
    ranked = sorted(pool, key=lambda b: (-c_drop[b], -c_long[b], -b))
    drop_ball = ranked[0]
    return sorted(b for b in pool if b != drop_ball)


def eval_dragon(
    draws: List[Dict[str, Any]],
    end: int,
    w_short: int,
    max_short: int,
    w_long: int,
    max_long: int,
    min_gap: int,
    min_miss3: int,
    max_prev: int,
    drop_win: int,
) -> Dict[str, Any]:
    warmup = max(w_long, drop_win)
    if end < warmup:
        return {"status": "WAIT", "near": f"Warmup {end}/{warmup} draws"}
    last = draws[end - 1]
    quals = []
    near = []
    for idx, c in enumerate(COLS):
        s_short = sum_col_win(draws, end, w_short, c)
        s_long = sum_col_win(draws, end, w_long, c)
        gap = col_gap(draws, end, w_short, c)
        miss3 = streak_tail(draws, end, lambda d, col=c: col_count(d, col) < 3)
        prev = col_count(last, c)
        if s_short <= max_short and s_long <= max_long and gap >= min_gap and miss3 >= min_miss3 and prev <= max_prev:
            quals.append((s_short, s_long, -miss3, prev, idx, c))
        elif s_short <= max_short + 2 and s_long <= max_long + 3 and miss3 >= max(1, min_miss3 - 1):
            near.append(f"{c} ({w_short}d={s_short}/{max_short}, {w_long}d={s_long}/{max_long}, gap={gap}/{min_gap}, m3={miss3}/{min_miss3})")
    if not quals:
        return {"status": "WAIT", "near": near[0] if near else "Scanning colour windows..."}
    quals.sort()
    pick_col = quals[0][5]
    balls15 = dragon_15_pick(draws, end, pick_col, drop_win, w_long)
    return {
        "status": "BET",
        "market": "Dragon 15",
        "pick": f"D15 {pick_col.upper()} (15 Balls)",
        "colour": pick_col,
        "balls": balls15,
        "base_odds": 1.5,
    }


def scan_bz_balls(
    draws: List[Dict[str, Any]],
    end: int,
    min_st: int = 1,
    h12_min: Optional[int] = None,
    h24_min: Optional[int] = None,
    h24_max: Optional[int] = None,
    h55_min: Optional[int] = None,
    h89_min: Optional[int] = None,
    allowed_balls: Optional[List[int]] = None,
    sort_mode: str = "streak_first",
) -> List[Dict[str, int]]:
    pool = allowed_balls if allowed_balls is not None else list(range(1, 50))
    quals: List[Dict[str, int]] = []
    for b in pool:
        st = ball_streak(draws, end, b)
        if st < min_st:
            continue
        h12 = ball_hits(draws, end, 12, b) if h12_min is not None else 0
        if h12_min is not None and h12 < h12_min:
            continue
        h24 = ball_hits(draws, end, 24, b) if (h24_min is not None or h24_max is not None) else 0
        if h24_min is not None and h24 < h24_min:
            continue
        if h24_max is not None and h24 > h24_max:
            continue
        h55 = ball_hits(draws, end, 55, b) if h55_min is not None else 0
        if h55_min is not None and h55 < h55_min:
            continue
        h89 = ball_hits(draws, end, 89, b) if h89_min is not None else 0
        if h89_min is not None and h89 < h89_min:
            continue
        quals.append({"ball": b, "st": st, "h12": h12, "h24": h24, "h55": h55, "h89": h89})

    if sort_mode == "h12_first":
        quals.sort(key=lambda x: (-x["h12"], -x["st"], x["ball"]))
    else:
        quals.sort(key=lambda x: (-x["st"], -x["h24"], x["ball"]))
    return quals


def evaluate_strategy(strategy_id: str, draws_chrono: List[Dict[str, Any]], custom_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    end = len(draws_chrono)
    if end == 0:
        return {"status": "WAIT", "near": "No draws loaded yet."}

    if strategy_id == "custom" and custom_cfg:
        market = custom_cfg.get("market", "Rainbow 2+")
        w_short = max(2, int(custom_cfg.get("window_short", 6) or 6))
        max_short = int(custom_cfg.get("max_short", 8))
        min_gap = int(custom_cfg.get("min_gap", 3))
        if end < w_short:
            return {"status": "WAIT", "near": f"Need {w_short} draws"}
        quals = []
        for idx, c in enumerate(COLS):
            s_short = sum_col_win(draws_chrono, end, w_short, c)
            gap = col_gap(draws_chrono, end, w_short, c)
            if s_short <= max_short and gap >= min_gap:
                quals.append((s_short, -gap, idx, c))
        if not quals:
            return {"status": "WAIT", "near": f"Custom waiting ({w_short}d<={max_short}, gap>={min_gap})"}
        quals.sort()
        col = quals[0][3]
        if market == "Total Colour Win":
            return {"status": "BET", "strategy_id": "custom", "strategy_name": "Custom Strategy", "market": market, "pick": f"WinCol {col.upper()}", "colour": col, "base_odds": 3.8}
        if market == "Rainbow 0":
            return {"status": "BET", "strategy_id": "custom", "strategy_name": "Custom Strategy", "market": market, "pick": f"RB0 {col.upper()}", "colour": col, "base_odds": 12.0}
        return {"status": "BET", "strategy_id": "custom", "strategy_name": "Custom Strategy", "market": "Rainbow 2+", "pick": f"RB2+ {col.upper()}", "colour": col, "base_odds": 1.5}

    if strategy_id == "auto_best":
        notes = []
        for s in STRATEGIES:
            res = evaluate_strategy(s["id"], draws_chrono)
            if res.get("status") == "BET":
                return res
            if res.get("near"):
                notes.append(f"{s['name'].split(' (')[0]}: {res['near']}")
        return {"status": "WAIT", "near": notes[0] if notes else "All 18 strategies scanning..."}

    meta = STRATEGY_MAP.get(strategy_id)
    if not meta:
        return {"status": "WAIT", "near": f"Unknown strategy {strategy_id}"}
    if end < int(meta["min_draws"]):
        return {"status": "WAIT", "near": f"Warmup {end}/{meta['min_draws']} draws"}

    last = draws_chrono[end - 1]

    if strategy_id in DRAGON_PARAMS:
        res = eval_dragon(draws_chrono, end, *DRAGON_PARAMS[strategy_id])
        if res.get("status") == "BET":
            res["strategy_id"] = strategy_id
            res["strategy_name"] = meta["name"]
        return res

    if strategy_id == "wincol_cold_snap":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s5 = sum_col_win(draws_chrono, end, 5, c)
            s18 = sum_col_win(draws_chrono, end, 18, c)
            gap5 = col_gap(draws_chrono, end, 5, c)
            miss_win = streak_tail(draws_chrono, end, lambda d, col=c: d.get("winning_color") != col)
            prev = col_count(last, c)
            if s5 <= 5 and s18 <= 30 and gap5 >= 3 and miss_win >= 10 and prev <= 1:
                quals.append((s5, s18, -miss_win, prev, idx, c))
            elif s5 <= 7 and miss_win >= 7:
                near.append(f"{c} (5d={s5}/5, missWin={miss_win}/10)")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for cold winning colour"}
        quals.sort()
        col = quals[0][5]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Total Colour Win", "pick": f"WinCol {col.upper()}", "colour": col, "base_odds": 3.8}

    if strategy_id == "rb0_hot_exhaust":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s6 = sum_col_win(draws_chrono, end, 6, c)
            s12 = sum_col_win(draws_chrono, end, 12, c)
            gap6 = col_gap(draws_chrono, end, 6, c)
            miss0 = streak_tail(draws_chrono, end, lambda d, col=c: col_count(d, col) > 0)
            prev = col_count(last, c)
            if s6 <= 9 and s12 <= 15 and gap6 >= 2 and miss0 >= 4 and prev <= 2:
                quals.append((s6, s12, -miss0, idx, c))
            elif s6 <= 10 and miss0 >= 3:
                near.append(f"{c} (6d={s6}/9, 12d={s12}/15, miss0={miss0}/4)")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for RB0 cold drop"}
        quals.sort()
        col = quals[0][4]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Rainbow 0", "pick": f"RB0 {col.upper()}", "colour": col, "base_odds": 12.0}

    if strategy_id == "rb2_vault_sniper":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s6 = sum_col_win(draws_chrono, end, 6, c)
            s24 = sum_col_win(draws_chrono, end, 24, c)
            gap6 = col_gap(draws_chrono, end, 6, c)
            miss2 = streak_tail(draws_chrono, end, lambda d, col=c: col_count(d, col) < 2)
            prev = col_count(last, c)
            if s6 <= 8 and s24 <= 34 and gap6 >= 4 and miss2 >= 1 and prev <= 1:
                quals.append((s6, s24, -miss2, idx, c))
            elif s6 <= 9 and s24 <= 36:
                near.append(f"{c} (6d={s6}/8, 24d={s24}/34, gap={gap6}/4)")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for RB2+ bounce"}
        quals.sort()
        col = quals[0][4]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Rainbow 2+", "pick": f"RB2+ {col.upper()}", "colour": col, "base_odds": 1.5}

    if strategy_id == "rb2_daily_bank_pro":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s10 = sum_col_win(draws_chrono, end, 10, c)
            s18 = sum_col_win(draws_chrono, end, 18, c)
            gap10 = col_gap(draws_chrono, end, 10, c)
            miss2 = streak_tail(draws_chrono, end, lambda d, col=c: col_count(d, col) < 2)
            prev = col_count(last, c)
            if s10 <= 13 and s18 <= 30 and gap10 >= 4 and miss2 >= 3 and prev == 0:
                quals.append((s10, s18, -miss2, idx, c))
            elif s10 <= 15 and miss2 >= 2:
                near.append(f"{c} (10d={s10}/13, miss2={miss2}/3, prev={prev})")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for RB2 Daily Bank trigger"}
        quals.sort()
        col = quals[0][4]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Rainbow 2+", "pick": f"RB2+ {col.upper()}", "colour": col, "base_odds": 1.5}

    if strategy_id == "rb4_hot_surge":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s15 = sum_col_win(draws_chrono, end, 15, c)
            miss4 = streak_tail(draws_chrono, end, lambda d, col=c: col_count(d, col) < 4)
            prev = col_count(last, c)
            if s15 >= 33 and miss4 >= 18 and prev >= 3:
                quals.append((-s15, -miss4, -prev, idx, c))
            elif s15 >= 30 and prev >= 2:
                near.append(f"{c} (15d={s15}/33, miss4={miss4}/18, prev={prev}/3)")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for RB4+ hot surge"}
        quals.sort()
        col = quals[0][4]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Rainbow 4+", "pick": f"RB4+ {col.upper()}", "colour": col, "base_odds": 12.0}

    if strategy_id == "betzero3_sum_fade":
        quals = scan_bz_balls(draws_chrono, end, min_st=1, h12_min=3, h24_min=4, h24_max=6, h55_min=7, h89_min=12)
        if len(quals) < 3 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/3 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:3]]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Bet Zero 3", "pick": f"BZ3 {picked}", "balls": picked, "base_odds": 1.45}

    if strategy_id == "betzero2_dual_exhaust":
        quals = scan_bz_balls(draws_chrono, end, min_st=1, h12_min=3, h24_min=3, h24_max=6, h55_min=10, sort_mode="h12_first")
        if len(quals) < 2 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/2 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:2]]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Bet Zero 2", "pick": f"BZ2 {picked}", "balls": picked, "base_odds": 1.25}

    if strategy_id == "betzero2_hotcol_exhaust":
        hot_cols = [c for c in COLS if sum_col_win(draws_chrono, end, 15, c) >= 30]
        if not hot_cols:
            return {"status": "WAIT", "near": "No colour at 15d>=30"}
        allowed: List[int] = []
        for c in hot_cols:
            rem = 1 if c == "Red" else (2 if c == "Blue" else 0)
            allowed.extend(n for n in range(1, 49) if n % 3 == rem)
        quals = scan_bz_balls(draws_chrono, end, min_st=2, h24_min=5, h24_max=7, h55_min=10, allowed_balls=allowed)
        if len(quals) < 2:
            return {"status": "WAIT", "near": f"Hot {'/'.join(hot_cols)}: {len(quals)}/2 balls qualified"}
        picked = [x["ball"] for x in quals[:2]]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Bet Zero 2", "pick": f"BZ2 {'/'.join(hot_cols).upper()} {picked}", "balls": picked, "base_odds": 1.25}

    if strategy_id == "betzero4_quad_exhaust":
        quals = scan_bz_balls(draws_chrono, end, min_st=1, h12_min=2, h24_min=4, h24_max=6, h55_min=8)
        if len(quals) < 4 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/4 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:4]]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Bet Zero 4", "pick": f"BZ4 {picked}", "balls": picked, "base_odds": 1.65}

    if strategy_id == "betzero3_daytime_banker":
        quals = scan_bz_balls(draws_chrono, end, min_st=1, h12_min=2, h24_min=3, h24_max=6, h55_min=7)
        if len(quals) < 3 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/3 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:3]]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Bet Zero 3", "pick": f"BZ3 Daytime {picked}", "balls": picked, "base_odds": 1.45}

    if strategy_id == "betzero2_ultra_exhaust":
        quals = scan_bz_balls(draws_chrono, end, min_st=1, h12_min=3, h24_min=3, h24_max=6, h55_min=10, h89_min=14, sort_mode="h12_first")
        if len(quals) < 2 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/2 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:2]]
        return {"status": "BET", "strategy_id": strategy_id, "strategy_name": meta["name"], "market": "Bet Zero 2", "pick": f"BZ2 Ultra {picked}", "balls": picked, "base_odds": 1.25}

    return {"status": "WAIT", "near": "No trigger"}


def settle_ticket_against_draw(ticket: Dict[str, Any], outcome_draw: Dict[str, Any]) -> Tuple[str, float]:
    stake = float(ticket.get("stake") or 0.0)
    market = str(ticket.get("market") or "")
    balls_drawn = set(outcome_draw.get("balls") or [])
    sel = str(ticket.get("selection") or "")
    payload = ticket.get("payload") or {}

    if market == "Dragon 15":
        picked_balls = set(payload.get("balls") or [])
        hits = len(balls_drawn.intersection(picked_balls))
        mult = dragon_payout_multiplier(hits)
        payout = round(stake * mult, 2)
        return ("WON" if payout > 0 else "LOST", payout)

    if market == "Rainbow 2+":
        col = payload.get("colour") or sel.split()[-1].title()
        c_cnt = col_count(outcome_draw, col)
        payout = round(stake * 1.5, 2) if c_cnt >= 2 else 0.0
        return ("WON" if payout > 0 else "LOST", payout)

    if market == "Total Colour Win":
        col = payload.get("colour") or sel.split()[-1].title()
        payout = round(stake * 3.8, 2) if outcome_draw.get("winning_color") == col else 0.0
        return ("WON" if payout > 0 else "LOST", payout)

    if market == "Rainbow 0":
        col = payload.get("colour") or sel.split()[-1].title()
        c_cnt = col_count(outcome_draw, col)
        payout = round(stake * 12.0, 2) if c_cnt == 0 else 0.0
        return ("WON" if payout > 0 else "LOST", payout)

    if market == "Rainbow 4+":
        col = payload.get("colour") or sel.split()[-1].title()
        c_cnt = col_count(outcome_draw, col)
        payout = round(stake * 12.0, 2) if c_cnt >= 4 else 0.0
        return ("WON" if payout > 0 else "LOST", payout)

    if market.startswith("Bet Zero"):
        picked_balls = payload.get("balls")
        if not picked_balls:
            nums = [int(n) for n in re.findall(r"\d+", sel)]
            picked_balls = nums
        odds_map = {"Bet Zero 2": 1.25, "Bet Zero 3": 1.45, "Bet Zero 4": 1.65}
        mult = odds_map.get(market, 1.25)
        won = all(b not in balls_drawn for b in picked_balls)
        payout = round(stake * mult, 2) if won else 0.0
        return ("WON" if won else "LOST", payout)

    return ("LOST", 0.0)


def compute_recommended_stake(controls: Dict[str, Any], strat_id: str) -> Tuple[float, str]:
    if controls.get("session_locked"):
        return 0.0, controls.get("lock_reason") or "Session locked"
    bank = float(controls.get("current_bankroll") or 0.0)
    if bank < 50.0:
        return 0.0, "Bankroll below minimum ₦50 stake"

    if controls.get("drawdown_enabled"):
        ref = float(controls.get("peak_bankroll") or bank) if controls.get("drawdown_from_peak") else float(controls.get("start_bankroll") or bank)
        stop_pct = float(controls.get("stop_loss_pct") or 0.285)
        floor = ref * (1.0 - stop_pct)
        if bank <= floor:
            return 0.0, f"Drawdown floor reached (₦{bank:,.0f} <= ₦{floor:,.0f})"

    meta = STRATEGY_MAP.get(strat_id) or {"rec_pct": 1.0, "odds": 1.5}
    base_unit = snap_nearest(max(50.0, float(controls.get("base_unit") or 100.0)))
    mode = controls.get("staking_mode") or "auto"
    rec_pct = float(meta.get("rec_pct") or 1.0)
    is_longshot = float(meta.get("odds") or 1.5) >= 10.0

    if mode == "flat":
        stake = base_unit
    elif mode == "scaled":
        if is_longshot:
            stake = max(50.0, snap_nearest(bank * (min(0.3, rec_pct * 2.5) / 100.0)))
        else:
            stake = max(base_unit, snap_nearest(bank * ((rec_pct * 1.5) / 100.0)))
    else:
        if is_longshot:
            stake = max(50.0, snap_nearest(bank * (min(0.3, rec_pct * 2.5) / 100.0)))
        else:
            stake = max(base_unit, snap_nearest(bank * (rec_pct / 100.0)))

    if controls.get("max_stake_enabled"):
        max_cap = snap_floor(float(controls.get("max_stake_amt") or bank))
        if max_cap > 0:
            stake = min(stake, max_cap)

    stake = min(stake, snap_floor(bank))
    if stake < 50.0:
        return 0.0, "Calculated stake below ₦50"
    return float(stake), "OK"


def send_discord_notification(webhook_url: str, message: str) -> bool:
    url = (webhook_url or "").strip()
    if not url:
        return False
    try:
        payload = json.dumps({"content": message[:1950]}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "49jaStrategyLab/1.0"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


class DatabaseStore:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()
        self.last_fetch_info: Dict[str, Any] = {"ok": None, "parsed_count": 0, "error": None, "checked_at": None}

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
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
                merged = dict(DEFAULT_CONTROLS)
                conn.execute(
                    "INSERT INTO controls (id, json_data, updated_at) VALUES (1, ?, ?)",
                    (json.dumps(merged), datetime.now(timezone.utc).isoformat()),
                )
            conn.commit()

    def upsert_draws(self, incoming_analyzed: List[Dict[str, Any]]) -> Tuple[int, Optional[str]]:
        if not incoming_analyzed:
            return 0, None
        now_iso = datetime.now(timezone.utc).isoformat()
        inserted = 0
        latest_id: Optional[str] = None
        with self._lock, self._connect() as conn:
            for item in incoming_analyzed:
                did = str(item["draw_id"])
                try:
                    dnum = int(re.sub(r"\D+", "", did) or "0")
                except ValueError:
                    dnum = 0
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
                    inserted += 1
                    latest_id = did
            conn.commit()
        return inserted, latest_id

    def get_draws_chrono(self, limit: int = 50000) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 50000), 200000))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT draw_id, balls_json, sum_val, hilo, winning_color, color_counts_json
                FROM draws
                ORDER BY draw_num DESC, rowid DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        out_desc: List[Dict[str, Any]] = []
        for r in rows:
            balls = json.loads(r["balls_json"])
            cc = json.loads(r["color_counts_json"])
            out_desc.append(
                {
                    "draw_id": r["draw_id"],
                    "balls": balls,
                    "ball_colors": [get_ball_color(b) for b in balls],
                    "sum": r["sum_val"],
                    "hilo": r["hilo"],
                    "color_counts": cc,
                    "winning_color": r["winning_color"],
                }
            )
        out_desc.reverse()
        return out_desc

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

        ref = float(data.get("peak_bankroll") or data.get("current_bankroll") or 30000.0) if data.get("drawdown_from_peak") else float(data.get("start_bankroll") or 30000.0)
        stop_pct = float(data.get("stop_loss_pct") or 0.285)
        data["stop_loss_floor"] = round(ref * (1.0 - stop_pct), 2)
        return data

    def save_controls(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        current = self.get_controls()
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

        current.pop("stop_loss_floor", None)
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
            rows = conn.execute(
                "SELECT * FROM tickets ORDER BY id DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
        out = []
        for r in rows:
            out.append(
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
            )
        return out

    def settle_open_tickets_for_draw(self, draw_obj: Dict[str, Any], controls: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], float]:
        now_iso = datetime.now(timezone.utc).isoformat()
        settled_summary: List[Dict[str, Any]] = []
        bank_delta = 0.0
        with self._lock, self._connect() as conn:
            open_rows = conn.execute("SELECT * FROM tickets WHERE status = 'OPEN' ORDER BY id ASC").fetchall()
            for r in open_rows:
                t_dict = {
                    "id": r["id"],
                    "draw_id": r["draw_id"],
                    "strategy_id": r["strategy_id"],
                    "market": r["market"],
                    "selection": r["selection"],
                    "stake": float(r["stake"]),
                    "payload": json.loads(r["payload_json"] or "{}"),
                }
                status, payout = settle_ticket_against_draw(t_dict, draw_obj)
                net = payout - float(r["stake"])
                bank_delta += net
                conn.execute(
                    "UPDATE tickets SET status = ?, payout = ?, settled_at = ? WHERE id = ?",
                    (status, payout, now_iso, r["id"]),
                )
                settled_summary.append({**t_dict, "status": status, "payout": payout, "net": net})
            conn.commit()

        if settled_summary:
            new_bank = max(0.0, float(controls.get("current_bankroll") or 0.0) + bank_delta)
            new_peak = max(float(controls.get("peak_bankroll") or new_bank), new_bank)
            patch: Dict[str, Any] = {"current_bankroll": round(new_bank, 2), "peak_bankroll": round(new_peak, 2)}
            if controls.get("drawdown_enabled"):
                ref = new_peak if controls.get("drawdown_from_peak") else float(controls.get("start_bankroll") or new_bank)
                stop_pct = float(controls.get("stop_loss_pct") or 0.285)
                floor = ref * (1.0 - stop_pct)
                if new_bank <= floor:
                    patch["session_locked"] = True
                    patch["lock_reason"] = f"Drawdown limit hit (₦{new_bank:,.0f} <= ₦{floor:,.0f})"
            self.save_controls(patch)

        return settled_summary, bank_delta


store = DatabaseStore(DB_PATH)


def parse_draws_from_text(raw_text: str) -> List[Dict[str, Any]]:
    trimmed = (raw_text or "").strip()
    if not trimmed:
        return []
    parsed: List[Dict[str, Any]] = []
    if trimmed.startswith("[") or trimmed.startswith("{"):
        try:
            data = json.loads(trimmed)
            items = data if isinstance(data, list) else (data.get("draws") or [])
            for item in items:
                if not isinstance(item, dict):
                    continue
                did = item.get("draw_id") or item.get("id") or item.get("draw")
                balls = item.get("balls") or item.get("numbers")
                a = analyze_draw(did, balls)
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
            a = analyze_draw(nums[0], nums[1:7])
            if a:
                parsed.append(a)
        elif len(nums) == 6:
            a = analyze_draw(len(parsed) + 1, nums)
            if a:
                parsed.append(a)
    return parsed


def _build_fetch_debug_snippet(html_body: str) -> str:
    if not html_body:
        return ""
    lower = html_body.lower()
    idx = lower.find("49ja")
    if idx == -1:
        idx = lower.find("draw")
    if idx == -1:
        idx = 0
    start = max(0, idx - 120)
    end = min(len(html_body), idx + 480)
    clean = re.sub(r"\s+", " ", html_body[start:end]).strip()
    return clean[:360]


def _extract_draws_from_html_or_text(html_body: str) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add(did: Any, balls_raw: Any) -> None:
        a = analyze_draw(did, balls_raw)
        if a and a["draw_id"] not in seen_ids:
            seen_ids.add(a["draw_id"])
            found.append(a)

    trimmed = (html_body or "").strip()
    if trimmed.startswith("{") or trimmed.startswith("["):
        try:
            data = json.loads(trimmed)
            items = data if isinstance(data, list) else (data.get("draws") or data.get("data") or data.get("results") or [])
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

    pattern = re.compile(
        r"(?:#|draw\s*|no\.?\s*)?(\d{4,10})(?:<[^>]+>|[^\d\r\n]){1,220}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,60}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,60}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,60}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,60}"
        r"(\d{1,2})(?:<[^>]+>|[^\d\r\n]){1,60}"
        r"(\d{1,2})",
        flags=re.I,
    )
    for m in pattern.finditer(html_body or ""):
        did = m.group(1)
        balls = [int(m.group(i)) for i in range(2, 8)]
        _add(did, balls)

    return found


def _build_ssl_context(insecure: bool = False) -> ssl.SSLContext:
    if insecure:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    return ssl.create_default_context()


def fetch_kurosoft_draws() -> List[Dict[str, Any]]:
    url = os.environ.get("KUROSOFT_URL", "https://kurosofthub.com/")
    allow_insecure = os.environ.get("KUROSOFT_INSECURE_SSL", "1").strip().lower() in ("1", "true", "yes")
    now_iso = datetime.now(timezone.utc).isoformat()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    }

    def _do_request(target_url: str, ctx: ssl.SSLContext) -> Tuple[int, str]:
        req = urllib.request.Request(target_url, headers=headers)
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            status_code = getattr(resp, "status", 200)
            body = resp.read().decode("utf-8", errors="ignore")
        return status_code, body

    try:
        try:
            status_code, html_body = _do_request(url, _build_ssl_context(insecure=False))
        except Exception as ssl_exc:
            msg = str(ssl_exc)
            if allow_insecure and ("SSL" in msg or "CERTIFICATE" in msg or "Hostname mismatch" in msg):
                status_code, html_body = _do_request(url, _build_ssl_context(insecure=True))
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

    found = _extract_draws_from_html_or_text(html_body)
    store.last_fetch_info = {
        "url": url,
        "ok": True,
        "status_code": status_code,
        "error": None if found else f"No draw pattern matched (body_len={len(html_body)})",
        "sample": None if found else _build_fetch_debug_snippet(html_body),
        "parsed_count": len(found),
        "checked_at": now_iso,
    }
    return found


def run_tick_cycle() -> None:
    fetched = fetch_kurosoft_draws()
    inserted, _ = store.upsert_draws(fetched)
    draws_chrono = store.get_draws_chrono(limit=50000)
    controls = store.get_controls()

    if inserted > 0 and draws_chrono:
        latest_draw = draws_chrono[-1]
        settled, bank_delta = store.settle_open_tickets_for_draw(latest_draw, controls)
        controls = store.get_controls()
        if settled and controls.get("discord_webhook_url"):
            lines = [f"49ja Draw #{latest_draw['draw_id']} Settled ({latest_draw['balls']}):"]
            for s in settled:
                lines.append(f"- {s['selection']} ({s['status']}): Stake ₦{s['stake']:,.0f}, Payout ₦{s['payout']:,.0f}")
            lines.append(f"Bankroll: ₦{float(controls.get('current_bankroll') or 0):,.0f} ({bank_delta:+,.0f})")
            send_discord_notification(controls["discord_webhook_url"], "\n".join(lines))

    controls = store.get_controls()
    if controls.get("auto_trader_enabled") and not controls.get("session_locked") and draws_chrono:
        strat_id = controls.get("active_strategy_id") or "auto_best"
        sig = evaluate_strategy(strat_id, draws_chrono, controls.get("custom_strategy"))
        if sig.get("status") == "BET":
            resolved_id = sig.get("strategy_id") or strat_id
            stake, reason = compute_recommended_stake(controls, resolved_id)
            if stake >= 50.0:
                try:
                    next_num = int(re.sub(r"\D+", "", str(draws_chrono[-1]["draw_id"])) or "0") + 1
                    next_draw_id = str(next_num)
                except ValueError:
                    next_draw_id = "NEXT"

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
    max_stake_enabled: Optional[bool] = None
    max_stake_amt: Optional[float] = Field(default=None, ge=0)
    discord_webhook_url: Optional[str] = None
    custom_strategy: Optional[Dict[str, Any]] = None


app = FastAPI(title="49ja Strategy Lab & Auto Trader")


@app.on_event("startup")
async def on_startup() -> None:
    async def _loop() -> None:
        while True:
            try:
                await asyncio.to_thread(run_tick_cycle)
            except Exception:
                pass
            await asyncio.sleep(15)

    asyncio.create_task(_loop())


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
        "total_draws": store.count_draws(),
        "latest_draw_id": latest_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "fetch": store.last_fetch_info,
    }


@app.get("/api/strategies")
async def api_strategies() -> Dict[str, Any]:
    return {"strategies": STRATEGIES}


@app.get("/api/draws")
async def api_draws(limit: int = Query(default=5000, ge=1, le=200000)) -> Dict[str, Any]:
    draws_chrono = store.get_draws_chrono(limit=limit)
    draws_desc = list(reversed(draws_chrono))
    return {"total": len(draws_desc), "draws": draws_desc}


@app.post("/api/draws/import")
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
                            a = analyze_draw(item.get("draw_id") or item.get("id"), item.get("balls") or item.get("numbers"))
                            if a:
                                analyzed.append(a)
                if body.get("raw_text"):
                    analyzed.extend(parse_draws_from_text(str(body["raw_text"])))
        except Exception:
            raw_body = (await request.body()).decode("utf-8", errors="ignore")
            analyzed = parse_draws_from_text(raw_body)

    inserted, latest_id = store.upsert_draws(analyzed)
    return {
        "parsed": len(analyzed),
        "inserted": inserted,
        "total_draws": store.count_draws(),
        "latest_inserted_id": latest_id,
    }


@app.get("/api/controls")
async def api_get_controls() -> Dict[str, Any]:
    return store.get_controls()


@app.post("/api/controls")
async def api_save_controls(patch: ControlsPatch) -> Dict[str, Any]:
    payload = patch.dict(exclude_none=True)
    return store.save_controls(payload)


@app.get("/api/trader/preview")
async def api_trader_preview() -> Dict[str, Any]:
    controls = store.get_controls()
    draws_chrono = store.get_draws_chrono(limit=50000)
    latest_id = draws_chrono[-1]["draw_id"] if draws_chrono else None
    try:
        next_draw_id = str(int(re.sub(r"\D+", "", str(latest_id))) + 1) if latest_id else "NEXT"
    except ValueError:
        next_draw_id = "NEXT"

    strat_id = controls.get("active_strategy_id") or "auto_best"
    sig = evaluate_strategy(strat_id, draws_chrono, controls.get("custom_strategy"))
    resolved_id = sig.get("strategy_id") or strat_id
    stake, reason = compute_recommended_stake(controls, resolved_id)
    if sig.get("status") != "BET":
        stake = 0.0

    safe_sig = {k: v for k, v in sig.items() if callable(v) is False}
    return {
        "latest_draw_id": latest_id,
        "next_draw_id": next_draw_id,
        "active_strategy_id": strat_id,
        "signal": safe_sig,
        "recommended_stake": stake,
        "reason": reason,
    }


@app.get("/api/trader/tickets")
async def api_trader_tickets(limit: int = Query(default=25, ge=1, le=200)) -> Dict[str, Any]:
    return {"tickets": store.list_tickets(limit=limit)}


@app.post("/api/trader/test-ticket")
async def api_trader_test_ticket() -> Dict[str, Any]:
    controls = store.get_controls()
    draws_chrono = store.get_draws_chrono(limit=50000)
    latest_id = draws_chrono[-1]["draw_id"] if draws_chrono else "TEST"
    try:
        next_draw_id = str(int(re.sub(r"\D+", "", str(latest_id))) + 1) if latest_id != "TEST" else "TEST-1"
    except ValueError:
        next_draw_id = "TEST-1"

    strat_id = controls.get("active_strategy_id") or "auto_best"
    sig = evaluate_strategy(strat_id, draws_chrono, controls.get("custom_strategy"))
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
