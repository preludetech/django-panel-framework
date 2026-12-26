#!/bin/bash
# Sourced by the wrappers beside it, after they set SCRIPT_DIR and PROJECT_ROOT. Sets PLUGIN_DIR.
# The plugin's place differs per machine, so it comes from the gitignored
# .claude/ds/config.local.md: `- Plugin directory: <absolute path, or relative to the project root>`.
PLUGIN="$(sed -n 's/^- Plugin directory:[[:space:]]*\(.*[^[:space:]]\)[[:space:]]*$/\1/p' \
    "$SCRIPT_DIR/../config.local.md" 2>/dev/null | head -n 1)"
if [ -z "$PLUGIN" ]; then
    echo "Set '- Plugin directory: <path to the django-stack plugin>' in .claude/ds/config.local.md" >&2
    exit 1
fi
case "$PLUGIN" in
    /*) PLUGIN_DIR="$PLUGIN" ;;
    *) PLUGIN_DIR="$PROJECT_ROOT/$PLUGIN" ;;
esac
