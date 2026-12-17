[CmdletBinding()]
param([Alias('sem-abrir')][switch]$SemAbrir)
$ErrorActionPreference = 'Stop'
$scriptPath = Join-Path $PSScriptRoot 'skills/court-record-map/scripts/instalar.py'
foreach ($name in @('py', 'python', 'python3')) {
    $command = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $command) { continue }
    $options = @()
    if ($name -eq 'py') { $options += '-3' }
    & $command.Source @options -c 'import sys; sys.exit(sys.version_info < (3, 10))'
    if ($LASTEXITCODE -ne 0) { continue }
    $options += @('-B', '-X', 'utf8', $scriptPath)
    if ($SemAbrir) { $options += '--sem-abrir' }
    & $command.Source @options
    exit $LASTEXITCODE
}
throw 'Instale o Python 3.10 ou superior e execute o instalador novamente.'
