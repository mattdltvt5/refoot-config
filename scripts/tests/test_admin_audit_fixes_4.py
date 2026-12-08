"""Web Admin audit round 4 (mobile + desktop): Countries cards under 1024px,
touch / keyboard broadcaster reorder, Undo on broadcaster delete, leave-page
warning for country statuses, Pipeline runs rows, phone small print,
Ctrl+S / "/" shortcuts, full-width Countries on desktop."""
from pathlib import Path

ADMIN = (Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")
CARD = "#countries-section:not(:fullscreen):not(.ctry-pseudo-fs)"


def _fn(name):
    start = ADMIN.index(name)
    return ADMIN[start:ADMIN.index("\n}\n", start)]


def test_countries_cards_with_labels():
    rc = _fn("function renderCountries()")
    assert "labels.push(txt)" in rc
    assert "d.dataset.label = lbl" in rc
    assert f"{CARD} .ctry-table tr:has(> th) {{ display: none; }}" in ADMIN
    assert f"{CARD} .ctry-table td[data-label]:not(.ctry-name):not(.ctry-stat)::before" in ADMIN
    assert "content: attr(data-label)" in ADMIN
    # Full screen keeps the real table (the selector excludes it).
    assert ADMIN.count(f"{CARD} .ctry-table tr {{") == 2


def test_broadcaster_reorder_touch_and_keys():
    assert "touch-action: none" in ADMIN[ADMIN.index(".bcast-grip {"):ADMIN.index(".bcast-grip:hover")]
    assert "gripEl.tabIndex = 0;" in ADMIN
    assert "gripEl.addEventListener('keydown'" in ADMIN
    assert "e.key !== 'ArrowUp' && e.key !== 'ArrowDown'" in ADMIN
    assert "gripEl.addEventListener('pointerdown'" in ADMIN
    assert "e.pointerType === 'mouse'" in ADMIN  # mouse keeps HTML5 drag and drop
    assert "_bcastDragTarget(rows, y)" in ADMIN
    assert "gripEl.addEventListener('pointercancel', finish);" in ADMIN
    assert ".bcast-grip { min-width: var(--tap-min); min-height: var(--tap-min);" in ADMIN


def test_broadcaster_delete_has_undo():
    assert "toast('Removed ' + label, '', { label: 'Undo', icon: 'fi-br-undo'" in ADMIN
    assert "toast('Restored ' + label, 'success');" in ADMIN
    assert "delBtn.addEventListener('click', () => { row.remove(); markUnsaved(); });" not in ADMIN


def test_leave_warning_covers_country_statuses():
    assert "if (unsaved || Object.keys(countryEdits).length) { e.preventDefault(); e.returnValue = ''; }" in ADMIN


def test_pipeline_rows_and_phone_small_print():
    assert ".wf-row { display: grid; grid-template-columns: auto minmax(0, 1fr);" in ADMIN
    assert ".wf-row .wf-detail { grid-column: 2; }" in ADMIN
    assert "#workflow-status, #last-saved, #fetch-log-bar, .cand-evidence, .gap-ev-meta { font-size: var(--font-small); }" in ADMIN


def test_desktop_shortcuts():
    assert "(e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && k === 's'" in ADMIN
    assert "toast('Nothing to save')" in ADMIN
    assert "input[type=\"search\"]" in ADMIN
    assert 'aria-keyshortcuts="Control+S Meta+S"' in ADMIN


def test_countries_full_width_on_desktop():
    assert "--content-max-wide: 1600px;" in ADMIN
    assert "body:has(#panel-countries.active) { --content-max: var(--content-max-wide); }" in ADMIN
    assert ".ctry-table th:not(.ctry-name):not(.ctry-stat) { white-space: normal;" in ADMIN
