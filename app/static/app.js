/* Orion Lumen — Clarity before capital */
const logEl = document.getElementById("log");
let providers = [];
let currentProposal = null;
let topIdeaId = null;

const money = (n) =>
  Number(n || 0).toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 2 });
const pct = (n) => `${Number(n || 0).toFixed(2)}%`;

function toast(msg, type = "ok") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  document.getElementById("toasts").appendChild(el);
  setTimeout(() => el.remove(), type === "err" ? 7000 : 4500);
}

/** Modal helper — false on cancel; { ok:true, values } on confirm. single: one button only */
function showModal({
  title,
  html,
  okText = "Confirm",
  cancelText = "Cancel",
  danger = false,
  single = false,
}) {
  return new Promise((resolve) => {
    const root = document.getElementById("modalRoot");
    document.getElementById("modalTitle").textContent = title || "Confirm";
    document.getElementById("modalBody").innerHTML = html || "";
    const ok = document.getElementById("modalOk");
    const cancel = document.getElementById("modalCancel");
    ok.textContent = okText;
    cancel.textContent = cancelText;
    ok.className = danger ? "btn-accent" : "btn-primary";
    cancel.classList.toggle("hidden", !!single);
    root.classList.remove("hidden");
    const done = (okClicked) => {
      const values = {};
      const liveIn = document.getElementById("modalLiveInput");
      if (liveIn) values.live = (liveIn.value || "").trim();
      root.classList.add("hidden");
      cancel.classList.remove("hidden");
      ok.onclick = null;
      cancel.onclick = null;
      if (!okClicked) {
        resolve(false);
        return;
      }
      resolve({ ok: true, values });
    };
    ok.onclick = () => done(true);
    cancel.onclick = () => done(false);
  });
}

function showReceipt(payload) {
  const mode = payload.mode || "paper";
  const lines = payload.lines || [];
  const swap = payload.swap_url
    ? `<div class="ok-box"><a href="${payload.swap_url}" target="_blank" rel="noopener" class="btn-primary" style="display:inline-block;text-decoration:none;padding:0.45rem 0.9rem">Sign / open swap in xPortal</a></div>`
    : "";
  const order = payload.order_id
    ? `<p><strong>Order id:</strong> <code>${payload.order_id}</code></p>`
    : "";
  showModal({
    title: payload.title || "Trade receipt",
    okText: "Done",
    cancelText: "Close",
    html: `
      <div class="${mode === "paper" ? "ok-box" : "risk-box"}">
        <strong>Mode: ${String(mode).toUpperCase()}</strong>
        ${payload.subtitle ? `<div>${payload.subtitle}</div>` : ""}
      </div>
      ${order}
      <ul>${lines.map((l) => `<li>${l}</li>`).join("")}</ul>
      ${swap}
      ${payload.note ? `<p class="meta">${payload.note}</p>` : ""}
    `,
  });
}

// Stabilize big $ numbers: never flash total↔cash on every 10s refresh
let _displayTotals = { total: null, cash: null, updatedAt: 0 };
const TOTALS_MIN_MS = 45_000; // only re-animate large total jumps this often

function updateStickyStrip({ total, cash, pnl, ret, live, force = false }) {
  const now = Date.now();
  const prevT = _displayTotals.total;
  const prevC = _displayTotals.cash;

  // Prefer stable total: ignore temporary tiny totals when we already show a large one
  let nextTotal = total;
  if (
    !force &&
    prevT != null &&
    total != null &&
    Number(prevT) > 50 &&
    Number(total) < Number(prevT) * 0.25
  ) {
    // Likely cash/stables mistaken for total — keep previous total
    nextTotal = prevT;
  } else if (
    !force &&
    prevT != null &&
    total != null &&
    Math.abs(Number(total) - Number(prevT)) / Math.max(Number(prevT), 1) < 0.01 &&
    now - _displayTotals.updatedAt < TOTALS_MIN_MS
  ) {
    // Tiny price noise — keep previous to avoid flicker
    nextTotal = prevT;
  }

  let nextCash = cash;
  if (
    !force &&
    prevC != null &&
    cash != null &&
    now - _displayTotals.updatedAt < TOTALS_MIN_MS &&
    Math.abs(Number(cash) - Number(prevC)) < 0.5
  ) {
    nextCash = prevC;
  }

  if (nextTotal != null) _displayTotals.total = Number(nextTotal);
  if (nextCash != null) _displayTotals.cash = Number(nextCash);
  if (force || nextTotal !== prevT || nextCash !== prevC) {
    _displayTotals.updatedAt = now;
  }

  const el = (id, v) => {
    const n = document.getElementById(id);
    if (n) n.textContent = v;
  };
  el("ssTotal", _displayTotals.total != null ? money(_displayTotals.total) : "—");
  el("ssCash", _displayTotals.cash != null ? money(_displayTotals.cash) : "—");
  // Big hero number always tracks total portfolio estimate (not free cash)
  const big = document.getElementById("equityBig");
  if (big && _displayTotals.total != null) {
    big.textContent = money(_displayTotals.total);
  }
  if (document.getElementById("ssPnl")) {
    const p = document.getElementById("ssPnl");
    p.textContent = pnl != null ? money(pnl) : "—";
    p.className = Number(pnl) >= 0 ? "pos" : "neg";
  }
  if (document.getElementById("ssRet")) {
    const r = document.getElementById("ssRet");
    r.textContent = ret != null ? `${Number(ret) >= 0 ? "+" : ""}${Number(ret).toFixed(2)}%` : "—";
    r.className = Number(ret) >= 0 ? "pos" : "neg";
  }
  const m = document.getElementById("ssMode");
  if (m) {
    m.textContent = live ? "LIVE" : "PAPER";
    m.className = live ? "neg" : "pos";
  }
}
function log(m, o) {
  logEl.textContent = `${new Date().toLocaleTimeString()} ${m}${o ? " " + JSON.stringify(o) : ""}\n` + logEl.textContent;
}
async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  let data = {};
  try {
    data = await res.json();
  } catch (_) {}
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || res.statusText));
  return data;
}
function setBusy(on) {
  document.getElementById("busyHint").classList.toggle("hidden", !on);
  ["btnBest", "btnArb", "btnStartBest", "btnExecuteSelected", "btnConnect"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.disabled = on;
  });
}
function withBusy(fn) {
  return async () => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast(e.message || String(e), "err");
      log("ERR", e.message);
    } finally {
      setBusy(false);
    }
  };
}

/* Providers + stables */
function currentProvider() {
  return providers.find((p) => p.id === document.getElementById("providerSelect").value) || providers[0];
}
function fillStables(list, selected) {
  const sel = document.getElementById("stableSelect");
  sel.innerHTML = (list || ["USDT"]).map((s) => `<option value="${s}" ${s === selected ? "selected" : ""}>${s}</option>`).join("");
}
function onProviderChange() {
  const p = currentProvider();
  fillStables(p.stables, p.default_stable);
  const ex = p.kind === "exchange";
  document.getElementById("keyWrap").classList.toggle("hidden", !ex);
  document.getElementById("secretWrap").classList.toggle("hidden", !ex);
  document.getElementById("addrWrap").classList.toggle("hidden", p.kind === "demo");
  document.getElementById("addrInput").placeholder =
    p.id === "xportal" ? "erd1… public only" : p.kind === "exchange" ? "optional label" : "0x… public only";
  document.getElementById("walletHint").textContent = p.blurb + (p.can_live ? " · Can go LIVE" : " · Practice only");
}
async function loadProviders() {
  providers = await api("/api/wallets/providers");
  const sel = document.getElementById("providerSelect");
  sel.innerHTML = providers.map((p) => `<option value="${p.id}">${p.name}</option>`).join("");
  sel.onchange = onProviderChange;
  onProviderChange();
}

// When true, refresh() must NOT re-collapse the connect form (user clicked Change)
let _connectPanelPinnedOpen = false;

document.getElementById("btnToggleConnect")?.addEventListener("click", () => {
  const body = document.getElementById("connectBody");
  const summary = document.getElementById("connectSummary");
  const btn = document.getElementById("btnToggleConnect");
  const opening = body.classList.contains("hidden");
  if (opening) {
    body.classList.remove("hidden");
    summary?.classList.add("hidden");
    _connectPanelPinnedOpen = true;
    if (btn) btn.textContent = "Done";
  } else {
    body.classList.add("hidden");
    summary?.classList.remove("hidden");
    _connectPanelPinnedOpen = false;
    if (btn) btn.textContent = "Change";
  }
});

document.getElementById("btnConnect").onclick = withBusy(async () => {
  const p = currentProvider();
  const body = {
    provider: p.id,
    quote_asset: document.getElementById("stableSelect").value,
    address: document.getElementById("addrInput").value || null,
    starting_balance: Number(document.getElementById("balInput").value || 10000),
    api_key: document.getElementById("apiKeyInput").value || null,
    api_secret: document.getElementById("apiSecretInput").value || null,
  };
  const w = await api("/api/wallet/connect", { method: "POST", body: JSON.stringify(body) });
  toast(`Connected ${w.provider} · ${w.quote_asset}`);
  // Collapse form after a successful connect
  _connectPanelPinnedOpen = false;
  await refresh();
});
document.getElementById("btnDisconnect").onclick = withBusy(async () => {
  await api("/api/wallet/disconnect", { method: "POST" });
  toast("Disconnected");
  await refresh();
});
document.getElementById("stableSelect").onchange = withBusy(async () => {
  const q = document.getElementById("stableSelect").value;
  try {
    await api("/api/session/quote", { method: "POST", body: JSON.stringify({ quote_asset: q }) });
    toast(`Stable: ${q}`);
    await refresh();
  } catch (e) {
    /* wallet not connected yet — ok */
  }
});

/* LIVE toggle — full risk modal */
function applyLiveUi(live) {
  const badge = document.getElementById("liveBadge");
  const toggle = document.getElementById("liveToggle");
  const label = document.getElementById("liveToggleLabel");
  const status = document.getElementById("liveStatusText");
  const bar = document.getElementById("liveBar");
  const help = document.getElementById("liveHelpLine");
  const ssMode = document.getElementById("ssMode");
  if (toggle) toggle.checked = !!live;
  if (badge) {
    badge.textContent = live ? "LIVE ON" : "PAPER";
    badge.className = "chip " + (live ? "chip-live" : "chip-paper");
  }
  if (label) label.textContent = live ? "LIVE trading is ON" : "Enable LIVE trading";
  if (status) {
    status.textContent = live ? "Mode: LIVE (real money path)" : "Mode: PAPER (safe practice)";
    status.className = "live-status-text " + (live ? "on" : "off");
  }
  if (bar) bar.classList.toggle("is-live", !!live);
  if (help) {
    help.innerHTML = live
      ? "<strong style='color:#fca5a5'>LIVE is ON</strong> — red badge is correct. Trades use real path (xPortal sign / CEX API). Flip switch off to return to paper."
      : "Flip the switch → type <strong>LIVE</strong> in the popup → badge turns red <strong>LIVE ON</strong>. Green badge = paper only.";
  }
  if (ssMode) {
    ssMode.textContent = live ? "LIVE" : "PAPER";
    ssMode.className = live ? "neg" : "pos";
  }
}

