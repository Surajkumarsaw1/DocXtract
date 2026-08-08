#!/usr/bin/env bash
# Usage: ./run_tests.sh [unit|integration|e2e|all]
set -euo pipefail

SUITE="${1:-all}"
PYTHON=".venv/Scripts/python.exe"
[ -x "$PYTHON" ] || PYTHON=".venv/bin/python"

run_unit() {
    echo "==> unit tests"
    "$PYTHON" -m pytest tests/unit -m unit -v
}

run_integration() {
    echo "==> starting integration infra (postgres, redis, minio)"
    docker compose -f docker-compose.test.yml up -d --build postgres redis minio test-setup
    echo "==> waiting for test-setup to finish (schema + bucket)"
    docker compose -f docker-compose.test.yml wait test-setup

    trap 'echo "==> tearing down integration infra"; docker compose -f docker-compose.test.yml down -v' EXIT
    echo "==> integration tests"
    "$PYTHON" -m pytest tests/integration -m integration -v
}

run_e2e() {
    echo "==> starting full stack (web, worker, postgres, redis, minio)"
    docker compose -f docker-compose.test.yml up -d --build

    trap 'echo "==> tearing down full stack"; docker compose -f docker-compose.test.yml down -v' EXIT
    echo "==> e2e tests"
    "$PYTHON" -m pytest tests/e2e -m e2e -v
}

case "$SUITE" in
    unit) run_unit ;;
    integration) run_integration ;;
    e2e) run_e2e ;;
    all)
        run_unit
        run_integration
        trap - EXIT
        run_e2e
        ;;
    *)
        echo "unknown suite: $SUITE (expected unit|integration|e2e|all)" >&2
        exit 1
        ;;
esac

echo "==> all requested suites passed"
