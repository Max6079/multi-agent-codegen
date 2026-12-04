#Requires -Version 5.1
<#
.SYNOPSIS
    Install or verify multi-agent-codegen in the local OpenCode config.

.DESCRIPTION
    Development happens in a git worktree, never in the live OpenCode folders.
    Run this script from the worktree (or repo) after a change is reviewed to
    copy skill/, agents/ and commands/ into the OpenCode config.

    -Check compares the repo against the live install and exits 1 on drift.
    It never writes to the live folders.

.PARAMETER Check
    Report drift only; do not write anything.

.PARAMETER Target
    config | legacy | both  (default: both)
    config -> $HOME\.config\opencode (skills, agents, commands)
    legacy -> $HOME\.opencode        (skill only; the older discovery path)

.EXAMPLE
    .\scripts\install.ps1 -Check

.EXAMPLE
    .\scripts\install.ps1 -Target config
#>
[CmdletBinding()]
param(
    [switch]$Check,
    [ValidateSet('config', 'legacy', 'both')]
    [string]$Target = 'both'
)

$ErrorActionPreference = 'Stop'

$RepoRoot   = Split-Path -Parent $PSScriptRoot
$SkillName  = 'multi_agent_codegen'
$SkillSrc   = Join-Path $RepoRoot 'skill'
$AgentsSrc  = Join-Path $RepoRoot 'agents'
$CommandSrc = Join-Path $RepoRoot 'commands\multi_agent_codegen'

# Files/directories that must never be copied out of, or deleted from, the
# live skill: run checkpoints and Python bytecode are local state.
$SkillExcludes = @('__pycache__', '.opencode\multi_agent_output')

$Targets = @()
if ($Target -in @('config', 'both')) {
    $Targets += [pscustomobject]@{
        Name          = 'config'
        Root          = Join-Path $HOME '.config\opencode'
        SkillDir      = 'skills'
        InstallAgents = $true
        CommandDir    = 'commands'
    }
}
if ($Target -in @('legacy', 'both')) {
    $Targets += [pscustomobject]@{
        Name          = 'legacy'
        Root          = Join-Path $HOME '.opencode'
        SkillDir      = 'skill'
        InstallAgents = $false
        CommandDir    = $null
    }
}