document.getElementById("liveToggle").onchange = async (e) => {
  const on = e.target.checked;
  if (on) {
    let checklist = {};
    try {
      checklist = await api("/api/live/checklist");
    } catch (_) {}
    const steps = (checklist.steps || [])
      .map((s) => `<li>${s.ok ? "✓" : "✗"} ${s.label}</li>`)
      .join("");
    const safety = checklist.safety || {};
    const modalRes = await showModal({
      title: "Enable LIVE trading?",
      danger: true,
      okText: "I understand — enable LIVE",
      html: `
        <div class="risk-box">
          <strong>What can go wrong</strong>
          <ul>
            <li>You can lose money — markets move fast.</li>
            <li>Fees and slippage reduce profit (especially arb).</li>
            <li><strong>Cross-exchange is NOT atomic</strong> — buy may succeed and sell fail.</li>
            <li>xPortal LIVE: you sign each swap in xPortal (xExchange path).</li>
            <li>Binance/Kraken LIVE: API market orders — withdrawals must stay OFF.</li>
          </ul>
        </div>
        <p><strong>Safety caps:</strong> min $${safety.live_min_notional ?? 5} · max $${safety.live_max_notional ?? 250} per LIVE order.</p>
        <ul>${steps}</ul>
        <p>Type the word <strong>LIVE</strong> in the box below (exactly), then press the red button:</p>
        <input id="modalLiveInput" class="modal-input" placeholder="Type LIVE here" autocomplete="off" autofocus />
      `,
    });
    const typed = String(modalRes?.values?.live || "")
      .trim()
      .toUpperCase();
    if (!modalRes || typed !== "LIVE") {
      e.target.checked = false;
      applyLiveUi(false);
      toast(
        typed && typed !== "LIVE"
          ? `You typed "${typed}" — must be exactly LIVE`
          : "LIVE not enabled — cancelled or empty box",
        "err"
      );
      return;
    }
    try {
      const sess = await api("/api/session/live", {
        method: "POST",
        body: JSON.stringify({ enabled: true, confirm_text: "LIVE" }),
      });
      if (!sess.live_enabled) {
        throw new Error("Server did not enable LIVE — try again");
      }
      applyLiveUi(true);
      toast("LIVE ON — red badge means real money path is active", "err");
      await showModal({
        title: "LIVE is ON",
        single: true,
        okText: "Got it",
        html: `<div class="risk-box">
          <strong>Red badge = LIVE ON</strong><br/>
          Green PAPER = practice only.<br/>
          xPortal: Sign in wallet · CEX: needs API keys in Settings.
        </div>`,
      });
    } catch (err) {
      e.target.checked = false;
      applyLiveUi(false);
      toast(err.message || String(err), "err");
    }
  } else {
    await api("/api/session/live", { method: "POST", body: JSON.stringify({ enabled: false }) });
    applyLiveUi(false);
    toast("Back to PAPER (safe practice)");
  }
  await refresh();
};

/* Ideas */
function ideaActionLabel(c) {
  const a = String(c.action || "").toLowerCase();
  if (c.risk_reason === "no_short_paper_spot" || a === "sell" || a === "short") return "STAY FLAT";
  if (a === "close") return "CLOSE";
  if (a === "buy" || a === "long") return "BUY";
  return (a || "HOLD").toUpperCase();
}

function fmtInvTime(iso) {
  if (!iso) return "—";
  const s = String(iso).replace("T", " ");
  return s.length >= 16 ? `${s.slice(0, 16)} UTC` : s;
}

function liveLevelsFor(c) {
  const slPct = Number(document.querySelector(`.fld-sl[data-id="${c.id}"]`)?.value || (c.stop_loss_pct || 0.02) * 100) / 100;
  const tpPct = Number(document.querySelector(`.fld-tp[data-id="${c.id}"]`)?.value || (c.take_profit_pct || 0.04) * 100) / 100;
  const entry = Number(c.entry_price_est || c.price || 0);
  const act = String(c.action || "buy").toLowerCase();
  if (!entry) return { entry: null, sl: c.stop_loss_price, tp: c.take_profit_price };
  if (act === "close" || act === "sell") {
    return { entry, sl: entry * (1 + slPct), tp: entry * (1 - tpPct) };
  }
  return { entry, sl: entry * (1 - slPct), tp: entry * (1 + tpPct) };
}

function applyIdeaChart(c) {
  if (!c || !c.symbol) return;
  const range = c.chart_range || { "15m": "1d", "1h": "1d", "4h": "1w", "1d": "1m" }[c.signal_tf] || "1w";
  const lv = liveLevelsFor(c);
  window._chartLevels = { symbol: c.symbol, entry: lv.entry, sl: lv.sl, tp: lv.tp };
  const sel = document.getElementById("chartSymbol");
  if (sel) {
    if (![...sel.options].some((o) => o.value === c.symbol)) {
      const opt = document.createElement("option");
      opt.value = c.symbol;
      opt.textContent = c.symbol;
      sel.appendChild(opt);
    }
    sel.value = c.symbol;
  }
  loadChart(c.symbol, range);
}

function confirmLine(c) {
  if (c.confirm_sentence) return c.confirm_sentence;
  const coin = (c.symbol || "?").replace(/\/.*/, "");
  const act = String(c.action || "").toLowerCase();
  const side = act === "close" ? "CLOSE" : act === "buy" || act === "long" ? "LONG" : "FLAT";
  const label = c.horizon_label || "Swing";
  const tf = c.signal_tf || "4h";
  const hold = String(c.expected_hold || "1d–5d").replace("1d–5d", "1–5d");
  return `${coin} ${side} · ${label} ${tf} · hold ${hold} · dead if ${tf} close beyond SL or after ${fmtInvTime(c.invalidation_at)}`;
}

function renderIdeas(p) {
  currentProposal = p;
  topIdeaId = null;
  const root = document.getElementById("ideaCards");
  root.innerHTML = "";
  document.getElementById("btnExecuteSelected").disabled = true;
  document.getElementById("btnStartBest").disabled = true;
  if (!p || p.empty) {
    document.getElementById("sizingNote").textContent = "No ideas yet.";
    return;
  }
  const sz = p.sizing || {};
  const srcChip =
    p.source === "rule_based_fallback" || p.source === "rules"
      ? "Rules (1h RSI)"
      : p.source === "grok"
        ? "Grok"
        : p.source || "";
  document.getElementById("proposalMeta").textContent = `${srcChip} · ${p.regime || ""}`;
  document.getElementById("sizingNote").textContent =
    `Equity ${money(sz.equity)} · cash ${money(sz.cash)} · stable ${(p.wallet && p.wallet.quote_asset) || ""} · edit amount/SL/TP then start`;

  const selectable = (p.candidates || []).filter((c) => c.selectable);
  if (selectable[0]) topIdeaId = selectable[0].id;

  (p.candidates || []).forEach((c) => {
    const card = document.createElement("div");
    card.className = "idea-card " + (c.selectable ? "allowed" : "blocked");
    const coin = (c.symbol || "").replace(/\/.*/, "");
    const sl = ((c.stop_loss_pct || 0.02) * 100).toFixed(1);
    const tp = ((c.take_profit_pct || 0.04) * 100).toFixed(1);
    const slip = ((c.slippage_pct || 0.001) * 100).toFixed(2);
    const isTop = c.id === topIdeaId;
    const noShort = c.risk_reason === "no_short_paper_spot";
    const srcLabel = c.source_label || (c.source === "grok" ? "Grok" : c.source === "rule_based_fallback" ? `Rules (${c.indicators_tf || "1h"} RSI)` : "Grok");
    const hz = c.horizon_label || "Swing";
    const tf = c.signal_tf || "4h";
    card.innerHTML = `
      <div class="idea-card-top">
        <h3>
          <input type="checkbox" class="idea-check" data-id="${c.id}" ${c.selectable && (isTop || c.selected_default) ? "checked" : ""} ${c.selectable ? "" : "disabled"} />
          ${isTop ? "★ " : ""}${c.kind || "trade"} ${coin} ${ideaActionLabel(c)}
        </h3>
        <span>
          <span class="chip chip-soft">${srcLabel}</span>
          <span class="chip">${hz} · ${tf}</span>
          <span class="muted small">${pct((c.confidence || 0) * 100)} conf</span>
        </span>
      </div>
      <div class="idea-meta">
        <div><span class="k">Entry</span><span class="v">${c.entry_price_est != null ? Number(c.entry_price_est).toLocaleString() : "—"}</span></div>
        <div><span class="k">Stop</span><span class="v neg">${c.stop_loss_price != null ? Number(c.stop_loss_price).toLocaleString() : "—"}</span></div>
        <div><span class="k">Target</span><span class="v pos">${c.take_profit_price != null ? Number(c.take_profit_price).toLocaleString() : "—"}</span></div>
        <div><span class="k">Risk</span><span class="v neg">${money(c.risk_usdt)}</span></div>
        <div><span class="k">Reward</span><span class="v pos">${money(c.reward_usdt)}</span></div>
        <div><span class="k">R:R</span><span class="v">${c.risk_reward ?? "—"}</span></div>
        <div><span class="k">Signal TF</span><span class="v">${tf}</span></div>
        <div><span class="k">Hold</span><span class="v">${c.expected_hold || "—"}</span></div>
        <div><span class="k">Invalidates</span><span class="v">${c.invalidation_bars || "—"}×${tf} · ${fmtInvTime(c.invalidation_at)}</span></div>
      </div>
      <div class="idea-controls">
        <label>Amount <input type="number" class="fld-amount" data-id="${c.id}" value="${c.amount_usdt || 0}" ${c.selectable ? "" : "disabled"} /></label>
        <label>SL% <input type="number" class="fld-sl" data-id="${c.id}" value="${sl}" step="0.1" ${c.selectable ? "" : "disabled"} /></label>
        <label>TP% <input type="number" class="fld-tp" data-id="${c.id}" value="${tp}" step="0.1" ${c.selectable ? "" : "disabled"} /></label>
        <label>Slip% <input type="number" class="fld-slip" data-id="${c.id}" value="${slip}" step="0.01" ${c.selectable ? "" : "disabled"} /></label>
      </div>
      <p class="idea-summary">${noShort ? "No short — paper spot desk. Stay flat." : c.trade_summary || c.rationale || ""}</p>`;
    card.addEventListener("click", () => applyIdeaChart(c));
    card.querySelector(".idea-check")?.addEventListener("change", (ev) => {
      if (ev.target.checked) applyIdeaChart(c);
    });
    ["fld-sl", "fld-tp"].forEach((cls) => {
      card.querySelector(`.${cls}`)?.addEventListener("input", () => applyIdeaChart(c));
    });
    root.appendChild(card);
  });
  document.getElementById("btnExecuteSelected").disabled = !selectable.length;
  document.getElementById("btnStartBest").disabled = !topIdeaId;
  const focus = (p.candidates || []).find((c) => c.id === topIdeaId) || (p.candidates || [])[0];
  if (focus) applyIdeaChart(focus);
}

function collectOverrides(ids) {
  return ids.map((id) => ({
    id,
    amount_usdt: Number(document.querySelector(`.fld-amount[data-id="${id}"]`)?.value || 0),
    stop_loss_pct: Number(document.querySelector(`.fld-sl[data-id="${id}"]`)?.value || 2) / 100,
    take_profit_pct: Number(document.querySelector(`.fld-tp[data-id="${id}"]`)?.value || 4) / 100,
    slippage_pct: Number(document.querySelector(`.fld-slip[data-id="${id}"]`)?.value || 0.1) / 100,
  }));
}
function selectedIds() {
  return Array.from(document.querySelectorAll(".idea-check:checked:not(:disabled)")).map((el) => el.dataset.id);
}

