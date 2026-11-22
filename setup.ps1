param(
    [string]$Python = "python",
    [string]$PyPIIndexUrl = "https://pypi.org/simple"
)

$ErrorActionPreference = "Stop"

function Invoke-Step {
    param(
        [string]$Program,
        [string[]]$Arguments
    )
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Program exited with code $LASTEXITCODE."
    }
}

Push-Location -LiteralPath $PSScriptRoot
try {
    $compatibilityCheck = "import platform, sys; assert sys.platform == 'win32' and sys.version_info[:2] == (3, 13) and platform.machine().upper() == 'AMD64' and sys.maxsize > 2**32, 'Use 64-bit Python 3.13 on Windows.'"
    Invoke-Step -Program $Python -Arguments @("-B", "-c", $compatibilityCheck)

    $wheel = ".models/wheels/en_core_web_sm-3.8.0-py3-none-any.whl"
    $modelFiles = @(
        $wheel,
        ".models/bart/config.json",
        ".models/bart/tokenizer.json",
        ".models/bart/model.safetensors",
        ".models/encoder/config.json",
        ".models/encoder/tokenizer.json",
        ".models/encoder/model.safetensors"
    )
    foreach ($file in $modelFiles) {
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            throw "Required submission file missing: $file"
        }
    }
    $wheelHash = "1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85"
    if ((Get-FileHash -LiteralPath $wheel -Algorithm SHA256).Hash -ne $wheelHash) {
        throw "Checksum mismatch: $wheel"
    }

    $venv = Join-Path $PSScriptRoot ".venv"
    $venvPython = Join-Path $venv "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        Invoke-Step -Program $Python -Arguments @("-m", "venv", $venv)
    }
    Invoke-Step -Program $venvPython -Arguments @("-B", "-c", $compatibilityCheck)

    $pip = @("-m", "pip", "--isolated", "--disable-pip-version-check", "--no-input")
    Invoke-Step -Program $venvPython -Arguments ($pip + @(
        "install", "--index-url", "https://download.pytorch.org/whl/cpu",
        "--retries", "5", "--timeout", "30", "--no-deps", "--only-binary=:all:",
        "torch==2.6.0+cpu"
    ))
    Invoke-Step -Program $venvPython -Arguments ($pip + @(
        "install", "--index-url", $PyPIIndexUrl,
        "--retries", "5", "--timeout", "30", "--no-deps", "--only-binary=:all:",
        "-r", "requirements-models.txt", $wheel
    ))
    Invoke-Step -Program $venvPython -Arguments ($pip + @("check"))
    Invoke-Step -Program $venvPython -Arguments @("-B", "-m", "scripts.verify_models")

    Write-Host 'Ready. Run .\.venv\Scripts\python.exe -m pilot_search serve --port 8001'
} finally {
    Pop-Location
}
