const COLS = ["Red", "Green", "Blue"];

function fmtN(n) {
  const num = Number(n || 0);
  const sign = num < 0 ? "-" : "";
  return sign + "₦" + Math.abs(num).toLocaleString("en-NG", { maximumFractionDigits: 0 });
}

function getBallColor(ball) {
  if (ball === 49) return "Special49";
  const rem = ball % 3;
  if (rem === 1) return "Red";
  if (rem === 2) return "Blue";
  return "Green";
}

function ballBadgeClass(ball) {
  const c = getBallColor(ball);
  if (c === "Special49") return "ball b-gold";
  if (c === "Red") return "ball b-red";
  if (c === "Blue") return "ball b-blue";
  return "ball b-green";
}

function analyzeDraw(drawId, balls) {
  if (!Array.isArray(balls) || balls.length !== 6) return null;
  const clean = balls.map(Number);
  if (clean.some(b => Number.isNaN(b) || b < 1 || b > 49)) return null;
  if (new Set(clean).size !== 6) return null;

  const did = String(drawId || "").trim();
  if (!did) return null;

  const totalSum = clean.reduce((a, b) => a + b, 0);
  let hilo = "Hi";
  if (totalSum <= 148) hilo = "Lo";
  else if (totalSum <= 151) hilo = "Mid";

  const colors = clean.map(getBallColor);
  const counts = {
    Red: colors.filter(x => x === "Red").length,
    Blue: colors.filter(x => x === "Blue").length,
    Green: colors.filter(x => x === "Green").length,
    Special49: colors.filter(x => x === "Special49").length,
  };
  const mainCols = ["Red", "Blue", "Green"];
  const maxC = Math.max(...mainCols.map(c => counts[c]));
  const topCols = mainCols.filter(c => counts[c] === maxC);
  const winningColor = topCols.length === 1 ? topCols[0] : "Draw";

  return {
    draw_id: did,
    balls: clean,
    ball_colors: colors,
    sum: totalSum,
    hilo,
    color_counts: counts,
    winning_color: winningColor,
  };
}

function snapNearest(x) {
  if (x < 62.5) return 50;
  if (x < 87.5) return 75;
  if (x < 125.0) return 100;
  return Math.max(100, Math.round(x / 50.0) * 50);
}

function snapCeil(x) {
  if (x <= 50) return 50;
  if (x <= 75) return 75;
  if (x <= 100) return 100;
  return Math.ceil(x / 50.0) * 50;
}

function snapFloor(x) {
  if (x < 50) return 0;
  if (x < 75) return 50;
  if (x < 100) return 75;
  return Math.floor(x / 50.0) * 50;
}

function dragonPayout(hits) {
  if (hits >= 6) return 175.0;
  if (hits === 5) return 50.0;
  if (hits === 4) return 4.0;
  if (hits === 3) return 1.5;
  return 0.0;
}

function colCount(draw, col) {
  return Number((draw.color_counts && draw.color_counts[col]) || 0);
}

function sumColWin(draws, end, w, col) {
  const start = Math.max(0, end - w);
  let s = 0;
  for (let i = start; i < end; i++) s += colCount(draws[i], col);
  return s;
}

function streakTail(draws, end, pred) {
  let k = 0;
  for (let i = end - 1; i >= 0; i--) {
    if (pred(draws[i])) k++;
    else break;
  }
  return k;
}

function ballStreak(draws, end, ball) {
  let k = 0;
  for (let i = end - 1; i >= 0; i--) {
    if (draws[i].balls.includes(ball)) k++;
    else break;
  }
  return k;
}

function ballHits(draws, end, w, ball) {
  const start = Math.max(0, end - w);
  let h = 0;
  for (let i = start; i < end; i++) {
    if (draws[i].balls.includes(ball)) h++;
  }
  return h;
}

function colGap(draws, end, w, col) {
  const t = sumColWin(draws, end, w, col);
  const rivals = COLS.filter(o => o !== col).map(o => sumColWin(draws, end, w, o));
  return Math.min(...rivals) - t;
}

