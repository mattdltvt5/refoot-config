"""Alias tab and Gap finder: Pending / Completed views.

Decided proposals used to vanish after a reload. Each panel now has a Pending /
Completed switch (the Candidates tab's look). Completed is read from the
decision files, so it keeps every decision: approved aliases from
team-aliases.json (`_changed` = when), rejected aliases from
alias-rejections.json (`_changed` written from now on; older ones show "date not
recorded"), rejected Gap finder proposals from gap-rejections.json
(`rejected_at`). Pending lists undecided proposals only; a card decided a
moment ago keeps its badge in place until the list redraws. Alias decisions have an
Undo (two taps) that takes the short form out of its file again.

The new `_changed` map in alias-rejections.json is not a list, so both
detectors' loaders ignore it.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import detect_alias_gaps as dag  # noqa: E402
import gap_finder as gf  # noqa: E402

ADMIN = (ROOT / "admin.html").read_text(encoding="utf-8")


def test_both_panels_have_a_pending_completed_switch():
    for tabs in ('id="alias-tabs"', 'id="gap-tabs"'):
        i = ADMIN.index(tabs)
        block = ADMIN[i:i + 400]
        assert 'data-view="pending"' in block and 'data-view="completed"' in block, tabs
    assert "btn.addEventListener('click', () => setDecisionView('alias', btn.dataset.view))" in ADMIN
    assert "btn.addEventListener('click', () => setDecisionView('gap', btn.dataset.view))" in ADMIN


def test_candidates_switch_only_drives_candidates():
    assert "document.querySelectorAll('#cand-tabs .cand-tab').forEach(btn =>" in ADMIN
    assert "document.querySelectorAll('.cand-tab').forEach(btn =>" not in ADMIN


def test_completed_reads_the_decision_files():
    assert "add(aliasOverrides, 'approved', aliasApprovedAt);" in ADMIN
    assert "add(aliasRejections, 'rejected', aliasRejectedAt);" in ADMIN
    assert "aliasApprovedAt = { ...aliasApprovedAt, ...changedMap(ovrRaw) };" in ADMIN
    assert "aliasRejectedAt = { ...aliasRejectedAt, ...changedMap(rejRaw) };" in ADMIN
    assert "title: gapRejectedInfo[id].summary || id, detail: '', state: 'rejected', at: gapRejectedInfo[id].rejected_at || '' }" in ADMIN
    # Newest first, undated last.
    assert "(b.at || '').localeCompare(a.at || '') || a.title.localeCompare(b.title)" in ADMIN
    assert "'date not recorded'" in ADMIN


def test_pending_lists_undecided_only():
    assert "if (aliasApproved(team, row.alias)) return;" in ADMIN
    assert "const gapAliasShown = gapAlias.filter(p => gapDecided(p) !== 'approved');" in ADMIN
    assert "        if (state) return;" in ADMIN
    assert "if (decisionView.alias === 'completed') { renderDecisions(body, aliasDecisions()); return; }" in ADMIN
    assert "if (decisionView.gap === 'completed') { renderDecisions(body, gapDecisions()); return; }" in ADMIN


def test_reject_alias_records_when():
    assert "obj._changed = { ...changedMap(obj), [team]: decidedAt };" in ADMIN
    assert "aliasRejectedAt[team] = decidedAt;" in ADMIN
    assert "aliasApprovedAt[team] = decidedAt;" in ADMIN


def test_switch_labels_carry_counts():
    assert "setDecisionTabCounts('alias', aliasPendingCount(), aliasDecisions().length);" in ADMIN
    assert "setDecisionTabCounts('gap', countriesPendingCount(), gapDecisions().length);" in ADMIN


def test_detectors_ignore_the_changed_map(tmp_path):
    p = tmp_path / "alias-rejections.json"
    p.write_text(json.dumps({"_comment": "x", "Eintracht Frankfurt": ["eintracht"],
                             "_changed": {"Eintracht Frankfurt": "2026-12-08T10:00:00Z"}}), encoding="utf-8")
    assert dag.load_rejections(p) == {"Eintracht Frankfurt": {"eintracht"}}
    assert gf.load_alias_rejections(p) == {"Eintracht Frankfurt": {"eintracht"}}


# Undo (alias decisions only): two taps, then the short form leaves its file.
def test_alias_decisions_have_a_two_tap_undo():
    assert "kind: 'alias', team, alias }" in ADMIN
    assert "if (d.kind === 'alias') {" in ADMIN
    assert "setIconLabel(undo, ' Tap again to undo', 'fi-br-undo', true);" in ADMIN
    assert "undo._disarm = setTimeout(idle, 4000);" in ADMIN


def test_undo_removes_the_short_form_and_this_sessions_copy():
    assert "async function undoAliasDecision(d, card, btn) {" in ADMIN
    assert "const file = approved ? ALIAS_OVERRIDE_FILE : ALIAS_REJECT_FILE;" in ADMIN
    assert ".filter(t => aliasNorm(t) !== aliasNorm(d.alias));" in ADMIN
    assert "if (list.length) obj[d.team] = list; else delete obj[d.team];" in ADMIN
    assert "if (approved) { drop(aliasOverrides); drop(aliasSessionApproved); }" in ADMIN
    assert "else { drop(aliasRejections); drop(aliasSessionRejected);" in ADMIN
    assert "'Undo alias ' + (approved ? 'approval' : 'rejection')" in ADMIN
    assert "if (!ghPat) { toast('Enter your GitHub token to undo', 'error');" in ADMIN
