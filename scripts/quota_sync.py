#!/usr/bin/env python3
"""Commit this runner's YouTube units into highlights/quota-tracker.json on main.

Every YouTube-spending workflow runs this as its last step (``if: always()``), and
the backfill calls ``sync()`` after each competition. It never overwrites another
runner's units:

  1. read this runner's units from highlights/.quota-run.json (git-ignored);
  2. ``git fetch`` main and read the tracker as it is there NOW;
  3. add the units to it (youtube_quota.merge_tracker: per day / job / method);
  4. build a commit holding only that file on top of the fetched main (plumbing,
     a private index: the working tree and the job's own staged files are not
     touched), as github-actions[bot], with ``[skip ci]``;
  5. push it; if main moved meanwhile the push is rejected, so go back to 2 -
     up to 5 attempts with backoff (2, 4, 8, 16 s + jitter).
On success the run file is cleared. If every attempt fails it exits 1 (loud);
the run file is kept, so nothing is lost and a re-run of this step can retry.

Usage: python scripts/quota_sync.py [--dry-run] [--remote origin] [--branch main]
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import youtube_quota as yq  # noqa: E402

log = logging.getLogger("quota_sync")

TRACKER_REL = "highlights/quota-tracker.json"
BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "github-actions[bot]@users.noreply.github.com"
ATTEMPTS = 5


class SyncFailed(RuntimeError):
    pass


def _git(args, *, cwd: Path, env=None, input_bytes: bytes | None = None, check=True):
    res = subprocess.run(["git", *args], cwd=cwd, env=env, input=input_bytes,
                         capture_output=True, check=False)
    if check and res.returncode != 0:
        raise SyncFailed(f"git {' '.join(args)} failed: {res.stderr.decode(errors='replace').strip()}")
    return res


def _jobs_in(days: dict) -> list[str]:
    return sorted({job for jobs in days.values() for job in jobs})


def run_units(days: dict) -> int:
    return sum(sum(sum(m.values()) for m in jobs.values()) for jobs in days.values())


def _attempt(repo: Path, remote: str, branch: str, days: dict, dry_run: bool) -> dict:
    """One fetch-merge-commit-push. Returns the merged tracker; raises SyncFailed
    (push rejected or git error) so the caller retries."""
    _git(["fetch", "--quiet", remote, branch], cwd=repo)
    base = _git(["rev-parse", "FETCH_HEAD"], cwd=repo).stdout.decode().strip()
    shown = _git(["show", f"{base}:{TRACKER_REL}"], cwd=repo, check=False)
    remote_tracker = None
    if shown.returncode == 0:
        try:
            remote_tracker = json.loads(shown.stdout.decode("utf-8"))
        except ValueError:
            log.warning("quota-tracker.json on main is not valid JSON - its units cannot be kept")
    merged = yq.merge_tracker(remote_tracker, days)
    if dry_run:
        return merged
    blob = _git(["hash-object", "-w", "--stdin"], cwd=repo,
                input_bytes=yq.dumps_tracker(merged).encode("utf-8")).stdout.decode().strip()
    fd, index = tempfile.mkstemp(prefix="quota-index-")
    os.close(fd)
    os.unlink(index)  # git creates it
    env = {**os.environ, "GIT_INDEX_FILE": index,
           "GIT_AUTHOR_NAME": BOT_NAME, "GIT_AUTHOR_EMAIL": BOT_EMAIL,
           "GIT_COMMITTER_NAME": BOT_NAME, "GIT_COMMITTER_EMAIL": BOT_EMAIL}
    try:
        _git(["read-tree", base], cwd=repo, env=env)
        _git(["update-index", "--add", "--cacheinfo", f"100644,{blob},{TRACKER_REL}"], cwd=repo, env=env)
        tree = _git(["write-tree"], cwd=repo, env=env).stdout.decode().strip()
    finally:
        try:
            os.unlink(index)
        except OSError:
            pass
    jobs = ", ".join(_jobs_in(days))
    msg = f"chore: record YouTube quota ({jobs}: {run_units(days)} units) [skip ci]"
    commit = _git(["commit-tree", tree, "-p", base, "-m", msg], cwd=repo, env=env).stdout.decode().strip()
    pushed = _git(["push", "--quiet", remote, f"{commit}:refs/heads/{branch}"], cwd=repo, check=False)
    if pushed.returncode != 0:
        raise SyncFailed(f"push rejected: {pushed.stderr.decode(errors='replace').strip()}")
    return merged


def sync(repo: Path | None = None, *, remote: str = "origin", branch: str = "main",
         run_path: Path | None = None, attempts: int = ATTEMPTS, dry_run: bool = False,
         sleep=None) -> dict | None:
    """Commit the runner's recorded units. Returns the merged tracker (None when
    there was nothing to record). Raises SyncFailed after ``attempts`` failures."""
    repo = repo or yq.REPO_ROOT
    run_path = run_path or yq.QUOTA_RUN_PATH
    sleep = sleep or time.sleep
    days = yq.load_run_days(run_path)
    if run_units(days) == 0:
        log.info("Quota sync: no YouTube units recorded by this run - nothing to commit")
        return None
    last = None
    for attempt in range(1, attempts + 1):
        try:
            merged = _attempt(repo, remote, branch, days, dry_run)
        except SyncFailed as exc:
            last = exc
            log.warning(f"Quota sync attempt {attempt}/{attempts} failed: {exc}")
            if attempt < attempts:
                sleep(2 ** attempt + random.uniform(0, 2))
            continue
        if not dry_run:
            run_path.unlink(missing_ok=True)
        log.info(f"Quota sync: recorded {run_units(days)} units ({', '.join(_jobs_in(days))}) "
                 f"on attempt {attempt}; {merged['date']} total {merged['units_used']} units"
                 + (" [dry run]" if dry_run else ""))
        return merged
    raise SyncFailed(f"could not commit quota-tracker.json after {attempts} attempts: {last}")


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--dry-run", action="store_true", help="merge and print, commit nothing")
    args = ap.parse_args(argv)
    try:
        merged = sync(remote=args.remote, branch=args.branch, dry_run=args.dry_run)
    except SyncFailed as exc:
        log.error(f"QUOTA NOT RECORDED: {exc}. The units stay in {yq.QUOTA_RUN_PATH.name} on this runner.")
        return 1
    if args.dry_run and merged:
        print(yq.dumps_tracker(merged))
    return 0


if __name__ == "__main__":
    sys.exit(main())