function dragon15Pick(draws, end, col, dropWin, longWin) {
  const rem = col === "Red" ? 1 : (col === "Blue" ? 2 : 0);
  const pool = [];
  for (let n = 1; n <= 48; n++) {
    if (n % 3 === rem) pool.push(n);
  }
  const cDrop = {};
  const cLong = {};
  for (const b of pool) {
    cDrop[b] = ballHits(draws, end, dropWin, b);
    cLong[b] = ballHits(draws, end, longWin, b);
  }
  const ranked = [...pool].sort((a, b) => (cDrop[b] - cDrop[a]) || (cLong[b] - cLong[a]) || (b - a));
  const dropBall = ranked[0];
  return pool.filter(b => b !== dropBall).sort((a, b) => a - b);
}

function evalDragon(draws, end, wShort, maxShort, wLong, maxLong, minGap, minMiss3, maxPrev, dropWin) {
  const warmup = Math.max(wLong, dropWin);
  if (end < warmup) return { status: "WAIT", near: `Warmup ${end}/${warmup} draws` };
  const last = draws[end - 1];
  const quals = [];
  const near = [];
  COLS.forEach((c, idx) => {
    const sShort = sumColWin(draws, end, wShort, c);
    const sLong = sumColWin(draws, end, wLong, c);
    const gap = colGap(draws, end, wShort, c);
    const miss3 = streakTail(draws, end, d => colCount(d, c) < 3);
    const prev = colCount(last, c);
    if (sShort <= maxShort && sLong <= maxLong && gap >= minGap && miss3 >= minMiss3 && prev <= maxPrev) {
      quals.push([sShort, sLong, -miss3, prev, idx, c]);
    } else if (sShort <= maxShort + 2 && sLong <= maxLong + 3 && miss3 >= Math.max(1, minMiss3 - 1)) {
      near.push(`${c} (${wShort}d=${sShort}/${maxShort}, ${wLong}d=${sLong}/${maxLong}, gap=${gap}/${minGap}, m3=${miss3}/${minMiss3})`);
    }
  });
  if (!quals.length) return { status: "WAIT", near: near[0] || "Scanning colour windows..." };
  quals.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]) || (a[2] - b[2]) || (a[3] - b[3]) || (a[4] - b[4]));
  const pickCol = quals[0][5];
  const balls15 = dragon15Pick(draws, end, pickCol, dropWin, wLong);
  return {
    status: "BET",
    market: "Dragon 15",
    pick: `D15 ${pickCol.toUpperCase()} (15 Balls)`,
    colour: pickCol,
    balls: balls15,
    base_odds: 1.5,
    mult: d => dragonPayout(d.balls.filter(b => balls15.includes(b)).length),
  };
}

function scanBzBalls(draws, end, opts = {}) {
  const minSt = opts.minSt ?? 1;
  const h12Min = opts.h12Min ?? null;
  const h24Min = opts.h24Min ?? null;
  const h24Max = opts.h24Max ?? null;
  const h55Min = opts.h55Min ?? null;
  const h89Min = opts.h89Min ?? null;
  const pool = opts.allowedBalls || Array.from({ length: 49 }, (_, i) => i + 1);
  const quals = [];
  for (const b of pool) {
    const st = ballStreak(draws, end, b);
    if (st < minSt) continue;
    const h12 = h12Min !== null ? ballHits(draws, end, 12, b) : 0;
    if (h12Min !== null && h12 < h12Min) continue;
    const h24 = (h24Min !== null || h24Max !== null) ? ballHits(draws, end, 24, b) : 0;
    if (h24Min !== null && h24 < h24Min) continue;
    if (h24Max !== null && h24 > h24Max) continue;
    const h55 = h55Min !== null ? ballHits(draws, end, 55, b) : 0;
    if (h55Min !== null && h55 < h55Min) continue;
    const h89 = h89Min !== null ? ballHits(draws, end, 89, b) : 0;
    if (h89Min !== null && h89 < h89Min) continue;
    quals.push({ ball: b, st, h12, h24, h55, h89 });
  }
  if (opts.sortMode === "h12_first") {
    quals.sort((a, b) => (b.h12 - a.h12) || (b.st - a.st) || (a.ball - b.ball));
  } else {
    quals.sort((a, b) => (b.st - a.st) || (b.h24 - a.h24) || (a.ball - b.ball));
  }
  return quals;
}