document.getElementById("btnBest").onclick = withBusy(async () => {
  toast("Fetching best ideas…");
  const p = await api("/api/ideas", { method: "POST" });
  renderIdeas(p);
  toast(`${(p.candidates || []).filter((c) => c.selectable).length} ready`);
});
document.getElementById("btnArb").onclick = withBusy(async () => {
  const a = await api("/api/arbitrage/scan", { method: "POST" });
  document.getElementById("arbMini").textContent = a.blurb || "Arb done";
  toast(a.blurb || "Arb scan done");
});
document.getElementById("btnStartBest").onclick = withBusy(async () => {
  if (!currentProposal?.id || !topIdeaId) return;
  // ensure top checked
  document.querySelectorAll(".idea-check").forEach((el) => {
    el.checked = el.dataset.id === topIdeaId;
  });
  await startSelected();
});
document.getElementById("btnExecuteSelected").onclick = withBusy(startSelected);
document.getElementById("btnRejectAll").onclick = withBusy(async () => {
  if (!currentProposal?.id) return;
  await api(`/api/proposals/${currentProposal.id}/reject`, { method: "POST" });
  currentProposal = null;
  document.getElementById("ideaCards").innerHTML = "";
  toast("Skipped");
});

async function startSelected() {
  if (!currentProposal?.id) {
    toast("Press Best ideas first", "err");
    return;
  }
  const ids = selectedIds();
  if (!ids.length) {
    toast("Tick an idea", "err");
    return;
  }
  const overrides = collectOverrides(ids);
  const live = document.getElementById("liveToggle").checked;
  const detail = ids
    .map((id) => {
      const c = (currentProposal.candidates || []).find((x) => x.id === id) || {};
      const o = overrides.find((x) => x.id === id) || {};
      const act = String(c.action || "").toLowerCase();
      const side =
        act === "close" ? "CLOSE LONG" : act === "buy" || act === "long" ? "LONG BUY" : "STAY FLAT";
      return `<p><strong>${side}</strong> — ${confirmLine(c)}<br/>${money(o.amount_usdt)} · SL ${((o.stop_loss_pct || 0) * 100).toFixed(1)}% · TP ${((o.take_profit_pct || 0) * 100).toFixed(1)}%</p>`;
    })
    .join("");
  const go = await showModal({
    title: live ? "Confirm LIVE trades" : "Confirm paper trades",
    danger: live,
    okText: live ? "Start LIVE" : "Start paper",
    html: `<div class="${live ? "risk-box" : "ok-box"}"><strong>${live ? "REAL MONEY" : "Practice money"}</strong> — ${ids.length} trade(s)</div>${detail}`,
  });
  if (!go) return;
  const r = await api(`/api/proposals/${currentProposal.id}/execute`, {
    method: "POST",
    body: JSON.stringify({ selected_ids: ids, overrides }),
  });
  const filled = (r.results || []).filter((x) => x.fill?.status === "filled");
  toast(`Started ${filled.length} · ${live ? "LIVE" : "paper"}`);
  // Build receipt from first filled + any xportal swap
  const lines = [];
  let swap_url = null;
  let order_id = null;
  let mode = live ? "live" : "paper";
  filled.forEach((x) => {
    const f = x.fill || {};
    const t = x.ticket || {};
    mode = f.mode || mode;
    if (f.swap_url) swap_url = f.swap_url;
    const meta = f.meta || {};
    if (f.live?.order?.id) order_id = f.live.order.id;
    if (f.live?.live_order_id) order_id = f.live.live_order_id;
    if (meta.live_order_id) order_id = meta.live_order_id;
    lines.push(
      `${x.candidate?.symbol || "?"} ${x.candidate?.action || ""} · ${money(t.amount_usdt || x.candidate?.amount_usdt || 0)} · mode ${f.mode || "?"}`
    );
    if (f.instructions) f.instructions.forEach((i) => lines.push(i));
  });
  if (filled.length) {
    await showReceipt({
      title: "Trade receipt",
      mode,
      order_id,
      swap_url,
      lines: lines.length ? lines : ["Filled"],
      note: mode === "xportal_guided" ? "Complete the swap in xPortal, then mark intent Done in Wallet." : "",
    });
  }
  // Store SL/TP for chart overlays from user overrides (not pre-edit card)
  if (overrides[0] && currentProposal) {
    const cand = (currentProposal.candidates || []).find((c) => c.id === overrides[0].id);
    if (cand) {
      const lv = liveLevelsFor({ ...cand, id: overrides[0].id });
      window._chartLevels = {
        symbol: cand.symbol,
        entry: lv.entry || cand.entry_price_est || cand.price,
        sl: lv.sl,
        tp: lv.tp,
      };
    }
  }
  currentProposal = null;
  document.getElementById("ideaCards").innerHTML = "";
  await refresh();
}

/* Manual */
function manualBody() {
  const fd = new FormData(document.getElementById("manualForm"));
  return {
    symbol: String(fd.get("symbol")),
    action: String(fd.get("action")),
    amount_usdt: Number(fd.get("amount_usdt")),
    stop_loss_pct: Number(fd.get("stop_loss_pct")) / 100,
    take_profit_pct: Number(fd.get("take_profit_pct")) / 100,
    slippage_pct: Number(fd.get("slippage_pct")) / 100,
  };
}
document.getElementById("btnPreview").onclick = withBusy(async () => {
  const p = await api("/api/trade/preview", { method: "POST", body: JSON.stringify(manualBody()) });
  document.getElementById("manualPreview").textContent = p.trade_summary + `\nRisk ${money(p.risk_usdt)} / Reward ${money(p.reward_usdt)}`;
});
document.getElementById("manualForm").onsubmit = async (e) => {
  e.preventDefault();
  setBusy(true);
  try {
    const live = document.getElementById("liveToggle").checked;
    if (!confirm(`${live ? "LIVE" : "PAPER"} place manual bet?`)) return;
    const r = await api("/api/trade/manual", { method: "POST", body: JSON.stringify(manualBody()) });
    document.getElementById("manualPreview").textContent = r.trade_ticket?.trade_summary || "ok";
    toast(`Manual ${r.mode || "paper"} filled`);
    const tt = r.trade_ticket || {};
    window._chartLevels = {
      symbol: tt.symbol || manualBody().symbol,
      entry: tt.entry_price_est,
      sl: tt.stop_loss_price,
      tp: tt.take_profit_price,
    };
    await showReceipt({
      title: "Manual trade receipt",
      mode: r.mode || "paper",
      order_id: r.fill?.live?.order?.id || r.fill?.meta?.live_order_id,
      swap_url: r.swap_url || r.fill?.swap_url,
      lines: [tt.trade_summary || "Filled", ...(r.instructions || r.fill?.instructions || [])],
      note: r.mode === "xportal_guided" ? "Sign in xPortal, then mark intent Done in Wallet." : "",
    });
    await refresh();
    const sym = document.getElementById("chartSymbol")?.value;
    if (sym) loadChart(sym, chartRange);
  } catch (err) {
    toast(err.message, "err");
  } finally {
    setBusy(false);
  }
};

document.getElementById("xaiForm").onsubmit = async (e) => {
  e.preventDefault();
  const api_key = new FormData(e.target).get("api_key");
  try {
    await api("/api/settings/xai-key", { method: "POST", body: JSON.stringify({ api_key }) });
    toast("Grok key saved");
    e.target.reset();
    await refresh();
  } catch (err) {
    toast(err.message, "err");
  }
};

document.getElementById("exKeyForm").onsubmit = async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target).entries());
  try {
    await api("/api/keys", { method: "POST", body: JSON.stringify(body) });
    toast(`Saved ${body.exchange_id} key (encrypted on this PC)`);
    e.target.reset();
    await loadCrossVenues();
    await refreshSavedKeys();
  } catch (err) {
    toast(err.message, "err");
  }
};

async function refreshSavedKeys() {
  const el = document.getElementById("savedKeys");
  if (!el) return;
  try {
    const keys = await api("/api/keys");
    if (!keys || !keys.length) {
      el.textContent = "Saved keys: none yet — add Binance or Kraken above for CEX LIVE.";
      return;
    }
    el.innerHTML =
      "Saved keys: " +
      keys
        .map((k) => `<strong>${k.exchange_id}</strong>${k.label ? ` (${k.label})` : ""}`)
        .join(" · ");
  } catch (_) {
    el.textContent = "Saved keys: could not load";
  }
}

