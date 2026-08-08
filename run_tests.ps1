param(
    [ValidateSet("unit", "integration", "e2e", "all")]
    [string]$Suite = "all"
)

$ErrorActionPreference = "Stop"
$python = ".\.venv\Scripts\python.exe"

function Run-Unit {
    Write-Host "==> unit tests" -ForegroundColor Cyan
    & $python -m pytest tests/unit -m unit -v
    if ($LASTEXITCODE -ne 0) { throw "unit tests failed" }
}

function Run-Integration {
    Write-Host "==> starting integration infra (postgres, redis, minio)" -ForegroundColor Cyan
    docker compose -f docker-compose.test.yml up -d --build postgres redis minio test-setup
    if ($LASTEXITCODE -ne 0) { throw "docker compose up failed" }

    Write-Host "==> waiting for test-setup to finish (schema + bucket)" -ForegroundColor Cyan
    docker compose -f docker-compose.test.yml wait test-setup
    if ($LASTEXITCODE -ne 0) { throw "test-setup did not complete successfully" }

    try {
        Write-Host "==> integration tests" -ForegroundColor Cyan
        & $python -m pytest tests/integration -m integration -v
        if ($LASTEXITCODE -ne 0) { throw "integration tests failed" }
    } finally {
        Write-Host "==> tearing down integration infra" -ForegroundColor Cyan
        docker compose -f docker-compose.test.yml down -v
    }
}

function Run-E2E {
    Write-Host "==> starting full stack (web, worker, postgres, redis, minio)" -ForegroundColor Cyan
    docker compose -f docker-compose.test.yml up -d --build
    if ($LASTEXITCODE -ne 0) { throw "docker compose up failed" }

    try {
        Write-Host "==> e2e tests" -ForegroundColor Cyan
        & $python -m pytest tests/e2e -m e2e -v
        if ($LASTEXITCODE -ne 0) { throw "e2e tests failed" }
    } finally {
        Write-Host "==> tearing down full stack" -ForegroundColor Cyan
        docker compose -f docker-compose.test.yml down -v
    }
}

switch ($Suite) {
    "unit" { Run-Unit }
    "integration" { Run-Integration }
    "e2e" { Run-E2E }
    "all" {
        Run-Unit
        Run-Integration
        Run-E2E
    }
}

Write-Host "==> all requested suites passed" -ForegroundColor Green
