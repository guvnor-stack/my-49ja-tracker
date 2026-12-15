const FALLBACK_STRATEGIES = [
  { id: "dragon_cold_colour_15", num: 1, name: "Dragon Cold 15 (1.5x-175x)", market: "Dragon 15" },
  { id: "dragon_4d_flash_15", num: 2, name: "Dragon 4d Flash (1.5x-175x)", market: "Dragon 15" },
  { id: "dragon_6d_surge_15", num: 3, name: "Dragon 7d Surge (1.5x-175x)", market: "Dragon 15" },
  { id: "dragon_12d_cycle_15", num: 4, name: "Dragon 9d Cycle (1.5x-175x)", market: "Dragon 15" },
  { id: "dragon_cold_shield_15", num: 5, name: "Dragon Shield 15 (1.5x-175x)", market: "Dragon 15" },
  { id: "dragon_quantum_vault_15", num: 6, name: "Dragon Quantum 15 (1.5x-175x)", market: "Dragon 15" },
  { id: "dragon_turbo_apex_15", num: 7, name: "Dragon Turbo Apex (1.5x-175x)", market: "Dragon 15" },
  { id: "wincol_cold_snap", num: 8, name: "Win Colour Snap (3.80x)", market: "Total Colour Win" },
  { id: "rb0_hot_exhaust", num: 9, name: "Rainbow 0 Cold (12.00x)", market: "Rainbow 0" },
  { id: "rb2_vault_sniper", num: 10, name: "RB2 Precision Vault (1.50x)", market: "Rainbow 2+" },
  { id: "rb2_daily_bank_pro", num: 11, name: "RB2 Daily Bank Pro (1.50x)", market: "Rainbow 2+" },
  { id: "rb4_hot_surge", num: 12, name: "RB4 Hot Surge (12.00x)", market: "Rainbow 4+" },
  { id: "betzero3_sum_fade", num: 13, name: "Bet Zero 3 Trio (1.45x)", market: "Bet Zero 3" },
  { id: "betzero2_dual_exhaust", num: 14, name: "Bet Zero 2 Vault (1.25x)", market: "Bet Zero 2" },
  { id: "betzero2_hotcol_exhaust", num: 15, name: "BZ2 Hot-Col Vault (1.25x)", market: "Bet Zero 2" },
  { id: "betzero4_quad_exhaust", num: 16, name: "Bet Zero 4 Quad (1.65x)", market: "Bet Zero 4" },
  { id: "betzero3_daytime_banker", num: 17, name: "BZ3 Daytime Bank (1.45x)", market: "Bet Zero 3" },
  { id: "betzero2_ultra_exhaust", num: 18, name: "BZ2 Ultra 90% (1.25x)", market: "Bet Zero 2" },
];

let _loadedStrategies = FALLBACK_STRATEGIES;
let _strategiesLoaded = false;

function switchSpace(id) {
  document.querySelectorAll(".panel").forEach(p => p.classList.remove("active"));
  document.querySelectorAll(".tab-btn").forEach(t => t.classList.remove("active"));
  document.getElementById(id).classList.add("active");
  document.querySelector(`.tab-btn[data-space="${id}"]`).classList.add("active");
}

function getAdminHeaders(extra = {}) {
  const inp = document.getElementById("admin_api_key");
  const typed = inp ? inp.value.trim() : "";
  if (typed) localStorage.setItem("admin_api_key", typed);
  const key = typed || localStorage.getItem("admin_api_key") || "";
  return key ? { ...extra, "X-Admin-Key": key } : extra;
}

function getStrategyLabel(stratId) {
  if (!stratId || stratId === "auto_best") return "Auto Best (Highest Edge)";
  if (stratId === "custom") return "Custom Rule Builder";
  const found = _loadedStrategies.find(s => s.id === stratId);
  return found ? `#${found.num} ${found.name} (${found.market})` : stratId;
}

function updatePreviewStrategyHeader(stratId) {
  const el = document.getElementById("preview-active-strategy");
  if (el) {
    el.innerHTML = `Active Strategy: <strong>${getStrategyLabel(stratId)}</strong> <span class="mono">(${stratId || "auto_best"})</span>`;
  }
}

function toggleCustomBuilder() {
  const sel = document.getElementById("active_strategy_id").value;
  document.getElementById("custom-builder-box").style.display = sel === "custom" ? "block" : "none";
}

function onStrategySelectionChange() {
  toggleCustomBuilder();
  updatePreviewStrategyHeader(document.getElementById("active_strategy_id").value);
}

function setToast(msg) {
  ["toast-1", "toast-2", "toast-3"].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.textContent = msg;
  });
}

