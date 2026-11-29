#!/usr/bin/env python3
"""
Repository cleanliness verification gate for GDEC CI.

Fails closed if `git status --porcelain --untracked-files=all` reports any
modified tracked files, staged/unstaged changes, or unexpected untracked files.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def check_repo_cleanliness(repo_dir: Path) -> tuple[bool, list[str]]:
    """Return (is_clean, changed_lines) for the given git repository directory."""
    proc = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return False, [f"git status failed (exit {proc.returncode}): {proc.stderr.strip()}"]
    lines = [line.rstrip("\r\n") for line in proc.stdout.splitlines() if line.strip()]
    return (len(lines) == 0), lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify git working tree is completely clean after tests/evidence.")
    parser.add_argument(
        "--repo-dir",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Path to git repository root",
    )
    args = parser.parse_args(argv)
    clean, lines = check_repo_cleanliness(args.repo_dir.resolve())
    if not clean:
        print(f"[FAIL] Repository working tree is dirty ({len(lines)} path(s)):", file=sys.stderr)
        for line in lines:
            print(f"  {line}", file=sys.stderr)
        return 1
    print("[PASS] Repository working tree is clean (0 tracked/staged/untracked changes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