function drawEquityTimeline(curve) {
  const canvas = document.getElementById("equityCanvas");
  const hover = document.getElementById("equityHover");
  const set = (id, v) => {
    const n = document.getElementById(id);
    if (n) n.textContent = v;
  };
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const cssW = canvas.clientWidth || 480;
  const cssH = 160;
  canvas.width = cssW * dpr;
  canvas.height = cssH * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cssW, cssH);

  const pts = (curve || []).map((c) => ({
    equity: Number(c.equity || 0),
    at: c.created_at || "",
  }));
  if (pts.length < 2) {
    set("eqCount", String(pts.length));
    set("eqFirst", pts[0] ? money(pts[0].equity) : "—");
    set("eqLast", pts[0] ? money(pts[0].equity) : "—");
    set("eqDelta", "—");
    ctx.fillStyle = "#94a3b8";
    ctx.font = "12px Inter,sans-serif";
    const msg =
      pts.length === 1
        ? `Only one reading so far: ${money(pts[0].equity)}. Press Sync xPortal again later to draw a line.`
        : "No history yet. Press Sync xPortal (or trade) — each Sync adds one point on this line.";
    // word wrap simple
    const words = msg.split(" ");
    let line = "";
    let y = 36;
    words.forEach((w) => {
      const test = line ? `${line} ${w}` : w;
      if (ctx.measureText(test).width > cssW - 24) {
        ctx.fillText(line, 12, y);
        line = w;
        y += 16;
      } else line = test;
    });
    if (line) ctx.fillText(line, 12, y);
    if (hover) {
      hover.textContent =
        "This chart = how rich your whole wallet is over time (BTC+EGLD+everything), not individual coins.";
    }
    return;
  }

  const slice = pts.slice(-80);
  const vals = slice.map((p) => p.equity);
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = max - min || 1;
  // room for Y-axis title + value labels
  const pad = { l: 54, r: 10, t: 22, b: 28 };
  const plotW = cssW - pad.l - pad.r;
  const plotH = cssH - pad.t - pad.b;
  const xAt = (i) => pad.l + (i / (slice.length - 1)) * plotW;
  const yAt = (v) => pad.t + (1 - (v - min) / span) * plotH;

  // title on chart
  ctx.fillStyle = "#e2e8f0";
  ctx.font = "bold 11px Inter,sans-serif";
  ctx.fillText("Total wallet value in USD  (all coins combined)", pad.l, 14);

  // grid
  ctx.strokeStyle = "rgba(148,163,184,0.12)";
  ctx.lineWidth = 1;
  for (let g = 0; g < 3; g++) {
    const y = pad.t + (plotH * g) / 2;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(cssW - pad.r, y);
    ctx.stroke();
  }

  // area fill
  ctx.beginPath();
  slice.forEach((p, i) => {
    const x = xAt(i);
    const y = yAt(p.equity);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.lineTo(xAt(slice.length - 1), pad.t + plotH);
  ctx.lineTo(xAt(0), pad.t + plotH);
  ctx.closePath();
  ctx.fillStyle = "rgba(56,189,248,0.12)";
  ctx.fill();

  // line
  ctx.beginPath();
  slice.forEach((p, i) => {
    const x = xAt(i);
    const y = yAt(p.equity);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = "#38bdf8";
  ctx.lineWidth = 2.5;
  ctx.stroke();

  // start + end dots with labels
  const first = slice[0];
  const last = slice[slice.length - 1];
  ctx.fillStyle = "#94a3b8";
  ctx.beginPath();
  ctx.arc(xAt(0), yAt(first.equity), 3.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "#34d399";
  ctx.beginPath();
  ctx.arc(xAt(slice.length - 1), yAt(last.equity), 4.5, 0, Math.PI * 2);
  ctx.fill();

  // Y labels = dollars
  ctx.fillStyle = "#94a3b8";
  ctx.font = "10px Inter,sans-serif";
  ctx.fillText(money(max), 2, pad.t + 4);
  ctx.fillText(money(min), 2, pad.t + plotH);
  // X labels
  ctx.fillText("Start (older)", pad.l, cssH - 8);
  ctx.fillText("Now →", cssW - 44, cssH - 8);
  // small annotation near end
  ctx.fillStyle = "#34d399";
  ctx.font = "bold 10px Inter,sans-serif";
  const endLabel = money(last.equity);
  ctx.fillText(endLabel, Math.max(pad.l, xAt(slice.length - 1) - 36), yAt(last.equity) - 8);

  const delta = last.equity - first.equity;
  const deltaPct = first.equity ? (delta / first.equity) * 100 : 0;
  set("eqCount", `${slice.length} readings`);
  set("eqFirst", money(first.equity));
  set("eqLast", money(last.equity));
  set(
    "eqDelta",
    `${delta >= 0 ? "up " : "down "}${money(Math.abs(delta))} (${deltaPct >= 0 ? "+" : ""}${deltaPct.toFixed(2)}%)`
  );
  const dEl = document.getElementById("eqDelta");
  if (dEl) dEl.className = delta >= 0 ? "pos" : "neg";

  canvas.onmousemove = (ev) => {
    const rect = canvas.getBoundingClientRect();
    const mx = ev.clientX - rect.left;
    const idx = Math.round(((mx - pad.l) / plotW) * (slice.length - 1));
    if (idx < 0 || idx >= slice.length || !hover) return;
    const p = slice[idx];
    const when = (p.at || "").replace("T", " ").slice(0, 16);
    hover.textContent = `At ${when || "this time"}: total wallet was ${money(p.equity)} (all coins added together).`;
  };
  canvas.onmouseleave = () => {
    if (hover) {
      hover.textContent =
        "Blue line = total $ of everything you hold (BTC + EGLD + …). Goes up/down when prices change or you Sync.";
    }
  };
  if (hover) {
    hover.textContent =
      "Blue line = total $ of everything you hold (BTC + EGLD + …). Goes up/down when prices change or you Sync.";
  }
}

/* Cross-exchange A→B */
async function loadCrossVenues() {
  const venues = await api("/api/cross/venues");
  const opts = venues
    .map((v) => `<option value="${v.id}">${v.name}${v.has_api_key ? " ✓key" : ""}</option>`)
    .join("");
  document.getElementById("buyVenue").innerHTML = opts;
  document.getElementById("sellVenue").innerHTML = opts;
  // default different venues
  const buy = document.getElementById("buyVenue");
  const sell = document.getElementById("sellVenue");
  if (buy.options.length > 1) sell.selectedIndex = Math.min(1, sell.options.length - 1);
}

function crossBody() {
  const fd = new FormData(document.getElementById("crossForm"));
  return {
    symbol: String(fd.get("symbol")),
    buy_venue: String(fd.get("buy_venue")),
    sell_venue: String(fd.get("sell_venue")),
    amount_quote: Number(fd.get("amount_quote")),
    fee_pct_each: Number(fd.get("fee_pct_each")),
    slippage_pct: Number(fd.get("slippage_pct")),
  };
}

document.getElementById("btnCrossPreview").onclick = withBusy(async () => {
  const p = await api("/api/cross/preview", { method: "POST", body: JSON.stringify(crossBody()) });
  document.getElementById("crossPreview").textContent =
    p.summary +
    `\nGross ${money(p.gross_pnl)} · fees ${money(p.fees)} · net ${money(p.net_pnl)} (${pct(p.net_pnl_pct)})` +
    `\n${p.worth_it ? "Looks profitable after fees" : "Not worth it after fees/slip"}`;
});

document.getElementById("crossForm").onsubmit = async (e) => {
  e.preventDefault();
  setBusy(true);
  try {
    const live = document.getElementById("liveToggle").checked;
    const body = crossBody();
    if (
      !confirm(
        `${live ? "LIVE dual-exchange" : "PAPER"}: buy ${body.symbol} on ${body.buy_venue}, sell on ${body.sell_venue} for ${money(body.amount_quote)}?`
      )
    )
      return;
    const r = await api("/api/cross/execute", { method: "POST", body: JSON.stringify(body) });
    document.getElementById("crossPreview").textContent =
      `${r.result_label}\n${r.trade?.summary || ""}\nmode=${r.mode}`;
    toast(r.result_label || "Cross trade done");
    await refresh();
  } catch (err) {
    toast(err.message, "err");
  } finally {
    setBusy(false);
  }
};
document.getElementById("btnStopApp").onclick = async () => {
  if (!confirm("Stop app?")) return;
  try {
    await api("/api/app/stop", { method: "POST" });
  } catch (_) {}
  document.body.innerHTML = "<div style='padding:2rem;background:#0b1020;color:#fff;font-family:Segoe UI'><h1>Stopped</h1></div>";
};

/* Full wallet panel */
async function renderWalletFull() {
  const w = await api("/api/wallet/full?history_limit=80");
  const panel = document.getElementById("walletPanel");
  if (!w.connected) {
    panel.classList.add("hidden");
    toast("Connect a wallet first", "err");
    return;
  }
  panel.classList.remove("hidden");
  const v = w.value || {};
  const perf = w.performance || {};
  const onchain = w.onchain_assets || [];
  document.getElementById("walletValueGrid").innerHTML = `
    <div class="cell"><span class="k">Total value</span><span class="v">${money(v.total)}</span></div>
    <div class="cell"><span class="k">Cash free (stables)</span><span class="v">${money(v.cash)}</span></div>
    <div class="cell"><span class="k">On-chain coins</span><span class="v">${money(v.onchain_total || 0)}</span></div>
    <div class="cell"><span class="k">Open positions</span><span class="v">${money(v.holdings)}</span></div>
    <div class="cell"><span class="k">Unrealized</span><span class="v ${Number(v.unrealized_pnl)>=0?"pos":"neg"}">${money(v.unrealized_pnl)}</span></div>
    <div class="cell"><span class="k">All-time Δ</span><span class="v ${Number(v.all_time_return)>=0?"pos":"neg"}">${money(v.all_time_return)} (${pct(v.all_time_return_pct)})</span></div>
    <div class="cell"><span class="k">Win rate</span><span class="v">${pct((perf.win_rate||0)*100)}</span></div>
    <div class="cell"><span class="k">Trades</span><span class="v">${perf.trades||0} (W${perf.wins||0}/L${perf.losses||0})</span></div>
  `;
  const htb = document.querySelector("#holdTable tbody");
  htb.innerHTML = "";
  // Prefer on-chain asset rows (all coins) for xPortal / watch wallets
  if (onchain.length) {
    onchain.forEach((h) => {
      const val = Number(h.usd_value || 0);
      const amt = Number(h.amount || 0);
      const tick = (h.ticker || h.asset || "").toString();
      htb.innerHTML += `<tr>
        <td><strong>${tick}</strong><div class="meta">${amt} · ${h.price_source || ""}</div></td>
        <td>${money(val)}</td>
        <td>${h.allocation_pct || 0}%</td>
        <td>${h.usd_price ? Number(h.usd_price).toLocaleString(undefined,{maximumFractionDigits:6}) : "—"}</td></tr>`;
    });
  } else {
    htb.innerHTML += `<tr><td>CASH</td><td>${money(v.cash)}</td><td>${v.cash_allocation_pct||0}%</td><td>—</td></tr>`;
  }
  (w.holdings || []).forEach((h) => {
    const pnl = Number(h.unrealized_pnl || 0);
    htb.innerHTML += `<tr>
      <td>${(h.symbol||"").replace(/\/.*/,"")} <span class="meta">open pos</span></td>
      <td>${money(h.market_value)}</td>
      <td>${h.allocation_pct||0}%</td>
      <td class="${pnl>=0?"pos":"neg"}">${money(pnl)}</td></tr>`;
  });
  // BTC note when connected to xPortal without WBTC / native BTC
  if (w.btc_note) {
    htb.innerHTML += `<tr><td colspan="4" class="meta" style="color:#fbbf24;white-space:normal;padding:0.6rem 0.4rem">${w.btc_note}</td></tr>`;
  }
  // Prefill linked multi-chain addresses (remembered forever)
  try {
    const metaAddr = (w.wallet && w.wallet.btc_address) || "";
    const btcLast = (w.wallet && w.wallet.btc_last) || {};
    const inp = document.getElementById("btcAddrInput");
    if (inp && metaAddr) inp.value = metaAddr;
    const st = document.getElementById("btcLinkStatus");
    if (st && metaAddr) {
      st.textContent = btcLast.btc != null
        ? `BTC auto-linked · ${btcLast.btc} BTC · ${money(btcLast.usd_value || 0)} · refreshes every Sync`
        : `BTC address saved · ${metaAddr}`;
    }
    // chain book status
    api("/api/xportal/chains").then((ch) => {
      const book = ch.book || {};
      const el = document.getElementById("chainBookStatus");
      if (el) {
        const parts = Object.entries(book).map(([k, v]) => `${k}: ${String(v).slice(0, 12)}…`);
        el.textContent = parts.length
          ? `Auto-refresh chains: ${parts.join(" · ")}`
          : "No extra chains linked yet (MultiversX still auto-syncs).";
      }
      if (book.ethereum) {
        const e = document.getElementById("ethAddrInput");
        if (e && !e.value) e.value = book.ethereum;
      }
    }).catch(() => {});
  } catch (_) {}
  if ((w.buyable_markets || []).length) {
    const markets = w.buyable_markets.map((m) => m.base).join(", ");
    htb.innerHTML += `<tr><td colspan="4" class="meta">Can buy with free cash: ${markets} (ideas / manual — not the same as holding BTC already)</td></tr>`;
  }
  if (!onchain.length && !(w.holdings || []).length) {
    htb.innerHTML += `<tr><td colspan="4" class="meta">No holdings yet — Sync xPortal or trade</td></tr>`;
  }
  const hist = document.querySelector("#histTable tbody");
  hist.innerHTML = "";
  (w.trade_history || []).forEach((t) => {
    const pnl = Number(t.pnl || 0);
    const mode = (t.meta || {}).mode || t.mode || "";
    hist.innerHTML += `<tr>
      <td>${(t.created_at||"").slice(5,16).replace("T"," ")}</td>
      <td>${t.side}</td>
      <td>${(t.symbol||"").replace(/\/.*/,"")}</td>
      <td>${money(t.notional)}</td>
      <td class="${pnl>=0?"pos":"neg"}">${money(pnl)}</td>
      <td>${mode}</td></tr>`;
  });
  // Portfolio value over time — clear line chart (total USD after each Sync/trade)
  drawEquityTimeline(w.equity_curve || []);
  const ww = w.wallet || {};
  document.getElementById("walletMeta").textContent =
    `${ww.provider} · ${ww.address || ""} · synced ${ww.synced_at || "—"} · ${ww.live_enabled ? "LIVE" : "paper"}`;

  const alerts = await api("/api/alerts?limit=20").catch(() => []);
  const ul = document.getElementById("alertList");
  ul.innerHTML = alerts.length
    ? alerts.map((a) => `<li>[${(a.created_at||"").slice(11,16)}] ${a.title} — ${a.body || ""}</li>`).join("")
    : "<li>No alerts yet (SL/TP auto-closes will show here)</li>";

  // Pie + bar = allocation by coin (all on-chain assets), not one giant cash block
  let pieSlices = (w.allocation || []).map((a) => ({
    label: a.label,
    value: Number(a.value || 0),
  })).filter((s) => s.value > 0);
  if (!pieSlices.length) {
    pieSlices = [{ label: "Cash", value: Number(v.cash || 0) }];
    (w.holdings || []).forEach((h) => {
      pieSlices.push({
        label: String(h.symbol || "").split("/")[0],
        value: Number(h.market_value || 0),
      });
    });
    pieSlices = pieSlices.filter((s) => s.value > 0);
  }
  drawPie(document.getElementById("pieChart"), pieSlices);
  drawBars(
    document.getElementById("barChart"),
    pieSlices.map((s) => ({ label: s.label, value: s.value }))
  );

  // xPortal intents
  try {
    const intents = await api("/api/xportal/intents");
    const itb = document.querySelector("#intentTable tbody");
    if (itb) {
      itb.innerHTML = "";
      (intents || []).forEach((it) => {
        const tr = document.createElement("tr");
        tr.innerHTML = `<td>${it.id}</td><td>${it.side}</td><td>${(it.symbol||"").replace(/\/.*/,"")}</td>
          <td>${money(it.amount_quote)}</td><td>${it.status}</td>
          <td>
            ${it.swap_url ? `<a class="btn-primary" style="display:inline-block;text-decoration:none;padding:0.25rem 0.5rem;font-size:0.75rem" href="${it.swap_url}" target="_blank" rel="noopener">Sign in xPortal</a>` : ""}
            ${it.status !== "completed" ? `<button type="button" class="btn-text btn-intent-done" data-id="${it.id}">Done</button>` : ""}
          </td>`;
        itb.appendChild(tr);
      });
      document.querySelectorAll(".btn-intent-done").forEach((btn) => {
        btn.onclick = withBusy(async () => {
          await api(`/api/xportal/intents/${btn.dataset.id}/complete`, { method: "POST" });
          toast("Intent marked done + balances re-synced");
          await renderWalletFull();
          await refresh();
        });
      });
    }
  } catch (_) {}
}

document.getElementById("btnWallet").onclick = withBusy(async () => {
  await renderWalletFull();
  document.getElementById("walletPanel").scrollIntoView({ behavior: "smooth" });
});
document.getElementById("btnCloseWallet").onclick = () => {
  document.getElementById("walletPanel").classList.add("hidden");
};
document.getElementById("btnExport").onclick = () => {
  window.open("/api/wallet/export.csv", "_blank");
};
document.getElementById("btnExportXlsx").onclick = () => {
  window.open("/api/wallet/export.xlsx", "_blank");
};
document.getElementById("btnExportPdf").onclick = () => {
  window.open("/api/wallet/export.pdf", "_blank");
};
document.getElementById("btnSyncXportal").onclick = withBusy(async () => {
  const r = await api("/api/xportal/sync", { method: "POST" });
  toast(r.note || `Synced $${r.total_usd}`);
  if (r.has_btc) toast(`BTC included: $${(r.bitcoin && r.bitcoin.usd_value) || "—"}`);
  await refresh();
  await renderWalletFull();
});

document.getElementById("btnLinkBtc")?.addEventListener("click", withBusy(async () => {
  const btc_address = (document.getElementById("btcAddrInput")?.value || "").trim();
  if (!btc_address) {
    toast("Paste your Bitcoin receive address from xPortal first", "err");
    return;
  }
  const r = await api("/api/xportal/btc-address", {
    method: "POST",
    body: JSON.stringify({ btc_address }),
  });
  const btc = r.bitcoin || {};
  const st = document.getElementById("btcLinkStatus");
  if (st) {
    st.textContent = `Saved forever · ${btc.address || btc_address} · ${btc.btc ?? "—"} BTC · ${money(btc.usd_value || 0)} · auto on every Sync`;
  }
  toast(`BTC saved: ${btc.btc ?? "—"} BTC (${money(btc.usd_value || 0)}) — auto-refreshes`);
  await refresh();
  await renderWalletFull();
}));

document.getElementById("btnLinkEth")?.addEventListener("click", withBusy(async () => {
  const address = (document.getElementById("ethAddrInput")?.value || "").trim();
  if (!address) {
    toast("Paste Ethereum receive address from xPortal", "err");
    return;
  }
  const r = await api("/api/xportal/chain-address", {
    method: "POST",
    body: JSON.stringify({ chain: "ethereum", address }),
  });
  toast("Ethereum address saved — auto on every Sync");
  const st = document.getElementById("chainBookStatus");
  if (st) st.textContent = `Chains linked: ${Object.keys(r.book || {}).join(", ")}`;
  await refresh();
  await renderWalletFull();
}));

// Tool tabs (uncompressed panels)
document.querySelectorAll(".tool-tab").forEach((tab) => {
  tab.onclick = () => {
    document.querySelectorAll(".tool-tab").forEach((t) => t.classList.remove("active"));
    document.querySelectorAll(".tool-panel").forEach((p) => p.classList.remove("active"));
    tab.classList.add("active");
    const panel = document.getElementById(`tool-${tab.dataset.tool}`);
    if (panel) panel.classList.add("active");
  };
});

function drawPie(canvas, slices) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  const total = slices.reduce((s, x) => s + x.value, 0) || 1;
  let angle = -Math.PI / 2;
  const cx = w / 2;
  const cy = h / 2 + 6;
  const r = Math.min(w, h) * 0.32;
  const colors = ["#22c55e", "#38bdf8", "#a78bfa", "#fbbf24", "#f87171", "#94a3b8", "#2dd4bf"];
  slices.forEach((sl, i) => {
    const slice = (sl.value / total) * Math.PI * 2;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, r, angle, angle + slice);
    ctx.closePath();
    ctx.fillStyle = colors[i % colors.length];
    ctx.fill();
    angle += slice;
  });
  // legend
  ctx.font = "11px Inter, sans-serif";
  slices.forEach((sl, i) => {
    const y = 14 + i * 14;
    ctx.fillStyle = colors[i % colors.length];
    ctx.fillRect(8, y - 8, 10, 10);
    ctx.fillStyle = "#94a3b8";
    ctx.fillText(`${sl.label} ${((sl.value / total) * 100).toFixed(0)}%`, 22, y);
  });
}

function drawBars(canvas, bars) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (!bars.length) return;
  const max = Math.max(...bars.map((b) => b.value), 1);
  const gap = 8;
  const bw = (w - gap * (bars.length + 1)) / bars.length;
  bars.forEach((b, i) => {
    const bh = (b.value / max) * (h - 36);
    const x = gap + i * (bw + gap);
    const y = h - 20 - bh;
    ctx.fillStyle = "#38bdf8";
    ctx.fillRect(x, y, bw, bh);
    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px Inter, sans-serif";
    ctx.fillText(b.label.slice(0, 6), x, h - 6);
  });
}
document.getElementById("btnCheckSL").onclick = withBusy(async () => {
  const r = await api("/api/wallet/check-levels", { method: "POST" });
  toast(r.closed?.length ? `Closed ${r.closed.length} by SL/TP` : "No levels hit");
  await refresh();
  await renderWalletFull();
});

async function refresh() {
  const [health, dash, market] = await Promise.all([
    api("/api/health"),
    api("/api/dashboard"),
    api("/api/market"),
  ]);
  // Mission band from health (brand API)
  if (health.product_full) {
    const n = document.getElementById("missionName");
    if (n) n.textContent = health.product_full;
  }
  if (health.tagline) {
    const t = document.getElementById("missionTag");
    if (t) t.textContent = health.tagline;
  }
  if (health.mission_detail || health.mission) {
    const m = document.getElementById("missionText");
    if (m) m.textContent = health.mission_detail || health.mission;
  }
  if (health.ui_promise) {
    const p = document.getElementById("missionPromise");
    if (p) p.textContent = health.ui_promise;
  }
  const w = dash.wallet;
  const sess = dash.session || health.session || {};
  document.getElementById("walletBadge").textContent = w ? `${w.provider}` : "No wallet";
  document.getElementById("walletBadge").className = "chip " + (w ? "ok" : "warn");
  document.getElementById("xaiBadge").textContent = health.has_xai ? "Grok on" : "Demo brain";
  document.getElementById("xaiBadge").className = "chip " + (health.has_xai ? "ok" : "warn");
  const live = !!(sess.live_enabled || w?.live_enabled);
  applyLiveUi(live);
  // Do NOT set equityBig to dash.cash — only total portfolio (stabilized in updateStickyStrip)
  document.getElementById("quoteTag").textContent = sess.quote_asset || w?.quote_asset || "USDT";
  document.getElementById("statusLine").textContent = w
    ? `${w.provider} · total est. · free cash ${money(dash.cash)} · ${live ? "LIVE" : "paper"}`
    : "Connect → Best ideas → Start top";

  // Collapse connect when wallet linked — unless user pinned it open via Change
  const connectBody = document.getElementById("connectBody");
  const connectSummary = document.getElementById("connectSummary");
  const btnToggleConnect = document.getElementById("btnToggleConnect");
  if (w) {
    connectSummary.textContent = `Connected · ${w.provider} · ${w.quote_asset || "USDT"} · ${live ? "LIVE" : "paper"}`;
    btnToggleConnect.classList.remove("hidden");
    if (_connectPanelPinnedOpen) {
      connectBody.classList.remove("hidden");
      connectSummary.classList.add("hidden");
      btnToggleConnect.textContent = "Done";
    } else {
      connectBody.classList.add("hidden");
      connectSummary.classList.remove("hidden");
      btnToggleConnect.textContent = "Change";
    }
    if (w.stables) fillStables(w.stables, w.quote_asset);
  } else {
    _connectPanelPinnedOpen = false;
    connectBody.classList.remove("hidden");
    connectSummary.classList.add("hidden");
    btnToggleConnect.classList.add("hidden");
    btnToggleConnect.textContent = "Change";
  }

  const msel = document.getElementById("manualSymbol");
  const csel = document.getElementById("chartSymbol");
  const dsel = document.getElementById("dcaSymbol");
  const syms = dash.symbols || market.symbols || [];
  msel.innerHTML = syms.map((s) => `<option value="${s}">${s}</option>`).join("");
  if (dsel) dsel.innerHTML = msel.innerHTML;
  const prevChart = csel.value;
  csel.innerHTML = syms.map((s) => `<option value="${s}">${s}</option>`).join("");
  if (prevChart && syms.includes(prevChart)) csel.value = prevChart;
  const chartSym = csel.value || syms[0];
  // Avoid reloading chart every refresh tick if same symbol already drawn
  if (!chartData || chartData.symbol !== chartSym || chartData.range !== chartRange) {
    loadChart(chartSym, chartRange);
  }

  // Sticky strip + hero: total = full portfolio estimate; cash = free stables only
  const openPnl0 = (dash.open_pnl || {}).unrealized_total ?? (dash.stats || {}).unrealized_pnl ?? 0;
  // Prefer max(dash.equity, last shown) so a lagging API never flashes cash-as-total
  const dashTotal = Math.max(
    Number(dash.equity || 0),
    Number((w && w.balance_usdt) || 0),
    Number(_displayTotals.total || 0)
  );
  updateStickyStrip({
    total: dashTotal > 0 ? dashTotal : dash.equity,
    cash: dash.cash,
    pnl: openPnl0,
    ret: _displayTotals.ret ?? null,
    live,
  });
  if (w) {
    // Full multi-chain total is authoritative; throttle so it doesn't thrash every 10s
    const now = Date.now();
    const due = now - (_displayTotals.fullFetchAt || 0) > 30_000 || !_displayTotals.total;
    if (due) {
      _displayTotals.fullFetchAt = now;
      api("/api/wallet/full?history_limit=5")
        .then((fw) => {
          const v = fw.value || {};
          const fullTotal = Number(v.total ?? dash.equity);
          document.getElementById("retTag").textContent =
            v.all_time_return_pct != null
              ? `${Number(v.all_time_return_pct) >= 0 ? "+" : ""}${Number(v.all_time_return_pct).toFixed(2)}% all-time`
              : "";
          document.getElementById("retTag").className =
            "muted small " + (Number(v.all_time_return || 0) >= 0 ? "pos" : "neg");
          _displayTotals.ret = v.all_time_return_pct;
          updateStickyStrip({
            total: fullTotal,
            cash: v.cash ?? dash.cash,
            pnl: v.unrealized_pnl ?? openPnl0,
            ret: v.all_time_return_pct,
            live,
            force: true, // accept authoritative full-wallet total
          });
        })
        .catch(() => {});
    }
  }

  const openPnl = dash.open_pnl || {};
  const st = dash.stats || {};
  document.getElementById("openPnlTag").textContent =
    `unrealized ${money(openPnl.unrealized_total || st.unrealized_pnl || 0)} · ` +
    `${openPnl.open_winning || 0} winning / ${openPnl.open_losing || 0} losing`;

  const ptb = document.querySelector("#posTable tbody");
  ptb.innerHTML = "";
  (dash.active_trades || []).forEach((p) => {
    const pnl = Number(p.unrealized_pnl || 0);
    const pnlPct = Number(p.unrealized_pnl_pct || 0);
    const plan = p.plan_label || [p.horizon_label || p.horizon, p.signal_tf].filter(Boolean).join(" ") || "—";
    const slTxt = p.stop_loss_price != null ? Number(p.stop_loss_price).toLocaleString() : "—";
    const tpTxt = p.take_profit_price != null ? Number(p.take_profit_price).toLocaleString() : "—";
    const tr = document.createElement("tr");
    tr.style.cursor = "pointer";
    tr.title = "Load chart with this plan's SL/TP";
    tr.innerHTML = `<td><strong>${p.symbol.replace(/\/.*/, "")}</strong></td>
      <td>${p.mark_price != null ? Number(p.mark_price).toLocaleString() : "—"}</td>
      <td class="${pnl >= 0 ? "pos" : "neg"}">${money(pnl)}</td>
      <td class="${pnlPct >= 0 ? "pos" : "neg"}">${pnlPct.toFixed(1)}%</td>
      <td>${plan}</td>
      <td class="neg">${slTxt}</td>
      <td class="pos">${tpTxt}</td>
      <td class="${p.result === "winning" ? "pos" : p.result === "losing" ? "neg" : ""}">${p.result_label || "—"}</td>
      <td>
        <button type="button" class="btn-text btn-trail" data-sym="${p.symbol}">Trail</button>
        <button type="button" class="btn-text btn-close" data-sym="${p.symbol}">Close</button>
      </td>`;
    tr.addEventListener("click", (ev) => {
      if (ev.target.closest("button")) return;
      const range = p.chart_range || { "15m": "1d", "1h": "1d", "4h": "1w", "1d": "1m" }[p.signal_tf] || "1w";
      window._chartLevels = {
        symbol: p.symbol,
        entry: p.entry_price,
        sl: p.stop_loss_price,
        tp: p.take_profit_price,
      };
      const sel = document.getElementById("chartSymbol");
      if (sel) sel.value = p.symbol;
      loadChart(p.symbol, range);
    });
    ptb.appendChild(tr);
  });
  document.querySelectorAll(".btn-close").forEach((btn) => {
    btn.onclick = withBusy(async () => {
      const go = await showModal({
        title: `Close ${btn.dataset.sym}?`,
        okText: "Close position",
        html: `<p>Realize open P&L for this position now.</p>`,
      });
      if (!go) return;
      const r = await api("/api/trade/manual", {
        method: "POST",
        body: JSON.stringify({
          symbol: btn.dataset.sym,
          action: "close",
          amount_usdt: 0,
          stop_loss_pct: 0.02,
          take_profit_pct: 0.04,
          slippage_pct: 0.001,
        }),
      });
      toast("Closed — P&L realized");
      await showReceipt({
        title: "Close receipt",
        mode: r.mode || r.fill?.mode || "paper",
        order_id: r.fill?.live?.order?.id || r.fill?.meta?.live_order_id,
        swap_url: r.swap_url || r.fill?.swap_url,
        lines: [r.trade_ticket?.trade_summary || `Closed ${btn.dataset.sym}`],
      });
      await refresh();
    });
  });
  document.querySelectorAll(".btn-trail").forEach((btn) => {
    btn.onclick = withBusy(async () => {
      const raw = prompt("Trailing stop % from high (e.g. 2)", "2");
      if (raw == null) return;
      const trail_pct = Number(raw) / 100;
      if (!(trail_pct > 0 && trail_pct < 0.5)) {
        toast("Invalid trail %", "err");
        return;
      }
      await api("/api/trailing", {
        method: "POST",
        body: JSON.stringify({ symbol: btn.dataset.sym, trail_pct }),
      });
      toast(`Trailing stop ${(trail_pct * 100).toFixed(1)}% on`);
      await refresh();
    });
  });

  const btb = document.querySelector("#betsTable tbody");
  btb.innerHTML = "";
  (dash.history || []).slice(0, 12).forEach((b) => {
    const m = b.meta || {};
    const pnl = Number(b.pnl || 0);
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${(b.created_at || "").slice(5, 16).replace("T", " ")}</td>
      <td>${(b.symbol || "").replace(/\/.*/, "")}</td><td>${b.side}</td>
      <td>${money(b.notional)}</td>
      <td class="${pnl >= 0 ? "pos" : "neg"}">${money(pnl)}</td>
      <td>${m.mode || b.mode || "paper"}</td>`;
    btb.appendChild(tr);
  });

  try {
    const xh = await api("/api/cross/history?limit=15");
    const xtb = document.querySelector("#crossHistTable tbody");
    if (xtb) {
      xtb.innerHTML = "";
      (xh || []).forEach((t) => {
        const net = Number(t.net_pnl || 0);
        const tr = document.createElement("tr");
        tr.innerHTML = `<td>${(t.created_at || "").slice(5, 16).replace("T", " ")}</td>
          <td>${(t.symbol || "").replace(/\/.*/, "")}</td>
          <td>${t.buy_venue}→${t.sell_venue}</td>
          <td class="${net >= 0 ? "pos" : "neg"}">${money(net)}</td>
          <td>${t.mode}</td>`;
        xtb.appendChild(tr);
      });
    }
  } catch (_) {}

  const pending = await api("/api/proposals/pending").catch(() => ({ empty: true }));
  if (pending && !pending.empty && pending.status === "pending") renderIdeas(pending);
}

let chartRange = "1w";
let chartData = null;

function drawInteractiveChart(canvas, data) {
  if (!canvas || !data) return;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const cssW = canvas.clientWidth || 420;
  const showRsi = document.getElementById("chartRsi")?.checked !== false;
  const showVol = document.getElementById("chartVol")?.checked !== false;
  const cssH = showRsi || showVol ? 220 : 180;
  canvas.width = cssW * dpr;
  canvas.height = cssH * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const w = cssW;
  const h = cssH;
  ctx.clearRect(0, 0, w, h);
  const closes = data.closes || [];
  const highs = data.highs || closes;
  const lows = data.lows || closes;
  const volumes = data.volumes || [];
  const rsiArr = data.rsi || [];
  if (closes.length < 2) {
    ctx.fillStyle = "#94a3b8";
    ctx.font = "12px Inter,sans-serif";
    ctx.fillText("No chart data", 12, 24);
    return;
  }
  const subH = (showRsi ? 36 : 0) + (showVol ? 28 : 0);
  const pad = { l: 8, r: 8, t: 14, b: 8 + subH };
  const lv = window._chartLevels;
  let min = Math.min(...lows);
  let max = Math.max(...highs);
  if (lv && lv.symbol === data.symbol) {
    [lv.entry, lv.sl, lv.tp].forEach((v) => {
      if (v != null && Number(v) > 0) {
        min = Math.min(min, Number(v));
        max = Math.max(max, Number(v));
      }
    });
  }
  const span = max - min || 1;
  const plotW = w - pad.l - pad.r;
  const plotH = h - pad.t - pad.b;
  const xAt = (i) => pad.l + (i / (closes.length - 1)) * plotW;
  const yAt = (price) => pad.t + (1 - (price - min) / span) * plotH;

  ctx.strokeStyle = "rgba(148,163,184,0.12)";
  ctx.lineWidth = 1;
  for (let i = 0; i < 4; i++) {
    const y = pad.t + (plotH * i) / 3;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(w - pad.r, y);
    ctx.stroke();
  }

  const step = Math.max(1, Math.floor(closes.length / 80));
  const cw = Math.max(1.5, (plotW / (closes.length / step)) * 0.55);
  for (let i = 0; i < closes.length; i += step) {
    const o = i > 0 ? closes[i - 1] : closes[i];
    const c = closes[i];
    const hi = highs[i] ?? c;
    const lo = lows[i] ?? c;
    const upC = c >= o;
    ctx.strokeStyle = upC ? "#34d399" : "#f87171";
    ctx.fillStyle = upC ? "rgba(52,211,153,0.7)" : "rgba(248,113,113,0.7)";
    const x = xAt(i);
    ctx.beginPath();
    ctx.moveTo(x, yAt(hi));
    ctx.lineTo(x, yAt(lo));
    ctx.stroke();
    const top = yAt(Math.max(o, c));
    const bot = yAt(Math.min(o, c));
    ctx.fillRect(x - cw / 2, top, cw, Math.max(1, bot - top));
  }

  const up = (data.change_pct || 0) >= 0;
  ctx.strokeStyle = up ? "rgba(52,211,153,0.85)" : "rgba(248,113,113,0.85)";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  closes.forEach((c, i) => {
    const x = xAt(i);
    const y = yAt(c);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();

  if (lv && lv.symbol === data.symbol) {
    const drawLevel = (price, color, label) => {
      if (price == null || !(Number(price) > 0)) return;
      const y = yAt(Number(price));
      ctx.strokeStyle = color;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(pad.l, y);
      ctx.lineTo(w - pad.r, y);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = color;
      ctx.font = "10px Inter,sans-serif";
      ctx.fillText(`${label} ${Number(price).toLocaleString()}`, pad.l + 4, y - 3);
    };
    drawLevel(lv.entry, "#38bdf8", "Entry");
    drawLevel(lv.sl, "#f87171", "SL");
    drawLevel(lv.tp, "#34d399", "TP");
  }

  // Volume bars (bottom strip)
  let yCursor = pad.t + plotH + 4;
  if (showVol && volumes.length) {
    const vmax = Math.max(...volumes, 1);
    const vh = 24;
    for (let i = 0; i < volumes.length; i += step) {
      const bh = (volumes[i] / vmax) * vh;
      ctx.fillStyle = "rgba(56,189,248,0.35)";
      ctx.fillRect(xAt(i) - cw / 2, yCursor + vh - bh, cw, Math.max(1, bh));
    }
    ctx.fillStyle = "#64748b";
    ctx.font = "9px Inter,sans-serif";
    ctx.fillText("Vol", pad.l, yCursor + 10);
    yCursor += vh + 4;
  }

  // RSI strip
  if (showRsi && rsiArr.some((v) => v != null)) {
    const rh = 32;
    const rTop = yCursor;
    const rAt = (v) => rTop + (1 - v / 100) * rh;
    ctx.strokeStyle = "rgba(148,163,184,0.2)";
    ctx.beginPath();
    ctx.moveTo(pad.l, rAt(30));
    ctx.lineTo(w - pad.r, rAt(30));
    ctx.moveTo(pad.l, rAt(70));
    ctx.lineTo(w - pad.r, rAt(70));
    ctx.stroke();
    ctx.strokeStyle = "#a78bfa";
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    let started = false;
    rsiArr.forEach((v, i) => {
      if (v == null) return;
      const x = xAt(i);
      const y = rAt(v);
      if (!started) {
        ctx.moveTo(x, y);
        started = true;
      } else ctx.lineTo(x, y);
    });
    ctx.stroke();
    const lastR = [...rsiArr].reverse().find((v) => v != null);
    ctx.fillStyle = "#a78bfa";
    ctx.font = "9px Inter,sans-serif";
    ctx.fillText(`RSI ${lastR != null ? Number(lastR).toFixed(0) : "—"}`, pad.l, rTop + 10);
  }

  ctx.fillStyle = "#94a3b8";
  ctx.font = "10px Inter,sans-serif";
  ctx.fillText(max.toLocaleString(undefined, { maximumFractionDigits: 4 }), pad.l, 12);
  ctx.fillText(min.toLocaleString(undefined, { maximumFractionDigits: 4 }), pad.l, pad.t + plotH);

  canvas.onmousemove = (ev) => {
    const rect = canvas.getBoundingClientRect();
    const mx = ev.clientX - rect.left;
    const idx = Math.round(((mx - pad.l) / plotW) * (closes.length - 1));
    if (idx < 0 || idx >= closes.length) return;
    const c = closes[idx];
    const t = data.times && data.times[idx] ? new Date(data.times[idx]).toLocaleString() : `#${idx + 1}`;
    const r = rsiArr[idx] != null ? ` · RSI ${Number(rsiArr[idx]).toFixed(0)}` : "";
    document.getElementById("chartMeta").textContent =
      `${data.symbol} · ${data.range_label || data.range} · ${t} · ${Number(c).toLocaleString()} · ` +
      `${data.change_pct >= 0 ? "+" : ""}${data.change_pct}%${r}`;
  };
  canvas.onmouseleave = () => {
    if (chartData) {
      const d = chartData;
      document.getElementById("chartMeta").textContent = (d.closes || []).length
        ? `${d.symbol} · ${d.range_label || d.range} · last ${d.last} · ${d.change_pct >= 0 ? "+" : ""}${d.change_pct}% · n=${d.count}`
        : "No chart data";
    }
  };
}

async function loadChart(symbol, range) {
  if (!symbol) return;
  if (range) chartRange = range;
  try {
    const c = await api(
      `/api/market/chart?symbol=${encodeURIComponent(symbol)}&range=${encodeURIComponent(chartRange)}`
    );
    chartData = c;
    const closes = c.closes || [];
    document.getElementById("chartMeta").textContent = closes.length
      ? `${c.symbol} · ${c.range_label || c.range} · last ${c.last} · ${c.change_pct >= 0 ? "+" : ""}${c.change_pct}% · n=${c.count}`
      : "No chart data";
    drawInteractiveChart(document.getElementById("priceCanvas"), c);
    // sync range buttons
    document.querySelectorAll(".range-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.range === chartRange);
    });
  } catch (_) {}
}

document.getElementById("chartSymbol").onchange = (e) => loadChart(e.target.value, chartRange);
document.querySelectorAll(".range-btn").forEach((btn) => {
  btn.onclick = () => {
    const sym = document.getElementById("chartSymbol").value;
    loadChart(sym, btn.dataset.range);
  };
});
["chartRsi", "chartVol"].forEach((id) => {
  document.getElementById(id)?.addEventListener("change", () => {
    if (chartData) drawInteractiveChart(document.getElementById("priceCanvas"), chartData);
  });
});

document.getElementById("backtestForm")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  setBusy(true);
  try {
    const fd = new FormData(e.target);
    const body = {
      symbol: String(fd.get("symbol")),
      strategy: String(fd.get("strategy")),
      interval: String(fd.get("interval")),
      limit: Number(fd.get("limit")),
      start_cash: Number(fd.get("start_cash")),
    };
    const r = await api("/api/backtest", { method: "POST", body: JSON.stringify(body) });
    const el = document.getElementById("backtestOut");
    if (!r.ok) {
      el.textContent = r.error || "Backtest failed";
      return;
    }
    el.innerHTML = `
      <strong>${r.symbol}</strong> · ${r.strategy} · ${r.interval} · ${r.bars} bars<br/>
      Final ${money(r.final_equity)} · return <span class="${r.return_pct >= 0 ? "pos" : "neg"}">${r.return_pct}%</span><br/>
      Trades ${r.trades} · round trips ${r.round_trips} · win ${r.win_rate_pct}% · max DD ${r.max_drawdown_pct}%<br/>
      <span class="meta">${r.note || ""}</span>
    `;
    toast(`Backtest ${r.return_pct}%`);
  } catch (err) {
    toast(err.message || String(err), "err");
  } finally {
    setBusy(false);
  }
});

