---
description: Upgrade a host from one django-panel-framework tag to another, following the changelog
argument-hint: [<from> <to>]
allowed-tools: Read, Edit, Bash, Glob, Grep, WebFetch
---

# Update to a new django-panel-framework tag

Arguments: `$ARGUMENTS`. Two tags (`<from>` then `<to>`), one tag (`<from>`), or none.

Read `.claude/panel-framework/config.md` first. Each step below names the keys it reads. When a
key a step needs is blank, that step reports the key as missing (`set <key> in
.claude/panel-framework/config.md`), does nothing else, and the remaining steps carry on.

## 1. Resolve the tags

- `<to>`: the argument when given. Otherwise `v` plus the installed version: run
  `<Manage command> shell -c` with a snippet that prints
  `importlib.metadata.version("django-panel-framework")`. Needs `Manage command`.
- `<from>`: the argument when given. Otherwise the most recent earlier pin of
  `django-panel-framework` in the host's `pyproject.toml` whose ref is a `v<semver>` tag.
  Compare the working-tree pin first, then walk
  `git log -G'django-panel-framework @' -p -- pyproject.toml`. Skip pins to a commit or a branch.
  When none is found, ask the developer.

A changelog heading is `## [<version>]`, the tag without its `v`.

## 2. Read the changelog

Fetch `https://raw.githubusercontent.com/preludetech/django-panel-framework/<to>/CHANGELOG.md`
with `WebFetch`. Take every entry after `<from>` up to and including `<to>`, oldest first.

Parse each entry's flag block (the fenced `yaml` block under the heading) with a regex over its
lines, not a YAML parser. The flags are `requires_migrations`, `requires_template_review`,
`changed_template_paths`, `requires_settings_change` and `requires_tailwind_rebuild`. An entry
with no flag block, or a malformed one, counts as every flag true, and the report says so.

## 3. Act per flag, across all entries

- `requires_migrations`: run `<Manage command> migrate`. Needs `Manage command`.
- `requires_tailwind_rebuild`: run `<Tailwind build command>`. Needs `Tailwind build command`.
- `requires_template_review`: list each host template that overrides a path in
  `changed_template_paths`, with the entry that changed it. Never edit one.
- `requires_settings_change`: quote the entry's prose. Never edit settings.
- Every line starting `Upgrade:` and every deprecation an entry announces goes into the report.
  An entry with neither is fine.

## 4. Marketplace ref

When the host's `.claude/settings.json` has `extraKnownMarketplaces.panel-framework.source.ref`,
set it to `<to>`. Then tell the developer to run `/plugin marketplace update panel-framework`
and `/reload-plugins`, and to check that the loaded plugin version equals `<to>`. Without that
key, skip this step and say nothing about it.

## 5. Check the conventions

Run `<Manage command> check_panel_conventions`. Needs `Manage command`. What it lists goes into the
report for the developer. A finding does not fail the upgrade, and the command exits 0 either way.
Never fix one here.

## 6. Test

Run `<Test command>`. Needs `Test command`.

## 7. Report

Report the entries read, the steps run with their results, the items for the developer (template
overrides to review, settings prose, `Upgrade:` lines, deprecations, convention findings, missing
keys) and the test result.
