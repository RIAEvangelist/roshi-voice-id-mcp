"""Roshi's Voice ID Studio — Local-First Web Dashboard (`https://roshi.voice-id.local/`).

Matches the unified Roshi MCP visual identity (midnight-navy `#08101c`, burnished gold
`#d4a853`, sky-cyan `#38bdf8`), transparent `logo.png`, animated Zen Mokugyo & Mallet
loader, origin-guarded PWA install popup, offline LAN Share QR modal, in-browser 16 kHz
WAV microphone recorder for 1-click voice enrollment/testing, deduplication savings meter,
and first-class Hermes / open-source AI connect snippets.
"""

from __future__ import annotations

from . import CANONICAL_URL, LOCAL_HOSTNAME, SERVICE_ID, SERVICE_NAME, __version__


def render_dashboard_html() -> str:
    return f"""<!DOCTYPE html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{SERVICE_NAME} — Studio</title>
<link rel="icon" type="image/png" href="/assets/logo.png" />
<link rel="manifest" href="/manifest.webmanifest" />
<meta name="theme-color" content="#08101c" />
<style>
  :root {{
    --bg: #08101c;
    --bg2: #0d1829;
    --card: rgba(15, 27, 45, 0.88);
    --border: rgba(212, 168, 83, 0.24);
    --border-cyan: rgba(56, 189, 248, 0.28);
    --gold: #d4a853;
    --gold-bright: #f3d082;
    --cyan: #38bdf8;
    --mint: #34d399;
    --rose: #f87171;
    --text: #e6edf7;
    --muted: #93a6c2;
    --radius: 14px;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ max-width: 100%; overflow-x: hidden; }}
  body {{
    margin: 0;
    font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: radial-gradient(circle at 18% 8%, rgba(56,189,248,0.12), transparent 42%),
                radial-gradient(circle at 86% 10%, rgba(212,168,83,0.12), transparent 38%),
                var(--bg);
    color: var(--text);
    min-height: 100vh;
  }}
  a {{ color: var(--cyan); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  :focus-visible {{ outline: 2px solid var(--cyan); outline-offset: 2px; border-radius: 6px; }}
  .skip-link {{
    position: fixed; top: -120px; inset-inline-start: 16px; z-index: 999;
    background: var(--gold-bright); color: #08101c; font-weight: 700; font-size: 0.9rem;
    padding: 9px 14px; border-radius: 10px; box-shadow: 0 8px 24px rgba(0,0,0,0.5);
  }}
  .skip-link:focus, .skip-link:focus-visible {{ top: 12px; text-decoration: none; }}
  .sr-only {{
    position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
    overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
  }}
  .locale-select {{
    background: rgba(13,24,41,0.9); color: var(--text); border: 1px solid var(--border);
    border-radius: 999px; padding: 5px 10px; font-size: 0.78rem; cursor: pointer; width: auto;
  }}

  /* Header */
  header {{
    position: sticky; top: 0; z-index: 30;
    backdrop-filter: blur(14px);
    background: rgba(8, 16, 28, 0.88);
    border-bottom: 1px solid var(--border);
    padding: 12px 22px;
    display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap;
  }}
  .brand {{ display: flex; align-items: center; gap: 12px; }}
  .brand img {{ width: 42px; height: 42px; object-fit: contain; }}
  .brand h1 {{ margin: 0; font-size: 1.15rem; font-weight: 700; letter-spacing: 0.01em; color: #f8fbff; }}
  .brand .sub {{ font-size: 0.78rem; color: var(--gold); letter-spacing: 0.04em; text-transform: uppercase; }}
  .header-actions {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .pill {{
    display: inline-flex; align-items: center; gap: 6px;
    padding: 6px 11px; border-radius: 999px; font-size: 0.78rem; font-weight: 600;
    border: 1px solid var(--border); background: rgba(13,24,41,0.9); color: var(--text);
    cursor: pointer; transition: all 0.15s ease;
  }}
  .pill:hover {{ border-color: var(--gold-bright); background: rgba(212,168,83,0.12); }}
  .pill.local {{ border-color: rgba(52,211,153,0.45); color: var(--mint); }}
  .pill.lan {{ border-color: rgba(56,189,248,0.6); color: var(--cyan); }}
  .pill.gold {{ border-color: var(--gold); color: var(--gold-bright); }}
  .pill.hidden {{ display: none !important; }}

  main {{ max-width: 1280px; margin: 0 auto; padding: 20px 22px 48px; }}

  /* KPI Row */
  .kpi-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
    gap: 12px; margin-bottom: 18px;
  }}
  .kpi {{
    background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 14px 16px;
  }}
  .kpi .lbl {{ font-size: 0.74rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; }}
  .kpi .val {{ font-size: 1.55rem; font-weight: 700; margin-top: 4px; color: var(--gold-bright); }}
  .kpi .hint {{ font-size: 0.76rem; color: var(--cyan); margin-top: 2px; }}

  /* Tabs */
  .tabs {{
    display: flex; gap: 6px; border-bottom: 1px solid var(--border); margin-bottom: 18px; flex-wrap: wrap;
  }}
  .tab {{
    background: transparent; border: none; border-bottom: 2px solid transparent;
    color: var(--muted); font-size: 0.9rem; font-weight: 600; padding: 10px 16px; cursor: pointer;
    transition: all 0.15s ease;
  }}
  .tab:hover {{ color: var(--text); }}
  .tab.active {{ color: var(--gold-bright); border-bottom-color: var(--gold); }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; }}

  /* Cards & Forms */
  .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(320px, 100%), 1fr)); gap: 16px; }}
  .card {{
    background: var(--card); border: 1px solid var(--border); border-radius: var(--radius);
    padding: 18px; margin-bottom: 16px; min-width: 0;
  }}
  .card h2 {{ margin: 0 0 12px; font-size: 1.02rem; color: var(--gold-bright); display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }}
  .card h3 {{ margin: 0 0 8px; font-size: 0.92rem; color: var(--cyan); }}
  label {{ display: block; font-size: 0.78rem; color: var(--muted); margin: 10px 0 4px; }}
  input[type="text"], input[type="number"], select:not(.locale-select), textarea {{
    width: 100%; background: rgba(8,16,28,0.9); border: 1px solid rgba(147,166,194,0.28);
    color: var(--text); border-radius: 9px; padding: 9px 11px; font-size: 0.88rem;
  }}
  input:focus, select:focus, textarea:focus {{ border-color: var(--cyan); }}
  .row {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
  .btn {{
    display: inline-flex; align-items: center; justify-content: center; gap: 7px;
    border-radius: 9px; border: 1px solid var(--gold); background: rgba(212,168,83,0.16);
    color: var(--gold-bright); font-weight: 600; font-size: 0.85rem; padding: 8px 14px; cursor: pointer;
    transition: all 0.15s ease;
  }}
  .btn:hover {{ background: rgba(212,168,83,0.28); }}
  .btn.cyan {{ border-color: var(--cyan); background: rgba(56,189,248,0.14); color: #bae6fd; }}
  .btn.cyan:hover {{ background: rgba(56,189,248,0.26); }}
  .btn.danger {{ border-color: rgba(248,113,113,0.6); background: rgba(248,113,113,0.12); color: #fecaca; }}
  .btn.recording {{ border-color: var(--rose); background: rgba(248,113,113,0.26); color: #fff; animation: pulse 1.2s infinite; }}
  @keyframes pulse {{ 0%, 100% {{ box-shadow: 0 0 0 0 rgba(248,113,113,0.5); }} 50% {{ box-shadow: 0 0 0 8px rgba(248,113,113,0); }} }}

  /* Speaker cards */
  .person-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(min(280px, 100%), 1fr)); gap: 12px; }}
  .person-card {{
    background: rgba(10, 20, 35, 0.9); border: 1px solid rgba(56,189,248,0.22);
    border-radius: 12px; padding: 14px; display: flex; flex-direction: column; gap: 8px; min-width: 0;
  }}
  .person-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }}
  .person-name {{ font-weight: 700; font-size: 0.98rem; color: #fff; }}
  .person-role {{ font-size: 0.78rem; color: var(--gold); }}
  .badge {{
    display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 0.7rem; font-weight: 600;
    background: rgba(56,189,248,0.14); color: var(--cyan); border: 1px solid rgba(56,189,248,0.3);
  }}
  .badge.gold {{ background: rgba(212,168,83,0.14); color: var(--gold-bright); border-color: rgba(212,168,83,0.35); }}
  .badge.mint {{ background: rgba(52,211,153,0.14); color: var(--mint); border-color: rgba(52,211,153,0.35); }}
  .meta-line {{ font-size: 0.78rem; color: var(--muted); }}
  .bar-wrap {{ height: 7px; background: rgba(255,255,255,0.08); border-radius: 999px; overflow: hidden; margin-top: 4px; }}
  .bar-fill {{ height: 100%; background: linear-gradient(90deg, var(--gold), var(--cyan)); border-radius: 999px; }}

  .table-wrap {{ width: 100%; max-width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.84rem; min-width: 540px; }}
  th, td {{ text-align: start; padding: 9px 10px; border-bottom: 1px solid rgba(147,166,194,0.14); }}
  th {{ color: var(--gold); font-weight: 600; font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.05em; }}
  pre {{
    background: #050b14; border: 1px solid rgba(56,189,248,0.2); border-radius: 10px;
    padding: 12px; overflow-x: auto; max-width: 100%; font-size: 0.78rem; color: #dbeafe; line-height: 1.45;
  }}

  /* Zen Mokugyo Loader */
  .mokugyo-overlay {{
    position: fixed; inset: 0; z-index: 90; background: rgba(5, 11, 20, 0.78);
    backdrop-filter: blur(6px); display: none; align-items: center; justify-content: center;
  }}
  .mokugyo-overlay.show {{ display: flex; }}
  .mokugyo-card {{
    background: #0b1627; border: 1px solid var(--gold); border-radius: 18px;
    padding: 26px 32px; text-align: center; min-width: 280px; box-shadow: 0 20px 60px rgba(0,0,0,0.65);
  }}
  .mokugyo-stage {{ position: relative; width: 132px; height: 112px; margin: 0 auto 12px; }}
  .mokugyo-body {{
    position: absolute; bottom: 4px; left: 18px; width: 96px; height: 78px; object-fit: contain;
    animation: mokugyoPulse 0.9s ease-in-out infinite;
  }}
  .mokugyo-mallet {{
    position: absolute; top: 0; right: 2px; width: 68px; height: 68px; object-fit: contain;
    transform-origin: 85% 80%; animation: malletTap 0.9s ease-in-out infinite;
  }}
  .mokugyo-ripple {{
    position: absolute; left: 50%; top: 38%; width: 22px; height: 22px; margin-left: -11px; margin-top: -11px;
    border-radius: 50%; border: 2px solid var(--cyan); opacity: 0;
    animation: rippleOut 0.9s ease-out infinite;
  }}
  @keyframes malletTap {{
    0%, 100% {{ transform: rotate(14deg); }}
    42% {{ transform: rotate(-18deg); }}
    58% {{ transform: rotate(8deg); }}
  }}
  @keyframes mokugyoPulse {{
    0%, 38%, 100% {{ transform: scale(1); }}
    46% {{ transform: scale(1.045, 0.96); }}
  }}
  @keyframes rippleOut {{
    0%, 40% {{ transform: scale(0.5); opacity: 0; }}
    48% {{ opacity: 0.85; border-color: var(--gold-bright); }}
    100% {{ transform: scale(4.2); opacity: 0; border-color: var(--cyan); }}
  }}

  /* Modals */
  .modal-bg {{
    position: fixed; inset: 0; z-index: 80; background: rgba(4, 9, 18, 0.78);
    backdrop-filter: blur(5px); display: none; align-items: center; justify-content: center; padding: 16px;
  }}
  .modal-bg.show {{ display: flex; }}
  .modal {{
    background: #0d192c; border: 1px solid var(--gold); border-radius: 16px;
    max-width: 520px; width: 100%; padding: 22px; box-shadow: 0 24px 70px rgba(0,0,0,0.7);
  }}
  .toast {{
    position: fixed; bottom: 18px; inset-inline-end: 18px; z-index: 100;
    background: #0e1e36; border: 1px solid var(--cyan); color: #fff;
    padding: 10px 16px; border-radius: 10px; font-size: 0.84rem; display: none;
    max-width: calc(100vw - 36px);
  }}
  .toast.show {{ display: block; }}
  @media (max-width: 720px) {{
    header {{ padding: 10px 14px; }}
    main {{ padding: 14px 12px 42px; }}
    .tab {{ padding: 8px 11px; font-size: 0.84rem; }}
    #roster-search {{ width: 100% !important; }}
  }}
  @media (prefers-reduced-motion: reduce) {{
    .mokugyo-body, .mokugyo-mallet, .mokugyo-ripple, .btn.recording {{ animation: none !important; }}
    * {{ transition: none !important; }}
  }}
</style>
</head>
<body>
<a class="skip-link" href="#main-studio" data-i18n="skip">Skip to main studio content</a>
<div id="voiceLiveStatus" class="sr-only" aria-live="polite" aria-atomic="true"></div>
<header role="banner">
  <div class="brand">
    <img src="/assets/logo.png" alt="" aria-hidden="true" />
    <div>
      <h1 data-i18n="brand.title">{SERVICE_NAME}</h1>
      <div class="sub" data-i18n="brand.sub">Shared Local Voiceprints · Zero Duplication · v{__version__}</div>
    </div>
  </div>
  <div class="header-actions">
    <span id="badge-engine" class="pill gold">Engine: acoustic_v1</span>
    <button type="button" id="btn-hosting" class="pill local" onclick="openShareModal()">LOCAL ONLY</button>
    <a class="pill" href="https://roshi.face-id.local/" target="_blank" rel="noopener noreferrer" data-i18n="link.twin">Twin: Face ID</a>
    <button type="button" id="btn-install-app" class="pill gold hidden" onclick="installDesktopApp()" data-i18n="btn.installApp">Install App</button>
    <button type="button" class="pill" onclick="refreshAll()" data-i18n="btn.refresh">Refresh</button>
    <select id="studioLocaleSelect" class="locale-select" aria-label="Language"></select>
  </div>
</header>

<main id="main-studio" tabindex="-1">
  <section class="kpi-grid" aria-label="Vault telemetry summary">
    <div class="kpi"><div class="lbl" data-i18n="kpi.people">Canonical People</div><div id="kpi-persons" class="val">0</div><div class="hint">Shared with Face ID &amp; Rosters</div></div>
    <div class="kpi"><div class="lbl" data-i18n="kpi.clips">Unique Voice Clips</div><div id="kpi-blobs" class="val">0</div><div id="kpi-voiced" class="hint">0.0s voiced speech</div></div>
    <div class="kpi"><div class="lbl" data-i18n="kpi.dedup">Dedup Hits Saved</div><div id="kpi-dedup" class="val">0</div><div id="kpi-saved" class="hint">0 KB avoided across apps</div></div>
    <div class="kpi"><div class="lbl" data-i18n="kpi.apps">Connected Apps</div><div id="kpi-apps" class="val">0</div><div class="hint">Zero-copy REST + MCP clients</div></div>
  </section>

  <nav class="tabs" role="tablist" aria-label="Voice ID Studio sections">
    <button type="button" class="tab active" id="tab-roster" role="tab" aria-selected="true" aria-controls="panel-roster" tabindex="0" data-tab="roster" onclick="switchTab('roster')" data-i18n="tab.roster">Voiceprint Roster</button>
    <button type="button" class="tab" id="tab-lab" role="tab" aria-selected="false" aria-controls="panel-lab" tabindex="-1" data-tab="lab" onclick="switchTab('lab')" data-i18n="tab.lab">Enroll &amp; Identify Lab</button>
    <button type="button" class="tab" id="tab-apps" role="tab" aria-selected="false" aria-controls="panel-apps" tabindex="-1" data-tab="apps" onclick="switchTab('apps')" data-i18n="tab.apps">Connected Apps &amp; Dedup</button>
    <button type="button" class="tab" id="tab-engines" role="tab" aria-selected="false" aria-controls="panel-engines" tabindex="-1" data-tab="engines" onclick="switchTab('engines')" data-i18n="tab.engines">Engines &amp; Privacy</button>
    <button type="button" class="tab" id="tab-connect" role="tab" aria-selected="false" aria-controls="panel-connect" tabindex="-1" data-tab="connect" onclick="switchTab('connect')" data-i18n="tab.connect">Connect (Hermes · MCP · API)</button>
  </nav>

  <!-- TAB 1: ROSTER -->
  <section id="panel-roster" class="panel active" role="tabpanel" aria-labelledby="tab-roster" tabindex="0">
    <div class="card">
      <h2>
        <span data-i18n="roster.heading">Shared Speaker &amp; Person Registry</span>
        <div class="row">
          <label for="roster-search" class="sr-only">Search speakers</label>
          <input id="roster-search" type="text" data-i18n-placeholder="roster.searchPh" placeholder="Search name, alias, role, tag..." style="width:240px" oninput="loadPersons()" />
          <button type="button" class="btn cyan" onclick="switchTab('lab')" data-i18n="btn.enrollVoice">+ Enroll Voice</button>
        </div>
      </h2>
      <div id="person-grid" class="person-grid"></div>
    </div>
  </section>

  <!-- TAB 2: ENROLL & IDENTIFY LAB -->
  <section id="panel-lab" class="panel" role="tabpanel" aria-labelledby="tab-lab" tabindex="0">
    <div class="grid-2">
      <div class="card">
        <h2 data-i18n="lab.enrollHeading">Enroll Person Voiceprint</h2>
        <div class="meta-line">Enroll once here (or from any connected app). Duplicate audio clips are automatically SHA-256 deduplicated across all apps.</div>
        <label for="enr-name">Person Display Name</label>
        <input id="enr-name" type="text" placeholder="e.g. Alex Rivera" />
        <div class="row">
          <div style="flex:1;min-width:160px">
            <label for="enr-role">Role / Title (optional)</label>
            <input id="enr-role" type="text" placeholder="e.g. Host, Engineer, Clinician" />
          </div>
          <div style="flex:1;min-width:140px">
            <label for="enr-type">Entity Type</label>
            <select id="enr-type">
              <option value="human">Human</option>
              <option value="ai_agent">AI Agent</option>
              <option value="system">System</option>
            </select>
          </div>
        </div>
        <div class="row">
          <div style="flex:1;min-width:160px">
            <label for="enr-app">Source App ID</label>
            <input id="enr-app" type="text" value="roshi-voice-id-studio" />
          </div>
          <div style="flex:1;min-width:160px">
            <label for="enr-tags">Tags (comma-separated)</label>
            <input id="enr-tags" type="text" placeholder="team, family, podcast" />
          </div>
        </div>
        <label for="enr-file">Audio File (WAV / MP3 / M4A / FLAC) OR Record via Mic</label>
        <input id="enr-file" type="file" accept="audio/*,video/*" />
        <label for="enr-path">Or Local Audio Path on This Machine</label>
        <input id="enr-path" type="text" placeholder="C:/path/to/voice_sample.wav" />
        <div class="row" style="margin-top:12px">
          <button type="button" id="btn-mic-enr" class="btn cyan" onclick="toggleMicRecord('enroll')">Record Mic (4–8s)</button>
          <button type="button" class="btn" onclick="submitEnroll()">Enroll Voiceprint</button>
        </div>
        <pre id="enr-out" style="margin-top:12px; display:none"></pre>
      </div>

      <div class="card">
        <h2 data-i18n="lab.idHeading">Identify (1:N) &amp; Verify (1:1) Lab</h2>
        <div class="meta-line">Drop an audio clip, enter a path, or speak into your mic to test real-time speaker recognition against the shared vault.</div>
        <label for="id-mode">Mode</label>
        <select id="id-mode" onchange="document.getElementById('id-claim-wrap').style.display = this.value === 'verify' ? 'block' : 'none'">
          <option value="identify">Identify Speaker (1:N — Who is speaking?)</option>
          <option value="verify">Verify Speaker (1:1 — Is this a specific person?)</option>
        </select>
        <div id="id-claim-wrap" style="display:none">
          <label for="id-claim">Claimed Person (name, slug, or person_id)</label>
          <input id="id-claim" type="text" placeholder="e.g. Alex Rivera" />
        </div>
        <label for="id-file">Audio File OR Record via Mic</label>
        <input id="id-file" type="file" accept="audio/*,video/*" />
        <label for="id-path">Or Local Audio Path</label>
        <input id="id-path" type="text" placeholder="C:/path/to/test_clip.wav" />
        <div class="row" style="margin-top:12px">
          <button type="button" id="btn-mic-id" class="btn cyan" onclick="toggleMicRecord('identify')">Record Mic &amp; Test</button>
          <button type="button" class="btn" onclick="submitIdentify()">Run Recognition</button>
        </div>
        <div id="id-visual" style="margin-top:14px" aria-live="polite"></div>
        <pre id="id-out" style="margin-top:10px; display:none"></pre>
      </div>
    </div>
  </section>

  <!-- TAB 3: APPS & DEDUP -->
  <section id="panel-apps" class="panel" role="tabpanel" aria-labelledby="tab-apps" tabindex="0">
    <div class="card">
      <h2 data-i18n="apps.heading">Connected Apps Sharing This Voiceprint Vault</h2>
      <div class="meta-line" style="margin-bottom:12px">Every app queries <code>{CANONICAL_URL}api/v1/identify</code> or calls MCP tools directly — zero duplicate audio folders, zero re-training per app.</div>
      <div class="table-wrap">
        <table>
          <thead><tr><th scope="col">App ID</th><th scope="col">Name</th><th scope="col">Enroll</th><th scope="col">Identify</th><th scope="col">Verify</th><th scope="col">Dedup Saves</th><th scope="col">Last Seen</th></tr></thead>
          <tbody id="apps-tbody"></tbody>
        </table>
      </div>
      <div class="row" style="margin-top:14px">
        <label for="new-app-id" class="sr-only">New app ID</label>
        <input id="new-app-id" type="text" placeholder="app_id (e.g. roshi-live-chat-mcp)" style="flex:1;min-width:160px" />
        <label for="new-app-name" class="sr-only">New app display name</label>
        <input id="new-app-name" type="text" placeholder="Display Name" style="flex:1;min-width:160px" />
        <button type="button" class="btn" onclick="registerApp()">Register App</button>
      </div>
    </div>
  </section>

  <!-- TAB 4: ENGINES & PRIVACY -->
  <section id="panel-engines" class="panel" role="tabpanel" aria-labelledby="tab-engines" tabindex="0">
    <div class="grid-2">
      <div class="card">
        <h2 data-i18n="eng.heading">Local Embedding Engines (0% Cloud)</h2>
        <div id="engines-list"></div>
        <div class="row" style="margin-top:12px">
          <button type="button" class="btn cyan" onclick="reembedAll()">Re-Embed All Stored Clips</button>
        </div>
      </div>
      <div class="card">
        <h2 data-i18n="eng.thresholdsHeading">Thresholds, Privacy &amp; Portable Bundles</h2>
        <label for="set-match">Match Threshold (1:N cosine, default 0.72)</label>
        <input id="set-match" type="number" step="0.01" min="0.50" max="0.98" value="0.72" />
        <label for="set-verify">Verify Threshold (1:1 cosine, default 0.75)</label>
        <input id="set-verify" type="number" step="0.01" min="0.55" max="0.98" value="0.75" />
        <div class="row" style="margin-top:12px">
          <button type="button" class="btn" onclick="saveSettings()">Save Thresholds</button>
          <button type="button" class="btn cyan" onclick="exportBundle()">Export Voiceprint Bundle (Embeddings Only)</button>
        </div>
        <pre id="policy-box" style="margin-top:12px"></pre>
      </div>
    </div>
  </section>

  <!-- TAB 5: CONNECT -->
  <section id="panel-connect" class="panel" role="tabpanel" aria-labelledby="tab-connect" tabindex="0">
    <div class="card">
      <h2 data-i18n="conn.heading">Connect Hermes, OpenClaw, Antigravity, Codex, Claude Code &amp; Local Apps</h2>
      <h3>1. Drop-In HTTP REST API (Live Chat / Arcane OS / Python / Node / Shell)</h3>
      <pre>curl -k -X POST {CANONICAL_URL}api/v1/identify \\
  -H "Content-Type: application/json" \\
  -d '{{"audio_path": "/path/to/clip.wav", "app_id": "my-local-app"}}'</pre>
      <h3>2. Hermes / OpenClaw / Claude Code / Codex MCP Config</h3>
      <pre>{{
  "mcpServers": {{
    "{SERVICE_ID}": {{
      "command": "python",
      "args": ["bootstrap_mcp.py"]
    }}
  }}
}}</pre>
      <h3>3. Standalone CLI</h3>
      <pre>roshi-voice-id-cli enroll --name "Alex Rivera" --audio sample.wav --app-id my-app
roshi-voice-id-cli identify --audio meeting_clip.wav --app-id my-app
roshi-voice-id-cli timeline --audio full_recording.wav --app-id transcription</pre>
    </div>
  </section>
</main>

<!-- Zen Mokugyo Loader -->
<div id="mokugyo-overlay" class="mokugyo-overlay" role="status" aria-live="polite" aria-hidden="true">
  <div class="mokugyo-card">
    <div class="mokugyo-stage">
      <div class="mokugyo-ripple"></div>
      <img class="mokugyo-body" src="/assets/mokugyo.png" alt="Zen Mokugyo" />
      <img class="mokugyo-mallet" src="/assets/mokugyo-mallet.png" alt="Mokugyo Mallet" />
    </div>
    <div id="mokugyo-msg" style="color:var(--gold-bright); font-weight:600; font-size:0.92rem">Listening to voiceprints...</div>
  </div>
</div>

<!-- LAN Share / Hosting Modal -->
<div id="share-modal" class="modal-bg" role="dialog" aria-modal="true" aria-labelledby="shareModalTitle" aria-hidden="true" onclick="if(event.target===this)closeModal('share-modal')">
  <div class="modal">
    <h2 id="shareModalTitle" style="margin-top:0; color:var(--gold-bright)" data-i18n="modal.shareTitle">Local Hosting &amp; Intranet (LAN) Access</h2>
    <div id="share-content" class="meta-line">Loading...</div>
    <div class="row" style="margin-top:16px; justify-content:flex-end">
      <button type="button" id="btn-toggle-lan" class="btn cyan" onclick="toggleIntranet()">Enable Intranet (LAN)</button>
      <button type="button" class="btn" onclick="closeModal('share-modal')" data-i18n="btn.close">Close</button>
    </div>
  </div>
</div>

<!-- Origin-Guarded Desktop App Install Modal -->
<div id="install-modal" class="modal-bg" role="dialog" aria-modal="true" aria-labelledby="installModalTitle" aria-hidden="true">
  <div class="modal" style="text-align:center">
    <img src="/assets/logo.png" alt="" aria-hidden="true" style="width:68px; height:68px; margin-bottom:8px" />
    <h2 id="installModalTitle" style="margin:0 0 8px; color:var(--gold-bright)" data-i18n="modal.installTitle">Install Roshi's Voice ID Studio</h2>
    <p class="meta-line">Install as a standalone local desktop app with auto-waking shortcut at <code>{CANONICAL_URL}</code>.</p>
    <div class="row" style="justify-content:center; margin-top:16px">
      <button type="button" class="btn" onclick="installDesktopApp()" data-i18n="btn.installDesktop">Install Desktop App</button>
      <button type="button" class="pill" onclick="dismissInstall()" data-i18n="btn.notNow">Not now</button>
    </div>
  </div>
</div>

<div id="toast" class="toast" role="status" aria-live="polite"></div>

<script>
const CANONICAL_HOST = "{LOCAL_HOSTNAME}";
const VOICE_STORAGE_KEY = "roshi_voice_id_studio_locale";
const VOICE_SUPPORTED_LOCALES = ["en", "es", "zh", "hi", "ar", "pt", "fr", "ja", "de", "ko"];
const VOICE_LOCALE_LABELS = {{
  en: "English", es: "Español", zh: "中文", hi: "हिन्दी", ar: "العربية",
  pt: "Português", fr: "Français", ja: "日本語", de: "Deutsch", ko: "한국어",
}};
const VOICE_I18N = {{
  en: {{
    "skip": "Skip to main studio content",
    "link.twin": "Twin: Face ID", "btn.installApp": "Install App", "btn.refresh": "Refresh",
    "kpi.people": "Canonical People", "kpi.clips": "Unique Voice Clips",
    "kpi.dedup": "Dedup Hits Saved", "kpi.apps": "Connected Apps",
    "tab.roster": "Voiceprint Roster", "tab.lab": "Enroll & Identify Lab",
    "tab.apps": "Connected Apps & Dedup", "tab.engines": "Engines & Privacy",
    "tab.connect": "Connect (Hermes · MCP · API)",
    "roster.heading": "Shared Speaker & Person Registry",
    "roster.searchPh": "Search name, alias, role, tag...",
    "btn.enrollVoice": "+ Enroll Voice", "btn.close": "Close",
    "btn.installDesktop": "Install Desktop App", "btn.notNow": "Not now",
    "modal.shareTitle": "Local Hosting & Intranet (LAN) Access",
  }},
  es: {{
    "skip": "Saltar al contenido principal del estudio",
    "link.twin": "Gemelo: Face ID", "btn.installApp": "Instalar app", "btn.refresh": "Actualizar",
    "kpi.people": "Personas canónicas", "kpi.clips": "Clips de voz únicos",
    "kpi.dedup": "Duplicados evitados", "kpi.apps": "Apps conectadas",
    "tab.roster": "Registro de voces", "tab.lab": "Laboratorio de registro",
    "tab.apps": "Apps y deduplicación", "tab.engines": "Motores y privacidad",
    "tab.connect": "Conectar (Hermes · MCP · API)",
    "roster.heading": "Registro compartido de personas",
    "roster.searchPh": "Buscar nombre, alias, rol...",
    "btn.enrollVoice": "+ Registrar voz", "btn.close": "Cerrar",
    "modal.shareTitle": "Alojamiento local y acceso Intranet (LAN)",
  }},
  zh: {{
    "skip": "跳到工作室主内容",
    "link.twin": "孪生应用：Face ID", "btn.installApp": "安装应用", "btn.refresh": "刷新",
    "kpi.people": "标准人员数", "kpi.clips": "唯一语音片段",
    "kpi.dedup": "已避免重复", "kpi.apps": "已连接应用",
    "tab.roster": "声纹名录", "tab.lab": "录入与识别实验室",
    "tab.apps": "已连应用与去重", "tab.engines": "引擎与隐私",
    "tab.connect": "连接（Hermes · MCP · API）",
    "roster.heading": "共享说话人与人员注册表",
    "roster.searchPh": "搜索姓名、别名、角色…",
    "btn.enrollVoice": "+ 录入声音", "btn.close": "关闭",
  }},
  hi: {{
    "skip": "स्टूडियो मुख्य सामग्री पर जाएँ",
    "link.twin": "ट्विन: फेस आईडी", "btn.refresh": "रीफ़्रेश",
    "tab.roster": "वॉयसप्रिंट रोस्टर", "tab.lab": "नामांकन व पहचान लैब",
    "tab.apps": "जुड़े ऐप्स", "tab.engines": "इंजन व गोपनीयता",
    "tab.connect": "कनेक्ट (Hermes · MCP · API)",
    "roster.searchPh": "नाम, उपनाम, भूमिका खोजें...", "btn.close": "बंद करें",
  }},
  ar: {{
    "skip": "الانتقال إلى محتوى الاستوديو الرئيسي",
    "link.twin": "التوأم: معرّف الوجه", "btn.installApp": "تثبيت التطبيق", "btn.refresh": "تحديث",
    "kpi.people": "الأشخاص الموحّدون", "kpi.clips": "مقاطع صوت فريدة",
    "kpi.dedup": "التكرارات المحفوظة", "kpi.apps": "التطبيقات المتصلة",
    "tab.roster": "سجل البصمات الصوتية", "tab.lab": "مختبر التسجيل والتعرّف",
    "tab.apps": "التطبيقات وإزالة التكرار", "tab.engines": "المحركات والخصوصية",
    "tab.connect": "الاتصال (Hermes · MCP · API)",
    "roster.heading": "سجل المتحدثين والأشخاص المشترك",
    "roster.searchPh": "ابحث بالاسم أو اللقب أو الدور...",
    "btn.enrollVoice": "+ تسجيل صوت", "btn.close": "إغلاق",
    "modal.shareTitle": "الاستضافة المحلية والوصول عبر الشبكة (LAN)",
  }},
  pt: {{
    "skip": "Pular para o conteúdo principal", "btn.refresh": "Atualizar",
    "tab.roster": "Registro de vozes", "tab.lab": "Laboratório",
    "tab.apps": "Apps e deduplicação", "tab.engines": "Motores e privacidade",
    "tab.connect": "Conectar (Hermes · MCP · API)",
    "roster.searchPh": "Buscar nome, apelido, papel...", "btn.close": "Fechar",
  }},
  fr: {{
    "skip": "Aller au contenu principal du studio", "btn.refresh": "Actualiser",
    "tab.roster": "Registre vocal", "tab.lab": "Labo d’enregistrement",
    "tab.apps": "Applications et dédup", "tab.engines": "Moteurs et confidentialité",
    "tab.connect": "Connecter (Hermes · MCP · API)",
    "roster.searchPh": "Rechercher nom, alias, rôle...", "btn.close": "Fermer",
  }},
  ja: {{
    "skip": "スタジオのメインコンテンツへスキップ", "btn.refresh": "更新",
    "tab.roster": "声紋名簿", "tab.lab": "登録・識別ラボ",
    "tab.apps": "連携アプリ & 重複排除", "tab.engines": "エンジン & プライバシー",
    "tab.connect": "接続 (Hermes · MCP · API)",
    "roster.searchPh": "名前・別名・役割を検索...", "btn.close": "閉じる",
  }},
  de: {{
    "skip": "Zum Studio-Hauptinhalt springen", "btn.refresh": "Aktualisieren",
    "tab.roster": "Stimmabdruck-Liste", "tab.lab": "Registrierungs- & Testlabor",
    "tab.apps": "Verbundene Apps", "tab.engines": "Engines & Datenschutz",
    "tab.connect": "Verbinden (Hermes · MCP · API)",
    "roster.searchPh": "Name, Alias, Rolle suchen...", "btn.close": "Schließen",
  }},
  ko: {{
    "skip": "스튜디오 본문으로 건너뛰기", "btn.refresh": "새로고침",
    "tab.roster": "성문 명부", "tab.lab": "등록 및 식별 랩",
    "tab.apps": "연결된 앱 및 중복 제거", "tab.engines": "엔진 및 개인정보",
    "tab.connect": "연결 (Hermes · MCP · API)",
    "roster.searchPh": "이름, 별칭, 역할 검색...", "btn.close": "닫기",
  }},
}};

function normalizeVoiceLocale(tag) {{
  if (!tag || typeof tag !== "string") return "";
  const cleaned = tag.trim().replace(/_/g, "-");
  if (!cleaned) return "";
  try {{
    if (typeof Intl !== "undefined" && typeof Intl.Locale === "function") {{
      const l = new Intl.Locale(cleaned);
      const m = typeof l.maximize === "function" ? l.maximize() : l;
      const b = (m.language || l.language || "").toLowerCase();
      if (VOICE_SUPPORTED_LOCALES.includes(b)) return b;
    }}
  }} catch {{}}
  const p = cleaned.toLowerCase().split("-")[0];
  return VOICE_SUPPORTED_LOCALES.includes(p) ? p : "";
}}

function resolveVoiceLocale() {{
  try {{
    const q = normalizeVoiceLocale(new URLSearchParams(window.location.search || "").get("lang") || "");
    if (q) {{
      try {{ localStorage.setItem(VOICE_STORAGE_KEY, q); }} catch {{}}
      return q;
    }}
  }} catch {{}}
  try {{
    const s = normalizeVoiceLocale(localStorage.getItem(VOICE_STORAGE_KEY) || "");
    if (s) return s;
  }} catch {{}}
  const navs = [];
  if (Array.isArray(navigator.languages)) navs.push(...navigator.languages);
  if (navigator.language) navs.push(navigator.language);
  for (const c of navs) {{
    const m = normalizeVoiceLocale(c);
    if (m) return m;
  }}
  return "en";
}}

function applyVoiceLocale(loc, persist) {{
  const code = VOICE_SUPPORTED_LOCALES.includes(loc) ? loc : "en";
  const dict = VOICE_I18N[code] || VOICE_I18N.en;
  const fb = VOICE_I18N.en;
  document.documentElement.lang = code;
  document.documentElement.dir = code === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-i18n]").forEach(el => {{
    const k = el.getAttribute("data-i18n");
    const v = dict[k] || fb[k];
    if (v) el.textContent = v;
  }});
  document.querySelectorAll("[data-i18n-placeholder]").forEach(el => {{
    const k = el.getAttribute("data-i18n-placeholder");
    const v = dict[k] || fb[k];
    if (v) el.setAttribute("placeholder", v);
  }});
  const sel = document.getElementById("studioLocaleSelect");
  if (sel && sel.value !== code) sel.value = code;
  if (persist) {{
    try {{ localStorage.setItem(VOICE_STORAGE_KEY, code); }} catch {{}}
    const live = document.getElementById("voiceLiveStatus");
    if (live) live.textContent = VOICE_LOCALE_LABELS[code] || code;
  }}
}}

function initVoiceI18n() {{
  const sel = document.getElementById("studioLocaleSelect");
  if (sel && !sel.options.length) {{
    for (const c of VOICE_SUPPORTED_LOCALES) {{
      const o = document.createElement("option");
      o.value = c;
      o.textContent = VOICE_LOCALE_LABELS[c] || c;
      sel.appendChild(o);
    }}
    sel.addEventListener("change", (ev) => applyVoiceLocale(ev.target.value, true));
  }}
  applyVoiceLocale(resolveVoiceLocale(), false);
}}

let _modalOpener = null;
function openModal(id) {{
  _modalOpener = document.activeElement;
  const m = document.getElementById(id);
  if (!m) return;
  m.classList.add("show");
  m.setAttribute("aria-hidden", "false");
  const first = m.querySelector("button, input, select, a[href], [tabindex]:not([tabindex='-1'])");
  if (first) setTimeout(() => first.focus(), 10);
}}
function closeModal(id) {{
  const m = document.getElementById(id);
  if (!m) return;
  m.classList.remove("show");
  m.setAttribute("aria-hidden", "true");
  if (_modalOpener && typeof _modalOpener.focus === "function") _modalOpener.focus();
  _modalOpener = null;
}}

let _deferredPrompt = null;
let _micState = null;
let _recordedB64 = {{ enroll: "", identify: "" }};
let _hostingMode = "local_only";

function showLoader(msg) {{
  document.getElementById("mokugyo-msg").textContent = msg || "Processing voiceprint...";
  const ov = document.getElementById("mokugyo-overlay");
  ov.classList.add("show");
  ov.setAttribute("aria-hidden", "false");
}}
function hideLoader() {{
  const ov = document.getElementById("mokugyo-overlay");
  ov.classList.remove("show");
  ov.setAttribute("aria-hidden", "true");
}}
function toast(msg) {{
  const el = document.getElementById("toast");
  el.textContent = msg; el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 3200);
}}

function switchTab(name) {{
  document.querySelectorAll(".tab").forEach(t => {{
    const active = t.dataset.tab === name;
    t.classList.toggle("active", active);
    t.setAttribute("aria-selected", active ? "true" : "false");
    t.setAttribute("tabindex", active ? "0" : "-1");
  }});
  document.querySelectorAll(".panel").forEach(p => p.classList.toggle("active", p.id === "panel-" + name));
}}

(function initTabAndModalKeys() {{
  const tablist = document.querySelector(".tabs[role='tablist']");
  if (tablist) {{
    tablist.addEventListener("keydown", (e) => {{
      const tabs = [...tablist.querySelectorAll("[role='tab']")];
      const idx = tabs.indexOf(document.activeElement);
      if (idx === -1) return;
      const isRtl = document.documentElement.dir === "rtl";
      let nextIdx = -1;
      if (e.key === "ArrowRight") nextIdx = (idx + (isRtl ? -1 : 1) + tabs.length) % tabs.length;
      else if (e.key === "ArrowLeft") nextIdx = (idx + (isRtl ? 1 : -1) + tabs.length) % tabs.length;
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = tabs.length - 1;
      if (nextIdx >= 0) {{
        e.preventDefault();
        switchTab(tabs[nextIdx].dataset.tab);
        tabs[nextIdx].focus();
      }}
    }});
  }}
  document.addEventListener("keydown", (e) => {{
    const m = document.querySelector(".modal-bg.show");
    if (!m) return;
    if (e.key === "Escape") {{
      e.preventDefault();
      if (m.id === "install-modal") dismissInstall();
      else closeModal(m.id);
      return;
    }}
    if (e.key === "Tab") {{
      const focusables = [...m.querySelectorAll("button, input, select, a[href], [tabindex]:not([tabindex='-1'])")]
        .filter(el => !el.disabled && el.offsetParent !== null);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) {{ e.preventDefault(); last.focus(); }}
      else if (!e.shiftKey && document.activeElement === last) {{ e.preventDefault(); first.focus(); }}
    }}
  }});
}})();

async function api(path, opts) {{
  const r = await fetch(path, opts);
  return await r.json();
}}

function fmtBytes(b) {{
  if (!b) return "0 B";
  if (b < 1024) return b + " B";
  if (b < 1024 * 1024) return (b / 1024).toFixed(1) + " KB";
  return (b / (1024 * 1024)).toFixed(2) + " MB";
}}

function esc(s) {{
  return String(s || "").replace(/[&<>"]/g, c => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }}[c]));
}}

async function refreshAll() {{
  try {{
    const st = await api("/api/v1/status");
    const s = st.stats || {{}};
    document.getElementById("kpi-persons").textContent = s.person_count || 0;
    document.getElementById("kpi-blobs").textContent = s.unique_audio_blobs || 0;
    document.getElementById("kpi-voiced").textContent = (s.total_voiced_seconds || 0).toFixed(1) + "s voiced speech";
    document.getElementById("kpi-dedup").textContent = s.dedup_hits || 0;
    document.getElementById("kpi-saved").textContent = fmtBytes(s.bytes_saved_by_dedup || 0) + " avoided across apps";
    document.getElementById("kpi-apps").textContent = s.connected_app_count || 0;

    const eng = st.engines || {{}};
    document.getElementById("badge-engine").textContent = "Engine: " + (eng.active_engine || "acoustic_v1");

    const h = st.hosting || {{}};
    _hostingMode = h.mode || "local_only";
    const hb = document.getElementById("btn-hosting");
    hb.textContent = _hostingMode === "intranet" ? "INTRANET (LAN)" : "LOCAL ONLY";
    hb.className = "pill " + (_hostingMode === "intranet" ? "lan" : "local");

    const es = st.engine_settings || {{}};
    document.getElementById("set-match").value = es.match_threshold ?? 0.72;
    document.getElementById("set-verify").value = es.verify_threshold ?? 0.75;
    document.getElementById("policy-box").textContent = JSON.stringify(st.policy || {{}}, null, 2);

    renderEngines(eng);
    await loadPersons();
    await loadApps();
  }} catch (e) {{
    toast("Status refresh error: " + e.message);
  }}
}}

async function loadPersons() {{
  const q = encodeURIComponent(document.getElementById("roster-search").value || "");
  const res = await api("/api/v1/persons?include_shared=1&q=" + q);
  const grid = document.getElementById("person-grid");
  const list = res.persons || [];
  if (!list.length) {{
    grid.innerHTML = '<div class="meta-line">No voiceprints enrolled yet. Open the <b>Enroll &amp; Identify Lab</b> tab to enroll your first voice!</div>';
    return;
  }}
  grid.innerHTML = list.map(p => `
    <div class="person-card">
      <div class="person-head">
        <div>
          <div class="person-name">${{esc(p.display_name)}}</div>
          <div class="person-role">${{esc(p.role || p.entity_type || "human")}}</div>
        </div>
        <span class="badge ${{p.face_id_linked ? 'mint' : 'gold'}}">${{p.face_id_linked ? 'Voice + Face ID' : esc(p.entity_type || 'human')}}</span>
      </div>
      <div class="meta-line">ID: <code>${{esc(p.person_id)}}</code> · <b>${{p.sample_count}}</b> clip(s) · ${{(p.total_voiced_seconds || 0).toFixed(1)}}s voiced</div>
      <div class="row">
        ${{(p.enrolled_engines || []).map(e => `<span class="badge">${{esc(e)}}</span>`).join("")}}
        ${{Object.keys(p.app_links || {{}}).map(a => `<span class="badge gold">${{esc(a)}}</span>`).join("")}}
      </div>
      <div class="row" style="margin-top:4px">
        <button class="pill" onclick="prefillEnroll('${{esc(p.display_name)}}')">+ Add Sample</button>
        <button class="pill" onclick="deletePerson('${{esc(p.person_id)}}', '${{esc(p.display_name)}}')">Remove</button>
      </div>
    </div>
  `).join("");
}}

function prefillEnroll(name) {{
  document.getElementById("enr-name").value = name;
  switchTab("lab");
}}

async function deletePerson(pid, name) {{
  if (!confirm("Remove voiceprints for " + name + " (" + pid + ")?")) return;
  showLoader("Removing voiceprint...");
  try {{
    await api("/api/v1/persons/" + encodeURIComponent(pid) + "?confirm=true", {{ method: "DELETE" }});
    toast("Removed " + name);
    await refreshAll();
  }} finally {{ hideLoader(); }}
}}

async function loadApps() {{
  const res = await api("/api/v1/apps");
  const tbody = document.getElementById("apps-tbody");
  const apps = res.apps || [];
  if (!apps.length) {{
    tbody.innerHTML = '<tr><td colspan="7" class="meta-line">No apps recorded yet — enroll or identify with any <code>app_id</code> to auto-register.</td></tr>';
    return;
  }}
  tbody.innerHTML = apps.map(a => `
    <tr>
      <td><code>${{esc(a.app_id)}}</code></td>
      <td>${{esc(a.display_name)}}</td>
      <td>${{a.enroll_calls || 0}}</td>
      <td>${{a.identify_calls || 0}}</td>
      <td>${{a.verify_calls || 0}}</td>
      <td style="color:var(--mint); font-weight:700">${{a.dedup_saves || 0}}</td>
      <td class="meta-line">${{esc((a.last_seen_at || "").slice(0, 19).replace("T", " "))}}</td>
    </tr>
  `).join("");
}}

function renderEngines(eng) {{
  const el = document.getElementById("engines-list");
  const built = eng.built_in_engine || {{}};
  const models = eng.neural_onnx_models || [];
  let html = `<div class="person-card" style="margin-bottom:10px">
    <div class="person-head"><div class="person-name">${{esc(built.display_name)}}</div><span class="badge mint">Built-in Ready</span></div>
    <div class="meta-line">${{esc(built.description)}}</div>
  </div>`;
  html += models.map(m => `
    <div class="person-card" style="margin-bottom:10px">
      <div class="person-head">
        <div><div class="person-name">${{esc(m.display_name)}}</div><div class="meta-line">${{m.embedding_dim}}-dim · ~${{m.approx_mb}} MB · ${{esc(m.license)}}</div></div>
        <span class="badge ${{m.ready ? 'mint' : 'gold'}}">${{m.ready ? 'Ready' : (m.installed ? 'Needs onnxruntime' : 'Optional')}}</span>
      </div>
      <div class="meta-line">${{esc(m.description)}}</div>
      ${{!m.installed ? `<div><button class="btn cyan" onclick="downloadModel('${{esc(m.model_key)}}')">Download Local ONNX</button></div>` : ''}}
    </div>
  `).join("");
  el.innerHTML = html;
}}

async function downloadModel(key) {{
  showLoader("Downloading local neural speaker model (" + key + ")...");
  try {{
    const res = await api("/api/v1/engines/download", {{
      method: "POST", headers: {{"Content-Type": "application/json"}},
      body: JSON.stringify({{ model_key: key }})
    }});
    toast(res.ok ? "Model ready: " + key : (res.message || "Download failed"));
    await refreshAll();
  }} finally {{ hideLoader(); }}
}}

async function reembedAll() {{
  showLoader("Re-embedding canonical clips across vault...");
  try {{
    const res = await api("/api/v1/engines/reembed", {{
      method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{ engine: "auto" }})
    }});
    toast("Re-embedded " + (res.reembedded_blobs || 0) + " clips.");
    await refreshAll();
  }} finally {{ hideLoader(); }}
}}

async function saveSettings() {{
  const res = await api("/api/v1/engines/settings", {{
    method: "POST", headers: {{"Content-Type": "application/json"}},
    body: JSON.stringify({{
      match_threshold: parseFloat(document.getElementById("set-match").value),
      verify_threshold: parseFloat(document.getElementById("set-verify").value)
    }})
  }});
  toast(res.ok ? "Saved thresholds." : "Save failed");
}}

async function exportBundle() {{
  showLoader("Exporting SHA-256 voiceprint bundle...");
  try {{
    const res = await api("/api/v1/bundles/export", {{
      method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{ include_audio_clips: false }})
    }});
    toast(res.ok ? "Exported to " + res.path : "Export failed");
  }} finally {{ hideLoader(); }}
}}

async function registerApp() {{
  const app_id = document.getElementById("new-app-id").value.trim();
  if (!app_id) return toast("Enter an app_id");
  await api("/api/v1/apps", {{
    method: "POST", headers: {{"Content-Type": "application/json"}},
    body: JSON.stringify({{ app_id, display_name: document.getElementById("new-app-name").value.trim() || app_id }})
  }});
  document.getElementById("new-app-id").value = "";
  document.getElementById("new-app-name").value = "";
  toast("Registered " + app_id);
  await loadApps();
}}

function fileToBase64(file) {{
  return new Promise((resolve, reject) => {{
    const r = new FileReader();
    r.onload = () => resolve(String(r.result).split(",")[1] || "");
    r.onerror = reject;
    r.readAsDataURL(file);
  }});
}}

// In-browser 16 kHz mono WAV recorder using WebAudio API
async function toggleMicRecord(target) {{
  const btn = document.getElementById(target === "enroll" ? "btn-mic-enr" : "btn-mic-id");
  if (_micState) {{
    const st = _micState; _micState = null;
    st.proc.disconnect(); st.src.disconnect(); st.stream.getTracks().forEach(t => t.stop());
    btn.classList.remove("recording");
    btn.textContent = target === "enroll" ? "Record Mic (4–8s)" : "Record Mic & Test";
    const totalLen = st.chunks.reduce((a, c) => a + c.length, 0);
    const merged = new Float32Array(totalLen);
    let off = 0; for (const c of st.chunks) {{ merged.set(c, off); off += c.length; }}
    const resampled = resampleTo16k(merged, st.sr);
    _recordedB64[target] = encodeWavBase64(resampled, 16000);
    toast("Captured " + (resampled.length / 16000).toFixed(1) + "s of mic audio!");
    if (target === "identify") await submitIdentify();
    return;
  }}
  try {{
    const stream = await navigator.mediaDevices.getUserMedia({{ audio: true }});
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(4096, 1, 1);
    const chunks = [];
    proc.onaudioprocess = ev => chunks.push(new Float32Array(ev.inputBuffer.getChannelData(0)));
    src.connect(proc); proc.connect(ctx.destination);
    _micState = {{ stream, ctx, src, proc, chunks, sr: ctx.sampleRate }};
    btn.classList.add("recording");
    btn.textContent = "Stop Recording";
  }} catch (e) {{
    toast("Microphone unavailable: " + e.message);
  }}
}}

function resampleTo16k(samples, srcSr) {{
  if (srcSr === 16000) return samples;
  const outLen = Math.max(1, Math.round(samples.length * 16000 / srcSr));
  const out = new Float32Array(outLen);
  const ratio = (samples.length - 1) / Math.max(1, outLen - 1);
  for (let i = 0; i < outLen; i++) {{
    const pos = i * ratio; const lo = Math.floor(pos); const hi = Math.min(samples.length - 1, lo + 1);
    const frac = pos - lo; out[i] = samples[lo] * (1 - frac) + samples[hi] * frac;
  }}
  return out;
}}

function encodeWavBase64(samples, sr) {{
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buf);
  const ws = (o, s) => {{ for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); }};
  ws(0, "RIFF"); v.setUint32(4, 36 + samples.length * 2, true); ws(8, "WAVE");
  ws(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  ws(36, "data"); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {{
    const s = Math.max(-1, Math.min(1, samples[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 32768 : s * 32767, true);
  }}
  let bin = ""; const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i += 8192) bin += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(bin);
}}

async function submitEnroll() {{
  const name = document.getElementById("enr-name").value.trim();
  if (!name) return toast("Enter a person display name first.");
  const payload = {{
    display_name: name,
    role: document.getElementById("enr-role").value.trim(),
    entity_type: document.getElementById("enr-type").value,
    app_id: document.getElementById("enr-app").value.trim() || "roshi-voice-id-studio",
    tags: document.getElementById("enr-tags").value.split(",").map(s => s.trim()).filter(Boolean)
  }};
  const f = document.getElementById("enr-file").files[0];
  const p = document.getElementById("enr-path").value.trim();
  if (f) payload.audio_b64 = await fileToBase64(f);
  else if (_recordedB64.enroll) payload.audio_b64 = _recordedB64.enroll;
  else if (p) payload.audio_path = p;
  else return toast("Select an audio file, enter a path, or record from mic.");

  showLoader("Extracting & deduplicating voiceprint...");
  try {{
    const res = await api("/api/v1/enroll", {{
      method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify(payload)
    }});
    const pre = document.getElementById("enr-out");
    pre.style.display = "block"; pre.textContent = JSON.stringify(res, null, 2);
    _recordedB64.enroll = "";
    toast(res.deduplicated ? "Deduplicated existing clip for " + name : (res.ok ? "Enrolled " + name : (res.message || "Enrollment failed")));
    await refreshAll();
  }} finally {{ hideLoader(); }}
}}

async function submitIdentify() {{
  const mode = document.getElementById("id-mode").value;
  const payload = {{ app_id: "roshi-voice-id-studio" }};
  if (mode === "verify") payload.claimed_person = document.getElementById("id-claim").value.trim();
  const f = document.getElementById("id-file").files[0];
  const p = document.getElementById("id-path").value.trim();
  if (f) payload.audio_b64 = await fileToBase64(f);
  else if (_recordedB64.identify) payload.audio_b64 = _recordedB64.identify;
  else if (p) payload.audio_path = p;
  else return toast("Select an audio file, enter a path, or record from mic.");

  showLoader(mode === "verify" ? "Verifying speaker voiceprint..." : "Matching voiceprint across shared registry...");
  try {{
    const endpoint = mode === "verify" ? "/api/v1/verify" : "/api/v1/identify";
    const res = await api(endpoint, {{
      method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify(payload)
    }});
    _recordedB64.identify = "";
    const pre = document.getElementById("id-out");
    pre.style.display = "block"; pre.textContent = JSON.stringify(res, null, 2);
    const vis = document.getElementById("id-visual");
    if (mode === "verify") {{
      vis.innerHTML = `<div class="person-card"><div class="person-head"><div class="person-name">${{res.verified ? "VERIFIED: " + esc(res.display_name) : "NOT VERIFIED"}}</div><span class="badge ${{res.verified ? 'mint' : 'gold'}}">${{((res.confidence || 0)*100).toFixed(1)}}%</span></div><div class="meta-line">Similarity: ${{(res.similarity || 0).toFixed(4)}} (threshold ${{(res.threshold || 0).toFixed(2)}})</div></div>`;
    }} else {{
      const cands = res.candidates || [];
      vis.innerHTML = `<div class="person-card">
        <div class="person-head"><div class="person-name">${{res.matched ? "Matched: " + esc(res.display_name) : "Decision: " + esc(res.decision)}}</div><span class="badge ${{res.matched ? 'mint' : 'gold'}}">${{((res.confidence || 0)*100).toFixed(1)}}%</span></div>
        ${{cands.slice(0, 4).map(c => `<div style="margin-top:6px"><div class="row" style="justify-content:space-between; font-size:0.82rem"><span>${{esc(c.display_name)}}</span><span>${{(c.similarity*100).toFixed(1)}}%</span></div><div class="bar-wrap"><div class="bar-fill" style="width:${{Math.max(4, Math.min(100, c.similarity*100))}}%"></div></div></div>`).join("")}}
      </div>`;
    }}
  }} finally {{ hideLoader(); }}
}}

async function openShareModal() {{
  openModal("share-modal");
  const btn = document.getElementById("btn-toggle-lan");
  btn.textContent = _hostingMode === "intranet" ? "Switch to Local Only" : "Enable Intranet (LAN)";
  const box = document.getElementById("share-content");
  try {{
    const s = await api("/api/v1/hosting/share");
    box.innerHTML = `
      <div>Canonical HTTPS URL: <a href="{CANONICAL_URL}" target="_blank">{CANONICAL_URL}</a></div>
      <div style="margin-top:8px">Mode: <b>${{esc(s.mode || _hostingMode)}}</b></div>
      ${{s.qr_svg ? `<div style="margin:12px auto; width:210px; background:#fff; padding:10px; border-radius:10px">${{s.qr_svg}}</div>` : ''}}
      ${{s.mdns_url ? `<div class="meta-line">LAN mDNS: <code>${{esc(s.mdns_url)}}</code></div>` : ''}}
      ${{s.ip_url ? `<div class="meta-line">LAN IP: <code>${{esc(s.ip_url)}}</code></div>` : ''}}
    `;
  }} catch (e) {{
    box.textContent = "LAN share details are available from loopback only.";
  }}
}}

async function toggleIntranet() {{
  const action = _hostingMode === "intranet" ? "disable_intranet" : "enable_intranet";
  await api("/api/v1/hosting", {{
    method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify({{ action }})
  }});
  toast("Updated hosting mode: " + action);
  setTimeout(refreshAll, 900);
}}

// Origin-guarded PWA & Desktop App Install UI
function isCanonicalOrigin() {{
  return window.location.protocol === "https:" && window.location.hostname.toLowerCase() === CANONICAL_HOST;
}}

window.addEventListener("beforeinstallprompt", e => {{
  if (!isCanonicalOrigin()) return;
  e.preventDefault(); _deferredPrompt = e;
  document.getElementById("btn-install-app").classList.remove("hidden");
}});

async function checkAppInstall() {{
  if (!isCanonicalOrigin()) return;
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {{}});
  try {{
    const st = await api("/api/v1/app/status");
    if (!st.installed) {{
      document.getElementById("btn-install-app").classList.remove("hidden");
      if (!st.dismissed) openModal("install-modal");
    }}
  }} catch (e) {{}}
}}

async function installDesktopApp() {{
  if (_deferredPrompt) {{ _deferredPrompt.prompt(); _deferredPrompt = null; }}
  const res = await api("/api/v1/app/install", {{ method: "POST" }});
  closeModal("install-modal");
  if (res.installed) document.getElementById("btn-install-app").classList.add("hidden");
  toast("Desktop app shortcut ready!");
}}

async function dismissInstall() {{
  closeModal("install-modal");
  await api("/api/v1/app/dismiss-install", {{ method: "POST" }});
}}

initVoiceI18n();
refreshAll();
checkAppInstall();
</script>
</body>
</html>"""
