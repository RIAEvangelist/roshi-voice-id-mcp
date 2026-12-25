"""Accessibility, WAI-ARIA, responsive layout & 10-locale auto-init tests for Roshi's Voice ID MCP."""

from __future__ import annotations

import threading
import urllib.request
from pathlib import Path

from voice_id_mcp.dashboard_studio import render_dashboard_html
from voice_id_mcp.hosting import create_http_server
from voice_id_mcp.lan_share import LAN_SHARE_WIDGET_SCRIPT, render_lan_signin_gate_html
from voice_id_mcp.vault import VoiceIDVault

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "site"
SUPPORTED_LOCALES = ("en", "es", "zh", "hi", "ar", "pt", "fr", "ja", "de", "ko")


def test_static_site_wai_aria_and_landmarks() -> None:
    for page in ("index.html", "integration.html", "privacy.html"):
        html = (SITE_DIR / page).read_text(encoding="utf-8")
        assert 'class="skip-link"' in html
        assert 'href="#main-content"' in html
        assert '<header class="site-header" role="banner">' in html
        assert '<nav class="nav"' in html
        assert '<main id="main-content" tabindex="-1">' in html
        assert '<footer role="contentinfo">' in html
        assert 'id="siteLocaleSelect"' in html
        assert 'id="navToggleBtn"' in html
        assert 'id="siteLiveStatus"' in html
        assert 'aria-current="page"' in html
        assert 'src="app.js"' in html
        assert 'alt=""' in html


def test_static_site_styles_and_locale_script() -> None:
    css = (SITE_DIR / "styles.css").read_text(encoding="utf-8")
    assert ":focus-visible" in css
    assert ".skip-link" in css
    assert "@media (max-width: 720px)" in css
    assert "@media (prefers-reduced-motion: reduce)" in css

    app_js = (SITE_DIR / "app.js").read_text(encoding="utf-8")
    for loc in SUPPORTED_LOCALES:
        assert f"'{loc}'" in app_js or f"{loc}:" in app_js
    assert "navigator.languages" in app_js
    assert "Intl.Locale" in app_js
    assert "dir = loc === 'ar' ? 'rtl' : 'ltr'" in app_js


def test_studio_dashboard_wai_aria_responsive_and_locales() -> None:
    html = render_dashboard_html()
    assert '<html lang="en" dir="ltr">' in html
    assert 'class="skip-link" href="#main-studio"' in html
    assert 'id="voiceLiveStatus"' in html
    assert '<header role="banner">' in html
    assert '<main id="main-studio" tabindex="-1">' in html
    assert 'role="tablist"' in html
    assert 'role="tab"' in html
    assert 'role="tabpanel"' in html
    assert 'role="dialog" aria-modal="true" aria-labelledby="shareModalTitle"' in html
    assert 'role="dialog" aria-modal="true" aria-labelledby="installModalTitle"' in html
    assert 'for="enr-name"' in html
    assert 'for="id-mode"' in html
    assert 'for="set-match"' in html
    assert 'id="studioLocaleSelect"' in html
    assert 'class="table-wrap"' in html
    assert '<th scope="col">' in html
    assert ":focus-visible" in html
    assert "@media (prefers-reduced-motion: reduce)" in html
    assert "@media (max-width: 720px)" in html
    assert "VOICE_SUPPORTED_LOCALES" in html
    assert "navigator.languages" in html
    assert "Intl.Locale" in html
    assert "ArrowRight" in html and "ArrowLeft" in html
    for tab in ("roster", "lab", "apps", "engines", "connect"):
        assert f'id="tab-{tab}"' in html
        assert f'id="panel-{tab}"' in html


def test_lan_share_gate_and_widget_accessibility() -> None:
    gate = render_lan_signin_gate_html("Roshi's Voice ID MCP", canonical_hostname="roshi.voice-id.local").decode("utf-8")
    assert 'class="skip-link" href="#main-content"' in gate
    assert '<main class="card" id="main-content" tabindex="-1">' in gate
    assert 'for="tok-input"' in gate
    assert 'id="lanLocaleSelect"' in gate
    assert 'aria-live="polite"' in gate
    assert ":focus-visible" in gate
    assert "Intl.Locale" in gate
    assert "navigator.languages" in gate
    assert "calc(100vw - 32px)" in LAN_SHARE_WIDGET_SCRIPT
    assert 'aria-pressed="' in LAN_SHARE_WIDGET_SCRIPT


def test_studio_http_serves_accessible_root(tmp_path: Path) -> None:
    vault = VoiceIDVault(
        vault_dir=tmp_path / "vault",
        state_dir=tmp_path / "state",
        models_dir=tmp_path / "models",
        shared_dir=tmp_path / "shared",
    )
    server, port, _v, _mon = create_http_server(vault=vault, state_dir=vault.state_dir, bind_host="127.0.0.1", port=0)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with opener.open(f"http://127.0.0.1:{port}/", timeout=5) as resp:
            body = resp.read().decode("utf-8")
            assert resp.status == 200
        assert 'id="studioLocaleSelect"' in body
        assert 'href="#main-studio"' in body
        assert 'role="tablist"' in body
    finally:
        server.shutdown()
        server.server_close()
