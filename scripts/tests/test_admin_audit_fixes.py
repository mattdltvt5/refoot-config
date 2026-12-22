"""Web Admin audit fixes (2026-12-07): paused-job text size, Undo in the
approve / reject toast, and an inline Add team form instead of prompt()."""
import re
from pathlib import Path

ADMIN = (Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")


# 1. "(last run ...)" on a paused job is secondary: never bigger than its row.
def test_paused_job_secondary_text_matches_its_row():
    assert ".wf-secondary { color: var(--muted); font-size: inherit; }" in ADMIN
    assert "font-size: var(--font-small); }" not in ADMIN.split(".wf-secondary {", 1)[1].split("\n", 1)[0]


# 2. Undo right in the toast after approving / rejecting.
def test_toast_takes_an_optional_action_and_is_announced():
    assert "function toast(msg, type = '', action) {" in ADMIN
    assert '<div id="toast" role="status" aria-live="polite"></div>' in ADMIN
    assert "#toast.has-action {" in ADMIN
    has_action = ADMIN.split("#toast.has-action {", 1)[1].split("}", 1)[0]
    assert "pointer-events: auto;" in has_action
    assert "toastTimer = setTimeout(hide, action ? 6000 : 3500);" in ADMIN
    assert ".toast-action {" in ADMIN
    assert "min-height: var(--tap-min);" in ADMIN.split(".toast-action {", 1)[1].split("}", 1)[0]


def test_alias_and_gap_decisions_offer_undo_in_their_toast():
    assert "decisionUndoAction({ kind: 'alias', state: 'approved', team, alias })" in ADMIN
    assert "decisionUndoAction({ kind: 'alias', state: 'rejected', team, alias })" in ADMIN
    assert "decisionUndoAction({ kind: 'gap', id: p.id, title: p.summary || p.id })" in ADMIN
    assert "(d.kind === 'gap' ? undoGapRejection(d, null, btn) : undoAliasDecision(d, null, btn))" in ADMIN


def test_alias_undo_redraws_the_alias_tab_only_once_loaded():
    # A toast Undo from the Gap finder can run before the Alias tab ever loaded.
    assert "if (aliasGapsLoaded) renderAliasGaps(aliasGapsData);\r\n        if (gapLoaded) renderGapFinder();" in ADMIN \
        or "if (aliasGapsLoaded) renderAliasGaps(aliasGapsData);\n        if (gapLoaded) renderGapFinder();" in ADMIN


# 3. Add team: inline form, no browser dialogs.
def test_no_prompt_or_alert_left():
    script = "\n".join(re.findall(r"<script(?![^>]*src)[^>]*>(.*?)</script>", ADMIN, re.S))
    assert not re.search(r"\b(?:window\.)?(?:prompt|alert)\(", script)


def test_add_team_is_an_inline_form():
    body = ADMIN.split("function addTeam(slug, compName, list, addBtn) {", 1)[1].split("\nfunction ", 1)[0]
    assert "form.className = 'add-team-form';" in body
    assert "wireSuggest(input, names, check)" in body
    assert "is already in this list." in body
    assert "msg.textContent = 'Enter a team name.';" in body
    assert "Not in any synced roster" in body
    assert "if (e.key === 'Enter') { e.preventDefault(); if (!suggest.pick()) submit(); }" in body
    assert "else if (e.key === 'Escape') { e.preventDefault(); if (!suggest.close()) close(); }" in body
    assert "markUnsaved();" in body
    assert "function knownTeamNames() {" in ADMIN
