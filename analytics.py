import math
from typing import Any

COLS = ("Red", "Green", "Blue")


def get_ball_color(ball: int) -> str:
    if ball == 49:
        return "Special49"  # GOLD (excluded from Red/Blue/Green)
    rem = ball % 3
    if rem == 1:
        return "Red"
    elif rem == 2:
        return "Blue"
    else:
        return "Green"


def analyze_draw(draw_id: str, balls: list[int]) -> dict:
    if len(balls) != 6:
        raise ValueError("A draw must have 6 balls.")

    total_sum = sum(balls)
    if total_sum <= 148:
        hilo = "Lo"
    elif total_sum <= 151:
        hilo = "Mid"
    else:
        hilo = "Hi"

    colors = [get_ball_color(b) for b in balls]
    counts = {
        "Red": colors.count("Red"),
        "Blue": colors.count("Blue"),
        "Green": colors.count("Green"),
        "Special49": colors.count("Special49"),
    }

    main_counts = {k: counts[k] for k in ("Red", "Blue", "Green")}
    max_count = max(main_counts.values())
    top_colors = [c for c, cnt in main_counts.items() if cnt == max_count]
    winning_color = top_colors[0] if len(top_colors) == 1 else "Draw"

    evens = sum(1 for b in balls if b % 2 == 0)
    odds = 6 - evens

    return {
        "draw_id": str(draw_id),
        "balls": balls,
        "ball_colors": colors,
        "sum": total_sum,
        "hilo": hilo,
        "color_counts": counts,
        "winning_color": winning_color,
        "even_count": evens,
        "odd_count": odds,
    }


# Exact Bet9ja Stake Ladder: 50, 75, 100, 150, 200, ... (+50 from 100 upwards)
def snap_nearest(x: float) -> float:
    if x < 62.5:
        return 50.0
    if x < 87.5:
        return 75.0
    if x < 125.0:
        return 100.0
    return float(max(100, round(x / 50.0) * 50))


def snap_ceil(x: float) -> float:
    if x <= 50.0:
        return 50.0
    if x <= 75.0:
        return 75.0
    if x <= 100.0:
        return 100.0
    return float(math.ceil(x / 50.0) * 50)


def snap_floor(x: float) -> float:
    if x < 50.0:
        return 0.0
    if x < 75.0:
        return 50.0
    if x < 100.0:
        return 75.0
    return float(math.floor(x / 50.0) * 50)


def dragon_payout(hits: int) -> float:
    if hits >= 6:
        return 175.0
    if hits == 5:
        return 50.0
    if hits == 4:
        return 4.0
    if hits == 3:
        return 1.5
    return 0.0


def _col_count(draw: dict, col: str) -> int:
    cc = draw.get("color_counts") or {}
    return int(cc.get(col, 0))


def _sum_col_win(draws: list[dict], end: int, w: int, col: str) -> int:
    start = max(0, end - w)
    return sum(_col_count(draws[i], col) for i in range(start, end))


def _streak_tail(draws: list[dict], end: int, pred) -> int:
    k = 0
    for i in range(end - 1, -1, -1):
        if pred(draws[i]):
            k += 1
        else:
            break
    return k


def _ball_streak(draws: list[dict], end: int, ball: int) -> int:
    k = 0
    for i in range(end - 1, -1, -1):
        if ball in draws[i]["balls"]:
            k += 1
        else:
            break
    return k


def _ball_hits(draws: list[dict], end: int, w: int, ball: int) -> int:
    start = max(0, end - w)
    return sum(1 for i in range(start, end) if ball in draws[i]["balls"])


def _dragon15_pick(draws: list[dict], end: int, col: str, drop_win: int, long_win: int) -> list[int]:
    rem = 1 if col == "Red" else (2 if col == "Blue" else 0)
    pool = [n for n in range(1, 49) if n % 3 == rem]
    c_drop = {b: _ball_hits(draws, end, drop_win, b) for b in pool}
    c_long = {b: _ball_hits(draws, end, long_win, b) for b in pool}
    # Highest hit count in drop_win, tie-break highest hit count in long_win, then highest ball number
    ranked = sorted(pool, key=lambda b: (-c_drop[b], -c_long[b], -b))
    drop_ball = ranked[0]
    return sorted(b for b in pool if b != drop_ball)


def _col_gap(draws: list[dict], end: int, w: int, col: str) -> int:
    t = _sum_col_win(draws, end, w, col)
    rivals = [_sum_col_win(draws, end, w, o) for o in COLS if o != col]
    return min(rivals) - t


