let _btJobToken = 0;
let drawsDesc = [];
let drawsChrono = [];
let sessionStartIndex = 0;
let ledger = [];
let lastSignal = null;
let initialLoaded = false;
let latestKnownDrawId = null;

function showToast(msg) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.style.display = "block";
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => { el.style.display = "none"; }, 2800);
}

function getActiveDrawsChrono() {
  return drawsChrono.slice(sessionStartIndex);
}

function getAdvisorConfig() {
  return {
    bank: Math.max(50, Number(document.getElementById("cfg-bank").value || 30000)),
    base: Math.max(50, Number(document.getElementById("cfg-base").value || 100)),
    mode: document.getElementById("cfg-mode").value || "auto",
  };
}

function getBacktestConfig() {
  return {
    bank: Math.max(50, Number(document.getElementById("bt-bank").value || 30000)),
    base: Math.max(50, Number(document.getElementById("bt-base").value || 100)),
    mode: document.getElementById("bt-mode").value || "auto",
  };
}

function onConfigChange() {
  refreshAdvisor();
}

function switchTab(name) {
  ["advisor", "backtest", "draws"].forEach(t => {
    document.getElementById(`tab-${t}`).classList.toggle("active", t === name);
    document.getElementById(`panel-${t}`).classList.toggle("active", t === name);
  });
  if (name === "draws") renderDrawsSpace(drawsDesc);
  if (name === "backtest") populateBacktestDrawSteps();
}

function populateStrategySelects() {
  const sel = document.getElementById("sel-strategy");
  const bt = document.getElementById("bt-strategy");
  sel.innerHTML = "";
  bt.innerHTML = "";

  const autoOpt = document.createElement("option");
  autoOpt.value = "auto_best";
  autoOpt.textContent = "Auto-Scan All 18 Strategies";
  sel.appendChild(autoOpt);

  for (const s of STRATEGIES) {
    const o1 = document.createElement("option");
    o1.value = s.id;
    o1.textContent = s.name;
    sel.appendChild(o1);

    const o2 = document.createElement("option");
    o2.value = s.id;
    o2.textContent = s.name;
    bt.appendChild(o2);
  }

  const custOpt = document.createElement("option");
  custOpt.value = "custom";
  custOpt.textContent = "Custom Colour Strategy";
  sel.appendChild(custOpt);
}

function buildStepIntervalsUpTo100k() {
  const steps = [];
  for (let n = 2000; n <= 10000; n += 2000) steps.push(n);
  for (let n = 15000; n <= 100000; n += 5000) steps.push(n);
  return steps;
}

function populateExportSteps() {
  const expSel = document.getElementById("export-limit");
  if (!expSel) return;
  const prevVal = expSel.value;
  const steps = buildStepIntervalsUpTo100k();
  expSel.innerHTML = steps.map(n => `<option value="${n}">Last ${n.toLocaleString()}</option>`).join("");
  if (prevVal && steps.includes(Number(prevVal))) expSel.value = prevVal;
  else if (steps.includes(6000)) expSel.value = "6000";
}

function populateBacktestDrawSteps() {
  const btSel = document.getElementById("bt-draws-count");
  if (!btSel) return;
  const prevVal = btSel.value;
  const loadedCount = drawsChrono.length;
  const allSteps = buildStepIntervalsUpTo100k();
  const validSteps = loadedCount > 0 ? allSteps.filter(n => n <= loadedCount) : allSteps.filter(n => n <= 10000);

  const optionsHtml = [
    ...validSteps.map(n => `<option value="${n}">Last ${n.toLocaleString()} draws</option>`),
    `<option value="all">Up to Current Draw (${loadedCount.toLocaleString()})</option>`,
  ];
  btSel.innerHTML = optionsHtml.join("");

  if (prevVal && Array.from(btSel.options).some(o => o.value === prevVal)) {
    btSel.value = prevVal;
  } else if (validSteps.length > 0) {
    btSel.value = String(validSteps[validSteps.length - 1]);
  } else {
    btSel.value = "all";
  }
}