let _wcPollTimer = null;
async function finishXportalConnected(address, note) {
  if (_wcPollTimer) {
    clearInterval(_wcPollTimer);
    _wcPollTimer = null;
  }
  const box = document.getElementById("wcBox");
  if (box) {
    box.innerHTML = `<div class="ok-box"><strong>xPortal connected</strong><div class="meta" style="word-break:break-all">${address || ""}</div>
      <div>${note || "Loading MultiversX + linked BTC/ETH…"}</div></div>
      <button type="button" id="btnWcSyncNow" class="btn-primary" style="margin-top:0.5rem">Sync all chains now</button>`;
    document.getElementById("btnWcSyncNow")?.addEventListener("click", () => {
      document.getElementById("btnSyncXportal")?.click();
    });
  }
  toast("xPortal connected — syncing all saved chains", "ok");
  try {
    // Auto-sync MultiversX tokens + every linked chain (BTC etc.) — no re-paste needed
    const sync = await api("/api/xportal/sync", { method: "POST" });
    if (sync.has_btc) {
      toast(`Full wallet ~${money(sync.total_usd)} (includes BTC)`, "ok");
    } else {
      toast(sync.note || `Synced $${sync.total_usd}`);
    }
  } catch (_) {}
  const sel = document.getElementById("providerSelect");
  if (sel) {
    const opt = [...sel.options].find((o) => o.value === "xportal");
    if (opt) sel.value = "xportal";
  }
  await refresh();
  try {
    await renderWalletFull();
    document.getElementById("walletPanel")?.classList.remove("hidden");
  } catch (_) {}
}