def _eval_dragon(
    draws: list[dict],
    end: int,
    w_short: int,
    max_short: int,
    w_long: int,
    max_long: int,
    min_gap: int,
    min_miss3: int,
    max_prev: int,
    drop_win: int,
) -> dict:
    warmup = max(w_long, drop_win)
    if end < warmup:
        return {"status": "WAIT", "near": f"Warmup {end}/{warmup} draws"}
    last = draws[end - 1]
    quals = []
    near = []
    for idx, c in enumerate(COLS):
        s_short = _sum_col_win(draws, end, w_short, c)
        s_long = _sum_col_win(draws, end, w_long, c)
        gap = _col_gap(draws, end, w_short, c)
        miss3 = _streak_tail(draws, end, lambda d, col=c: _col_count(d, col) < 3)
        prev = _col_count(last, c)
        if s_short <= max_short and s_long <= max_long and gap >= min_gap and miss3 >= min_miss3 and prev <= max_prev:
            quals.append((s_short, s_long, -miss3, prev, idx, c))
        elif s_short <= max_short + 2 and s_long <= max_long + 3 and miss3 >= max(1, min_miss3 - 1):
            near.append(
                f"{c} ({w_short}d={s_short}/{max_short}, {w_long}d={s_long}/{max_long}, "
                f"gap={gap}/{min_gap}, m3={miss3}/{min_miss3})"
            )
    if not quals:
        return {"status": "WAIT", "near": near[0] if near else "Scanning colour windows..."}
    quals.sort()
    pick_col = quals[0][5]
    balls15 = _dragon15_pick(draws, end, pick_col, drop_win, w_long)
    return {
        "status": "BET",
        "market": "Dragon 15",
        "pick": f"D15 {pick_col.upper()} (15 Balls)",
        "colour": pick_col,
        "balls": balls15,
        "base_odds": 1.5,
        "check_win": lambda d, bs=balls15: dragon_payout(sum(1 for b in d["balls"] if b in bs)),
    }


def _scan_bz_balls(
    draws: list[dict],
    end: int,
    min_st: int = 1,
    h12_min: int | None = None,
    h24_min: int | None = None,
    h24_max: int | None = None,
    h55_min: int | None = None,
    h89_min: int | None = None,
    allowed_balls: list[int] | None = None,
    sort_mode: str = "st_first",
) -> list[dict]:
    pool = allowed_balls if allowed_balls is not None else list(range(1, 50))
    quals = []
    for b in pool:
        st = _ball_streak(draws, end, b)
        if st < min_st:
            continue
        h12 = _ball_hits(draws, end, 12, b) if h12_min is not None else 0
        if h12_min is not None and h12 < h12_min:
            continue
        h24 = _ball_hits(draws, end, 24, b) if (h24_min is not None or h24_max is not None) else 0
        if h24_min is not None and h24 < h24_min:
            continue
        if h24_max is not None and h24 > h24_max:
            continue
        h55 = _ball_hits(draws, end, 55, b) if h55_min is not None else 0
        if h55_min is not None and h55 < h55_min:
            continue
        h89 = _ball_hits(draws, end, 89, b) if h89_min is not None else 0
        if h89_min is not None and h89 < h89_min:
            continue
        quals.append({"ball": b, "st": st, "h12": h12, "h24": h24, "h55": h55, "h89": h89})
    if sort_mode == "h12_first":
        quals.sort(key=lambda x: (-x["h12"], -x["st"], x["ball"]))
    else:
        quals.sort(key=lambda x: (-x["st"], -x["h24"], x["ball"]))
    return quals