function toggleSessionIsolator() {
  const btn = document.getElementById("session-isolator-btn");
  if (sessionStartIndex === 0 && drawsChrono.length > 0) {
    sessionStartIndex = Math.max(0, drawsChrono.length - 1);
    btn.textContent = `From #${drawsChrono[sessionStartIndex].draw_id}`;
    btn.className = "btn-ok";
    showToast("Session anchor set to latest draw");
  } else {
    sessionStartIndex = 0;
    btn.textContent = "Full History";
    btn.className = "";
    showToast("Using full draw history");
  }
  refreshAdvisor();
}

function getCustomCfg() {
  return {
    market: document.getElementById("cust-market").value,
    window_short: Number(document.getElementById("cust-win").value || 6),
    max_short: Number(document.getElementById("cust-max").value || 8),
    min_gap: Number(document.getElementById("cust-gap").value || 3),
  };
}

function computeLedgerState(startBank) {
  let bank = startBank;
  let peak = startBank;
  let losses = 0;
  let wins = 0;
  const chrono = [...ledger].reverse().map(item => {
    bank += item.pnl;
    if (bank > peak) peak = bank;
    if (item.result === "WIN") {
      wins++;
      losses = 0;
    } else {
      losses++;
    }
    return { ...item, runningBank: bank };
  });
  return { bank, peak, losses, wins, chrono };
}

function refreshAdvisor() {
  const stratVal = document.getElementById("sel-strategy").value;
  document.getElementById("custom-box").style.display = stratVal === "custom" ? "block" : "none";

  const activeDraws = getActiveDrawsChrono();
  const cfg = getAdvisorConfig();
  const sig = evaluateStrategy(stratVal, activeDraws, stratVal === "custom" ? getCustomCfg() : null);
  lastSignal = sig;

  const box = document.getElementById("live-signal-box");
  const badge = document.getElementById("sig-badge");
  const metaEl = document.getElementById("sig-meta");
  const pickEl = document.getElementById("sig-pick");
  const detailEl = document.getElementById("sig-detail");
  const ballsEl = document.getElementById("sig-balls");

  const resolvedId = sig.strategy_id || (stratVal === "auto_best" ? "dragon_cold_colour_15" : stratVal);
  const meta = STRATEGY_MAP[resolvedId] || { rec_pct: 1.0, odds: 1.5 };
  const st = computeLedgerState(cfg.bank);
  const stake = computeStake(cfg, resolvedId, st.bank, st.losses, st.peak);
  const mult = Number((sig && sig.base_odds) || meta.odds || 1.5);
  const expectedNetWin = stake * Math.max(0, mult - 1.0);

  document.getElementById("kpi-stake").textContent = fmtN(stake);
  document.getElementById("kpi-win").textContent = `+${fmtN(expectedNetWin)}`;
  document.getElementById("kpi-recpct").textContent = `${Number(meta.rec_pct).toFixed(2)}%`;
  document.getElementById("kpi-odds").textContent = meta.category === "Dragon 15" ? "1.5x–175x" : `${mult.toFixed(2)}x`;

  if (sig.status === "BET") {
    box.className = "signal-box bet";
    badge.className = "badge ok";
    badge.textContent = "ACTIVE SIGNAL";
    metaEl.textContent = `${sig.strategy_name || resolvedId} · ${sig.market || ""}`;
    pickEl.textContent = sig.pick;
    detailEl.textContent = `Stake ${fmtN(stake)} (${cfg.mode.toUpperCase()}) · Base ${sig.base_odds}x`;
    ballsEl.innerHTML = Array.isArray(sig.balls) && sig.balls.length
      ? sig.balls.map(b => `<span class="${ballBadgeClass(b)}">${b}</span>`).join("")
      : "";
  } else {
    box.className = "signal-box wait";
    badge.className = "badge";
    badge.textContent = "SCANNING / WAIT";
    metaEl.textContent = `${activeDraws.length.toLocaleString()} session draws`;
    pickEl.textContent = "No Bet Signal Yet";
    detailEl.textContent = sig.near || "Waiting for trigger conditions";
    ballsEl.innerHTML = "";
  }

  renderScanner18(activeDraws, resolvedId);
  renderLedger(cfg.bank, st);
}