const STRATEGIES = [
  { id: "dragon_cold_colour_15", num: 1, name: "#1 Dragon Cold 15 (1.5x-175x)", category: "Dragon 15", market: "Dragon 15", odds: 1.5, max_dd_guard: 28.5, rec_pct: 0.5, min_draws: 144 },
  { id: "dragon_4d_flash_15", num: 2, name: "#2 Dragon 4d Flash (1.5x-175x)", category: "Dragon 15", market: "Dragon 15", odds: 1.5, max_dd_guard: 28.5, rec_pct: 0.5, min_draws: 89 },
  { id: "dragon_6d_surge_15", num: 3, name: "#3 Dragon 7d Surge (1.5x-175x)", category: "Dragon 15", market: "Dragon 15", odds: 1.5, max_dd_guard: 28.5, rec_pct: 0.35, min_draws: 144 },
  { id: "dragon_12d_cycle_15", num: 4, name: "#4 Dragon 9d Cycle (1.5x-175x)", category: "Dragon 15", market: "Dragon 15", odds: 1.5, max_dd_guard: 28.5, rec_pct: 0.35, min_draws: 144 },
  { id: "dragon_cold_shield_15", num: 5, name: "#5 Dragon Shield 15 (1.5x-175x)", category: "Dragon 15", market: "Dragon 15", odds: 1.5, max_dd_guard: 28.5, rec_pct: 0.5, min_draws: 55 },
  { id: "dragon_quantum_vault_15", num: 6, name: "#6 Dragon Quantum 15 (1.5x-175x)", category: "Dragon 15", market: "Dragon 15", odds: 1.5, max_dd_guard: 28.5, rec_pct: 0.35, min_draws: 89 },
  { id: "dragon_turbo_apex_15", num: 7, name: "#7 Dragon Turbo Apex (1.5x-175x)", category: "Dragon 15", market: "Dragon 15", odds: 1.5, max_dd_guard: 28.5, rec_pct: 0.35, min_draws: 144 },
  { id: "wincol_cold_snap", num: 8, name: "#8 Win Colour Snap (3.80x)", category: "Total Colour", market: "Total Colour Win", odds: 3.8, max_dd_guard: 28.5, rec_pct: 1.0, min_draws: 18 },
  { id: "rb0_hot_exhaust", num: 9, name: "#9 Rainbow 0 Cold (12.00x)", category: "Rainbow 0", market: "Rainbow 0", odds: 12.0, max_dd_guard: 28.5, rec_pct: 0.3, min_draws: 12 },
  { id: "rb2_vault_sniper", num: 10, name: "#10 RB2 Precision Vault (1.50x)", category: "Rainbow 2+", market: "Rainbow 2+", odds: 1.5, max_dd_guard: 28.5, rec_pct: 2.0, min_draws: 24 },
  { id: "rb2_daily_bank_pro", num: 11, name: "#11 RB2 Daily Bank Pro (1.50x)", category: "Rainbow 2+", market: "Rainbow 2+", odds: 1.5, max_dd_guard: 28.5, rec_pct: 2.0, min_draws: 18 },
  { id: "rb4_hot_surge", num: 12, name: "#12 RB4 Hot Surge (12.00x)", category: "Rainbow 4+", market: "Rainbow 4+", odds: 12.0, max_dd_guard: 28.5, rec_pct: 0.3, min_draws: 15 },
  { id: "betzero3_sum_fade", num: 13, name: "#13 Bet Zero 3 Trio (1.45x)", category: "Bet Zero 3", market: "Bet Zero 3", odds: 1.45, max_dd_guard: 28.5, rec_pct: 3.5, min_draws: 89 },
  { id: "betzero2_dual_exhaust", num: 14, name: "#14 Bet Zero 2 Vault (1.25x)", category: "Bet Zero 2", market: "Bet Zero 2", odds: 1.25, max_dd_guard: 16.5, rec_pct: 5.0, min_draws: 89 },
  { id: "betzero2_hotcol_exhaust", num: 15, name: "#15 BZ2 Hot-Col Vault (1.25x)", category: "Bet Zero 2", market: "Bet Zero 2", odds: 1.25, max_dd_guard: 16.5, rec_pct: 5.0, min_draws: 55 },
  { id: "betzero4_quad_exhaust", num: 16, name: "#16 Bet Zero 4 Quad (1.65x)", category: "Bet Zero 4", market: "Bet Zero 4", odds: 1.65, max_dd_guard: 28.5, rec_pct: 3.5, min_draws: 55 },
  { id: "betzero3_daytime_banker", num: 17, name: "#17 BZ3 Daytime Bank (1.45x)", category: "Bet Zero 3", market: "Bet Zero 3", odds: 1.45, max_dd_guard: 28.5, rec_pct: 4.0, min_draws: 89 },
  { id: "betzero2_ultra_exhaust", num: 18, name: "#18 BZ2 Ultra 90% (1.25x)", category: "Bet Zero 2", market: "Bet Zero 2", odds: 1.25, max_dd_guard: 16.5, rec_pct: 12.0, min_draws: 89 },
];