STRATEGIES: list[dict[str, Any]] = [
    {
        "id": "dragon_cold_colour_15",
        "num": 1,
        "name": "#1 Dragon Cold 15 (1.5x-175x)",
        "category": "Dragon 15",
        "market": "Dragon 15",
        "odds": 1.5,
        "max_dd_guard": 28.5,
        "rec_pct": 0.5,
        "min_draws": 144,
        "summary": "8d<=10, 24d<=39, 8d Gap>=5, 3+Miss>=6, Prev<=1, Drop hottest in 144d",
    },
    {
        "id": "dragon_4d_flash_15",
        "num": 2,
        "name": "#2 Dragon 4d Flash (1.5x-175x)",
        "category": "Dragon 15",
        "market": "Dragon 15",
        "odds": 1.5,
        "max_dd_guard": 28.5,
        "rec_pct": 0.5,
        "min_draws": 89,
        "summary": "4d<=4, 18d<=29, Gap>=0, 3+Miss>=6, Prev<=1, Drop hottest in 89d",
    },
    {
        "id": "dragon_6d_surge_15",
        "num": 3,
        "name": "#3 Dragon 7d Surge (1.5x-175x)",
        "category": "Dragon 15",
        "market": "Dragon 15",
        "odds": 1.5,
        "max_dd_guard": 28.5,
        "rec_pct": 0.35,
        "min_draws": 144,
        "summary": "7d<=8, 21d<=32, 7d Gap>=4, 3+Miss>=2, Prev<=1, Drop hottest in 144d",
    },
    {
        "id": "dragon_12d_cycle_15",
        "num": 4,
        "name": "#4 Dragon 9d Cycle (1.5x-175x)",
        "category": "Dragon 15",
        "market": "Dragon 15",
        "odds": 1.5,
        "max_dd_guard": 28.5,
        "rec_pct": 0.35,
        "min_draws": 144,
        "summary": "9d<=13, 21d<=32, 9d Gap>=3, 3+Miss>=6, Prev<=1, Drop hottest in 144d",
    },
    {
        "id": "dragon_cold_shield_15",
        "num": 5,
        "name": "#5 Dragon Shield 15 (1.5x-175x)",
        "category": "Dragon 15",
        "market": "Dragon 15",
        "odds": 1.5,
        "max_dd_guard": 28.5,
        "rec_pct": 0.5,
        "min_draws": 55,
        "summary": "7d<=8, 27d<=44, 7d Gap>=5, 3+Miss>=6, Prev<=1, Drop hottest in 55d",
    },
    {
        "id": "dragon_quantum_vault_15",
        "num": 6,
        "name": "#6 Dragon Quantum 15 (1.5x-175x)",
        "category": "Dragon 15",
        "market": "Dragon 15",
        "odds": 1.5,
        "max_dd_guard": 28.5,
        "rec_pct": 0.35,
        "min_draws": 89,
        "summary": "6d<=7, 18d<=27, 6d Gap>=4, 3+Miss>=3, Prev<=1, Drop hottest in 89d",
    },
    {
        "id": "dragon_turbo_apex_15",
        "num": 7,
        "name": "#7 Dragon Turbo Apex (1.5x-175x)",
        "category": "Dragon 15",
        "market": "Dragon 15",
        "odds": 1.5,
        "max_dd_guard": 28.5,
        "rec_pct": 0.35,
        "min_draws": 144,
        "summary": "6d<=6, 27d<=44, 6d Gap>=5, 3+Miss>=2, Prev<=1, Drop hottest in 144d",
    },
    {
        "id": "wincol_cold_snap",
        "num": 8,
        "name": "#8 Win Colour Snap (3.80x)",
        "category": "Total Colour",
        "market": "Total Colour Win",
        "odds": 3.8,
        "max_dd_guard": 28.5,
        "rec_pct": 1.0,
        "min_draws": 18,
        "summary": "5d<=5, 18d<=30, 5d Gap>=3, WinMiss>=10, Prev<=1",
    },
    {
        "id": "rb0_hot_exhaust",
        "num": 9,
        "name": "#9 Rainbow 0 Cold (12.00x)",
        "category": "Rainbow 0",
        "market": "Rainbow 0",
        "odds": 12.0,
        "max_dd_guard": 28.5,
        "rec_pct": 0.3,
        "min_draws": 12,
        "summary": "6d<=9, 12d<=15, 6d Gap>=2, Miss0>=4, Prev<=2 (Longshot 12x)",
    },
    {
        "id": "rb2_vault_sniper",
        "num": 10,
        "name": "#10 RB2 Precision Vault (1.50x)",
        "category": "Rainbow 2+",
        "market": "Rainbow 2+",
        "odds": 1.5,
        "max_dd_guard": 28.5,
        "rec_pct": 2.0,
        "min_draws": 24,
        "summary": "6d<=8, 24d<=34, 6d Gap>=4, Miss2>=1, Prev<=1",
    },
    {
        "id": "rb2_daily_bank_pro",
        "num": 11,
        "name": "#11 RB2 Daily Bank Pro (1.50x)",
        "category": "Rainbow 2+",
        "market": "Rainbow 2+",
        "odds": 1.5,
        "max_dd_guard": 28.5,
        "rec_pct": 2.0,
        "min_draws": 18,
        "summary": "10d<=13, 18d<=30, 10d Gap>=4, Miss2>=3, Prev==0",
    },
    {
        "id": "rb4_hot_surge",
        "num": 12,
        "name": "#12 RB4 Hot Surge (12.00x)",
        "category": "Rainbow 4+",
        "market": "Rainbow 4+",
        "odds": 12.0,
        "max_dd_guard": 28.5,
        "rec_pct": 0.3,
        "min_draws": 15,
        "summary": "15d>=33, Miss4>=18, Prev>=3 (Hot Momentum Longshot 12x)",
    },
    {
        "id": "betzero3_sum_fade",
        "num": 13,
        "name": "#13 Bet Zero 3 Trio (1.45x)",
        "category": "Bet Zero 3",
        "market": "Bet Zero 3",
        "odds": 1.45,
        "max_dd_guard": 28.5,
        "rec_pct": 3.5,
        "min_draws": 89,
        "summary": "st>=1 (top>=3), 12d>=3, 4<=24d<=6, 55d>=7, 89d>=12 -> Top 3 balls",
    },
    {
        "id": "betzero2_dual_exhaust",
        "num": 14,
        "name": "#14 Bet Zero 2 Vault (1.25x)",
        "category": "Bet Zero 2",
        "market": "Bet Zero 2",
        "odds": 1.25,
        "max_dd_guard": 16.5,
        "rec_pct": 5.0,
        "min_draws": 89,
        "summary": "st>=1 (top>=3), 12d>=3, 3<=24d<=6, 55d>=10 -> Top 2 balls (16.5% DD Guard)",
    },
    {
        "id": "betzero2_hotcol_exhaust",
        "num": 15,
        "name": "#15 BZ2 Hot-Col Vault (1.25x)",
        "category": "Bet Zero 2",
        "market": "Bet Zero 2",
        "odds": 1.25,
        "max_dd_guard": 16.5,
        "rec_pct": 5.0,
        "min_draws": 55,
        "summary": "Hot Col 15d>=30; inside col: st>=2, 5<=24d<=7, 55d>=10 -> Top 2 balls (16.5% DD Guard)",
    },
    {
        "id": "betzero4_quad_exhaust",
        "num": 16,
        "name": "#16 Bet Zero 4 Quad (1.65x)",
        "category": "Bet Zero 4",
        "market": "Bet Zero 4",
        "odds": 1.65,
        "max_dd_guard": 28.5,
        "rec_pct": 3.5,
        "min_draws": 55,
        "summary": "st>=1 (top>=3), 12d>=2, 4<=24d<=6, 55d>=8 -> Top 4 balls",
    },
    {
        "id": "betzero3_daytime_banker",
        "num": 17,
        "name": "#17 BZ3 Daytime Bank (1.45x)",
        "category": "Bet Zero 3",
        "market": "Bet Zero 3",
        "odds": 1.45,
        "max_dd_guard": 28.5,
        "rec_pct": 4.0,
        "min_draws": 89,
        "summary": "st>=1 (top>=3), 12d>=2, 3<=24d<=6, 55d>=7 -> Top 3 balls (Daytime Safe)",
    },
    {
        "id": "betzero2_ultra_exhaust",
        "num": 18,
        "name": "#18 BZ2 Ultra 90% (1.25x)",
        "category": "Bet Zero 2",
        "market": "Bet Zero 2",
        "odds": 1.25,
        "max_dd_guard": 16.5,
        "rec_pct": 12.0,
        "min_draws": 89,
        "summary": "st>=1 (top>=3), 12d>=3, 3<=24d<=6, 55d>=10, 89d>=14 -> Top 2 balls (12% Compounding)",
    },
]