function renderScanner18(activeDraws, selectedId) {
  const container = document.getElementById("live-18-scanner");
  let betCount = 0;
  container.innerHTML = STRATEGIES.map(s => {
    const r = evaluateStrategy(s.id, activeDraws);
    const isBet = r.status === "BET";
    if (isBet) betCount++;
    const selClass = s.id === selectedId ? "selected" : "";
    return `
      <div class="scan-item ${isBet ? "bet" : ""} ${selClass}" onclick="selectStrategyFromScanner('${s.id}')">
        <div class="row" style="justify-content:space-between">
          <strong style="font-size:0.78rem">${s.name}</strong>
          <span class="badge ${isBet ? "ok" : ""}">${isBet ? "BET" : "WAIT"}</span>
        </div>
        <div class="muted" style="margin-top:4px">${isBet ? r.pick : (r.near || "Scanning...")}</div>
      </div>
    `;
  }).join("");
  document.getElementById("scanner-summary").textContent = `${betCount}/18 active signals · Click any to select`;
}

function selectStrategyFromScanner(id) {
  document.getElementById("sel-strategy").value = id;
  refreshAdvisor();
}

function recordManualResult(outcome) {
  const cfg = getAdvisorConfig();
  const st = computeLedgerState(cfg.bank);
  const stratId = (lastSignal && lastSignal.strategy_id) || document.getElementById("sel-strategy").value;
  const meta = STRATEGY_MAP[stratId] || { odds: 1.5, name: stratId };
  const stake = computeStake(cfg, stratId, st.bank, st.losses, st.peak);
  const mult = outcome === "WIN" ? Number((lastSignal && lastSignal.base_odds) || meta.odds || 1.5) : 0;
  const pnl = outcome === "WIN" ? stake * (mult - 1.0) : -stake;
  const latestDrawId = drawsDesc.length ? drawsDesc[0].draw_id : "MANUAL";

  ledger.unshift({
    draw_id: latestDrawId,
    pick: (lastSignal && lastSignal.status === "BET") ? lastSignal.pick : meta.name,
    stake,
    result: outcome,
    pnl,
  });
  refreshAdvisor();
  showToast(`Recorded ${outcome} (${fmtN(pnl)})`);
}

function resetLedger() {
  ledger = [];
  refreshAdvisor();
  showToast("Session ledger cleared");
}

