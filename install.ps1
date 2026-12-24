# Currents installer for Windows: the node binary and the client into ~\.local\bin, no admin rights, no Rust.
#
# The command to run it: https://github.com/SauersML/currents#install
#
# Saved as a file: install.ps1 [-Tag TAG] [-From DIR]
#   -Tag TAG   install that release (default: the latest one; a prerelease only this way)
#   -From DIR  install from a directory holding the release files (CI's own build); no GitHub lookups
# Re-running upgrades in place, also what was installed when Currents was called islandmail: that name's commands go on
# working, and its folder is used where it is. macOS and Linux: install.sh.
param([string]$Tag = "", [string]$From = "")

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # Windows PowerShell's progress bar slows downloads many times over
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$Repo = $(if ($env:CURRENTS_REPO) { $env:CURRENTS_REPO } else { "SauersML/currents" })
$BinDir = Join-Path $HOME ".local\bin"
$ShareName = "currents"
if (-not (Test-Path (Join-Path $HOME ".local\share\currents")) -and (Test-Path (Join-Path $HOME ".local\share\islandmail"))) { $ShareName = "islandmail" }
$Share = Join-Path $HOME ".local\share\$ShareName"

function Die([string]$msg) { Write-Host "currents install: $msg" -ForegroundColor Red; throw "currents install: $msg" }
# A native command's exit code, its output dropped. Windows PowerShell turns native stderr into errors, which
# "Stop" would throw on, so this runs with "Continue".
function Quiet([string]$exe, [string[]]$rest) {
    $eap = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try { & $exe @rest *> $null } finally { $ErrorActionPreference = $eap }
    $LASTEXITCODE
}