STRATEGY_MAP = {s["id"]: s for s in STRATEGIES}


def evaluate_strategy(strategy_id: str, draws_chrono: list[dict], custom_cfg: dict | None = None) -> dict:
    end = len(draws_chrono)
    if end == 0:
        return {"status": "WAIT", "near": "No draws loaded yet."}

    # Custom user strategy support
    if strategy_id == "custom" and custom_cfg:
        market = custom_cfg.get("market", "Rainbow 2+")
        w_short = max(2, int(custom_cfg.get("window_short", 6)))
        max_short = int(custom_cfg.get("max_short", 8))
        min_gap = int(custom_cfg.get("min_gap", 3))
        if end < w_short:
            return {"status": "WAIT", "near": f"Need {w_short} draws"}
        quals = []
        for idx, c in enumerate(COLS):
            s_short = _sum_col_win(draws_chrono, end, w_short, c)
            gap = _col_gap(draws_chrono, end, w_short, c)
            if s_short <= max_short and gap >= min_gap:
                quals.append((s_short, -gap, idx, c))
        if not quals:
            return {"status": "WAIT", "near": f"Custom rule waiting ({w_short}d<={max_short}, gap>={min_gap})"}
        quals.sort()
        col = quals[0][3]
        if market == "Total Colour Win":
            return {
                "status": "BET",
                "strategy_id": "custom",
                "strategy_name": "Custom Strategy",
                "market": "Total Colour Win",
                "pick": f"WinCol {col.upper()}",
                "colour": col,
                "base_odds": 3.8,
                "check_win": lambda d, c=col: 3.8 if d.get("winning_color") == c else 0.0,
            }
        elif market == "Rainbow 0":
            return {
                "status": "BET",
                "strategy_id": "custom",
                "strategy_name": "Custom Strategy",
                "market": "Rainbow 0",
                "pick": f"RB0 {col.upper()}",
                "colour": col,
                "base_odds": 12.0,
                "check_win": lambda d, c=col: 12.0 if _col_count(d, c) == 0 else 0.0,
            }
        else:
            return {
                "status": "BET",
                "strategy_id": "custom",
                "strategy_name": "Custom Strategy",
                "market": "Rainbow 2+",
                "pick": f"RB2+ {col.upper()}",
                "colour": col,
                "base_odds": 1.5,
                "check_win": lambda d, c=col: 1.5 if _col_count(d, c) >= 2 else 0.0,
            }

    # Auto-scan all 18 strategies in composite priority order
    if strategy_id == "auto_best":
        near_notes = []
        for s in STRATEGIES:
            res = evaluate_strategy(s["id"], draws_chrono)
            if res.get("status") == "BET":
                return res
            if res.get("near"):
                near_notes.append(f"{s['name'].split(' (')[0]}: {res['near']}")
        return {"status": "WAIT", "near": near_notes[0] if near_notes else "All 18 strategies scanning..."}

    meta = STRATEGY_MAP.get(strategy_id)
    if not meta:
        return {"status": "WAIT", "near": f"Unknown strategy {strategy_id}"}
    if end < meta["min_draws"]:
        return {"status": "WAIT", "near": f"Warmup {end}/{meta['min_draws']} draws"}

    last = draws_chrono[end - 1]

    # Group A: 7 Dragon 15 Strategies
    dragon_params = {
        "dragon_cold_colour_15": (8, 10, 24, 39, 5, 6, 1, 144),
        "dragon_4d_flash_15": (4, 4, 18, 29, 0, 6, 1, 89),
        "dragon_6d_surge_15": (7, 8, 21, 32, 4, 2, 1, 144),
        "dragon_12d_cycle_15": (9, 13, 21, 32, 3, 6, 1, 144),
        "dragon_cold_shield_15": (7, 8, 27, 44, 5, 6, 1, 55),
        "dragon_quantum_vault_15": (6, 7, 18, 27, 4, 3, 1, 89),
        "dragon_turbo_apex_15": (6, 6, 27, 44, 5, 2, 1, 144),
    }
    if strategy_id in dragon_params:
        res = _eval_dragon(draws_chrono, end, *dragon_params[strategy_id])
        if res["status"] == "BET":
            res["strategy_id"] = strategy_id
            res["strategy_name"] = meta["name"]
        return res

    # Group B: Colour & Rainbow Strategies (#8-#12)
    if strategy_id == "wincol_cold_snap":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s5 = _sum_col_win(draws_chrono, end, 5, c)
            s18 = _sum_col_win(draws_chrono, end, 18, c)
            gap5 = _col_gap(draws_chrono, end, 5, c)
            miss_win = _streak_tail(draws_chrono, end, lambda d, col=c: d.get("winning_color") != col)
            prev = _col_count(last, c)
            if s5 <= 5 and s18 <= 30 and gap5 >= 3 and miss_win >= 10 and prev <= 1:
                quals.append((s5, s18, -miss_win, prev, idx, c))
            elif s5 <= 7 and miss_win >= 7:
                near.append(f"{c} (5d={s5}/5, missWin={miss_win}/10)")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for cold winning colour"}
        quals.sort()
        col = quals[0][5]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Total Colour Win",
            "pick": f"WinCol {col.upper()}",
            "colour": col,
            "base_odds": 3.8,
            "check_win": lambda d, c=col: 3.8 if d.get("winning_color") == c else 0.0,
        }

    if strategy_id == "rb0_hot_exhaust":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s6 = _sum_col_win(draws_chrono, end, 6, c)
            s12 = _sum_col_win(draws_chrono, end, 12, c)
            gap6 = _col_gap(draws_chrono, end, 6, c)
            miss0 = _streak_tail(draws_chrono, end, lambda d, col=c: _col_count(d, col) > 0)
            prev = _col_count(last, c)
            if s6 <= 9 and s12 <= 15 and gap6 >= 2 and miss0 >= 4 and prev <= 2:
                quals.append((s6, s12, -miss0, idx, c))
            elif s6 <= 10 and miss0 >= 3:
                near.append(f"{c} (6d={s6}/9, 12d={s12}/15, miss0={miss0}/4)")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for RB0 cold drop"}
        quals.sort()
        col = quals[0][4]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Rainbow 0",
            "pick": f"RB0 {col.upper()}",
            "colour": col,
            "base_odds": 12.0,
            "check_win": lambda d, c=col: 12.0 if _col_count(d, c) == 0 else 0.0,
        }

    if strategy_id == "rb2_vault_sniper":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s6 = _sum_col_win(draws_chrono, end, 6, c)
            s24 = _sum_col_win(draws_chrono, end, 24, c)
            gap6 = _col_gap(draws_chrono, end, 6, c)
            miss2 = _streak_tail(draws_chrono, end, lambda d, col=c: _col_count(d, col) < 2)
            prev = _col_count(last, c)
            if s6 <= 8 and s24 <= 34 and gap6 >= 4 and miss2 >= 1 and prev <= 1:
                quals.append((s6, s24, -miss2, idx, c))
            elif s6 <= 9 and s24 <= 36:
                near.append(f"{c} (6d={s6}/8, 24d={s24}/34, gap={gap6}/4)")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for RB2+ bounce"}
        quals.sort()
        col = quals[0][4]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Rainbow 2+",
            "pick": f"RB2+ {col.upper()}",
            "colour": col,
            "base_odds": 1.5,
            "check_win": lambda d, c=col: 1.5 if _col_count(d, c) >= 2 else 0.0,
        }

    if strategy_id == "rb2_daily_bank_pro":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s10 = _sum_col_win(draws_chrono, end, 10, c)
            s18 = _sum_col_win(draws_chrono, end, 18, c)
            gap10 = _col_gap(draws_chrono, end, 10, c)
            miss2 = _streak_tail(draws_chrono, end, lambda d, col=c: _col_count(d, col) < 2)
            prev = _col_count(last, c)
            if s10 <= 13 and s18 <= 30 and gap10 >= 4 and miss2 >= 3 and prev == 0:
                quals.append((s10, s18, -miss2, idx, c))
            elif s10 <= 15 and miss2 >= 2:
                near.append(f"{c} (10d={s10}/13, miss2={miss2}/3, prev={prev})")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for RB2 Daily Bank trigger"}
        quals.sort()
        col = quals[0][4]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Rainbow 2+",
            "pick": f"RB2+ {col.upper()}",
            "colour": col,
            "base_odds": 1.5,
            "check_win": lambda d, c=col: 1.5 if _col_count(d, c) >= 2 else 0.0,
        }

    if strategy_id == "rb4_hot_surge":
        quals, near = [], []
        for idx, c in enumerate(COLS):
            s15 = _sum_col_win(draws_chrono, end, 15, c)
            miss4 = _streak_tail(draws_chrono, end, lambda d, col=c: _col_count(d, col) < 4)
            prev = _col_count(last, c)
            if s15 >= 33 and miss4 >= 18 and prev >= 3:
                quals.append((-s15, -miss4, -prev, idx, c))
            elif s15 >= 30 and prev >= 2:
                near.append(f"{c} (15d={s15}/33, miss4={miss4}/18, prev={prev}/3)")
        if not quals:
            return {"status": "WAIT", "near": near[0] if near else "Waiting for RB4+ hot surge"}
        quals.sort()
        col = quals[0][4]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Rainbow 4+",
            "pick": f"RB4+ {col.upper()}",
            "colour": col,
            "base_odds": 12.0,
            "check_win": lambda d, c=col: 12.0 if _col_count(d, c) >= 4 else 0.0,
        }

    # Group C: Bet Zero Repeat-Exhaustion Strategies (#13-#18)
    if strategy_id == "betzero3_sum_fade":
        quals = _scan_bz_balls(draws_chrono, end, min_st=1, h12_min=3, h24_min=4, h24_max=6, h55_min=7, h89_min=12)
        if len(quals) < 3 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/3 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:3]]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Bet Zero 3",
            "pick": f"BZ3 [{', '.join(map(str, picked))}]",
            "balls": picked,
            "base_odds": 1.45,
            "check_win": lambda d, bs=picked: 1.45 if all(b not in d["balls"] for b in bs) else 0.0,
        }

    if strategy_id == "betzero2_dual_exhaust":
        quals = _scan_bz_balls(draws_chrono, end, min_st=1, h12_min=3, h24_min=3, h24_max=6, h55_min=10, sort_mode="h12_first")
        if len(quals) < 2 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/2 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:2]]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Bet Zero 2",
            "pick": f"BZ2 [{', '.join(map(str, picked))}]",
            "balls": picked,
            "base_odds": 1.25,
            "check_win": lambda d, bs=picked: 1.25 if all(b not in d["balls"] for b in bs) else 0.0,
        }

    if strategy_id == "betzero2_hotcol_exhaust":
        hot_cols = [c for c in COLS if _sum_col_win(draws_chrono, end, 15, c) >= 30]
        if not hot_cols:
            return {"status": "WAIT", "near": "No colour at 15d>=30"}
        allowed = []
        for c in hot_cols:
            rem = 1 if c == "Red" else (2 if c == "Blue" else 0)
            allowed.extend(n for n in range(1, 49) if n % 3 == rem)
        quals = _scan_bz_balls(draws_chrono, end, min_st=2, h24_min=5, h24_max=7, h55_min=10, allowed_balls=allowed)
        if len(quals) < 2:
            return {"status": "WAIT", "near": f"Hot {'/'.join(hot_cols)}: {len(quals)}/2 balls qualified"}
        picked = [x["ball"] for x in quals[:2]]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Bet Zero 2",
            "pick": f"BZ2 {'/'.join(hot_cols).upper()} [{', '.join(map(str, picked))}]",
            "balls": picked,
            "base_odds": 1.25,
            "check_win": lambda d, bs=picked: 1.25 if all(b not in d["balls"] for b in bs) else 0.0,
        }

    if strategy_id == "betzero4_quad_exhaust":
        quals = _scan_bz_balls(draws_chrono, end, min_st=1, h12_min=2, h24_min=4, h24_max=6, h55_min=8)
        if len(quals) < 4 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/4 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:4]]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Bet Zero 4",
            "pick": f"BZ4 [{', '.join(map(str, picked))}]",
            "balls": picked,
            "base_odds": 1.65,
            "check_win": lambda d, bs=picked: 1.65 if all(b not in d["balls"] for b in bs) else 0.0,
        }

    if strategy_id == "betzero3_daytime_banker":
        quals = _scan_bz_balls(draws_chrono, end, min_st=1, h12_min=2, h24_min=3, h24_max=6, h55_min=7)
        if len(quals) < 3 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/3 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:3]]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Bet Zero 3",
            "pick": f"BZ3 Daytime [{', '.join(map(str, picked))}]",
            "balls": picked,
            "base_odds": 1.45,
            "check_win": lambda d, bs=picked: 1.45 if all(b not in d["balls"] for b in bs) else 0.0,
        }

    if strategy_id == "betzero2_ultra_exhaust":
        quals = _scan_bz_balls(draws_chrono, end, min_st=1, h12_min=3, h24_min=3, h24_max=6, h55_min=10, h89_min=14, sort_mode="h12_first")
        if len(quals) < 2 or quals[0]["st"] < 3:
            top_txt = f"#{quals[0]['ball']}({quals[0]['st']}st)" if quals else "0 quals"
            return {"status": "WAIT", "near": f"{len(quals)}/2 balls ({top_txt}, need top st>=3)"}
        picked = [x["ball"] for x in quals[:2]]
        return {
            "status": "BET",
            "strategy_id": strategy_id,
            "strategy_name": meta["name"],
            "market": "Bet Zero 2",
            "pick": f"BZ2 Ultra [{', '.join(map(str, picked))}]",
            "balls": picked,
            "base_odds": 1.25,
            "check_win": lambda d, bs=picked: 1.25 if all(b not in d["balls"] for b in bs) else 0.0,
        }

    return {"status": "WAIT", "near": "No trigger"}