function startXportalSessionPoll(statusEl) {
  if (_wcPollTimer) clearInterval(_wcPollTimer);
  let tries = 0;
  const maxTries = 90; // ~3 min at 2s
  _wcPollTimer = setInterval(async () => {
    tries += 1;
    if (statusEl) statusEl.textContent = `Waiting for phone approve… (${tries * 2}s)`;
    try {
      const sess = await api("/api/xportal/wc/session");
      if (sess && sess.address && String(sess.address).startsWith("erd1")) {
        await finishXportalConnected(sess.address, "Detected after xPortal approve");
      }
    } catch (_) {}
    if (tries >= maxTries) {
      clearInterval(_wcPollTimer);
      _wcPollTimer = null;
      if (statusEl) {
        statusEl.textContent =
          "Timed out waiting. Paste erd1 below → Confirm address (phone already approved is OK).";
      }
    }
  }, 2000);
}

document.getElementById("btnWcStart").onclick = withBusy(async () => {
  const box = document.getElementById("wcBox");
  box.classList.remove("hidden");
  const s = await api("/api/xportal/wc/start", { method: "POST" });
  let html = "";
  html += `<div><strong>xPortal / MultiversX connect</strong></div>`;
  html += `<p class="meta" id="wcPollStatus">Click Open login, approve on phone — Orion watches for success.</p>`;
  if (s.login_url) {
    html += `<div class="row-actions tight">
      <a class="btn-primary" style="display:inline-block;text-decoration:none;padding:0.5rem 1rem" href="${s.login_url}" target="_blank" rel="noopener">Open login</a>
      ${s.xportal_login_url ? `<a class="btn-secondary" style="display:inline-block;text-decoration:none;padding:0.5rem 1rem" href="${s.xportal_login_url}" target="_blank" rel="noopener">xPortal login</a>` : ""}
    </div>`;
  }
  if (s.uri) {
    html += `<div style="margin-top:0.5rem">WalletConnect URI (paste/scan in xPortal):</div>`;
    html += `<code style="font-size:0.7rem;word-break:break-all">${s.uri}</code>`;
    if (s.xportal_deep_link) {
      html += `<div class="row-actions tight"><a class="btn-secondary" style="display:inline-block;text-decoration:none;padding:0.4rem 0.8rem" href="${s.xportal_deep_link}" target="_blank" rel="noopener">xPortal deep link</a></div>`;
    }
  }
  if (s.instructions) {
    html += `<div style="margin-top:0.5rem">${s.instructions.map((i) => `• ${i}`).join("<br/>")}</div>`;
  }
  if (s.hint) html += `<p class="meta" style="margin-top:0.4rem">${s.hint}</p>`;
  if (s.setup) {
    html += `<div style="margin-top:0.5rem;color:#fbbf24">${s.setup.join("<br/>")}</div>`;
  }
  html += `<div style="margin-top:0.65rem" class="soft-panel">
    <label><strong>If auto-detect fails</strong> — paste erd1 after phone approve
    <input id="wcAddrInput" placeholder="erd1..." style="width:100%;margin-top:0.25rem;background:#070b14;border:1px solid rgba(148,163,184,0.2);color:#f1f5f9;border-radius:8px;padding:0.45rem"/></label>
    <div class="row-actions tight" style="margin-top:0.4rem">
      <button type="button" id="btnWcConfirm" class="btn-primary">Confirm address</button>
      <button type="button" id="btnWcStatus" class="btn-secondary">Check session</button>
    </div>
  </div>`;
  box.innerHTML = html;

  const statusEl = document.getElementById("wcPollStatus");
  startXportalSessionPoll(statusEl);

  document.getElementById("btnWcConfirm").onclick = withBusy(async () => {
    const address = document.getElementById("wcAddrInput").value;
    const r = await api("/api/xportal/wc/confirm", {
      method: "POST",
      body: JSON.stringify({ address }),
    });
    await finishXportalConnected(
      r.address || address,
      r.sync?.note || `Synced $${r.sync?.total_usd ?? "—"}`
    );
  });
  document.getElementById("btnWcStatus").onclick = withBusy(async () => {
    const sess = await api("/api/xportal/wc/session");
    if (sess.address) {
      document.getElementById("wcAddrInput").value = sess.address;
      await finishXportalConnected(sess.address, "Session already active");
    } else {
      toast("Not connected yet — approve on phone or paste erd1", "err");
    }
  });
});