function renderLedger(startBank, st) {
  const tbody = document.getElementById("ledger-tbody");
  const totalBets = ledger.length;
  const pnl = st.bank - startBank;
  const wr = totalBets > 0 ? ((st.wins / totalBets) * 100).toFixed(1) : "0.0";

  document.getElementById("ledger-count").textContent = `${totalBets} bets`;
  document.getElementById("led-bank").textContent = fmtN(st.bank);
  const pnlEl = document.getElementById("led-pnl");
  pnlEl.textContent = fmtN(pnl);
  pnlEl.className = `v mono ${pnl > 0 ? "pos" : (pnl < 0 ? "neg" : "")}`;
  document.getElementById("led-wr").textContent = `${wr}% (${st.losses}L)`;

  if (!st.chrono.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="muted">No bets recorded yet in this session.</td></tr>`;
    return;
  }

  tbody.innerHTML = [...st.chrono].reverse().map(r => `
    <tr>
      <td class="mono">#${r.draw_id}</td>
      <td>${r.pick}</td>
      <td class="mono">${fmtN(r.stake)}</td>
      <td><span class="badge ${r.result === "WIN" ? "ok" : "bad"}">${r.result}</span></td>
      <td class="mono ${r.pnl >= 0 ? "pos" : "neg"}">${fmtN(r.pnl)}</td>
    </tr>
  `).join("");
}

function yieldFrame() {
  return new Promise(resolve => setTimeout(resolve, 0));
}

async function simulateStrategyAsync(strategyId, poolChrono, cfg, jobToken) {
  let bank = cfg.bank;
  const startBank = cfg.bank;
  let peak = startBank;
  let maxDdPct = 0;
  let bets = 0;
  let wins = 0;
  let losses = 0;

  for (let i = 1; i < poolChrono.length; i++) {
    if (jobToken !== _btJobToken) return null;
    if (i % 1500 === 0) {
      await yieldFrame();
      if (jobToken !== _btJobToken) return null;
    }

    const historySlice = poolChrono.slice(0, i);
    const sig = evaluateStrategy(strategyId, historySlice);
    if (sig.status !== "BET" || typeof sig.mult !== "function") continue;

    const stake = computeStake(cfg, strategyId, bank, losses, peak);
    if (bank < stake) break;

    const outcomeDraw = poolChrono[i];
    const mult = Number(sig.mult(outcomeDraw) || 0);
    const pnl = mult > 0 ? stake * (mult - 1.0) : -stake;

    bank += pnl;
    bets++;
    if (pnl > 0) {
      wins++;
      losses = 0;
    } else {
      losses++;
    }
    if (bank > peak) peak = bank;
    if (peak > 0) {
      const dd = ((peak - bank) / peak) * 100.0;
      if (dd > maxDdPct) maxDdPct = dd;
    }
    if (bank <= 0) break;
  }

  const netPnl = bank - startBank;
  const roi = startBank > 0 ? (netPnl / startBank) * 100.0 : 0.0;
  const winRate = bets > 0 ? (wins / bets) * 100.0 : 0.0;

  return {
    strategy_id: strategyId,
    name: (STRATEGY_MAP[strategyId] && STRATEGY_MAP[strategyId].name) || strategyId,
    endBank: bank,
    netPnl,
    roi,
    bets,
    wins,
    losses: bets - wins,
    winRate,
    maxDdPct,
  };
}

function getBacktestPool() {
  const rawVal = document.getElementById("bt-draws-count").value;
  if (!rawVal || rawVal === "all") return drawsChrono;
  const count = Number(rawVal);
  if (!count || count >= drawsChrono.length) return drawsChrono;
  return drawsChrono.slice(drawsChrono.length - count);
}

function setBacktestBusy(busy) {
  const runBtn = document.getElementById("btn-run-bt");
  const rankBtn = document.getElementById("btn-rank-18");
  if (runBtn) runBtn.disabled = busy;
  if (rankBtn) rankBtn.disabled = busy;
}

async function runSingleBacktest() {
  const jobToken = ++_btJobToken;
  setBacktestBusy(true);
  try {
    const stratId = document.getElementById("bt-strategy").value;
    const pool = getBacktestPool();
    if (pool.length < 2) {
      document.getElementById("bt-notes").textContent = "Need at least 2 draws loaded to run a backtest.";
      return;
    }
    const cfg = getBacktestConfig();
    document.getElementById("bt-notes").textContent = `Running simulation across ${pool.length.toLocaleString()} draws...`;
    await yieldFrame();

    const res = await simulateStrategyAsync(stratId, pool, cfg, jobToken);
    if (!res || jobToken !== _btJobToken) return;

    document.getElementById("bt-end-bank").textContent = fmtN(res.endBank);
    const roiEl = document.getElementById("bt-roi");
    roiEl.textContent = `${fmtN(res.netPnl)} (${res.roi.toFixed(1)}%)`;
    roiEl.className = `v mono ${res.netPnl >= 0 ? "pos" : "neg"}`;
    document.getElementById("bt-wr").textContent = `${res.winRate.toFixed(1)}% (${res.wins}W/${res.losses}L)`;
    document.getElementById("bt-maxdd").textContent = `${res.maxDdPct.toFixed(1)}%`;
    document.getElementById("bt-notes").textContent = `Simulated ${res.name} across ${pool.length.toLocaleString()} draws (${cfg.mode.toUpperCase()} staking).`;

    document.getElementById("bt-thead-row").innerHTML = `<th>Metric</th><th>Value</th>`;
    document.getElementById("bt-tbody").innerHTML = `
      <tr><td>Strategy</td><td>${res.name}</td></tr>
      <tr><td>Total Bets</td><td class="mono">${res.bets.toLocaleString()}</td></tr>
      <tr><td>Wins / Losses</td><td class="mono">${res.wins.toLocaleString()}W / ${res.losses.toLocaleString()}L (${res.winRate.toFixed(1)}%)</td></tr>
      <tr><td>Net Profit / Loss</td><td class="mono ${res.netPnl >= 0 ? "pos" : "neg"}">${fmtN(res.netPnl)}</td></tr>
      <tr><td>ROI</td><td class="mono ${res.roi >= 0 ? "pos" : "neg"}">${res.roi.toFixed(2)}%</td></tr>
      <tr><td>Max Drawdown</td><td class="mono">${res.maxDdPct.toFixed(2)}%</td></tr>
    `;
  } finally {
    if (jobToken === _btJobToken) setBacktestBusy(false);
  }
}

async function rankAll18() {
  const jobToken = ++_btJobToken;
  setBacktestBusy(true);
  try {
    const pool = getBacktestPool();
    if (pool.length < 2) {
      document.getElementById("bt-notes").textContent = "Need at least 2 draws loaded to rank strategies.";
      return;
    }
    const cfg = getBacktestConfig();
    const rows = [];

    for (let i = 0; i < STRATEGIES.length; i++) {
      if (jobToken !== _btJobToken) return;
      const s = STRATEGIES[i];
      document.getElementById("bt-notes").textContent = `Ranking ${i + 1}/${STRATEGIES.length} (${s.name}) across ${pool.length.toLocaleString()} draws...`;
      await yieldFrame();
      const sim = await simulateStrategyAsync(s.id, pool, cfg, jobToken);
      if (!sim || jobToken !== _btJobToken) return;
      rows.push(sim);
    }

    rows.sort((a, b) => (b.netPnl - a.netPnl) || (b.winRate - a.winRate));

    const top = rows[0];
    document.getElementById("bt-end-bank").textContent = top ? fmtN(top.endBank) : "---";
    const roiEl = document.getElementById("bt-roi");
    roiEl.textContent = top ? `${fmtN(top.netPnl)} (${top.roi.toFixed(1)}%)` : "---";
    roiEl.className = `v mono ${top && top.netPnl >= 0 ? "pos" : "neg"}`;
    document.getElementById("bt-wr").textContent = top ? `${top.winRate.toFixed(1)}%` : "---";
    document.getElementById("bt-maxdd").textContent = top ? `${top.maxDdPct.toFixed(1)}%` : "---";
    document.getElementById("bt-notes").textContent = `Ranked all 18 strategies over ${pool.length.toLocaleString()} draws (${cfg.mode.toUpperCase()} mode).`;

    document.getElementById("bt-thead-row").innerHTML = `
      <th>Rank</th><th>Strategy</th><th>Bets</th><th>Win %</th><th>Net P&amp;L</th><th>ROI %</th><th>Max DD %</th>
    `;
    document.getElementById("bt-tbody").innerHTML = rows.map((r, idx) => `
      <tr>
        <td class="mono">#${idx + 1}</td>
        <td>${r.name}</td>
        <td class="mono">${r.bets.toLocaleString()}</td>
        <td class="mono">${r.winRate.toFixed(1)}%</td>
        <td class="mono ${r.netPnl >= 0 ? "pos" : "neg"}">${fmtN(r.netPnl)}</td>
        <td class="mono ${r.roi >= 0 ? "pos" : "neg"}">${r.roi.toFixed(1)}%</td>
        <td class="mono">${r.maxDdPct.toFixed(1)}%</td>
      </tr>
    `).join("");
  } finally {
    if (jobToken === _btJobToken) setBacktestBusy(false);
  }
}

function renderDrawsSpace(listDesc) {
  const tbody = document.getElementById("draws-tbody");
  document.getElementById("draws-count-label").textContent = `${listDesc.length.toLocaleString()} draws loaded`;
  const slice = listDesc.slice(0, 150);
  if (!slice.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="muted">No draws available yet. Import a CSV/JSON file above or configure a live JSON/SSE feed.</td></tr>`;
    return;
  }
  tbody.innerHTML = slice.map(d => {
    const cc = d.color_counts || {};
    return `
      <tr>
        <td class="mono">#${d.draw_id}</td>
        <td>${(d.balls || []).map(b => `<span class="${ballBadgeClass(b)}">${b}</span>`).join("")}</td>
        <td class="mono">${d.sum} <span class="badge">${d.hilo}</span></td>
        <td class="mono">${cc.Red ?? 0} / ${cc.Blue ?? 0} / ${cc.Green ?? 0} / ${cc.Special49 ?? 0}</td>
        <td><span class="badge ${d.winning_color === "Draw" ? "gold" : ""}">${d.winning_color}</span></td>
      </tr>
    `;
  }).join("");
}

