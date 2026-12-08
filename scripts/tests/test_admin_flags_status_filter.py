"""Web Admin flags + status filter: local round flag SVGs for every country in
countries.json (placeholder when one is missing), a remembered All / Live /
Testing / Hidden filter (default Live + Testing) that never hides a country
silently, Channels styled like Coverage (no black headers), phone sizing."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADMIN = (ROOT / "admin.html").read_text(encoding="utf-8")
PAGES = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")


def _countries():
    data = json.loads((ROOT / "countries.json").read_text(encoding="utf-8"))
    rows = data.get("countries", data) if isinstance(data, dict) else data
    if isinstance(rows, dict):
        return [k for k in rows if not k.startswith("_")]
    return [r["code"] for r in rows]


def test_every_country_has_a_local_flag():
    codes = _countries()
    assert codes
    for code in codes:
        svg = ROOT / "flags" / f"{code.lower()}.svg"
        assert svg.is_file(), f"missing flags/{code.lower()}.svg"
        text = svg.read_text(encoding="utf-8").lower()
        assert "<script" not in text and "onload" not in text and "href=" not in text
    assert (ROOT / "flags" / "LICENSE").is_file()
    # The UK flag is gb, never uk.
    assert not (ROOT / "flags" / "uk.svg").exists()


def test_flags_are_published_by_pages():
    assert "'flags/**'" in PAGES
    assert "cp -r flags _site/" in PAGES


def test_flag_helper_is_local_with_placeholder_and_no_emoji():
    assert "function countryFlag(" in ADMIN
    assert "'flags/' + " in ADMIN
    assert "countryFlagPlaceholder" in ADMIN
    assert "onerror" in ADMIN[ADMIN.index("function countryFlag("):]
    # No regional-indicator emoji flags anywhere.
    assert not re.search("[\U0001F1E6-\U0001F1FF]", ADMIN)


def test_status_filter_chips_and_default():
    assert 'id="status-filter"' in ADMIN
    for st in ("all", "live", "testing", "hidden"):
        assert f'data-status="{st}"' in ADMIN
    assert "STATUS_FILTER_KEY = 'refootAdmin.statusFilter'" in ADMIN
    block = ADMIN[ADMIN.index("STATUS_FILTER_KEY"):ADMIN.index("function statusFilterLabel")]
    assert "['live', 'testing']" in block
    assert "localStorage" in block


def test_filter_never_hides_silently():
    assert "function filterNote(" in ADMIN
    assert "Show all" in ADMIN[ADMIN.index("function filterNote("):]
    shown = ADMIN[ADMIN.index("function countryShown("):]
    shown = shown[:shown.index("\n}")]
    # No record / no status and unsaved edits stay visible.
    assert "countryEdits" in shown
    assert "statusFilter.has(" in shown


def test_coverage_total_row_is_labelled():
    assert "ctry-total" in ADMIN
    assert "statusFilterLabel()" in ADMIN[ADMIN.index("function renderCountries"):]


def test_channels_headers_are_light_like_coverage():
    assert "hdr.className = 'comp-header'" in ADMIN
    assert "surface-dark" not in ADMIN
    hdr = ADMIN[ADMIN.index(".comp-header {"):]
    hdr = hdr[:hdr.index("}")]
    assert "var(--white)" in hdr and "var(--text)" in hdr
    assert "#000" not in hdr and "black" not in hdr


def test_phone_block_comes_last_with_min_sizes():
    style_end = ADMIN.rindex("</style>")
    last_media = ADMIN.rindex("@media (max-width: 600px)", 0, style_end)
    tail = ADMIN[last_media:style_end]
    assert "var(--flag-size)" in tail
    assert "var(--font-base)" in tail
    assert "--flag-size: 28px" in ADMIN
