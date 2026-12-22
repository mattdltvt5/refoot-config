"""The Web Admin shows its own components, never the browser's: no native
dropdown, suggestion list, title tooltip, alert / confirm / prompt box or picker
input (CLAUDE.md, "UI components"). The one exception is the leave-page question
(beforeunload), which only the browser may ask."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGES = sorted(p.name for p in ROOT.glob("*.html"))
ADMIN = (ROOT / "admin.html").read_text(encoding="utf-8")


def _code(name):
    """The page without its comments (they may name what is banned)."""
    text = (ROOT / name).read_text(encoding="utf-8")
    text = re.sub(r"<!--.*?-->|/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"^\s*//.*$", "", text, flags=re.M)


TAGS = "select|datalist|dialog|progress|meter|textarea"
BANNED = {
    "native element": rf"<(?:{TAGS})\b|createElement\(\s*['\"](?:{TAGS})['\"]",
    "browser dialog": r"(?<![\w.$])(?:window\.)?(?:alert|confirm|prompt)\(",
    "title tooltip": r"<[a-z][^<>]*\stitle=|\.title\s*=(?!=)|setAttribute\(\s*['\"]title['\"]",
    "picker input": r"type\s*=\s*['\"](?:checkbox|radio|date|time|datetime-local|month|week|number|range|color|file)['\"]",
}


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("what", BANNED)
def test_no_browser_default_controls(page, what):
    hits = [m.group(0) for m in re.finditer(BANNED[what], _code(page))]
    assert not hits, f"{page}: {what}: {hits}"


@pytest.mark.parametrize("what,sample", [
    ("native element", "<select>"),
    ("native element", "document.createElement('datalist')"),
    ("browser dialog", "if (!confirm('Sure?')) return;"),
    ("browser dialog", "window.alert('x')"),
    ("title tooltip", '<button class="x" title="Reload">'),
    ("title tooltip", "btn.title = 'Reload';"),
    ("picker input", '<input type="checkbox">'),
])
def test_the_guard_catches(what, sample):
    assert re.search(BANNED[what], sample)


def test_browser_extras_inside_fields_are_hidden():
    for part in ("::-webkit-search-cancel-button", "::-ms-reveal", "::-ms-clear", ":-webkit-autofill"):
        assert part in ADMIN, part
    assert "scrollbar-width: thin; scrollbar-color:" in ADMIN


def test_icon_buttons_keep_a_name():
    """title used to name them; a hint (data-tip) doesn't, so each needs a label."""
    for tag in re.findall(r"<button\b[^>]*\bdata-tip=[^>]*>", _code("admin.html")):
        assert "aria-label=" in tag, tag


def test_floating_parts_show_in_full_screen():
    assert "function floatingHost() { return document.fullscreenElement || document.body; }" in ADMIN
    assert ADMIN.count("floatingHost().appendChild(") == 4  # hint, menu, suggestions, dialog


def test_focus_ring_is_not_covered_by_the_reveal_button():
    assert ".input-with-reveal .form-input:focus { position: relative; z-index: 1; }" in ADMIN


def test_approved_badge_is_not_stretched_into_a_button():
    assert ".cand-row-actions > .cand-approved-badge { align-self: center; flex: 0 0 auto; min-height: 0; }" in ADMIN
