"""Web Admin launch screen + branding: the ReFoot Config icon (site.webmanifest's
icon) everywhere, never the ReFoot app logo, and a launch ring copied from the
ReFoot app's splash (refoot_flutter/web/index.html #splash, light theme)."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADMIN = (ROOT / "admin.html").read_text(encoding="utf-8")
SPINNER = (ROOT / "launch-spinner.svg").read_text(encoding="utf-8")
MANIFEST = json.loads((ROOT / "site.webmanifest").read_text(encoding="utf-8"))
CONFIG_ICON = "refoot-admin-icon-192.png"


def _launch_markup():
    return re.search(r'<div id="launch-screen".*?\n</div>', ADMIN, re.S).group(0)


def test_manifest_names_and_icon():
    assert MANIFEST["name"] == MANIFEST["short_name"] == "ReFoot Config"
    assert MANIFEST["icons"][0]["src"].split("?")[0] == CONFIG_ICON


def test_titles_say_refoot_config():
    assert "<title>ReFoot Config</title>" in ADMIN
    assert '<span class="header-wordmark">ReFoot Config</span>' in ADMIN
    assert 'name="apple-mobile-web-app-title" content="ReFoot Config"' in ADMIN


def test_config_icon_everywhere_and_no_app_logo():
    assert "refoot-logo-" not in ADMIN
    assert f'class="launch-logo" src="{CONFIG_ICON}' in _launch_markup()
    assert f'class="header-logo" src="{CONFIG_ICON}' in ADMIN
    assert 'rel="apple-touch-icon" href="refoot-admin-icon-180.png' in ADMIN


def test_launch_ring_is_the_app_spinner():
    markup = _launch_markup()
    assert '<img class="launch-ring" src="launch-spinner.svg"' in markup
    # The app's values: r=54, 4px stroke, #2196F3 on a 14% track, 1.4s
    # ease-in-out grow-and-chase plus a 1.4s linear turn.
    assert SPINNER.count('r="54"') == 2
    for value in ("stroke-width: 4", "stroke: #2196F3", "rgba(33, 150, 243, .14)",
                  "stroke-linecap: round", "sb-dash 1.4s ease-in-out infinite",
                  "50%  { stroke-dasharray: 200 340; stroke-dashoffset: -40; }",
                  "100% { stroke-dasharray: 200 340; stroke-dashoffset: -338; }",
                  "prefers-reduced-motion"):
        assert value in SPINNER, value
    assert "animation: launch-rotate 1.4s linear infinite" in ADMIN


def test_launch_screen_is_white_and_hides_the_page():
    assert re.search(r"#launch-screen \{[^}]*background-color: #FFFFFF", ADMIN)
    assert "transition: opacity 420ms ease" in ADMIN
    assert "const LAUNCH_FADE_MS   = 420;" in ADMIN
    assert "body.is-loading { background-color: #FFFFFF; }" in ADMIN
    assert "body.is-loading > :not(#launch-screen):not(#auth-gate):not(script) { visibility: hidden; }" in ADMIN
    # Static and first in <body>, so it paints with the first frame.
    assert re.search(r'<body class="is-loading">\s*(<!--.*?-->\s*)*<div id="launch-screen"', ADMIN, re.S)
