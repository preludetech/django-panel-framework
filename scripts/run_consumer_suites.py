"""Run each consumer's panel tests against this working copy.

Usage: `uv run python scripts/run_consumer_suites.py [consumer-path]`.

Consumers are listed one path per line in `consumers.local.txt` at the repository root.
With no such file the suites are skipped and the exit code is 0. A list that exists must name
at least one consumer, and every consumer it names must pass.
Each consumer's `.claude/panel-framework/config.md` names its `Test command`. That command
is trusted as the committed config of a checkout the developer chose to list, and runs
through `bash -c`. Nothing is written inside a consumer.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CONSUMER_LIST = REPO_ROOT / "consumers.local.txt"
CONFIG_PATH = Path(".claude/panel-framework/config.md")
IMPORT_CHECK = 'python -c "import panel_framework; print(panel_framework.__file__)"'
TEST_COMMAND_KEY = "Test command"


@dataclass(frozen=True)
class Result:
    consumer: Path
    command: str
    passed: bool
    detail: str
    seconds: float


def read_consumers(text: str) -> list[Path]:
    """One path per line; blank lines and `#` comments are skipped."""
    paths: list[Path] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            paths.append(Path(stripped))
    return paths


def read_key(config_text: str, key: str) -> str | None:
    """The value of a `- <key>: <value>` line, or None when absent or blank."""
    match = re.search(
        rf"^\s*-\s*{re.escape(key)}:[ \t]*(.*?)[ \t]*$", config_text, re.MULTILINE
    )
    if match is None or not match.group(1):
        return None
    return match.group(1)


def run_in_consumer(consumer: Path, command: str) -> subprocess.CompletedProcess[str]:
    # The package must resolve to this working copy, whatever the consumer's
    # environment has installed, so no link has to exist beforehand.
    # A command that already starts "uv run" would nest a second uv run,
    # which resolves the package from the consumer's lock again.
    wrapped = (
        f"uv run --with-editable {shlex.quote(str(REPO_ROOT))} "
        f"{command.removeprefix('uv run ')}"
    )
    return subprocess.run(  # noqa: S603
        ["bash", "-c", wrapped],  # noqa: S607
        cwd=consumer,
        capture_output=True,
        text=True,
        check=False,
    )


Runner = Callable[[Path, str], subprocess.CompletedProcess[str]]


def _failure(consumer: Path, command: str, detail: str, started: float) -> Result:
    return Result(consumer, command, False, detail, time.monotonic() - started)


def check_consumer(consumer: Path, run: Runner = run_in_consumer) -> Result:
    started = time.monotonic()
    if not consumer.is_dir():
        return _failure(consumer, "", f"path does not exist: {consumer}", started)
    config_file = consumer / CONFIG_PATH
    if not config_file.is_file():
        return _failure(consumer, "", f"config file missing: {config_file}", started)
    command = read_key(config_file.read_text(), TEST_COMMAND_KEY)
    if command is None:
        return _failure(
            consumer,
            "",
            f"`{TEST_COMMAND_KEY}` missing or blank in {config_file}",
            started,
        )

    imported = run(consumer, IMPORT_CHECK)
    resolved = imported.stdout.strip()
    if imported.returncode != 0:
        detail = f"import check failed: {imported.stderr.strip()}"
        return _failure(consumer, command, detail, started)
    if not Path(resolved).is_relative_to(REPO_ROOT):
        detail = f"panel_framework resolves outside this working copy: {resolved}"
        return _failure(consumer, command, detail, started)

    outcome = run(consumer, command)
    passed = outcome.returncode == 0
    detail = "" if passed else f"exit code {outcome.returncode}\n{outcome.stdout}"
    if not passed and outcome.stderr:
        detail += outcome.stderr
    return Result(consumer, command, passed, detail, time.monotonic() - started)


def main(argv: list[str], run: Runner = run_in_consumer) -> int:
    if argv:
        consumers = [Path(argv[0])]
    # A dangling symlink is a broken list, not an absent one: reading it fails.
    elif CONSUMER_LIST.exists(follow_symlinks=False):
        consumers = read_consumers(CONSUMER_LIST.read_text())
        if not consumers:
            print(f"consumer list names no consumer: {CONSUMER_LIST}")  # noqa: T201
            return 1
    else:
        print(f"SKIPPED consumer suites: no {CONSUMER_LIST.name}")  # noqa: T201
        return 0

    failed = False
    for consumer in consumers:
        result = check_consumer(consumer, run)
        verdict = "PASS" if result.passed else "FAIL"
        print(  # noqa: T201
            f"{verdict} {result.consumer} [{result.command}] {result.seconds:.1f}s"
        )
        if not result.passed:
            failed = True
            print(result.detail)  # noqa: T201
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
