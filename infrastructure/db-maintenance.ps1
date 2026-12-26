param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("backup", "restore")]
    [string]$Action,
    [string]$Path,
    [switch]$ConfirmRestore
)

$ErrorActionPreference = "Stop"
$projectDirectory = Split-Path -Parent $PSScriptRoot
$composeFile = Join-Path $PSScriptRoot "docker-compose.yml"

if ($Action -eq "backup") {
    if (-not $Path) {
        $backupDirectory = Join-Path $projectDirectory "backups"
        New-Item -ItemType Directory -Path $backupDirectory -Force | Out-Null
        $Path = Join-Path $backupDirectory ("researchgraph-{0}.dump" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
    }
    $Path = [System.IO.Path]::GetFullPath($Path)
    if (Test-Path -LiteralPath $Path) {
        throw "Backup already exists: $Path"
    }
    $parent = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $parent -PathType Container)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }

    $arguments = "compose --project-name infrastructure --project-directory `"$projectDirectory`" -f `"$composeFile`" exec -T postgres pg_dump -U researchgraph -d researchgraph -Fc"
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo.FileName = "docker"
    $process.StartInfo.Arguments = $arguments
    $process.StartInfo.UseShellExecute = $false
    $process.StartInfo.RedirectStandardOutput = $true
    if (-not $process.Start()) {
        throw "Could not start Docker Compose for the PostgreSQL backup."
    }
    $stream = [System.IO.File]::Create($Path)
    try {
        $process.StandardOutput.BaseStream.CopyTo($stream)
    }
    finally {
        $stream.Dispose()
    }
    $process.WaitForExit()
    if ($process.ExitCode -ne 0) {
        Remove-Item -LiteralPath $Path -Force
        throw "PostgreSQL backup failed with exit code $($process.ExitCode)."
    }
    Write-Output "PostgreSQL backup created: $Path"
    return
}

if (-not $Path -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) {
    throw "Restore requires an existing custom-format dump file through -Path."
}
if (-not $ConfirmRestore) {
    throw "Restore replaces database objects. Re-run with -ConfirmRestore after taking and verifying a backup."
}

$Path = [System.IO.Path]::GetFullPath($Path)
$arguments = "compose --project-name infrastructure --project-directory `"$projectDirectory`" -f `"$composeFile`" exec -T postgres pg_restore --clean --if-exists --no-owner --single-transaction -U researchgraph -d researchgraph"
$process = New-Object System.Diagnostics.Process
$process.StartInfo.FileName = "docker"
$process.StartInfo.Arguments = $arguments
$process.StartInfo.UseShellExecute = $false
$process.StartInfo.RedirectStandardInput = $true
if (-not $process.Start()) {
    throw "Could not start Docker Compose for PostgreSQL restore."
}
$stream = [System.IO.File]::OpenRead($Path)
try {
    $stream.CopyTo($process.StandardInput.BaseStream)
}
finally {
    $stream.Dispose()
    $process.StandardInput.Close()
}
$process.WaitForExit()
if ($process.ExitCode -ne 0) {
    throw "PostgreSQL restore failed with exit code $($process.ExitCode)."
}
Write-Output "PostgreSQL restore completed from: $Path"