async function ensureStrategiesDropdown(selectedId) {
  if (!_strategiesLoaded) {
    try {
      const res = await fetch("/api/strategies");
      if (res.ok) {
        const json = await res.json();
        const arr = Array.isArray(json) ? json : (json.strategies || []);
        if (arr.length) {
          _loadedStrategies = arr;
          _strategiesLoaded = true;
        }
      }
    } catch (_) {}

    const sel = document.getElementById("active_strategy_id");
    let opts = `<option value="auto_best">Auto Best (Highest Edge)</option><option value="custom">Custom Rule Builder</option>`;
    opts += _loadedStrategies.map(s => `<option value="${s.id}">#${s.num} ${s.name} (${s.market})</option>`).join("");
    sel.innerHTML = opts;
  }

  const sel = document.getElementById("active_strategy_id");
  const finalVal = selectedId || "auto_best";
  if (!Array.from(sel.options).some(o => o.value === finalVal)) {
    const extra = document.createElement("option");
    extra.value = finalVal;
    extra.textContent = finalVal;
    sel.appendChild(extra);
  }
  sel.value = finalVal;
  toggleCustomBuilder();
  updatePreviewStrategyHeader(finalVal);
}

function renderPreviewBlock(ctrl, prev) {
  const activeStratId = (ctrl && ctrl.active_strategy_id) || document.getElementById("active_strategy_id").value || "auto_best";
  updatePreviewStrategyHeader(activeStratId);

  const sig = (prev && prev.signal) || {};
  const nextDraw = (prev && prev.next_draw_id) || "---";
  const stratDisplay = sig.strategy_name || getStrategyLabel(activeStratId);

  document.getElementById("preview-title").innerHTML =
    `Next Draw #${nextDraw} — <strong>${sig.status || "WAIT"}</strong> (${stratDisplay})`;
  document.getElementById("preview-detail").textContent = sig.status === "BET"
    ? `Market: ${sig.market} | Pick: ${sig.pick} | Stake: ₦${Number(prev.recommended_stake || 0).toLocaleString()} (${prev.reason || "OK"})`
    : (sig.near || (prev && prev.reason) || "Waiting for trigger conditions");
}

async function loadControlsAndPreview() {
  try {
    const [cRes, pRes, tRes] = await Promise.all([
      fetch("/api/controls"),
      fetch("/api/trader/preview"),
      fetch("/api/trader/tickets?limit=25"),
    ]);
    const ctrl = cRes.ok ? await cRes.json() : {};
    const prev = pRes.ok ? await pRes.json() : {};
    const tJson = tRes.ok ? await tRes.json() : [];
    const tickets = Array.isArray(tJson) ? tJson : (tJson.tickets || []);

    await ensureStrategiesDropdown(ctrl.active_strategy_id);

    document.getElementById("auto_trader_enabled").checked = !!ctrl.auto_trader_enabled;
    document.getElementById("session_locked").checked = !!ctrl.session_locked;
    document.getElementById("lock-reason-display").textContent = ctrl.lock_reason
      ? `Lock Reason: ${ctrl.lock_reason}`
      : `Stop-Loss Floor: ₦${Number(ctrl.stop_loss_floor || 0).toLocaleString()} | Consecutive Losses: ${ctrl.consecutive_losses || 0}`;

    if (ctrl.start_bankroll !== undefined) document.getElementById("start_bankroll").value = ctrl.start_bankroll;
    if (ctrl.current_bankroll !== undefined) document.getElementById("current_bankroll").value = ctrl.current_bankroll;
    if (ctrl.base_unit !== undefined) document.getElementById("base_unit").value = ctrl.base_unit;
    if (ctrl.staking_mode !== undefined) document.getElementById("staking_mode").value = ctrl.staking_mode;
    document.getElementById("drawdown_enabled").checked = !!ctrl.drawdown_enabled;
    document.getElementById("drawdown_from_peak").checked = !!ctrl.drawdown_from_peak;
    if (ctrl.stop_loss_pct !== undefined) document.getElementById("stop_loss_pct").value = ctrl.stop_loss_pct;
    document.getElementById("take_profit_enabled").checked = !!ctrl.take_profit_enabled;
    if (ctrl.take_profit_pct !== undefined) document.getElementById("take_profit_pct").value = ctrl.take_profit_pct;
    document.getElementById("loss_streak_enabled").checked = !!ctrl.loss_streak_enabled;
    if (ctrl.max_consecutive_losses !== undefined) document.getElementById("max_consecutive_losses").value = ctrl.max_consecutive_losses;
    document.getElementById("max_stake_enabled").checked = !!ctrl.max_stake_enabled;
    if (ctrl.max_stake_amt !== undefined) document.getElementById("max_stake_amt").value = ctrl.max_stake_amt;

    const webhookEl = document.getElementById("discord_webhook_url");
    if (webhookEl && ctrl.discord_webhook_configured && !webhookEl.value) {
      webhookEl.placeholder = "Configured on server (leave blank to keep)";
    }

    const cs = ctrl.custom_strategy || {};
    document.getElementById("cs_market").value = cs.market || "Rainbow 2+";
    document.getElementById("cs_window_short").value = cs.window_short ?? 6;
    document.getElementById("cs_max_short").value = cs.max_short ?? 8;
    document.getElementById("cs_min_gap").value = cs.min_gap ?? 3;

    renderPreviewBlock(ctrl, prev);

    document.getElementById("tickets-tbody").innerHTML = tickets.length
      ? tickets.map(t => `<tr>
          <td class="mono"><strong>#${t.draw_id}</strong></td>
          <td>${t.strategy_id}</td>
          <td>${t.market}</td>
          <td>${t.selection}</td>
          <td class="mono">₦${Number(t.stake || 0).toLocaleString()}</td>
          <td class="mono">₦${Number(t.payout || 0).toLocaleString()}</td>
          <td><span class="badge ${t.status === "WON" ? "ok" : (t.status === "LOST" ? "bad" : "")}">${t.status}</span></td>
        </tr>`).join("")
      : `<tr><td colspan="7" class="muted">No tickets generated yet.</td></tr>`;
  } catch (err) {
    console.error(err);
  }
}

