"""Web Admin audit, round 3 (2026-12-07): unique team-row ids, readable phone
headers, AA contrast palette, 11px minimum, labelled buttons, Countries table
sideways cues, chip key on phones."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADMIN = (ROOT / "admin.html").read_text(encoding="utf-8")


def _lum(hex_):
    r, g, b = (int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _ratio(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _token(name):
    return re.search(r"--" + name + r":\s*(#[0-9A-Fa-f]{6})", ADMIN).group(1)


# Team rows: no per-team ids (a team can be in several competitions).
def test_team_rows_have_no_per_team_ids():
    assert "statusDot.id = " not in ADMIN
    assert "chInp.id = " not in ADMIN
    assert "function sid(" not in ADMIN
    assert "statusDot.dataset.team = teamName;" in ADMIN
    assert "document.querySelectorAll('.dot[data-team]').forEach(dot => {" in ADMIN


# Palette meets WCAG AA for the way each colour is used.
def test_palette_meets_aa():
    white, bg = "#FFFFFF", _token("bg")
    for name in ("blue", "green", "red"):          # white text on these fills, and text on white
        assert _ratio(_token(name), white) >= 4.5, name
    assert _ratio(_token("muted"), white) >= 4.5
    assert _ratio(_token("muted"), bg) >= 4.5
    assert _ratio(_token("blue-dark"), bg) >= 4.5   # "How this works" on the page background
    assert _ratio(_token("warning-strong"), white) >= 4.5
    assert ".ctry-pct.mid  { color: var(--warning-strong); }" in ADMIN
    assert "barColor === 'var(--yellow)' ? 'var(--warning-strong)' : barColor" in ADMIN


def test_theme_colour_follows_the_blue():
    blue = _token("blue")
    assert '<meta name="theme-color" content="' + blue + '">' in ADMIN
    assert '"theme_color": "' + blue + '"' in (ROOT / "site.webmanifest").read_text(encoding="utf-8")


def test_no_text_under_11px_in_coverage_headers():
    for sel in (".cov-section-hdr {", ".cov-gw-hdr {"):
        rule = ADMIN.split(sel, 1)[1].split("}", 1)[0]
        assert "font-size: 11px;" in rule, sel


# Phone competition header keeps the name (two rows), no separate count.
def test_phone_comp_header_keeps_the_name():
    phone = ADMIN.split("@media (max-width: 600px) {", 1)[1].split("/* Pipeline workflow", 1)[0]
    assert ".comp-name  { display: none; }" not in phone
    assert ".comp-header { height: auto; flex-wrap: wrap;" in phone
    assert ".comp-header-top { flex: 1 1 100%; min-height: var(--tap-min); }" in phone
    assert "team-count-mobile" not in ADMIN


def test_phone_chip_labels_stay_for_screen_readers_and_have_a_key():
    phone = ADMIN.split("@media (max-width: 600px) {", 1)[1].split("/* Pipeline workflow", 1)[0]
    assert ".label-text { display: none; }" not in phone
    assert "clip-path: inset(50%);" in phone
    assert "legend.className = 'team-legend';" in ADMIN


def test_phone_tap_targets():
    touch = ADMIN.split("Phone / tablet touch layer (< 1024px)", 1)[1]
    assert ".add-bcast-btn, .add-team-btn { min-height: var(--tap-min);" in touch
    assert ".wf-run-link { min-height: var(--tap-min); }" in touch


def test_buttons_are_labelled():
    assert 'id="save-btn" disabled aria-label="Save to GitHub"' in ADMIN
    assert '<span class="btn-txt">Save</span>' in ADMIN
    assert 'id="reload-btn" aria-label="Reload data"' in ADMIN
    assert ADMIN.count("on YouTube');") >= 2
    assert "bPlayA.setAttribute('aria-label'," in ADMIN


def test_countries_table_sideways_cues():
    assert ".ctry-table td.ctry-name { position: sticky; left: 0;" in ADMIN
    assert ".ctry-wrap.more-end { box-shadow: inset" in ADMIN
    assert "function updateCountryFades() {" in ADMIN
