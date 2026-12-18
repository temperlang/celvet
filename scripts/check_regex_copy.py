# /// script
# requires-python = ">=3.11"
# ///
"""Checks that the RE2 dialect copied into src/regex/ matches its
source, the Temper regex parser, at the commit src/regex/SOURCE names.

    uv run scripts/check_regex_copy.py [--repo DIR] [--rev REV]

DIR is a checkout of temperlang/temper-regex-parser (by default
../temper-regex-parser, beside this repository). REV, by default the
recorded commit, may be any other, such as a branch, to see what changed
upstream since the copy. Prints a diff for each file that differs, is
missing, or is extra, and exits with 1 if any does.
"""

import argparse
import difflib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COPY = ROOT / "src" / "regex"
DIRS = ["re2", "shared"]  # The source's modules that were copied.


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=ROOT.parent / "temper-regex-parser")
    parser.add_argument("--rev")
    args = parser.parse_args()
    name, commit = (COPY / "SOURCE").read_text(encoding="utf-8").split()
    rev = args.rev or commit
    source = set(git(args.repo, "ls-tree", "-r", "--name-only", rev, "--", *DIRS).split("\n")) - {""}
    copied = {
        p.relative_to(COPY).as_posix()
        for d in DIRS
        for p in (COPY / d).rglob("*")
        if p.is_file()
    }
    differ = 0
    for path in sorted(source | copied):
        old = git(args.repo, "show", f"{rev}:{path}") if path in source else ""
        new = (COPY / path).read_text(encoding="utf-8") if path in copied else ""
        if old != new:
            differ += 1
            sys.stdout.writelines(difflib.unified_diff(
                old.splitlines(keepends=True), new.splitlines(keepends=True),
                f"{name}@{rev}:{path}" if path in source else "/dev/null",
                f"src/regex/{path}" if path in copied else "/dev/null",
            ))
    print(f"{len(source | copied) - differ} of {len(source | copied)} files match {name} at {rev}")
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