async function saveSettings() {
  const selectedStrategyId = document.getElementById("active_strategy_id").value;
  const payload = {
    active_strategy_id: selectedStrategyId,
    auto_trader_enabled: document.getElementById("auto_trader_enabled").checked,
    session_locked: document.getElementById("session_locked").checked,
    start_bankroll: parseFloat(document.getElementById("start_bankroll").value),
    current_bankroll: parseFloat(document.getElementById("current_bankroll").value),
    base_unit: parseFloat(document.getElementById("base_unit").value),
    staking_mode: document.getElementById("staking_mode").value,
    drawdown_enabled: document.getElementById("drawdown_enabled").checked,
    drawdown_from_peak: document.getElementById("drawdown_from_peak").checked,
    stop_loss_pct: parseFloat(document.getElementById("stop_loss_pct").value),
    take_profit_enabled: document.getElementById("take_profit_enabled").checked,
    take_profit_pct: parseFloat(document.getElementById("take_profit_pct").value),
    loss_streak_enabled: document.getElementById("loss_streak_enabled").checked,
    max_consecutive_losses: parseInt(document.getElementById("max_consecutive_losses").value, 10),
    max_stake_enabled: document.getElementById("max_stake_enabled").checked,
    max_stake_amt: parseFloat(document.getElementById("max_stake_amt").value),
    custom_strategy: {
      market: document.getElementById("cs_market").value,
      window_short: parseInt(document.getElementById("cs_window_short").value, 10),
      max_short: parseInt(document.getElementById("cs_max_short").value, 10),
      min_gap: parseInt(document.getElementById("cs_min_gap").value, 10),
    },
  };

  const webhookVal = document.getElementById("discord_webhook_url").value.trim();
  if (webhookVal) payload.discord_webhook_url = webhookVal;

  const res = await fetch("/api/controls", {
    method: "POST",
    headers: getAdminHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });

  if (res.ok) {
    const saved = await res.json();
    const persistedId = (saved && saved.active_strategy_id) || selectedStrategyId;
    document.getElementById("active_strategy_id").value = persistedId;
    updatePreviewStrategyHeader(persistedId);
    setToast(`Saved controls (${getStrategyLabel(persistedId)}).`);
    await loadControlsAndPreview();
  } else {
    setToast(`Save error (${res.status}). Check Admin Key if enabled.`);
  }
}

async function sendTestTicket() {
  const res = await fetch("/api/trader/test-ticket", {
    method: "POST",
    headers: getAdminHeaders(),
  });
  if (!res.ok) {
    setToast(`Test ticket failed (${res.status}). Check Admin Key.`);
    return;
  }
  const data = await res.json();
  setToast(data.sent
    ? `Test ticket sent to Discord for Draw #${data.ticket.draw_id}`
    : `Created test ticket #${data.ticket.draw_id} (no Discord webhook set)`);
  await loadControlsAndPreview();
}

document.addEventListener("DOMContentLoaded", () => {
  const savedKey = localStorage.getItem("admin_api_key");
  const keyInp = document.getElementById("admin_api_key");
  if (savedKey && keyInp) keyInp.value = savedKey;

  loadControlsAndPreview();
  setInterval(loadControlsAndPreview, 15000);
});
