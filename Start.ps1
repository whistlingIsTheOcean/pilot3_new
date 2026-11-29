param(
    [string]$Python = $env:PILOT3_PYTHON,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$StartArguments
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Python) {
        & $Python -B -m scripts.start @StartArguments
        exit $LASTEXITCODE
    }

    $check = "import platform, sys; sys.exit(not (platform.python_implementation() == 'CPython' and (3, 11) <= sys.version_info[:2] <= (3, 13) and sys.maxsize > 2**32))"
    if ((Get-Command python -ErrorAction SilentlyContinue)) {
        & python -c $check
        if ($LASTEXITCODE -eq 0) {
            & python -B -m scripts.start @StartArguments
            exit $LASTEXITCODE
        }
    }
    if ((Get-Command py -ErrorAction SilentlyContinue)) {
        foreach ($version in @('-3.13', '-3.12', '-3.11')) {
            & py $version -c $check
            if ($LASTEXITCODE -eq 0) {
                & py $version -B -m scripts.start @StartArguments
                exit $LASTEXITCODE
            }
        }
    }
    throw 'Install 64-bit CPython 3.11, 3.12 or 3.13, or specify -Python.'
} finally {
    Pop-Location
}
