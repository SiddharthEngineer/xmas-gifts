#!/usr/bin/env bash
# One PASS line per step. Steps run only once their part exists (the app arrives plan by plan).
set -euo pipefail
cd "$(dirname "$0")/.."

for f in scripts/*.sh; do bash -n "$f"; done
echo "PASS bash -n scripts"

if [ -d app ]; then
    python3 -m py_compile $(find app scripts -name '*.py' 2>/dev/null)
    echo "PASS py_compile"
fi

if [ -d tests ] && ls tests/test_*.py >/dev/null 2>&1; then
    uv run -q --no-project --python 3.12 --with-requirements requirements.txt --with pytest --with httpx \
        python -m pytest -q -p no:cacheprovider 2>&1 | tail -n 30
    test "${PIPESTATUS[0]}" -eq 0
    echo "PASS pytest"
fi

if [ -f web/package.json ]; then
    npm ci --prefix web --no-audit --no-fund --loglevel=error >/dev/null
    npm run --prefix web build >/dev/null
    echo "PASS web build"
    if grep -q '"test"' web/package.json; then
        npm run --prefix web test --silent
        echo "PASS web test"
    fi
fi
