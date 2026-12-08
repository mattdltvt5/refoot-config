"""Web Admin mobile pass: country status pills, visible control borders, one
scroll at a time, phone bottom tab bar, sticky Save bar, per-tab scroll memory,
ID inputs without autocorrect, Back to top."""
import re
from pathlib import Path

ADMIN = (Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")


def _hex_lum(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(a, b):
    la, lb = sorted((_hex_lum(a), _hex_lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_control_border_meets_non_text_contrast():
    m = re.search(r"--control-border:\s*(#[0-9A-Fa-f]{6})", ADMIN)
    assert m and _ratio(m.group(1), "#FFFFFF") >= 3.0
    for sel in (".input-compact, .ch-input, .bcast-name-input, .pl-input {",):
        block = ADMIN[ADMIN.index(sel):ADMIN.index("}", ADMIN.index(sel))]
        assert "var(--control-border)" in block


def test_status_select_is_a_coloured_pill_with_chevron():
    assert "sel.className = 'ctry-status st-' + status" in ADMIN
    assert "selWrap.className = 'ctry-status-wrap'" in ADMIN
    assert '<i class="fi-br-angle-small-down" aria-hidden="true"></i>' in ADMIN
    for st in ("live", "testing", "hidden"):
        assert f".ctry-status.st-{st}" in ADMIN
    assert "appearance: none" in ADMIN[ADMIN.index(".ctry-status {"):]
    assert ".ctry-status.changed { box-shadow: 0 0 0 3px var(--accent-ring); }" in ADMIN


def test_no_nested_vertical_scroll_on_touch():
    assert "#countries-section:not(:fullscreen):not(.ctry-pseudo-fs) .ctry-wrap { max-height: none; overflow-y: visible; }" in ADMIN


def test_phone_bottom_tab_bar():
    phone = ADMIN[ADMIN.index("@media (max-width: 600px) {\r\n            :root { --bottom-nav-h") if "\r\n" in ADMIN
                  else ADMIN.index("@media (max-width: 600px) {\n            :root { --bottom-nav-h"):]
    phone = phone[:phone.index("</style>")]
    assert "position: fixed; top: auto; bottom: 0;" in phone
    assert ".main-tabs .tab .tab-ico { display: inline-flex;" in phone
    assert "flex: 1 1 0" in phone
    # Under the drawer (199) and auth gate, above page content.
    assert "z-index: 120" in phone


def test_action_bar_follows_unsaved_state():
    assert '<div id="action-bar" role="region" aria-label="Unsaved changes" hidden>' in ADMIN
    assert "function updateActionBar()" in ADMIN
    mu = ADMIN[ADMIN.index("function markUnsaved() {"):]
    assert "updateActionBar();" in mu[:mu.index("\n}")]
    assert "sourcesData = data; unsaved = false; updateActionBar();" in ADMIN
    assert "document.getElementById('countries-save-btn').disabled = n === 0;" in ADMIN
    assert "if (src && !src.disabled) src.click();" in ADMIN


def test_tabs_remember_scroll():
    at = ADMIN[ADMIN.index("function activateTab("):]
    at = at[:at.index("revealActiveTab(active);")]
    assert "activateTab._scroll" in at
    assert "window.scrollTo(0, scrollMemo['panel-' + name] || 0)" in at


def test_id_inputs_skip_autocorrect():
    assert "function idInputAttrs(inp)" in ADMIN
    for v in ("chInp", "plInp", "ci", "inp"):
        assert f"idInputAttrs({v});" in ADMIN, v


def test_back_to_top():
    assert '<button id="to-top" type="button" aria-label="Back to top"' in ADMIN
    assert "fi-br-arrow-small-up" in ADMIN
    assert "prefers-reduced-motion: reduce" in ADMIN[ADMIN.index("getElementById('to-top')"):]