document.getElementById("btnOnchain").onclick = withBusy(async () => {
  const box = document.getElementById("onchainBox");
  box.classList.remove("hidden");
  try {
    const d = await api("/api/onchain");
    const lines = Object.entries(d.balances || {}).map(([k, v]) => `${k}: ${v}`);
    if (d.also_bsc) {
      lines.push("--- also BSC ---");
      Object.entries(d.also_bsc).forEach(([k, v]) => lines.push(`${k}: ${v}`));
    }
    if (d.tokens && d.tokens.length) {
      lines.push("--- ESDT tokens ---");
      d.tokens.slice(0, 15).forEach((t) => lines.push(`${t.ticker}: ${t.balance}`));
    }
    const title = d.wallet_app || d.network || "";
    box.textContent = `${title} · ${d.address}\n${lines.join("\n")}\n${d.note || ""}`;
    toast(d.wallet_app === "xPortal" ? "xPortal balances loaded" : "On-chain balances loaded");
  } catch (e) {
    box.textContent = e.message || String(e);
    toast(e.message, "err");
  }
});

document.getElementById("btnLiveCheck").onclick = withBusy(async () => {
  const box = document.getElementById("liveCheckBox");
  box.classList.remove("hidden");
  const c = await api("/api/live/checklist");
  box.textContent =
    (c.ready ? "READY for LIVE path\n" : "NOT ready for LIVE yet\n") +
    (c.steps || []).map((s) => `${s.ok ? "✓" : "✗"} ${s.label}`).join("\n");
});

