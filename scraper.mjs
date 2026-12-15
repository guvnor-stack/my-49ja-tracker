const DRAW_HISTORY_URL = 'https://logigames.bet9ja.com/Games/Balls49/DrawHistory';
const APP_URL = (process.env.APP_URL || 'https://my-49ja-tracker.onrender.com').replace(/\/+$/, '');
const ADMIN_API_KEY = (process.env.ADMIN_API_KEY || '').trim();
const RUN_MS = clampNumber(process.env.RUN_MS, 30_000, 280_000, 270_000);
const LOOP_MS = clampNumber(process.env.LOOP_MS, 15_000, 60_000, 20_000);
const FETCH_TIMEOUT_MS = 15_000;

const USER_AGENTS = [
  'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36',
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
];

function clampNumber(value, min, max, fallback) {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(min, Math.min(max, Math.trunc(n)));
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function normalizeNumbers(raw) {
  if (Array.isArray(raw)) {
    const nums = raw.map(Number).filter((n) => Number.isFinite(n) && n >= 1 && n <= 49);
    return [...new Set(nums)].slice(0, 6);
  }
  if (raw && typeof raw.dr === 'string') return normalizeNumbers(raw.dr.split(/[,\s]+/));
  if (raw && Array.isArray(raw.numbers)) return normalizeNumbers(raw.numbers);
  if (raw && Array.isArray(raw.balls)) return normalizeNumbers(raw.balls);
  return [];
}

function normalizeDraw(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const id = String(raw.id ?? raw.drawId ?? raw.draw_id ?? raw.ID ?? '').trim();
  if (!/^\d{6,8}$/.test(id)) return null;
  const numbers = normalizeNumbers(raw);
  if (numbers.length !== 6) return null;
  return { draw_id: id, balls: numbers };
}

function extractDraws(payload) {
  const rawDraws =
    payload?.draws ||
    payload?.data?.draws ||
    payload?.Data?.draws ||
    payload?.data ||
    payload?.Data ||
    payload?.results ||
    [];
  const seen = new Set();
  return (Array.isArray(rawDraws) ? rawDraws : [])
    .map(normalizeDraw)
    .filter((draw) => {
      if (!draw || seen.has(draw.draw_id)) return false;
      seen.add(draw.draw_id);
      return true;
    })
    .sort((a, b) => Number(b.draw_id) - Number(a.draw_id));
}

async function fetchWithTimeout(url, options = {}, timeoutMs = FETCH_TIMEOUT_MS) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...options, signal: controller.signal });
  } finally {
    clearTimeout(timeout);
  }
}

async function wakeAndGetLatestId() {
  try {
    const res = await fetchWithTimeout(`${APP_URL}/api/health`, { method: 'GET' }, 60_000);
    if (!res.ok) return null;
    const data = await res.json();
    console.log(`[49ja-scraper] Render awake. Current DB draws=${data.total_draws}, latest=#${data.latest_draw_id}`);
    return data.latest_draw_id ? String(data.latest_draw_id) : null;
  } catch (err) {
    console.warn(`[49ja-scraper] Wake check warning: ${err.message}`);
    return null;
  }
}

async function fetchDrawHistory() {
  let lastError = null;
  for (const userAgent of USER_AGENTS) {
    try {
      const response = await fetchWithTimeout(DRAW_HISTORY_URL, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'User-Agent': userAgent,
          Accept: 'application/json, text/plain, */*',
          'Accept-Language': 'en-US,en;q=0.9',
          'Cache-Control': 'no-cache',
          Pragma: 'no-cache',
          Origin: 'https://logigames.bet9ja.com',
          Referer: 'https://logigames.bet9ja.com/Games/Launcher?gameId=11000&provider=0&pff=1&skin=201&sid=',
        },
        body: JSON.stringify({ pff: 1, gameId: 11000, tmp: new Date().toISOString() }),
      });
      if (!response.ok) {
        lastError = new Error(`DrawHistory HTTP ${response.status}`);
        continue;
      }
      const draws = extractDraws(await response.json());
      if (draws.length) return draws;
      lastError = new Error('DrawHistory returned no usable draws');
    } catch (error) {
      lastError = error;
    }
  }
  throw lastError || new Error('DrawHistory fetch failed');
}

async function pushDrawsToSite(draws) {
  const headers = { 'Content-Type': 'application/json' };
  if (ADMIN_API_KEY) headers['X-Admin-Key'] = ADMIN_API_KEY;

  const response = await fetchWithTimeout(
    `${APP_URL}/api/draws/import`,
    {
      method: 'POST',
      headers,
      body: JSON.stringify({ draws }),
    },
    45_000
  );
  const text = await response.text();
  if (!response.ok) throw new Error(`Import HTTP ${response.status}: ${text.slice(0, 200)}`);
  return text.slice(0, 200);
}

console.log(`[49ja-scraper] starting -> target ${APP_URL} for ${RUN_MS / 1000}s`);
let lastTopId = await wakeAndGetLatestId();
const deadline = Date.now() + RUN_MS;
let pushes = 0;

while (Date.now() < deadline) {
  try {
    const draws = await fetchDrawHistory();
    const fresh = lastTopId
      ? draws.filter((d) => Number(d.draw_id) > Number(lastTopId))
      : draws;

    if (fresh.length > 0) {
      const chronological = [...fresh].sort((a, b) => Number(a.draw_id) - Number(b.draw_id));
      const reply = await pushDrawsToSite(chronological.slice(-200));
      pushes += 1;
      lastTopId = draws[0].draw_id;
      console.log(`[49ja-scraper] pushed ${chronological.length} new draw(s), top=#${lastTopId} -> ${reply}`);
    }
  } catch (error) {
    console.warn(`[49ja-scraper] cycle error: ${error.message}`);
  }
  await sleep(LOOP_MS);
}

console.log(`[49ja-scraper] run complete: ${pushes} pushes, last top draw #${lastTopId}`);
