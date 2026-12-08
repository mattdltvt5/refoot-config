"""Web Admin audit fixes, second batch (2026-12-07): tab-bar edge fades,
failed-run links, Completed search + show-more, folded explainers, and the
viewer's local time beside UTC."""
from pathlib import Path

ADMIN = (Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")


# 4. Phone tab bar: fades in the bar's own solid colour, never a mask.
def test_tab_bar_fades_are_solid_and_toggled_by_scroll():
    assert ".main-tabs.more-start::before, .main-tabs.more-end::after { opacity: 1; }" in ADMIN
    assert "background: linear-gradient(to right, var(--white), transparent); }" in ADMIN
    assert "background: linear-gradient(to left, var(--white), transparent); }" in ADMIN
    assert "--tabs-fade: calc(var(--space-6) + var(--space-2));" in ADMIN
    assert "function updateTabFades() {" in ADMIN
    assert "bar.addEventListener('scroll', updateTabFades, { passive: true });" in ADMIN
    tabs_css = ADMIN.split(".main-tabs { --tabs-fade:", 1)[1].split("@media", 1)[0]
    assert "mask" not in tabs_css


# 5. Failed / overdue runs open their GitHub Actions log.
def test_failed_runs_link_to_their_log():
    assert "function wfRunLink(run, html, cls) {" in ADMIN
    assert "/^https:\\/\\/github\\.com\\//.test(run.html_url)" in ADMIN
    assert "wfRunLink(run, 'Failed', 'wf-fail')" in ADMIN
    assert "wfRunLink(run, 'last: ' + wfEsc(run.conclusion || run.status))" in ADMIN
    assert 'target="_blank" rel="noopener"' in ADMIN.split("function wfRunLink", 1)[1].split("\n}", 1)[0]


# 6. Completed: search over 5 decisions, newest 20 first, Show more.
def test_completed_has_search_and_show_more():
    assert "const DECISION_PAGE = 20;" in ADMIN
    assert "function renderDecisions(body, list, which) {" in ADMIN
    assert "if (list.length > 5) {" in ADMIN
    assert "input.placeholder = 'Search ' + list.length + ' decisions';" in ADMIN
    assert "[d.title, d.detail, d.state].join(' ').toLowerCase().includes(q)" in ADMIN
    assert "'Show ' + Math.min(DECISION_PAGE, left) + ' more (' + left + ' left)'" in ADMIN
    assert "renderDecisions(body, aliasDecisions(), 'alias');" in ADMIN
    assert "renderDecisions(body, gapDecisions(), 'gap');" in ADMIN


# 7. Explainers fold under "How this works" and remember being opened.
def test_explainers_fold_and_remember():
    for key in ("aliasgaps", "gapfinder", "countries"):
        assert 'data-explain="' + key + '"' in ADMIN
    assert ADMIN.count("How this works</summary>") == 3
    assert "const key = 'rf_explain_' + d.dataset.explain;" in ADMIN
    assert ".explain > summary { min-height: var(--tap-min);" in ADMIN


# 8. Times: UTC plus the viewer's own time.
def test_times_show_local_beside_utc():
    assert "function fmtUtcLocal(when, withDate) {" in ADMIN
    assert "if (d.getTimezoneOffset() === 0) return utc;" in ADMIN
    assert "return utc + ' · ' + local + ' local';" in ADMIN
    assert "const timeStr = fmtUtcLocal(dt);" in ADMIN
    assert "fmtUtcLocal(new Date(next))" in ADMIN          # next fetch (renderNextFetch)
    assert "const timeStr = fmtUtcLocal(new Date(created));" in ADMIN
    assert "'generated ' + fmtUtcLocal(r.generated_at, true)" in ADMIN
    assert "'updated ' + fmtUtcLocal(countryReport.generated_at, true)" in ADMIN
    # No hand-built "HH:MM UTC" strings left.
    assert "minute: '2-digit', timeZone: 'UTC' }) + ' UTC'" not in ADMIN


# Full-width rows in a competition block stay square: a rounded corner let a
# sliver of the block's inset status stripe show at the row's top-left.
def test_block_row_buttons_have_square_corners():
    assert ".add-bcast-btn, .add-team-btn { border-radius: 0; }" in ADMIN
