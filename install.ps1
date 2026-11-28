# Install a local standalone bundle or source checkout.
param(
    [switch]$Uninstall,
    [switch]$Status,
    [switch]$DryRun,
    [string]$Apps = ""
)
$ErrorActionPreference = 'Stop'
$argList = @()
if ($Uninstall) { $argList += '--uninstall' }
if ($Status) { $argList += '--status' }
if ($DryRun) { $argList += '--dry-run' }
if ($Apps) { $argList += @('--apps', $Apps) }
$binary = Join-Path $PSScriptRoot 'saodem.exe'
if (Test-Path -LiteralPath $binary) {
    if (-not $Uninstall -and -not $Status) { $argList = @('--install') + $argList }
    & $binary @argList
    exit $LASTEXITCODE
}
$installer = Join-Path $PSScriptRoot 'install.py'
if (-not (Test-Path -LiteralPath $installer)) {
    throw 'Please extract the complete release bundle or run from a source checkout.'
}
foreach ($name in @('python3', 'python', 'py')) {
    $command = Get-Command $name -ErrorAction SilentlyContinue
    if ($command) {
        if ($name -eq 'py') { & $command.Source -3 $installer @argList }
        else { & $command.Source $installer @argList }
        exit $LASTEXITCODE
    }
}
throw 'Source installation needs Python 3.8+. Use a standalone release for dependency-free installation.'
