import subprocess
from pathlib import Path

import pytest

from scripts import run_consumer_suites as suites
from scripts.run_consumer_suites import (
    CONFIG_PATH,
    REPO_ROOT,
    check_consumer,
    main,
    read_consumers,
    read_key,
    run_in_consumer,
)


def completed(
    returncode: int = 0, stdout: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr="")


def make_consumer(root: Path, name: str, config: str | None) -> Path:
    consumer = root / name
    consumer.mkdir()
    if config is not None:
        (consumer / CONFIG_PATH).parent.mkdir(parents=True)
        (consumer / CONFIG_PATH).write_text(config)
    return consumer


def runner_for(test_exit: int, calls: list[str] | None = None):
    def run(consumer: Path, command: str) -> subprocess.CompletedProcess[str]:
        if calls is not None:
            calls.append(command)
        if command == suites.IMPORT_CHECK:
            return completed(0, f"{REPO_ROOT}/panel_framework/__init__.py\n")
        return completed(test_exit, "tests output")

    return run


def test_read_consumers_skips_blank_lines_and_comments():
    text = "/a/one\n\n# a comment\n  /b/two  \n   \n"
    assert read_consumers(text) == [Path("/a/one"), Path("/b/two")]


def test_read_key_finds_the_value():
    config = "# Config\n- Other: x\n- Test command: uv run pytest -q\n"
    assert read_key(config, "Test command") == "uv run pytest -q"


@pytest.mark.parametrize("config", ["- Test command:\n", "- Test command:   \n", "x\n"])
def test_read_key_treats_blank_and_missing_as_absent(config):
    assert read_key(config, "Test command") is None


def test_missing_path_fails_naming_the_path(tmp_path):
    result = check_consumer(tmp_path / "nope", runner_for(0))
    assert not result.passed
    assert "nope" in result.detail


def test_missing_config_fails_naming_the_file(tmp_path):
    consumer = make_consumer(tmp_path, "c", None)
    result = check_consumer(consumer, runner_for(0))
    assert not result.passed
    assert str(CONFIG_PATH) in result.detail


def test_missing_test_command_fails_naming_the_key(tmp_path):
    consumer = make_consumer(tmp_path, "c", "- Test command:\n")
    result = check_consumer(consumer, runner_for(0))
    assert not result.passed
    assert "Test command" in result.detail


def test_failing_command_is_a_failure(tmp_path):
    consumer = make_consumer(tmp_path, "c", "- Test command: pytest\n")
    result = check_consumer(consumer, runner_for(1))
    assert not result.passed
    assert result.command == "pytest"


def test_passing_command_passes(tmp_path):
    consumer = make_consumer(tmp_path, "c", "- Test command: pytest\n")
    assert check_consumer(consumer, runner_for(0)).passed


def test_package_resolving_outside_the_working_copy_fails(tmp_path):
    consumer = make_consumer(tmp_path, "c", "- Test command: pytest\n")

    def run(_consumer: Path, command: str) -> subprocess.CompletedProcess[str]:
        return completed(0, "/elsewhere/site-packages/panel_framework/__init__.py\n")

    result = check_consumer(consumer, run)
    assert not result.passed
    assert "/elsewhere" in result.detail


def test_uv_run_command_is_wrapped_in_a_single_uv_run(tmp_path, monkeypatch):
    seen: list[list[str]] = []

    def fake_run(args, **kwargs):
        seen.append(args)
        return completed()

    monkeypatch.setattr(subprocess, "run", fake_run)
    run_in_consumer(tmp_path, "uv run pytest -q")
    wrapped = seen[0][-1]
    assert wrapped.count("uv run") == 1
    assert wrapped.endswith("pytest -q")
    assert "--with-editable" in wrapped


def write_consumer_list(tmp_path: Path, monkeypatch, *consumers: Path) -> None:
    listing = tmp_path / "consumers.txt"
    listing.write_text("".join(f"{consumer}\n" for consumer in consumers))
    monkeypatch.setattr(suites, "CONSUMER_LIST", listing)


def run_failing(bad: Path):
    def run(consumer: Path, command: str) -> subprocess.CompletedProcess[str]:
        if command == suites.IMPORT_CHECK:
            return completed(0, f"{REPO_ROOT}/panel_framework/__init__.py\n")
        return completed(1 if consumer == bad else 0)

    return run


@pytest.fixture
def failing_consumer(tmp_path, monkeypatch) -> Path:
    good = make_consumer(tmp_path, "good", "- Test command: pytest\n")
    bad = make_consumer(tmp_path, "bad", "- Test command: pytest\n")
    write_consumer_list(tmp_path, monkeypatch, good, bad)
    return bad


def test_exit_code_is_one_when_one_consumer_fails(failing_consumer):
    assert main([], run_failing(failing_consumer)) == 1


def test_failing_consumer_is_named_in_the_output(failing_consumer, capsys):
    main([], run_failing(failing_consumer))

    assert str(failing_consumer) in capsys.readouterr().out


def test_exit_code_is_zero_when_only_the_passing_consumer_is_run(tmp_path, monkeypatch):
    good = make_consumer(tmp_path, "good", "- Test command: pytest\n")
    bad = make_consumer(tmp_path, "bad", "- Test command: pytest\n")
    write_consumer_list(tmp_path, monkeypatch, good, bad)

    assert main([str(good)], run_failing(bad)) == 0


def test_missing_consumer_list_skips_the_suites(tmp_path, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(suites, "CONSUMER_LIST", tmp_path / "absent.txt")

    assert main([], runner_for(0, calls)) == 0
    assert calls == []


def test_consumer_list_naming_no_consumer_is_an_error(tmp_path, monkeypatch):
    listing = tmp_path / "consumers.txt"
    listing.write_text("# nothing listed\n")
    monkeypatch.setattr(suites, "CONSUMER_LIST", listing)

    assert main([], runner_for(0)) == 1