const STRATEGY_MAP = Object.fromEntries(STRATEGIES.map(s => [s.id, s]));

const DRAGON_PARAMS = {
  dragon_cold_colour_15: [8, 10, 24, 39, 5, 6, 1, 144],
  dragon_4d_flash_15: [4, 4, 18, 29, 0, 6, 1, 89],
  dragon_6d_surge_15: [7, 8, 21, 32, 4, 2, 1, 144],
  dragon_12d_cycle_15: [9, 13, 21, 32, 3, 6, 1, 144],
  dragon_cold_shield_15: [7, 8, 27, 44, 5, 6, 1, 55],
  dragon_quantum_vault_15: [6, 7, 18, 27, 4, 3, 1, 89],
  dragon_turbo_apex_15: [6, 6, 27, 44, 5, 2, 1, 144],
};

function evaluateStrategy(strategyId, drawsChrono, customCfg = null) {
  const end = drawsChrono.length;
  if (!end) return { status: "WAIT", near: "No draws loaded yet." };

  if (strategyId === "custom" && customCfg) {
    const market = customCfg.market || "Rainbow 2+";
    const wShort = Math.max(2, Number(customCfg.window_short || 6));
    const maxShort = Number(customCfg.max_short ?? 8);
    const minGap = Number(customCfg.min_gap ?? 3);
    if (end < wShort) return { status: "WAIT", near: `Need ${wShort} draws` };
    const quals = [];
    COLS.forEach((c, idx) => {
      const sShort = sumColWin(drawsChrono, end, wShort, c);
      const gap = colGap(drawsChrono, end, wShort, c);
      if (sShort <= maxShort && gap >= minGap) quals.push([sShort, -gap, idx, c]);
    });
    if (!quals.length) return { status: "WAIT", near: `Custom waiting (${wShort}d<=${maxShort}, gap>=${minGap})` };
    quals.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]) || (a[2] - b[2]));
    const col = quals[0][3];
    if (market === "Total Colour Win") {
      return { status: "BET", strategy_id: "custom", strategy_name: "Custom Strategy", market, pick: `WinCol ${col.toUpperCase()}`, colour: col, base_odds: 3.8, mult: d => d.winning_color === col ? 3.8 : 0 };
    }
    if (market === "Rainbow 0") {
      return { status: "BET", strategy_id: "custom", strategy_name: "Custom Strategy", market, pick: `RB0 ${col.toUpperCase()}`, colour: col, base_odds: 12.0, mult: d => colCount(d, col) === 0 ? 12.0 : 0 };
    }
    if (market === "Dragon 15") {
      const balls15 = dragon15Pick(drawsChrono, end, col, Math.min(end, 89), Math.min(end, 24));
      return { status: "BET", strategy_id: "custom", strategy_name: "Custom Strategy", market: "Dragon 15", pick: `D15 ${col.toUpperCase()} (15 Balls)`, colour: col, balls: balls15, base_odds: 1.5, mult: d => dragonPayout(d.balls.filter(b => balls15.includes(b)).length) };
    }
    return { status: "BET", strategy_id: "custom", strategy_name: "Custom Strategy", market: "Rainbow 2+", pick: `RB2+ ${col.toUpperCase()}`, colour: col, base_odds: 1.5, mult: d => colCount(d, col) >= 2 ? 1.5 : 0 };
  }

  if (strategyId === "auto_best") {
    const notes = [];
    for (const s of STRATEGIES) {
      const res = evaluateStrategy(s.id, drawsChrono);
      if (res.status === "BET") return res;
      if (res.near) notes.push(`${s.name.split(" (")[0]}: ${res.near}`);
    }
    return { status: "WAIT", near: notes[0] || "All 18 strategies scanning..." };
  }

  const meta = STRATEGY_MAP[strategyId];
  if (!meta) return { status: "WAIT", near: `Unknown strategy ${strategyId}` };
  if (end < meta.min_draws) return { status: "WAIT", near: `Warmup ${end}/${meta.min_draws} draws` };

  const last = drawsChrono[end - 1];

  if (DRAGON_PARAMS[strategyId]) {
    const res = evalDragon(drawsChrono, end, ...DRAGON_PARAMS[strategyId]);
    if (res.status === "BET") {
      res.strategy_id = strategyId;
      res.strategy_name = meta.name;
    }
    return res;
  }

  if (strategyId === "wincol_cold_snap") {
    const quals = [], near = [];
    COLS.forEach((c, idx) => {
      const s5 = sumColWin(drawsChrono, end, 5, c);
      const s18 = sumColWin(drawsChrono, end, 18, c);
      const gap5 = colGap(drawsChrono, end, 5, c);
      const missWin = streakTail(drawsChrono, end, d => d.winning_color !== c);
      const prev = colCount(last, c);
      if (s5 <= 5 && s18 <= 30 && gap5 >= 3 && missWin >= 10 && prev <= 1) quals.push([s5, s18, -missWin, prev, idx, c]);
      else if (s5 <= 7 && missWin >= 7) near.push(`${c} (5d=${s5}/5, missWin=${missWin}/10)`);
    });
    if (!quals.length) return { status: "WAIT", near: near[0] || "Waiting for cold winning colour" };
    quals.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]) || (a[2] - b[2]) || (a[3] - b[3]) || (a[4] - b[4]));
    const col = quals[0][5];
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Total Colour Win", pick: `WinCol ${col.toUpperCase()}`, colour: col, base_odds: 3.8, mult: d => d.winning_color === col ? 3.8 : 0 };
  }

  if (strategyId === "rb0_hot_exhaust") {
    const quals = [], near = [];
    COLS.forEach((c, idx) => {
      const s6 = sumColWin(drawsChrono, end, 6, c);
      const s12 = sumColWin(drawsChrono, end, 12, c);
      const gap6 = colGap(drawsChrono, end, 6, c);
      const miss0 = streakTail(drawsChrono, end, d => colCount(d, c) > 0);
      const prev = colCount(last, c);
      if (s6 <= 9 && s12 <= 15 && gap6 >= 2 && miss0 >= 4 && prev <= 2) quals.push([s6, s12, -miss0, idx, c]);
      else if (s6 <= 10 && miss0 >= 3) near.push(`${c} (6d=${s6}/9, 12d=${s12}/15, miss0=${miss0}/4)`);
    });
    if (!quals.length) return { status: "WAIT", near: near[0] || "Waiting for RB0 cold drop" };
    quals.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]) || (a[2] - b[2]) || (a[3] - b[3]));
    const col = quals[0][4];
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Rainbow 0", pick: `RB0 ${col.toUpperCase()}`, colour: col, base_odds: 12.0, mult: d => colCount(d, col) === 0 ? 12.0 : 0 };
  }

  if (strategyId === "rb2_vault_sniper") {
    const quals = [], near = [];
    COLS.forEach((c, idx) => {
      const s6 = sumColWin(drawsChrono, end, 6, c);
      const s24 = sumColWin(drawsChrono, end, 24, c);
      const gap6 = colGap(drawsChrono, end, 6, c);
      const miss2 = streakTail(drawsChrono, end, d => colCount(d, c) < 2);
      const prev = colCount(last, c);
      if (s6 <= 8 && s24 <= 34 && gap6 >= 4 && miss2 >= 1 && prev <= 1) quals.push([s6, s24, -miss2, idx, c]);
      else if (s6 <= 9 && s24 <= 36) near.push(`${c} (6d=${s6}/8, 24d=${s24}/34, gap=${gap6}/4)`);
    });
    if (!quals.length) return { status: "WAIT", near: near[0] || "Waiting for RB2+ bounce" };
    quals.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]) || (a[2] - b[2]) || (a[3] - b[3]));
    const col = quals[0][4];
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Rainbow 2+", pick: `RB2+ ${col.toUpperCase()}`, colour: col, base_odds: 1.5, mult: d => colCount(d, col) >= 2 ? 1.5 : 0 };
  }

  if (strategyId === "rb2_daily_bank_pro") {
    const quals = [], near = [];
    COLS.forEach((c, idx) => {
      const s10 = sumColWin(drawsChrono, end, 10, c);
      const s18 = sumColWin(drawsChrono, end, 18, c);
      const gap10 = colGap(drawsChrono, end, 10, c);
      const miss2 = streakTail(drawsChrono, end, d => colCount(d, c) < 2);
      const prev = colCount(last, c);
      if (s10 <= 13 && s18 <= 30 && gap10 >= 4 && miss2 >= 3 && prev === 0) quals.push([s10, s18, -miss2, idx, c]);
      else if (s10 <= 15 && miss2 >= 2) near.push(`${c} (10d=${s10}/13, miss2=${miss2}/3, prev=${prev})`);
    });
    if (!quals.length) return { status: "WAIT", near: near[0] || "Waiting for RB2 Daily Bank trigger" };
    quals.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]) || (a[2] - b[2]) || (a[3] - b[3]));
    const col = quals[0][4];
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Rainbow 2+", pick: `RB2+ ${col.toUpperCase()}`, colour: col, base_odds: 1.5, mult: d => colCount(d, col) >= 2 ? 1.5 : 0 };
  }

  if (strategyId === "rb4_hot_surge") {
    const quals = [], near = [];
    COLS.forEach((c, idx) => {
      const s15 = sumColWin(drawsChrono, end, 15, c);
      const miss4 = streakTail(drawsChrono, end, d => colCount(d, c) < 4);
      const prev = colCount(last, c);
      if (s15 >= 33 && miss4 >= 18 && prev >= 3) quals.push([-s15, -miss4, -prev, idx, c]);
      else if (s15 >= 30 && prev >= 2) near.push(`${c} (15d=${s15}/33, miss4=${miss4}/18, prev=${prev}/3)`);
    });
    if (!quals.length) return { status: "WAIT", near: near[0] || "Waiting for RB4+ hot surge" };
    quals.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]) || (a[2] - b[2]) || (a[3] - b[3]));
    const col = quals[0][4];
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Rainbow 4+", pick: `RB4+ ${col.toUpperCase()}`, colour: col, base_odds: 12.0, mult: d => colCount(d, col) >= 4 ? 12.0 : 0 };
  }

  if (strategyId === "betzero3_sum_fade") {
    const quals = scanBzBalls(drawsChrono, end, { minSt: 1, h12Min: 3, h24Min: 4, h24Max: 6, h55Min: 7, h89Min: 12 });
    if (quals.length < 3 || quals[0].st < 3) {
      const topTxt = quals.length ? `#${quals[0].ball}(${quals[0].st}st)` : "0 quals";
      return { status: "WAIT", near: `${quals.length}/3 balls (${topTxt}, need top st>=3)` };
    }
    const picked = quals.slice(0, 3).map(x => x.ball);
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Bet Zero 3", pick: `BZ3 [${picked.join(", ")}]`, balls: picked, base_odds: 1.45, mult: d => picked.every(b => !d.balls.includes(b)) ? 1.45 : 0 };
  }

  if (strategyId === "betzero2_dual_exhaust") {
    const quals = scanBzBalls(drawsChrono, end, { minSt: 1, h12Min: 3, h24Min: 3, h24Max: 6, h55Min: 10, sortMode: "h12_first" });
    if (quals.length < 2 || quals[0].st < 3) {
      const topTxt = quals.length ? `#${quals[0].ball}(${quals[0].st}st)` : "0 quals";
      return { status: "WAIT", near: `${quals.length}/2 balls (${topTxt}, need top st>=3)` };
    }
    const picked = quals.slice(0, 2).map(x => x.ball);
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Bet Zero 2", pick: `BZ2 [${picked.join(", ")}]`, balls: picked, base_odds: 1.25, mult: d => picked.every(b => !d.balls.includes(b)) ? 1.25 : 0 };
  }

  if (strategyId === "betzero2_hotcol_exhaust") {
    const hotCols = COLS.filter(c => sumColWin(drawsChrono, end, 15, c) >= 30);
    if (!hotCols.length) return { status: "WAIT", near: "No colour at 15d>=30" };
    const allowed = [];
    for (const c of hotCols) {
      const rem = c === "Red" ? 1 : (c === "Blue" ? 2 : 0);
      for (let n = 1; n <= 48; n++) if (n % 3 === rem) allowed.push(n);
    }
    const quals = scanBzBalls(drawsChrono, end, { minSt: 2, h24Min: 5, h24Max: 7, h55Min: 10, allowedBalls: allowed });
    if (quals.length < 2) return { status: "WAIT", near: `Hot ${hotCols.join("/")}: ${quals.length}/2 balls qualified` };
    const picked = quals.slice(0, 2).map(x => x.ball);
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Bet Zero 2", pick: `BZ2 ${hotCols.join("/").toUpperCase()} [${picked.join(", ")}]`, balls: picked, base_odds: 1.25, mult: d => picked.every(b => !d.balls.includes(b)) ? 1.25 : 0 };
  }

  if (strategyId === "betzero4_quad_exhaust") {
    const quals = scanBzBalls(drawsChrono, end, { minSt: 1, h12Min: 2, h24Min: 4, h24Max: 6, h55Min: 8 });
    if (quals.length < 4 || quals[0].st < 3) {
      const topTxt = quals.length ? `#${quals[0].ball}(${quals[0].st}st)` : "0 quals";
      return { status: "WAIT", near: `${quals.length}/4 balls (${topTxt}, need top st>=3)` };
    }
    const picked = quals.slice(0, 4).map(x => x.ball);
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Bet Zero 4", pick: `BZ4 [${picked.join(", ")}]`, balls: picked, base_odds: 1.65, mult: d => picked.every(b => !d.balls.includes(b)) ? 1.65 : 0 };
  }

  if (strategyId === "betzero3_daytime_banker") {
    const quals = scanBzBalls(drawsChrono, end, { minSt: 1, h12Min: 2, h24Min: 3, h24Max: 6, h55Min: 7 });
    if (quals.length < 3 || quals[0].st < 3) {
      const topTxt = quals.length ? `#${quals[0].ball}(${quals[0].st}st)` : "0 quals";
      return { status: "WAIT", near: `${quals.length}/3 balls (${topTxt}, need top st>=3)` };
    }
    const picked = quals.slice(0, 3).map(x => x.ball);
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Bet Zero 3", pick: `BZ3 Daytime [${picked.join(", ")}]`, balls: picked, base_odds: 1.45, mult: d => picked.every(b => !d.balls.includes(b)) ? 1.45 : 0 };
  }

  if (strategyId === "betzero2_ultra_exhaust") {
    const quals = scanBzBalls(drawsChrono, end, { minSt: 1, h12Min: 3, h24Min: 3, h24Max: 6, h55Min: 10, h89Min: 14, sortMode: "h12_first" });
    if (quals.length < 2 || quals[0].st < 3) {
      const topTxt = quals.length ? `#${quals[0].ball}(${quals[0].st}st)` : "0 quals";
      return { status: "WAIT", near: `${quals.length}/2 balls (${topTxt}, need top st>=3)` };
    }
    const picked = quals.slice(0, 2).map(x => x.ball);
    return { status: "BET", strategy_id, strategy_name: meta.name, market: "Bet Zero 2", pick: `BZ2 Ultra [${picked.join(", ")}]`, balls: picked, base_odds: 1.25, mult: d => picked.every(b => !d.balls.includes(b)) ? 1.25 : 0 };
  }

  return { status: "WAIT", near: "No trigger" };
}