function mergeDrawsChronologically(incoming) {
  const byId = new Map();
  for (const d of drawsChrono) byId.set(String(d.draw_id), d);
  for (const d of incoming) byId.set(String(d.draw_id), d);

  drawsChrono = Array.from(byId.values()).sort((a, b) => {
    const na = Number(String(a.draw_id).replace(/\D+/g, ""));
    const nb = Number(String(b.draw_id).replace(/\D+/g, ""));
    if (!Number.isNaN(na) && !Number.isNaN(nb) && na !== nb) return na - nb;
    return String(a.draw_id).localeCompare(String(b.draw_id));
  });
  drawsDesc = [...drawsChrono].reverse();
  latestKnownDrawId = drawsDesc.length ? drawsDesc[0].draw_id : null;
  populateBacktestDrawSteps();
}

async function importDrawsFile() {
  const inp = document.getElementById("import-file");
  const keyEl = document.getElementById("import-admin-key");
  const statusEl = document.getElementById("import-status");
  if (!inp.files || !inp.files.length) {
    showToast("Choose a .csv, .txt, or .json file first");
    return;
  }

  const file = inp.files[0];
  const adminKey = (keyEl && keyEl.value.trim()) || localStorage.getItem("admin_api_key") || "";
  if (keyEl && keyEl.value.trim()) {
    localStorage.setItem("admin_api_key", keyEl.value.trim());
  }

  statusEl.textContent = "Uploading and saving draws to database...";
  const formData = new FormData();
  formData.append("file", file);

  try {
    const headers = adminKey ? { "X-Admin-Key": adminKey } : {};
    const res = await fetch("/api/draws/import", {
      method: "POST",
      headers,
      body: formData,
    });
    if (!res.ok) {
      const errText = await res.text();
      statusEl.textContent = `Server upload failed (${res.status}): ${errText}`;
      showToast(`Upload error (${res.status})`);
      return;
    }
    const result = await res.json();
    const text = await file.text();
    const incoming = parseDrawsText(text);
    if (incoming.length) {
      mergeDrawsChronologically(incoming);
      sessionStartIndex = 0;
      renderDrawsSpace(drawsDesc);
      refreshAdvisor();
    }
    statusEl.textContent = `Saved to DB: ${result.inserted.toLocaleString()} new draws inserted (${result.parsed.toLocaleString()} parsed) · Total in DB: ${result.total_draws.toLocaleString()}`;
    showToast(`Saved ${result.inserted.toLocaleString()} new draws`);
  } catch (err) {
    statusEl.textContent = `Upload error: ${err.message}`;
    showToast("Upload failed");
  }
}

