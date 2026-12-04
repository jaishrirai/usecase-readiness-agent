# Step 3 helper: run tests and print a short summary you can paste back.
#   .\scripts\step3_check.ps1 -Install -Only chunk1   (first time: install, then run the Chunk 1 tests)
#   .\scripts\step3_check.ps1 -Only chunk1            (run the Chunk 1 tests)
#   .\scripts\step3_check.ps1                         (run the whole suite)
# If PowerShell blocks the script, run it like this instead:
#   powershell -ExecutionPolicy Bypass -File .\scripts\step3_check.ps1 -Only chunk1
param(
    [switch]$Install,
    [string]$Only = ""
)

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

$sets = @{
    chunk1 = @("tests/test_step3_kestrel_data.py", "tests/test_step3_effort_days.py",
               "tests/test_step3_s10_kpi_fixtures.py")
}

if ($Install) {
    Write-Host "=== INSTALL ==="
    python -m pip install -e ".[dev]" 2>&1 | Select-Object -Last 3
}

if ($Only -ne "" -and -not $sets.ContainsKey($Only)) {
    Write-Host "Unknown set '$Only'. Known sets: $($sets.Keys -join ', ')"
    exit 1
}
$targets = @()
if ($Only -ne "") { $targets = $sets[$Only] }

Write-Host "=== TESTS ==="
$out = python -m pytest -q --tb=line -rfE @targets 2>&1 | Out-String
Write-Host $out

Write-Host "=== SUMMARY ==="
$lines = $out -split "`r?`n"
$summary = $lines | Where-Object { $_ -match "(\d+ passed|\d+ failed|\d+ error|no tests ran)" } | Select-Object -Last 1
Write-Host "Result: $summary"
Write-Host "Python: $(python --version 2>&1)"
python -c "import numpy; print('numpy loads:', numpy.__version__)" 2>&1 | Select-Object -Last 1
python -c "import pandas; print('pandas loads:', pandas.__version__)" 2>&1 | Select-Object -Last 1
python -c "import roadmap_engine; print('engine loads:', roadmap_engine.__version__)" 2>&1 | Select-Object -Last 1
Write-Host "Git (short):"
git status --short
Write-Host "=== END ==="