function computeStake(cfg, stratId, bank, losses, peakBank = bank) {
  const meta = STRATEGY_MAP[stratId] || { rec_pct: 1.0, odds: 1.5, category: "Dragon 15", max_dd_guard: 28.5 };
  const baseUnit = snapNearest(Math.max(50, Number(cfg.base || 100)));
  const mode = cfg.mode || "auto";
  const recPct = Number(meta.rec_pct || 1.0);
  const isLongshot = Number(meta.odds || 1.5) >= 10.0;
  const isDragon = meta.category === "Dragon 15";
  const ddGuard = Number(meta.max_dd_guard || 28.5);
  const curDdPct = peakBank > 0 ? ((peakBank - bank) / peakBank) * 100.0 : 0.0;

  let stake = baseUnit;
  if (mode === "flat") {
    stake = baseUnit;
  } else if (mode === "comp") {
    stake = Math.max(50, snapFloor(bank * (recPct / 100.0)));
  } else if (mode === "prog") {
    if (isDragon) {
      const mult = Math.min(6.0, 1.0 + 0.5 * Math.floor(losses / 2));
      stake = snapCeil(baseUnit * mult);
    } else {
      const effOdds = Math.max(1.15, Number(meta.odds || 1.5));
      const mult = Math.min(6.0, (1.0 + losses * 0.85) / Math.max(0.25, effOdds - 1.0));
      stake = Math.max(baseUnit, snapCeil(baseUnit * mult));
    }
  } else if (mode === "turbo") {
    if (isLongshot) {
      stake = Math.max(50, snapNearest(bank * (Math.min(0.3, recPct * 2.5) / 100.0)));
    } else {
      const mult = losses === 0 ? 1.5 : (losses === 1 ? 2.0 : 0.75);
      stake = snapNearest(baseUnit * mult);
    }
  } else if (mode === "maxwin") {
    if (isLongshot) {
      stake = Math.max(50, snapNearest(bank * (Math.min(0.3, recPct * 2.5) / 100.0)));
    } else if (isDragon) {
      stake = curDdPct >= ddGuard
        ? Math.max(50, snapFloor(baseUnit * 0.5))
        : snapNearest(baseUnit * Math.min(6.0, 1.0 + 0.5 * Math.min(4, Math.floor(losses / 2))));
    } else {
      const mult = losses === 1 ? 1.25 : (losses >= 2 ? 0.7 : 1.0);
      stake = Math.max(50, snapNearest(bank * (Math.max(recPct, 1.0) / 100.0) * mult));
    }
  } else {
    if (curDdPct >= ddGuard) {
      stake = Math.max(50, snapFloor(baseUnit * 0.5));
    } else if (isLongshot) {
      stake = Math.max(50, snapNearest(bank * (Math.min(0.3, recPct * 2.5) / 100.0)));
    } else {
      stake = Math.max(baseUnit, snapNearest(bank * (recPct / 100.0)));
    }
  }

  if (curDdPct >= ddGuard) {
    stake = Math.min(stake, Math.max(50, snapFloor(baseUnit * 0.5)));
  }

  const maxCap = snapFloor(bank * 0.25);
  stake = Math.min(stake, maxCap, snapFloor(bank));
  return Math.max(50, stake);
}

function parseDrawsText(rawText) {
  const trimmed = (rawText || "").trim();
  const parsed = [];
  if (!trimmed) return parsed;

  if (trimmed.startsWith("[") || trimmed.startsWith("{")) {
    try {
      const json = JSON.parse(trimmed);
      const arr = Array.isArray(json) ? json : (json.draws || json.data || json.results || []);
      for (const item of arr) {
        const did = item.draw_id ?? item.id ?? item.draw ?? "";
        const balls = item.balls ?? item.numbers ?? [];
        const a = analyzeDraw(did, balls);
        if (a) parsed.push(a);
      }
      if (parsed.length) return parsed;
    } catch (_) {}
  }

  const lines = trimmed.split(/\r?\n/);
  for (const line of lines) {
    const nums = (line.match(/\d+/g) || []).map(Number);
    if (nums.length >= 7) {
      const a = analyzeDraw(nums[0], nums.slice(1, 7));
      if (a) parsed.push(a);
    } else if (nums.length === 6) {
      const a = analyzeDraw(parsed.length + 1, nums);
      if (a) parsed.push(a);
    }
  }
  return parsed;
}
