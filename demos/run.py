# /// script
# requires-python = ">=3.11"
# ///
"""Runs Celvet's tour in each language and checks the output matches.

Usage, from anywhere in the repo, after building the libraries:

    temper build -b cpp -b csharp -b java -b js -b lua -b py -b rust
    uv run demos/run.py [LANGUAGE ...]

Each `demos/tour/<language>/` builds with that language's usual tools,
as demos/README.md shows. This builds it, runs it, and checks that what
it prints is exactly `demos/tour/expected.txt`, with nothing on standard
error. Exits non-zero on any failure.
"""

import argparse
import difflib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOUR = ROOT / "demos" / "tour"

# Builds C#'s tour. No build servers, which would stay running after.
DOTNET_BUILD = ["dotnet", "build", "-v", "q", "--nologo", "-nodeReuse:false", "-p:UseSharedCompilation=false"]

# Per language, run in its directory: the commands that build the tour,
# and the command that runs it.
LANGUAGES = {
    "cpp": (
        [
            ["cmake", "-B", "build", "-DCMAKE_BUILD_TYPE=Release"],
            ["cmake", "--build", "build", "--target", "tour", "-j", "2"],
        ],
        ["build/tour"],
    ),
    # Building first keeps compiler warnings out of the tour's output.
    "csharp": ([DOTNET_BUILD], ["dotnet", "run", "--no-build"]),
    # installDist puts a launcher script in build/install, so the tour
    # runs without Gradle.
    "java": ([["./gradlew", "-q", "--no-daemon", "installDist"]], ["build/install/tour/bin/tour"]),
    # ci, not install: it re-copies the generated library after a rebuild.
    # Node finds the generated packages' own imports beside them in the
    # tour's node_modules, where `npm ci` links them, not where they are.
    "js": (
        [["npm", "ci", "--silent", "--no-audit", "--no-fund"]],
        ["node", "--preserve-symlinks", "tour.js"],
    ),
    "lua": ([], [os.environ.get("LUA", "lua"), "-l", "paths", "tour.lua"]),
    "py": ([["uv", "sync", "-q"]], ["uv", "run", "-q", "--no-sync", "tour.py"]),
    "rust": ([["cargo", "build", "-q", "--release"]], ["target/release/tour"]),
}


def run(args, dir):
    """Runs one command in `dir`, returning what it printed."""
    return subprocess.run(args, cwd=dir, capture_output=True, encoding="utf-8")


def tour(language):
    """Builds and runs the tour, returning what it printed."""
    dir = TOUR / language
    builds, command = LANGUAGES[language]
    for args in builds:
        result = run(args, dir)
        if result.returncode != 0:
            raise RuntimeError(f"{' '.join(args)} failed:\n{result.stderr}{result.stdout}")
    result = run(command, dir)
    if result.returncode != 0 or result.stderr:
        raise RuntimeError(f"The tour failed (exit status {result.returncode}):\n{result.stderr}{result.stdout}")
    return result.stdout.replace("\r\n", "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("languages", nargs="*", metavar="LANGUAGE", help=", ".join(LANGUAGES))
    languages = parser.parse_args().languages or list(LANGUAGES)
    unknown = set(languages) - set(LANGUAGES)
    if unknown:
        parser.error(f"unknown: {', '.join(sorted(unknown))}")
    expected = (TOUR / "expected.txt").read_text(encoding="utf-8")
    failed = []
    for language in languages:
        try:
            actual = tour(language)
        except (RuntimeError, OSError) as error:
            print(f"{language}: error\n{error}")
            failed.append(language)
            continue
        if actual == expected:
            print(f"{language}: ok")
        else:
            print(f"{language}: output differs")
            sys.stdout.writelines(
                difflib.unified_diff(
                    expected.splitlines(keepends=True), actual.splitlines(keepends=True), "expected.txt", language
                )
            )
            failed.append(language)
    if failed:
        print(f"Failed: {' '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