function Get-TreeFiles {
    param(
        [Parameter(Mandatory)][string]$Base,
        [string[]]$ExcludeRelativeDirs = @()
    )
    if (-not (Test-Path -LiteralPath $Base)) { return }
    Get-ChildItem -LiteralPath $Base -Recurse -File -Force | ForEach-Object {
        $rel = $_.FullName.Substring($Base.Length).TrimStart('\', '/')
        $skip = $false
        foreach ($dir in $ExcludeRelativeDirs) {
            $d = $dir -replace '/', '\'
            if ($rel -eq $d -or $rel.StartsWith($d + '\', [StringComparison]::OrdinalIgnoreCase)) {
                $skip = $true
            }
        }
        if ($rel -match '(^|\\)__pycache__(\\|$)' -or $rel -like '*.pyc') { $skip = $true }
        if (-not $skip) { $rel }
    }
}

function Get-NormalizedHash {
    param([Parameter(Mandatory)][string]$Path)

    $bytes = [System.IO.File]::ReadAllBytes($Path)
    if ($bytes -contains 0) {
        # Binary file: hash it as-is.
        return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    }

    # The repo has mixed CRLF/LF files. Line endings are not a real difference,
    # so hash the LF-normalized content and avoid false drift reports.
    $buffer = New-Object System.IO.MemoryStream
    for ($i = 0; $i -lt $bytes.Length; $i++) {
        if ($bytes[$i] -eq 13 -and ($i + 1) -lt $bytes.Length -and $bytes[$i + 1] -eq 10) { continue }
        $buffer.WriteByte($bytes[$i])
    }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $digest = $sha.ComputeHash($buffer.ToArray())
        return ([System.BitConverter]::ToString($digest)).Replace('-', '')
    }
    finally {
        $sha.Dispose()
        $buffer.Dispose()
    }
}

function Compare-Tree {
    param(
        [string]$Label,
        [string]$Source,
        [string]$Destination,
        [string[]]$ExcludeRelativeDirs = @(),
        [string]$Filter = '*'
    )

    if (-not (Test-Path -LiteralPath $Source)) {
        Write-Host ("SKIP     {0} (source missing: {1})" -f $Label, $Source) -ForegroundColor DarkGray
        return 0
    }

    $sourceFiles = @{}
    foreach ($rel in Get-TreeFiles -Base $Source -ExcludeRelativeDirs $ExcludeRelativeDirs) {
        if ($Filter -ne '*' -and $rel -notlike $Filter) { continue }
        $sourceFiles[$rel] = Get-NormalizedHash -Path (Join-Path $Source $rel)
    }

    $destFiles = @{}
    if (Test-Path -LiteralPath $Destination) {
        foreach ($rel in Get-TreeFiles -Base $Destination -ExcludeRelativeDirs $ExcludeRelativeDirs) {
            if ($Filter -ne '*' -and $rel -notlike $Filter) { continue }
            $destFiles[$rel] = Get-NormalizedHash -Path (Join-Path $Destination $rel)
        }
    }

    $drift = 0
    foreach ($rel in ($sourceFiles.Keys | Sort-Object)) {
        if (-not $destFiles.ContainsKey($rel)) {
            Write-Host ("  missing  {0}" -f $rel) -ForegroundColor Yellow
            $drift++
        }
        elseif ($sourceFiles[$rel] -ne $destFiles[$rel]) {
            Write-Host ("  stale    {0}" -f $rel) -ForegroundColor Yellow
            $drift++
        }
    }
    foreach ($rel in ($destFiles.Keys | Sort-Object)) {
        if (-not $sourceFiles.ContainsKey($rel)) {
            Write-Host ("  extra    {0}" -f $rel) -ForegroundColor DarkYellow
            $drift++
        }
    }

    if ($drift -eq 0) {
        Write-Host ("OK       {0}" -f $Label) -ForegroundColor Green
    }
    else {
        Write-Host ("DRIFT    {0} ({1} file(s))" -f $Label, $drift) -ForegroundColor Red
    }
    return $drift
}

function Copy-Tree {
    param(
        [string]$Label,
        [string]$Source,
        [string]$Destination,
        [string[]]$ExcludeRelativeDirs = @()
    )

    if (-not (Test-Path -LiteralPath $Source)) {
        Write-Host ("SKIP     {0} (source missing: {1})" -f $Label, $Source) -ForegroundColor DarkGray
        return
    }

    New-Item -ItemType Directory -Force -Path $Destination | Out-Null

    $excludeArgs = @('/XF', '*.pyc')
    foreach ($dir in $ExcludeRelativeDirs) {
        $normalized = $dir -replace '/', '\'
        if ($normalized -notmatch '\\') {
            # A bare name such as __pycache__ matches at every depth.
            $excludeArgs += '/XD'
            $excludeArgs += $normalized
        }
        else {
            # Nested paths must be listed for both the source and destination.
            $excludeArgs += '/XD'
            $excludeArgs += (Join-Path $Source $normalized)
            $excludeArgs += '/XD'
            $excludeArgs += (Join-Path $Destination $normalized)
        }
    }

    $arguments = @($Source, $Destination, '/E', '/NJH', '/NJS', '/NP', '/NFL', '/NDL', '/R:1', '/W:1') + $excludeArgs
    & robocopy @arguments | Out-Null
    if ($LASTEXITCODE -ge 8) {
        throw ("robocopy failed for {0} (exit {1})" -f $Label, $LASTEXITCODE)
    }

    # Purge files that no longer exist in the source, but never touch the
    # excluded local state (run checkpoints, bytecode).
    $sourceFiles = @(Get-TreeFiles -Base $Source -ExcludeRelativeDirs $ExcludeRelativeDirs)
    foreach ($rel in @(Get-TreeFiles -Base $Destination -ExcludeRelativeDirs $ExcludeRelativeDirs)) {
        if ($sourceFiles -notcontains $rel) {
            Remove-Item -LiteralPath (Join-Path $Destination $rel) -Force
        }
    }
    Write-Host ("synced   {0}" -f $Label) -ForegroundColor Green
}

function Copy-OnlyFiles {
    param(
        [string]$Label,
        [string]$Source,
        [string]$Destination,
        [string]$Filter = '*.md'
    )

    if (-not (Test-Path -LiteralPath $Source)) {
        Write-Host ("SKIP     {0} (source missing: {1})" -f $Label, $Source) -ForegroundColor DarkGray
        return
    }

    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    Get-ChildItem -LiteralPath $Source -File -Filter $Filter | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $Destination $_.Name) -Force
    }
    Write-Host ("synced   {0}" -f $Label) -ForegroundColor Green
}

$totalDrift = 0
foreach ($t in $Targets) {
    $skillDest   = Join-Path (Join-Path $t.Root $t.SkillDir) $SkillName
    $agentsDest  = Join-Path $t.Root 'agents'
    $commandDest = if ($t.CommandDir) { Join-Path (Join-Path $t.Root $t.CommandDir) $SkillName } else { $null }

    Write-Host ("[{0}] {1}" -f $t.Name, $t.Root) -ForegroundColor Cyan

    if ($Check) {
        $totalDrift += Compare-Tree -Label 'skill' -Source $SkillSrc -Destination $skillDest -ExcludeRelativeDirs $SkillExcludes
        if ($t.InstallAgents) {
            $totalDrift += Compare-Tree -Label 'agents' -Source $AgentsSrc -Destination $agentsDest -Filter '*.md'
        }
        if ($commandDest) {
            $totalDrift += Compare-Tree -Label 'commands' -Source $CommandSrc -Destination $commandDest
        }
    }
    else {
        Copy-Tree -Label 'skill' -Source $SkillSrc -Destination $skillDest -ExcludeRelativeDirs $SkillExcludes
        if ($t.InstallAgents) {
            Copy-OnlyFiles -Label 'agents' -Source $AgentsSrc -Destination $agentsDest -Filter '*.md'
        }
        if ($commandDest) {
            Copy-Tree -Label 'commands' -Source $CommandSrc -Destination $commandDest
        }
    }
}

if ($Check) {
    if ($totalDrift -gt 0) {
        Write-Host ''
        Write-Host ("{0} file(s) differ. Run scripts\install.ps1 to sync the live build." -f $totalDrift) -ForegroundColor Red
        exit 1
    }
    Write-Host ''
    Write-Host 'Live OpenCode build matches this checkout.' -ForegroundColor Green
}