def compute_bot_stake(ctrl: dict, signal: dict) -> tuple[bool, float, str]:
    if not ctrl.get("auto_trader_enabled"):
        return False, 0.0, "Auto Trader is OFF"
    if ctrl.get("session_locked"):
        return False, 0.0, ctrl.get("lock_reason") or "Session locked"

    bank = float(ctrl["current_bankroll"])
    start_bank = float(ctrl["start_bankroll"])
    peak_bank = max(start_bank, float(ctrl.get("peak_bankroll", start_bank)))

    strat_id = signal.get("strategy_id") or ctrl.get("active_strategy_id", "dragon_cold_colour_15")
    meta = STRATEGY_MAP.get(strat_id, {"max_dd_guard": 28.5, "rec_pct": 1.0, "odds": 1.5, "category": "Dragon 15"})

    # User Drawdown Protection OR Strategy-Specific DD Guard (16.5% for BZ2, 28.5% for others)
    if ctrl.get("drawdown_enabled"):
        ref_bank = peak_bank if ctrl.get("drawdown_from_peak") else start_bank
        floor = ref_bank * (1.0 - float(ctrl["stop_loss_pct"]))
        if bank <= floor:
            return False, 0.0, f"Drawdown limit hit (N{bank:,.0f} <= N{floor:,.0f})"

    if ctrl.get("take_profit_enabled"):
        tp_target = start_bank * (1.0 + float(ctrl["take_profit_pct"]))
        if bank >= tp_target:
            return False, 0.0, f"Take-profit target hit (N{bank:,.0f} >= N{tp_target:,.0f})"

    losses = int(ctrl.get("consecutive_losses", 0))
    if ctrl.get("loss_streak_enabled") and losses >= int(ctrl.get("max_consecutive_losses", 5)):
        return False, 0.0, f"Max consecutive losses ({losses}) reached"

    base_unit = snap_nearest(max(50.0, float(ctrl["base_unit"])))
    mode = ctrl.get("staking_mode", "auto")
    rec_pct = float(meta.get("rec_pct", 1.0))
    is_longshot = float(meta.get("odds", 1.5)) >= 10.0
    is_dragon = meta.get("category") == "Dragon 15"

    if mode == "flat":
        stake = base_unit
    elif mode == "comp":
        pct = rec_pct / 100.0
        stake = max(50.0, snap_floor(bank * pct))
    elif mode == "prog":
        if is_dragon:
            # Gentle Dragon recovery scaling (max 6x)
            mult = min(6.0, 1.0 + 0.5 * (losses // 2))
            stake = snap_ceil(base_unit * mult)
        else:
            eff_odds = max(1.15, float(meta.get("odds", 1.5)))
            mult = min(6.0, (1.0 + losses * 0.85) / max(0.25, eff_odds - 1.0))
            stake = max(base_unit, snap_ceil(base_unit * mult))
    elif mode == "turbo":
        if is_longshot:
            safe_pct = min(0.3, rec_pct * 2.5) / 100.0
            stake = max(50.0, snap_nearest(bank * safe_pct))
        else:
            mult = 1.5 if losses == 0 else (2.0 if losses == 1 else 0.75)
            stake = snap_nearest(base_unit * mult)
    elif mode == "maxwin":
        if is_longshot:
            safe_pct = min(0.3, rec_pct * 2.5) / 100.0
            stake = max(50.0, snap_nearest(bank * safe_pct))
        elif is_dragon:
            # Gentle Dragon recovery scaling (max 6x) + 28.5% DD guard
            cur_dd_pct = ((peak_bank - bank) / peak_bank * 100.0) if peak_bank > 0 else 0.0
            if cur_dd_pct >= float(meta.get("max_dd_guard", 28.5)):
                stake = max(50.0, snap_floor(base_unit * 0.5))
            else:
                mult = min(6.0, 1.0 + 0.5 * min(4, losses // 2))
                stake = snap_nearest(base_unit * mult)
        else:
            pct = max(rec_pct, 1.0) / 100.0
            mult = 1.25 if losses == 1 else (0.7 if losses >= 2 else 1.0)
            stake = max(50.0, snap_nearest(bank * pct * mult))
    else:
        # "auto" mode: strategy-specific sizing & DD guard
        cur_dd_pct = ((peak_bank - bank) / peak_bank * 100.0) if peak_bank > 0 else 0.0
        dd_guard = float(meta.get("max_dd_guard", 28.5))
        if cur_dd_pct >= dd_guard:
            stake = max(50.0, snap_floor(base_unit * 0.5))
        elif is_longshot:
            safe_pct = min(0.3, rec_pct * 2.5) / 100.0
            stake = max(50.0, snap_nearest(bank * safe_pct))
        else:
            pct_stake = snap_nearest(bank * (rec_pct / 100.0))
            stake = max(base_unit, pct_stake)

    # Strategy-specific DD guard enforcement (16.5% for Bet Zero 2, 28.5% for others)
    dd_guard = float(meta.get("max_dd_guard", 28.5))
    if peak_bank > 0 and ((peak_bank - bank) / peak_bank * 100.0) >= dd_guard:
        stake = min(stake, max(50.0, snap_floor(base_unit * 0.5)))

    max_stake = snap_floor(bank * float(ctrl.get("max_stake_pct", 0.25)))
    if max_stake < 50.0:
        return False, 0.0, f"Bankroll too low for minimum N50 stake (N{bank:,.0f})"

    stake = min(stake, max_stake)
    stake = min(stake, snap_floor(bank))
    if stake < 50.0:
        return False, 0.0, f"Insufficient bankroll for N50 stake (N{bank:,.0f})"

    return True, float(stake), "OK"