function exportCSV() {
  const limit = Number(document.getElementById("export-limit").value || 10000);
  const rows = drawsDesc.slice(0, limit);
  const header = ["draw_id", "ball_1", "ball_2", "ball_3", "ball_4", "ball_5", "ball_6", "sum", "hilo", "winning_color"].join(",");
  const lines = [header, ...rows.map(d => [d.draw_id, ...(d.balls || []), d.sum, d.hilo, d.winning_color].join(","))];
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `49ja_draws_${rows.length}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

function exportPDF() {
  window.print();
}

function updateFeedStatusUI(health) {
  const statusEl = document.getElementById("status");
  const debugEl = document.getElementById("feed-debug");
  const count = health.total_draws ?? drawsChrono.length ?? 0;
  const latest = health.latest_draw_id || latestKnownDrawId || "---";
  const fetchInfo = health.fetch || {};

  if (fetchInfo.ok === false || (fetchInfo.error && count === 0)) {
    statusEl.textContent = `Feed Warning · ${count.toLocaleString()} draws · Latest #${latest}`;
    statusEl.className = "pill warn";
  } else {
    statusEl.textContent = `Live · ${count.toLocaleString()} draws · Latest #${latest}`;
    statusEl.className = "pill ok";
  }

  if (debugEl) {
    debugEl.textContent = fetchInfo.error
      ? `Feed note: ${fetchInfo.error}`
      : (fetchInfo.url ? `Feed active (${fetchInfo.url}) · Last parsed: ${fetchInfo.parsed_count ?? 0}` : "Manual/API import mode");
  }
}

