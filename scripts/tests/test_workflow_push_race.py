"""Bot commits to main re-pull before they push.

The ~5-minute fetch-highlights run commits to main all day, so a workflow that
does a bare `git push` after its own commit can be rejected ("fetch first").
Standings sync failed that way on 2026-12-07. Every step that pushes must run
`git pull --rebase` before that push, in the same step (fetch-highlights.yml's
retry loop is the pattern: pull --rebase --autostash -X theirs, push, retry).

No YAML library is installed, so steps are split line by line on `- name:` /
`- uses:`, and comments are ignored.
"""
import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


def bare_pushes(text: str) -> list:
    """`git push` lines with no earlier `git pull --rebase` in the same step."""
    found, seen_pull = [], False
    for raw in text.splitlines():
        if re.match(r"^\s*- (name|uses):", raw):
            seen_pull = False  # a new step
        code = re.sub(r"(^|\s)#.*$", "", raw).strip()  # drop comments
        if not code:
            continue
        if re.search(r"\bgit pull\b", code) and "--rebase" in code:
            seen_pull = True
        if re.search(r"\bgit push\b", code) and not seen_pull:
            found.append(code)
    return found


def test_every_workflow_push_is_preceded_by_a_rebase_pull():
    offenders = {}
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        bare = bare_pushes(wf.read_text(encoding="utf-8"))
        if bare:
            offenders[wf.name] = bare
    assert not offenders, f"bare git push (add a pull --rebase retry loop): {offenders}"


def pushes_outside_a_retry_loop(text: str) -> list:
    """`git push` lines not inside a `for ... in 1 2 3 ...; do` loop of the same step."""
    found, in_loop = [], False
    for raw in text.splitlines():
        if re.match(r"^\s*- (name|uses):", raw):
            in_loop = False
        code = re.sub(r"(^|\s)#.*$", "", raw).strip()
        if re.match(r"for \w+ in 1 2 3\b.*; do$", code):
            in_loop = True
        elif code == "done":
            in_loop = False
        elif re.search(r"\bgit push\b", code) and not in_loop:
            found.append(code)
    return found


def test_every_workflow_push_is_retried():
    """One pull + push can still lose the race: main moved between the two on
    2026-12-21 and the season-playlists job lost its results."""
    offenders = {}
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        once = pushes_outside_a_retry_loop(wf.read_text(encoding="utf-8"))
        if once:
            offenders[wf.name] = once
    assert not offenders, f"git push without a retry loop: {offenders}"


def test_standings_and_teams_use_the_retry_loop():
    for name in ("sync-standings.yml", "sync-teams.yml", "sync-copa-tournament.yml"):
        text = (WORKFLOWS / name).read_text(encoding="utf-8")
        assert "for attempt in 1 2 3 4 5; do" in text, name
        assert "git pull --rebase --autostash -X theirs origin main && git push" in text, name
        assert "git rebase --abort" in text, name
        assert "--force" not in text, name


def test_checker():
    bare = "      - name: Commit\n        run: |\n          git commit -m x\n          git push\n"
    safe = "      - name: Commit\n        run: |\n          git commit -m x\n          git pull --rebase origin main && git push\n"
    other_step = ("      - name: Pull\n        run: git pull --rebase\n"
                  "      - name: Push\n        run: git push\n")
    commented = "      - name: Commit\n        run: |\n          # git push\n          echo hi  # then git push\n"
    assert bare_pushes(bare) == ["git push"]
    assert bare_pushes(safe) == []
    assert bare_pushes(other_step) == ["run: git push"]  # a pull in another step doesn't count
    assert bare_pushes(commented) == []


def test_retry_checker():
    once = "      - name: Commit\n        run: |\n          git pull --rebase origin main && git push\n"
    loop = ("      - name: Commit\n        run: |\n          for attempt in 1 2 3 4 5; do\n"
            "            if git pull --rebase origin main && git push; then exit 0; fi\n          done\n")
    assert pushes_outside_a_retry_loop(once) == ["git pull --rebase origin main && git push"]
    assert pushes_outside_a_retry_loop(loop) == []
    assert pushes_outside_a_retry_loop(loop + "          git push\n") == ["git push"]
