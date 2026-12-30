#!/bin/sh
# Opt-in: point git at the repo's .githooks/ (pre-push runs quick CI).
# Undo with: git config --unset core.hooksPath
set -e
repo_root=$(git rev-parse --show-toplevel)
chmod +x "$repo_root/.githooks/pre-push"
git -C "$repo_root" config core.hooksPath .githooks
echo "Hooks installed: core.hooksPath=.githooks (pre-push runs scripts/ci_local.py --quick)"
echo "Undo: git config --unset core.hooksPath"