async function loadDashboard() {
  try {
    const hRes = await fetch("/api/health");
    const health = hRes.ok ? await hRes.json() : {};
    let changed = false;

    if (!initialLoaded) {
      const dRes = await fetch("/api/draws?limit=50000");
      const dJson = dRes.ok ? await dRes.json() : {};
      const rawDraws = Array.isArray(dJson) ? dJson : (dJson.draws || []);
      const analyzed = rawDraws
        .map(d => analyzeDraw(d.draw_id ?? d.id, d.balls ?? d.numbers))
        .filter(Boolean);
      if (analyzed.length) mergeDrawsChronologically(analyzed);
      else populateBacktestDrawSteps();
      initialLoaded = true;
      changed = true;
    } else if (
      health.latest_draw_id &&
      (health.latest_draw_id !== latestKnownDrawId || Number(health.total_draws || 0) !== drawsChrono.length)
    ) {
      const q = latestKnownDrawId
        ? `/api/draws?limit=500&since_id=${encodeURIComponent(latestKnownDrawId)}`
        : "/api/draws?limit=500";
      const dRes = await fetch(q);
      const dJson = dRes.ok ? await dRes.json() : {};
      const rawDraws = Array.isArray(dJson) ? dJson : (dJson.draws || []);
      const analyzed = rawDraws
        .map(d => analyzeDraw(d.draw_id ?? d.id, d.balls ?? d.numbers))
        .filter(Boolean);
      if (analyzed.length) {
        mergeDrawsChronologically(analyzed);
        changed = true;
      }
    }

    updateFeedStatusUI(health);
    if (changed) {
      renderDrawsSpace(drawsDesc);
      refreshAdvisor();
    }
  } catch (e) {
    console.error(e);
    populateBacktestDrawSteps();
    const statusEl = document.getElementById("status");
    statusEl.textContent = "Sync error";
    statusEl.className = "pill warn";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const savedKey = localStorage.getItem("admin_api_key");
  const keyInp = document.getElementById("import-admin-key");
  if (savedKey && keyInp) keyInp.value = savedKey;

  populateStrategySelects();
  populateExportSteps();
  populateBacktestDrawSteps();
  loadDashboard();
  setInterval(loadDashboard, 15000);
});