document.getElementById("dcaSchedule").onchange = (e) => {
  document.getElementById("dcaCustomHoursWrap").classList.toggle("hidden", e.target.value !== "custom");
  paintDcaPreview();
};

function dcaFormValues() {
  const fd = new FormData(document.getElementById("dcaForm"));
  const amt = Number(fd.get("amount_quote") || 50);
  const capRaw = fd.get("max_allocation_usdt");
  const cap = capRaw ? Number(capRaw) : amt * 8;
  return {
    symbol: String(fd.get("symbol") || "BTC/USDT"),
    amount_quote: amt,
    schedule: String(fd.get("schedule") || "daily"),
    interval_hours: Number(fd.get("interval_hours") || 24),
    stop_loss_pct: Number(fd.get("stop_loss_pct")) / 100,
    take_profit_pct: Number(fd.get("take_profit_pct")) / 100,
    max_allocation_usdt: capRaw ? Number(capRaw) : null,
    skip_if_rsi_above: Number(fd.get("skip_if_rsi_above") || 70),
    condition_tf: String(fd.get("condition_tf") || "1d"),
    pause_drawdown_pct: Number(fd.get("pause_drawdown_pct") || 15),
    tp_on: String(fd.get("tp_on") || "whole_bag"),
    sl_on: String(fd.get("sl_on") || "whole_bag"),
    _cap: cap,
  };
}

function paintDcaPreview() {
  const el = document.getElementById("dcaPreview");
  if (!el) return;
  const v = dcaFormValues();
  const fills = v.amount_quote > 0 ? Math.floor(v._cap / v.amount_quote) : 0;
  const bag = v.tp_on === "whole_bag" ? "average bag" : "each ticket";
  el.textContent = `$${v.amount_quote} ${v.schedule}, cap $${v._cap} → at most ${fills} fills. Skip if ${v.condition_tf} RSI > ${v.skip_if_rsi_above}. Take profit +${(v.take_profit_pct * 100).toFixed(0)}% from ${bag}.`;
}

document.getElementById("dcaForm")?.addEventListener("input", paintDcaPreview);
paintDcaPreview();

document.getElementById("dcaForm").onsubmit = async (e) => {
  e.preventDefault();
  setBusy(true);
  try {
    const v = dcaFormValues();
    const body = {
      symbol: v.symbol,
      amount_quote: v.amount_quote,
      schedule: v.schedule,
      interval_hours: v.interval_hours,
      stop_loss_pct: v.stop_loss_pct,
      take_profit_pct: v.take_profit_pct,
      run_immediately: true,
      skip_if_rsi_above: v.skip_if_rsi_above,
      condition_tf: v.condition_tf,
      pause_drawdown_pct: v.pause_drawdown_pct,
      tp_on: v.tp_on,
      sl_on: v.sl_on,
    };
    if (v.max_allocation_usdt) body.max_allocation_usdt = v.max_allocation_usdt;
    const created = await api("/api/dca", { method: "POST", body: JSON.stringify(body) });
    const prev = created?.preview?.sentence;
    toast(prev ? `DCA started — ${prev}` : `DCA started (${body.schedule})`);
    await refreshDca();
    await refresh();
  } catch (err) {
    toast(err.message, "err");
  } finally {
    setBusy(false);
  }
};

document.getElementById("btnDcaRun").onclick = withBusy(async () => {
  const r = await api("/api/dca/run", { method: "POST" });
  toast(`DCA ran ${r.ran || 0} job(s)`);
  await refreshDca();
  await refresh();
});

function formatCountdown(iso, active) {
  if (!active) return "Paused";
  if (!iso) return "—";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return String(iso).slice(5, 16).replace("T", " ");
  const ms = t - Date.now();
  if (ms <= 0) return "Due now";
  const h = Math.floor(ms / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  return `Next in ${h}h ${String(m).padStart(2, "0")}m`;
}

function paintDcaCountdown() {
  document.querySelectorAll("[data-next-run]").forEach((el) => {
    const due = formatCountdown(el.dataset.nextRun, el.dataset.active !== "0");
    el.textContent = due;
    el.classList.toggle("neg", due === "Due now");
    el.title = el.dataset.nextRun || "";
  });
}

async function refreshDca() {
  const bots = await api("/api/dca").catch(() => []);
  const tb = document.querySelector("#dcaTable tbody");
  tb.innerHTML = "";
  (bots || []).forEach((b) => {
    const tr = document.createElement("tr");
    const sched = b.schedule_label || b.schedule || `${b.interval_hours}h`;
    const cap = b.spent_cap ?? b.max_allocation_usdt ?? Number(b.amount_quote || 0) * 8;
    const spent = b.spent ?? b.total_spent ?? 0;
    const left = b.remaining != null ? b.remaining : Math.max(0, cap - spent);
    const fills = b.fills_left != null ? b.fills_left : b.amount_quote ? Math.floor(left / b.amount_quote) : 0;
    tr.innerHTML = `<td>${b.id}</td>
      <td>${(b.symbol || "").replace(/\/.*/, "")}</td>
      <td>${money(b.amount_quote)}</td>
      <td>${sched}</td>
      <td>${money(spent)} / ${money(cap)}</td>
      <td>${money(left)}</td>
      <td class="dca-next" data-next-run="${b.next_run_at || ""}" data-active="${b.active ? 1 : 0}" title="${b.next_run_at || ""}">${formatCountdown(b.next_run_at, b.active)}</td>
      <td>${fills}</td>
      <td>${b.last_skip_reason || "—"}</td>
      <td><span class="chip chip-paper">PAPER</span></td>
      <td>
        <button type="button" class="btn ghost small btn-dca-pause" data-id="${b.id}" data-on="${b.active ? 0 : 1}">${b.active ? "Pause" : "Resume"}</button>
        <button type="button" class="btn ghost small btn-dca-del" data-id="${b.id}">Del</button>
      </td>`;
    tb.appendChild(tr);
  });
  document.querySelectorAll(".btn-dca-pause").forEach((btn) => {
    btn.onclick = withBusy(async () => {
      await api(`/api/dca/${btn.dataset.id}/active?active=${btn.dataset.on === "1"}`, { method: "POST" });
      await refreshDca();
    });
  });
  document.querySelectorAll(".btn-dca-del").forEach((btn) => {
    btn.onclick = withBusy(async () => {
      await api(`/api/dca/${btn.dataset.id}`, { method: "DELETE" });
      await refreshDca();
    });
  });
}

setInterval(paintDcaCountdown, 30000);

function showMissionDetail() {
  const name = document.getElementById("missionName")?.textContent || "Orion Lumen";
  const tag = document.getElementById("missionTag")?.textContent || "Clarity before capital";
  const mission =
    document.getElementById("missionText")?.textContent ||
    "Full wallet truth, ideas, and risk before capital moves. You stay in control.";
  const promise =
    document.getElementById("missionPromise")?.textContent ||
    "See everything. Move nothing until you say so.";
  return showModal({
    title: name,
    single: true,
    okText: "Got it",
    html: `
      <p class="meta" style="margin:0 0 0.5rem;color:#67e8f9;font-weight:600">${tag}</p>
      <p style="margin:0 0 0.75rem;line-height:1.5;color:#e2e8f0">${mission}</p>
      <div class="ok-box"><strong>${promise}</strong></div>
      <p class="meta" style="margin:0.65rem 0 0">Paper first. You approve every trade. Never paste seeds.</p>
    `,
  });
}

document.getElementById("btnMission")?.addEventListener("click", () => {
  showMissionDetail();
});

async function maybeFirstRunCoach() {
  try {
    if (localStorage.getItem("orion_coach_done") === "1") return;
    await showModal({
      title: "Welcome to Orion Lumen",
      single: true,
      okText: "Got it",
      html: `
        <div class="ok-box"><strong>Clarity before capital</strong></div>
        <ol>
          <li><strong>Connect</strong> Demo or xPortal</li>
          <li><strong>Best ideas</strong> → Start (paper)</li>
          <li>Turn <strong>LIVE</strong> on only when you mean it</li>
        </ol>
        <p class="meta">Use <strong>Mission</strong> (top) for the full statement. Never paste seeds.</p>
      `,
    });
    localStorage.setItem("orion_coach_done", "1");
  } catch (_) {}
}

loadProviders()
  .then(loadCrossVenues)
  .then(refresh)
  .then(refreshDca)
  .then(refreshSavedKeys)
  .then(() => log("Ready Orion Lumen v1.8.1"))
  .then(maybeFirstRunCoach)
  .catch((e) => toast(String(e.message || e), "err"));

document.getElementById("btnWalletStrip")?.addEventListener("click", () => {
  document.getElementById("btnWallet")?.click();
});

// Staggered background jobs — pause when window blurred / hidden
let _tick = 0;
let _appVisible = true;
document.addEventListener("visibilitychange", () => {
  _appVisible = document.visibilityState === "visible";
});
window.addEventListener("blur", () => {
  // keep SL/TP checks even if slightly blurred; full refresh pauses via visibility
});
setInterval(() => {
  if (!_appVisible) return; // pause heavy work when tab/window hidden
  _tick += 1;
  if (_tick % 2 === 0) {
    api("/api/wallet/check-levels", { method: "POST" })
      .then(async (levels) => {
        if (levels && levels.closed && levels.closed.length) {
          const names = levels.closed.map((c) => `${c.symbol} (${c.reason || "level"})`).join(", ");
          toast(`Auto-closed: ${names}`, "err");
          await showModal({
            title: "Stop / take-profit hit",
            okText: "OK",
            cancelText: "Close",
            html: `<div class="risk-box"><strong>Positions closed automatically</strong><ul>${levels.closed
              .map((c) => `<li>${c.symbol}: ${c.reason || c.error || "closed"} · est ${c.pnl_est ?? "—"}</li>`)
              .join("")}</ul></div>`,
          });
          await refresh();
        }
      })
      .catch(() => {});
  }
  if (_tick % 3 === 0) {
    api("/api/dca/run", { method: "POST" })
      .then(() => refreshDca())
      .catch(() => {});
  }
  // skip chart reload on interval — refresh only dash numbers
  refresh().catch(() => {});
}, 10000);
