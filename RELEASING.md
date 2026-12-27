# Releasing

A release is a commit on `main` and a tag on that commit. Tags are never moved, and `main` is
never rewritten.

1. Start from a clean `main` that holds the change, with `uv run pytest` passing.
2. Pick the version. Before 1.0: a fix raises the patch number; a new feature or a breaking change
   raises the minor number. A breaking change follows the deprecation rule at the top of
   `CHANGELOG.md`.
3. Set `version` in `pyproject.toml`, then run `uv lock` so `uv.lock` records it.
4. Set `version` in `claude_plugins/panel-framework/.claude-plugin/plugin.json` to the same
   value.
5. Add the `## [<version>] - <date>` entry at the top of the entries in `CHANGELOG.md`. It opens
   with the flag block that says what the upgrade asks of a host, then lists the changes under
   `Added`, `Changed`, `Fixed` and `Removed`.
6. Update the tag in the install snippet in `README.md`.
7. If a template or `panel_framework/css/` changed, run `npm run panel_framework_css` and include
   the rebuilt stylesheet. CI fails when the committed stylesheet is not the build's output.
8. Commit all of it as `Release v<version>`.
9. Check the release: `uv run python -m tests.check_release_tag v<version>` prints nothing.
10. Run the consumer suites: `uv run python scripts/run_consumer_suites.py` exits 0. Each
    consumer listed in `consumers.local.txt` runs its own `Test command` against this working
    copy. When that file does not exist, the script says the suites were skipped and exits 0: say
    in the release report that they were skipped, and go on to the tag. When the file exists, it
    must name at least one consumer and every suite must pass.
11. Tag the commit `v<version>`, then push `main` and the tag.

A host then pins the tag: see `DEVELOPING_WITH_A_HOST.md`.
