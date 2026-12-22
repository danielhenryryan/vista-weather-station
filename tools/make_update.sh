#!/bin/bash
# Build an update file from the last git commit, on the computer:  bash tools/make_update.sh
# Raise the number in VERSION and commit first. Upload the zip on the settings page under UPDATE.
set -e
cd "$(dirname "$0")/.."
if [ -n "$(git status --porcelain)" ]; then
    echo "Note: uncommitted changes are NOT included. Commit first if you want them in."
fi
OUT="vista-update-$(git show HEAD:VERSION | tr -d '[:space:]').zip"
git archive --format=zip -o "$OUT" HEAD vista tools README.md install.sh VERSION
echo "wrote $OUT"
