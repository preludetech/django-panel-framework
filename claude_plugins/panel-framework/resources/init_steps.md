# panel-framework init: extra steps

## 1. Report the blank keys

Read `.claude/panel-framework/config.md`. List each key whose value is blank as outstanding:
"set `<key>` in `.claude/panel-framework/config.md`". `Skill(panel-framework:panel-framework)`
defines each key and says what a skill does while it is blank.

## 2. Stop when there is no manage command

If `Manage command` is blank, say "fill `Manage command` in `.claude/panel-framework/config.md`
and run `/panel-framework:init` again", and skip the remaining steps.

## 3. Check the install

Run `<Manage command> shell -c` with a snippet that imports `panel_framework` and checks that
`panel_framework` is in `settings.INSTALLED_APPS`. Report an import error, or a missing entry,
as outstanding: add `panel_framework` to `INSTALLED_APPS`.

## 4. Run the system checks

Run `<Manage command> check`, then `<Manage command> check --database default`. The second
command runs the checks that need a database.

## 5. Report the framework's messages

Report every message whose ID starts with `panel_framework.` verbatim as outstanding.
`Skill(panel-framework:host-contract)` lists each check and the fix. Nothing in these steps stops
the init: a failing command or a message is reported, and the next step runs.
