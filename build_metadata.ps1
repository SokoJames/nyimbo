param(
    [Parameter(Mandatory = $true)]
    [string]$PythonPath
)

$ErrorActionPreference = "Stop"
$caption = (Get-CimInstance Win32_OperatingSystem).Caption
$match = [regex]::Match($caption, "Windows\s+\d+")
if (-not $match.Success) {
    throw "Unable to identify the Windows release from: $caption"
}

$architecture = & $PythonPath -c "import platform; print(platform.machine().lower())"
if ($LASTEXITCODE -ne 0 -or -not $architecture) {
    throw "Unable to detect the Python build architecture."
}

Write-Output "BUILD_DATE=$(Get-Date -Format 'yyyy.MM.dd')"
Write-Output "BUILD_OS=$($match.Value -replace '\s+', '-')"
Write-Output "PYTHON_ARCH=$($architecture.Trim())"
