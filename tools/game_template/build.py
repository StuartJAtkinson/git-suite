"""Universal game-<title> static single-page HTML builder (`Info · Checklists · Mods`).

Zero frontend build pipeline: embeds `site/db/gamedata.json` directly into a standalone
`site/index.html` styled with `:root` CSS design tokens (no binary game assets required).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>__GAME_TITLE__ — Info · Checklists · Mods</title>
  <style>
    :root {
      --bg: #0e1015;
      --panel: #161922;
      --panel-hi: #1d212d;
      --ink: #e8ecf4;
      --mute: #949db0;
      --dim: #646d82;
      --accent: #e0b25b;
      --accent-lo: #2b2418;
      --line: #252a38;
      --ok: #5bc98a;
      --warn: #e09f5b;
      --danger: #e06c6c;
      --chip-characters: #2b1d28;
      --chip-abilities: #1b2838;
      --chip-items: #1f2e22;
      --chip-quests: #2d2618;
      --chip-locations: #182b2b;
      --chip-achievements: #2a2136;
      --chip-formulas: #262936;
      --font-sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      --font-mono: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 13.5px;
      line-height: 1.45;
    }
    header.topbar {
      position: sticky;
      top: 0;
      z-index: 20;
      background: rgba(14, 16, 21, 0.94);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--line);
      padding: 10px 18px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      flex-wrap: wrap;
    }
    .brand {
      display: flex;
      align-items: baseline;
      gap: 10px;
    }
    .brand h1 {
      margin: 0;
      font-size: 16px;
      font-weight: 650;
      letter-spacing: -0.01em;
      color: var(--ink);
    }
    .brand .slug {
      font-family: var(--font-mono);
      font-size: 11.5px;
      color: var(--accent);
      background: var(--accent-lo);
      padding: 2px 7px;
      border-radius: 4px;
      border: 1px solid rgba(224, 178, 91, 0.28);
    }
    nav.pillars {
      display: flex;
      gap: 6px;
    }
    nav.pillars button {
      background: var(--panel);
      color: var(--mute);
      border: 1px solid var(--line);
      padding: 6px 13px;
      border-radius: 6px;
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
    }
    nav.pillars button.active {
      background: var(--accent-lo);
      color: var(--accent);
      border-color: var(--accent);
    }
    .pill-count {
      font-family: var(--font-mono);
      font-size: 11px;
      margin-left: 5px;
      opacity: 0.85;
    }
    .controls {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    input[type="search"], select {
      background: var(--panel);
      color: var(--ink);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 6px 10px;
      font-size: 12.5px;
    }
    input[type="search"] { width: 230px; }
    button.btn {
      background: var(--panel);
      color: var(--ink);
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 6px 10px;
      font-size: 12px;
      cursor: pointer;
    }
    button.btn:hover { border-color: var(--accent); }
    main {
      max-width: 1520px;
      margin: 0 auto;
      padding: 14px 18px 48px;
    }
    .subbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }
    .subtabs {
      display: flex;
      gap: 5px;
      flex-wrap: wrap;
    }
    .subtabs button {
      background: var(--panel);
      color: var(--mute);
      border: 1px solid var(--line);
      border-radius: 5px;
      padding: 5px 10px;
      font-size: 12px;
      cursor: pointer;
      text-transform: capitalize;
    }
    .subtabs button.active {
      background: var(--panel-hi);
      color: var(--ink);
      border-color: var(--accent);
    }
    .table-wrap {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      overflow-x: auto;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 12.5px;
    }
    th, td {
      padding: 7px 10px;
      text-align: left;
      border-bottom: 1px solid var(--line);
      vertical-align: top;
    }
    th {
      background: var(--panel-hi);
      color: var(--mute);
      font-weight: 600;
      font-size: 11.5px;
      text-transform: uppercase;
      letter-spacing: 0.03em;
      cursor: pointer;
      user-select: none;
      white-space: nowrap;
    }
    tr:hover td { background: rgba(255, 255, 255, 0.02); }
    code.oid {
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--accent);
      background: rgba(224, 178, 91, 0.09);
      padding: 1px 5px;
      border-radius: 3px;
    }
    code.oid.slug {
      color: var(--mute);
      background: rgba(148, 157, 176, 0.1);
    }
    .sheet-chip {
      display: inline-block;
      padding: 1px 6px;
      border-radius: 4px;
      font-size: 11px;
      color: var(--ink);
      background: var(--panel-hi);
      border: 1px solid var(--line);
    }
    .progress-banner {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 10px 14px;
      margin-bottom: 12px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      flex-wrap: wrap;
    }
    .bar-outer {
      flex: 1;
      min-width: 180px;
      height: 8px;
      background: var(--bg);
      border-radius: 4px;
      overflow: hidden;
      border: 1px solid var(--line);
    }
    .bar-inner {
      height: 100%;
      background: var(--ok);
      transition: width 0.15s ease;
    }
    tr.done-row td {
      opacity: 0.5;
    }
    .cmd-box {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px 14px;
      margin-bottom: 12px;
      font-family: var(--font-mono);
      font-size: 12px;
      color: var(--accent);
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand">
      <h1 id="game-title">__GAME_TITLE__</h1>
      <span class="slug" id="game-slug">game-__GAME_SLUG__</span>
    </div>
    <nav class="pillars">
      <button id="tab-info" class="active" onclick="setPillar('info')">
        Info <span class="pill-count" id="count-info">0</span>
      </button>
      <button id="tab-checklists" onclick="setPillar('checklists')">
        Checklists <span class="pill-count" id="count-checklists">0</span>
      </button>
      <button id="tab-mods" onclick="setPillar('mods')">
        Mods <span class="pill-count" id="count-mods">0</span>
      </button>
    </nav>
    <div class="controls">
      <input type="search" id="search-box" placeholder="Filter by name, official ID, stat..." oninput="render()" />
      <select id="sheet-filter" onchange="render()">
        <option value="">All sheets</option>
      </select>
      <button class="btn" onclick="exportCurrentCSV()">Export CSV</button>
    </div>
  </header>

  <main>
    <div id="view-info">
      <div class="subbar">
        <div class="subtabs" id="info-subtabs"></div>
      </div>
      <div class="table-wrap" id="info-table-wrap"></div>
    </div>

    <div id="view-checklists" style="display:none">
      <div class="progress-banner">
        <div>
          <strong id="chk-summary">0 / 0 completed</strong>
          <span style="color:var(--mute);margin-left:8px" id="hltb-meta"></span>
        </div>
        <div class="bar-outer"><div class="bar-inner" id="chk-bar" style="width:0%"></div></div>
        <div style="display:flex;gap:8px;align-items:center">
          <label style="font-size:12px;color:var(--mute);cursor:pointer">
            <input type="checkbox" id="hide-completed" onchange="render()" /> Hide completed
          </label>
          <button class="btn" onclick="exportChecklistJSON()">Export Progress</button>
        </div>
      </div>
      <div class="subbar">
        <div class="subtabs" id="chk-subtabs"></div>
      </div>
      <div class="table-wrap" id="chk-table-wrap"></div>
    </div>

    <div id="view-mods" style="display:none">
      <div class="cmd-box" id="mod-sync-cmd"></div>
      <div class="table-wrap" id="mods-table-wrap"></div>
    </div>
  </main>

  <script>
    const DATA = __GAMEDATA_JSON__;
    const STORAGE_KEY = "game_chk_" + DATA.game.slug;
    const INFO_KINDS = ["characters", "abilities", "items", "quests", "locations", "achievements", "formulas"];
    const CHK_TIERS = ["all", "main", "extras", "completionist"];

    let state = {
      pillar: "info",
      infoKind: INFO_KINDS.find(k => (DATA.info[k] || []).length > 0) || "characters",
      chkTier: "all",
      sortCol: null,
      sortAsc: true,
      ticks: loadTicks()
    };

    function loadTicks() {
      try {
        const raw = localStorage.getItem(STORAGE_KEY);
        if (raw) return JSON.parse(raw);
      } catch (e) {}
      const seed = {};
      for (const item of DATA.checklists || []) {
        if (item.default_checked) seed[item.id] = true;
      }
      return seed;
    }

    function saveTicks() {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(state.ticks));
      } catch (e) {}
    }

    function toggleTick(id, checked) {
      if (checked) state.ticks[id] = true;
      else delete state.ticks[id];
      saveTicks();
      render();
    }

    function setPillar(p) {
      state.pillar = p;
      state.sortCol = null;
      document.getElementById("tab-info").classList.toggle("active", p === "info");
      document.getElementById("tab-checklists").classList.toggle("active", p === "checklists");
      document.getElementById("tab-mods").classList.toggle("active", p === "mods");
      document.getElementById("view-info").style.display = p === "info" ? "" : "none";
      document.getElementById("view-checklists").style.display = p === "checklists" ? "" : "none";
      document.getElementById("view-mods").style.display = p === "mods" ? "" : "none";
      populateSheetFilter();
      render();
    }

    function setInfoKind(k) {
      state.infoKind = k;
      state.sortCol = null;
      populateSheetFilter();
      render();
    }

    function setChkTier(t) {
      state.chkTier = t;
      render();
    }

    function jumpToInfo(infoId) {
      for (const k of INFO_KINDS) {
        const match = (DATA.info[k] || []).find(r => r.id === infoId);
        if (match) {
          state.infoKind = k;
          document.getElementById("search-box").value = match.id;
          setPillar("info");
          return;
        }
      }
    }

    function populateSheetFilter() {
      const sel = document.getElementById("sheet-filter");
      const prev = sel.value;
      const rows = state.pillar === "info"
        ? (DATA.info[state.infoKind] || [])
        : state.pillar === "checklists"
        ? (DATA.checklists || [])
        : (DATA.mods.items || []);
      const sheets = Array.from(new Set(rows.map(r => r.sheet).filter(Boolean)));
      sel.innerHTML = '<option value="">All sheets (' + sheets.length + ')</option>' +
        sheets.map(s => '<option value="' + esc(s) + '">' + esc(s) + '</option>').join("");
      if (sheets.includes(prev)) sel.value = prev;
    }

    function esc(v) {
      return String(v == null ? "" : v)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function matchesQuery(rec, q, sheetFilter) {
      if (sheetFilter && rec.sheet !== sheetFilter) return false;
      if (!q) return true;
      if ((rec.id || "").toLowerCase().includes(q)) return true;
      if ((rec.name || "").toLowerCase().includes(q)) return true;
      if ((rec.sheet || "").toLowerCase().includes(q)) return true;
      const fields = rec.fields || {};
      for (const k in fields) {
        if (String(fields[k]).toLowerCase().includes(q)) return true;
      }
      return false;
    }

    function sortBy(col) {
      if (state.sortCol === col) state.sortAsc = !state.sortAsc;
      else { state.sortCol = col; state.sortAsc = true; }
      render();
    }

    function renderInfo(q, sheetFilter) {
      const subtabs = document.getElementById("info-subtabs");
      subtabs.innerHTML = INFO_KINDS.map(k => {
        const cnt = (DATA.info[k] || []).length;
        const cls = k === state.infoKind ? "active" : "";
        return '<button class="' + cls + '" onclick="setInfoKind(\\'' + k + '\\')">' +
          k + ' <span class="pill-count">(' + cnt + ')</span></button>';
      }).join("");

      const raw = (DATA.info[state.infoKind] || []).filter(r => matchesQuery(r, q, sheetFilter));
      const wrap = document.getElementById("info-table-wrap");
      if (!raw.length) {
        wrap.innerHTML = '<div style="padding:18px;color:var(--mute)">No records in ' + esc(state.infoKind) + ' matching filter.</div>';
        return;
      }

      const colSet = new Set();
      for (const r of raw) {
        for (const k of Object.keys(r.fields || {})) {
          colSet.add(k);
          if (colSet.size >= 14) break;
        }
      }
      const cols = Array.from(colSet);

      if (state.sortCol) {
        const sc = state.sortCol;
        const dir = state.sortAsc ? 1 : -1;
        raw.sort((a, b) => {
          const va = sc === "__id" ? a.id : sc === "__sheet" ? a.sheet : (a.fields[sc] || "");
          const vb = sc === "__id" ? b.id : sc === "__sheet" ? b.sheet : (b.fields[sc] || "");
          const na = parseFloat(va), nb = parseFloat(vb);
          if (!isNaN(na) && !isNaN(nb)) return (na - nb) * dir;
          return String(va).localeCompare(String(vb)) * dir;
        });
      }

      let html = '<table><thead><tr>' +
        '<th onclick="sortBy(\\'__id\\')">Official ID</th>' +
        '<th onclick="sortBy(\\'__sheet\\')">Sheet</th>' +
        cols.map(c => '<th onclick="sortBy(\\'' + esc(c).replace(/'/g, "") + '\\')">' + esc(c) + '</th>').join("") +
        '</tr></thead><tbody>';

      for (const r of raw) {
        const idCls = r.id_source === "slug" ? "oid slug" : "oid";
        html += '<tr>' +
          '<td><code class="' + idCls + '" title="Source: ' + esc(r.id_source) + '">' + esc(r.id) + '</code></td>' +
          '<td><span class="sheet-chip">' + esc(r.sheet) + '</span></td>' +
          cols.map(c => '<td>' + esc((r.fields || {})[c] || "") + '</td>').join("") +
          '</tr>';
      }
      html += '</tbody></table>';
      wrap.innerHTML = html;
    }

    function renderChecklists(q, sheetFilter) {
      const allItems = DATA.checklists || [];
      const doneTotal = allItems.filter(i => state.ticks[i.id]).length;
      const pct = allItems.length ? Math.round((doneTotal / allItems.length) * 100) : 0;
      document.getElementById("chk-summary").textContent = doneTotal + " / " + allItems.length + " completed (" + pct + "%)";
      document.getElementById("chk-bar").style.width = pct + "%";

      const subtabs = document.getElementById("chk-subtabs");
      subtabs.innerHTML = CHK_TIERS.map(t => {
        const cnt = t === "all" ? allItems.length : allItems.filter(i => i.tier === t).length;
        const cls = t === state.chkTier ? "active" : "";
        return '<button class="' + cls + '" onclick="setChkTier(\\'' + t + '\\')">' +
          t + ' <span class="pill-count">(' + cnt + ')</span></button>';
      }).join("");

      const hideDone = document.getElementById("hide-completed").checked;
      const rows = allItems.filter(item => {
        if (state.chkTier !== "all" && item.tier !== state.chkTier) return false;
        if (hideDone && state.ticks[item.id]) return false;
        return matchesQuery(item, q, sheetFilter);
      });

      const wrap = document.getElementById("chk-table-wrap");
      if (!rows.length) {
        wrap.innerHTML = '<div style="padding:18px;color:var(--mute)">No checklist items matching filter.</div>';
        return;
      }

      let html = '<table><thead><tr>' +
        '<th style="width:42px">Done</th>' +
        '<th>Official ID</th>' +
        '<th>Tier</th>' +
        '<th>Category</th>' +
        '<th>Name</th>' +
        '<th>Details</th>' +
        '</tr></thead><tbody>';

      for (const item of rows) {
        const checked = !!state.ticks[item.id];
        const detailPairs = Object.entries(item.fields || {})
          .filter(([k]) => k.toLowerCase() !== "name")
          .slice(0, 5)
          .map(([k, v]) => '<span style="color:var(--mute)">' + esc(k) + ':</span> ' + esc(v))
          .join(" · ");
        const linkBtn = item.linked_info_id
          ? ' <button class="btn" style="padding:1px 6px;font-size:11px" onclick="jumpToInfo(\\'' + esc(item.linked_info_id) + '\\')">Info ↗</button>'
          : '';
        html += '<tr class="' + (checked ? 'done-row' : '') + '">' +
          '<td><input type="checkbox" ' + (checked ? 'checked' : '') +
            ' onchange="toggleTick(\\'' + esc(item.id) + '\\', this.checked)" /></td>' +
          '<td><code class="oid">' + esc(item.id) + '</code></td>' +
          '<td><span class="sheet-chip">' + esc(item.tier) + '</span></td>' +
          '<td>' + esc(item.category) + '</td>' +
          '<td><strong>' + esc(item.name) + '</strong>' + linkBtn + '</td>' +
          '<td>' + detailPairs + '</td>' +
          '</tr>';
      }
      html += '</tbody></table>';
      wrap.innerHTML = html;
    }

    function renderMods(q, sheetFilter) {
      document.getElementById("mod-sync-cmd").textContent =
        "Mod & Save Sync: " + (DATA.mods.sync_command || "python syncmods.py --write");
      const items = (DATA.mods.items || []).filter(r => matchesQuery(r, q, sheetFilter));
      const wrap = document.getElementById("mods-table-wrap");
      if (!items.length) {
        wrap.innerHTML = '<div style="padding:18px;color:var(--mute)">No mod entries loaded yet. Add a Mods sheet or mods.json, or run <code>python syncmods.py</code> to inspect save mod dependencies.</div>';
        return;
      }
      let html = '<table><thead><tr><th>Official ID</th><th>Name</th><th>Sheet</th><th>Details</th></tr></thead><tbody>';
      for (const m of items) {
        const details = Object.entries(m.fields || {}).map(([k, v]) => esc(k) + ": " + esc(v)).join(" · ");
        html += '<tr><td><code class="oid">' + esc(m.id) + '</code></td><td>' + esc(m.name) +
          '</td><td>' + esc(m.sheet || "mods.json") + '</td><td>' + details + '</td></tr>';
      }
      html += '</tbody></table>';
      wrap.innerHTML = html;
    }

    function render() {
      document.getElementById("count-info").textContent = DATA.stats.total_info_records;
      document.getElementById("count-checklists").textContent = DATA.stats.total_checklists;
      document.getElementById("count-mods").textContent = DATA.stats.total_mods;

      const q = (document.getElementById("search-box").value || "").trim().toLowerCase();
      const sheetFilter = document.getElementById("sheet-filter").value;

      if (state.pillar === "info") renderInfo(q, sheetFilter);
      else if (state.pillar === "checklists") renderChecklists(q, sheetFilter);
      else renderMods(q, sheetFilter);
    }

    function exportCurrentCSV() {
      const rows = state.pillar === "info" ? (DATA.info[state.infoKind] || []) : (DATA.checklists || []);
      if (!rows.length) return;
      const keys = Array.from(new Set(rows.flatMap(r => Object.keys(r.fields || {}))));
      const header = ["id", "id_source", "sheet", ...keys];
      const lines = [header.join(",")];
      for (const r of rows) {
        const vals = [r.id, r.id_source, r.sheet, ...keys.map(k => (r.fields || {})[k] || "")];
        lines.push(vals.map(v => '"' + String(v).replace(/"/g, '""') + '"').join(","));
      }
      const blob = new Blob([lines.join("\\n")], { type: "text/csv" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = DATA.game.slug + "-" + state.pillar + ".csv";
      a.click();
    }

    function exportChecklistJSON() {
      const blob = new Blob([JSON.stringify({ game: DATA.game.slug, ticks: state.ticks }, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = DATA.game.slug + "-progress.json";
      a.click();
    }

    populateSheetFilter();
    render();
  </script>
</body>
</html>
"""


def build_html(gamedata: dict) -> str:
    title = str(gamedata.get("game", {}).get("title") or "Game Reference")
    slug = str(gamedata.get("game", {}).get("slug") or "game")
    payload = json.dumps(gamedata, ensure_ascii=False)
    return (
        HTML_TEMPLATE.replace("__GAME_TITLE__", title)
        .replace("__GAME_SLUG__", slug)
        .replace("__GAMEDATA_JSON__", payload)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Build standalone site/index.html from site/db/gamedata.json")
    parser.add_argument("--db", default="site/db/gamedata.json", help="Path to gamedata.json")
    parser.add_argument("--out", default="site/index.html", help="Output HTML path")
    args = parser.parse_args()

    db_path = Path(args.db)
    gamedata = json.loads(db_path.read_text(encoding="utf-8"))
    html = build_html(gamedata)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    print(f"Built {out_path} ({len(html):,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
