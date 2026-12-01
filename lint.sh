#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== Ruff Fixes ==="
uv run ruff check --fix .

echo "=== Lint ==="
uv run ruff check .

echo "=== Check Formatting ==="
uv run ruff format --check .

echo "=== Cognitive Complexity ==="
uv run complexipy .

echo "=== Dead Code Detection ==="
uv run vulture --config pyproject.toml

echo "=== Code Quality Tests ==="
tests/test_code_quality.sh

echo "=== Palette Contrast Gate ==="
uv run python tests/check_contrast.py

echo "=== Dependency Vulnerability Audit ==="
# --no-emit-project: the project itself exports as an editable install, which
# has no single file to hash and so cannot satisfy --require-hashes. Auditing
# wants the pinned dependency set anyway, not the project.
# --disable-pip: uv already resolved and hashed every pin, so pip-audit has
# nothing to resolve. Without it, pip-audit builds a throwaway venv with
# ensurepip, which fails on interpreters that lack it (e.g. Debian's python3).
uv run pip-audit --require-hashes --disable-pip \
    -r <(uv export --no-dev --no-emit-project)
