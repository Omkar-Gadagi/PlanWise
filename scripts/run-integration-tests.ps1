# Runs the integration tests inside a Linux container, next to the demo database.
#
# Why a container? On some Windows machines (Smart App Control / Application Control) the
# psycopg binary DLL is blocked, so DB code cannot run natively. CI runs these natively.
#
# Usage (from the repo root, with `docker compose up -d db` already running):
#   .\scripts\run-integration-tests.ps1
#   .\scripts\run-integration-tests.ps1 -k timeout     # extra pytest arguments

# Note: no $ErrorActionPreference = "Stop" here. In Windows PowerShell 5.1 it turns ANY
# stderr line from docker/pip (even a harmless notice) into a fatal error. The exit code
# of `docker run` (= pytest's exit code) is what we return instead.
$repo = (Resolve-Path "$PSScriptRoot\..").Path
$pytestArgs = ($args -join " ")

docker run --rm `
    --network planwise_default `
    -e PLANWISE_TEST_DATABASE_URL=postgresql://planwise_reader:planwise_reader_pw@db:5432/shop `
    -v "${repo}:/src:ro" `
    python:3.12-slim `
    sh -c "mkdir /work && tar -C /src --exclude=.venv --exclude=.git --exclude=node_modules -cf - . | tar -C /work -xf - && cd /work && pip install -q --root-user-action=ignore -e '.[dev]' && python -m pytest -m integration -v $pytestArgs"

exit $LASTEXITCODE