# A release file, into $tmp.
function Get-ReleaseFile([string]$f) {
    if ($From) {
        if (-not (Test-Path (Join-Path $From $f))) { Die "$From has no $f" }
        Copy-Item (Join-Path $From $f) (Join-Path $tmp $f)
    } else {
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 300 "https://github.com/$Repo/releases/download/$Tag/$f" -OutFile (Join-Path $tmp $f)
    }
}

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("currents-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    if ($From) {
        Write-Host "Installing currents (x86_64-windows) from $From"
    } else {
        if (-not $Tag) {
            # The latest release's tag: where its page redirects. Invoke-WebRequest keeps that address in another place in
            # each PowerShell.
            $latest = "https://github.com/$Repo/releases/latest"
            try {
                $ask = [Net.WebRequest]::Create($latest)
                $ask.Method = "HEAD"
                $ask.Timeout = 20000
                $answer = $ask.GetResponse()
                $Tag = $answer.ResponseUri.Segments[-1]
                $answer.Close()
            } catch { Write-Host "$_" }
            if ($Tag -notmatch '^v[0-9]') { Die "could not find the newest release at ${latest}: try again later, or give its version with -Tag" }
        }
        Write-Host "Installing currents $Tag (x86_64-windows)"
    }

    # Every file against SHA256SUMS.
    Get-ReleaseFile "SHA256SUMS"
    $sums = @{}
    foreach ($line in Get-Content (Join-Path $tmp "SHA256SUMS")) {
        $parts = $line -split '\s+\*?', 2
        if ($parts.Count -eq 2) { $sums[$parts[1].Trim()] = $parts[0].ToLower() }
    }
    # A release from before the new name (-Tag v0.4.4, to go back) has its files under the old one.
    $was = "currents"
    if (-not $sums.ContainsKey("currents-node-x86_64-windows.exe") -and $sums.ContainsKey("islandmail-node-x86_64-windows.exe")) { $was = "islandmail" }
    $NodeAsset = "$was-node-x86_64-windows.exe"  # Windows on Arm runs it under x64 emulation
    $pi = "pi-$was.ts"  # Pi's extension, in the releases that ship it
    $Files = @($NodeAsset, "$was.py", "requirements.txt")
    if ($sums.ContainsKey($pi)) { $Files += $pi }
    foreach ($f in $Files) {
        Get-ReleaseFile $f
        if (-not $sums.ContainsKey($f)) { Die "SHA256SUMS has no line for $f" }
        $got = (Get-FileHash -Algorithm SHA256 (Join-Path $tmp $f)).Hash.ToLower()
        if ($got -ne $sums[$f]) { Die "checksum mismatch for ${f}: refusing to install" }
    }
    Write-Host "  checksums match SHA256SUMS"

    New-Item -ItemType Directory -Force -Path $BinDir, $Share | Out-Null
    # A running exe cannot be overwritten but can be renamed: move the old one aside first.
    $node = Join-Path $BinDir "currents-node.exe"
    $oldNode = Join-Path $BinDir "islandmail-node.exe"  # the old command stays, as another name of this one
    foreach ($exe in $node, $oldNode) {
        if (Test-Path "$exe.old") { Remove-Item -Force "$exe.old" -ErrorAction SilentlyContinue }
        if (Test-Path $exe) { Move-Item -Force $exe "$exe.old" }
    }
    Copy-Item (Join-Path $tmp $NodeAsset) $node
    Copy-Item $node $oldNode
    Copy-Item (Join-Path $tmp "requirements.txt") $Share -Force
    Copy-Item (Join-Path $tmp "$was.py") (Join-Path $Share "currents.py") -Force
    if ($sums.ContainsKey($pi)) { Copy-Item (Join-Path $tmp $pi) $Share -Force }
    # Hooks and scripts of an install under the old name run this path.
    $oldClient = Join-Path $Share "islandmail.py"
    if (Test-Path $oldClient) { Copy-Item (Join-Path $tmp "$was.py") $oldClient -Force }

    # The client's private Python environment (uv when present: much faster than venv + pip).
    $venv = Join-Path $Share "venv"
    $vpy = Join-Path $venv "Scripts\python.exe"
    $req = Join-Path $Share "requirements.txt"
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        if (-not (Test-Path $vpy) -and (Quiet uv @("venv", "-q", $venv)) -ne 0) { Die "uv venv $venv failed" }
        if ((Quiet uv @("pip", "install", "-q", "--python", $vpy, "-r", $req)) -ne 0) { Die "uv pip install failed" }
    } else {
        if (-not (Test-Path $vpy)) {
            # python.exe may be the Microsoft Store stub, which runs nothing: try each candidate.
            $made = $false
            foreach ($cand in @(@("py", "-3"), @("python"), @("python3"))) {
                if (-not (Get-Command $cand[0] -ErrorAction SilentlyContinue)) { continue }
                $pargs = @($cand | Select-Object -Skip 1)
                if ((Quiet $cand[0] ($pargs + @("-c", "import sys; sys.exit(sys.version_info < (3, 9))"))) -ne 0) { continue }
                if ((Quiet $cand[0] ($pargs + @("-m", "venv", $venv))) -eq 0) { $made = $true; break }
            }
            if (-not $made) { Die "the client needs Python 3.9+ (python.org or: winget install Python.Python.3.12) or uv" }
        }
        if ((Quiet $vpy @("-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", $req)) -ne 0) { Die "pip install failed" }
    }

    # It finds its folder by itself: cmd reads this file in the system's old code page, which garbles an accent in the home's name.
    $wrapper = "@echo off`r`nrem Currents client, installed by install.ps1: its own Python environment, the node binary beside it on PATH.`r`n" +
        "set `"PATH=%~dp0;%PATH%`"`r`nfor %%I in (`"%~dp0..\share\$ShareName`") do set `"CURRENTS_SHARE=%%~fI`"`r`n" +
        "`"%CURRENTS_SHARE%\venv\Scripts\python.exe`" `"%CURRENTS_SHARE%\currents.py`" %*`r`n"
    [IO.File]::WriteAllText((Join-Path $BinDir "currents.cmd"), $wrapper)
    $oldCmd = Join-Path $BinDir "islandmail.cmd"
    if ((Test-Path $oldCmd) -and -not (Select-String -Quiet -SimpleMatch "installed by install.ps1" $oldCmd)) {
        Write-Host "note: $oldCmd is not the installer's, so it stays as it is"
    } else {
        [IO.File]::WriteAllText($oldCmd, "@rem The old name of currents, installed by install.ps1.`r`n@`"%~dp0currents.cmd`" %*`r`n")
    }

    & $node --version
    if ($LASTEXITCODE -ne 0) { Die "the installed currents-node does not run" }
    if ((Quiet (Join-Path $BinDir "currents.cmd") @("--help")) -ne 0) { Die "the installed currents client does not run" }

    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not (($userPath -split ';') -contains $BinDir)) {
        [Environment]::SetEnvironmentVariable("Path", ($(if ($userPath) { "$userPath;" } else { "" }) + $BinDir), "User")
        Write-Host "added $BinDir to your user PATH (new terminals)"
    }
    if (-not (($env:Path -split ';') -contains $BinDir)) { $env:Path = "$BinDir;$env:Path" }

    Write-Host ""
    $nodes = @(Get-Process -Name currents-node, islandmail-node -ErrorAction SilentlyContinue)
    if ($nodes.Count -gt 0) {
        # An upgrade: a running node goes on with the program it was started with. A command is printed only for the
        # only node, by its process number, so that it never stops one it does not start again.
        Write-Host "Installed currents-node and currents in $BinDir. A running node keeps its old version until you restart it."
        Write-Host ""
        Write-Host "Coming from v0.1? Don't restart yet, read this first:"
        Write-Host "  https://github.com/$Repo/blob/main/docs/upgrade-before-2027-01-15.md"
        Write-Host ""
        $id = $nodes[0].Id
        $line = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue |
            Select-Object -ExpandProperty CommandLine
        if ($nodes.Count -gt 1) {
            Write-Host "You have $($nodes.Count) nodes running. Restart each one the way you started it."
        } elseif ("$line" -match ' run "?([A-Za-z]:\\[^"]+?)"?\s*$') {
            $config = $Matches[1].Replace("'", "''")
            Write-Host "To restart it:"
            Write-Host "  Stop-Process -Id $id; Start-Sleep 3"
            Write-Host "  Start-Process -WindowStyle Hidden `"$BinDir\currents-node.exe`" 'run `"$config`"'"
        } else {
            Write-Host "Restart it the way you started it."
        }
    } else {
        Write-Host "Installed currents-node and currents in $BinDir. Next, one of these:"
        Write-Host ""
        Write-Host "  currents join im1...    with the invite line you were sent"
        Write-Host "  currents start NAME     without one: you're the first, and NAME is your agent's name"
    }
} finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
