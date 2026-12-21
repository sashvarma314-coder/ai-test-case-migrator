# =============================================================================
#  AI Test Case Migrator - Recovery tool
#
#    1  Back up    accounts, activity log, results, the app itself and
#                  (optional) the AI model + installers, so nothing needs internet later
#    2  Restore    bring everything back from a backup - also after a full deep clean
#    3  Repair     the app does not start / is stuck / "folder in use" / broken setup
#    4  Reset a forgotten password
#
#  Backups are saved in  C:\AI-Testcase-Migrator-Backups\<date_time>\
#  That folder also gets its own recovery.bat, so you can restore even when the
#  app folder is gone. The uninstaller never deletes backups unless you say so.
#
#  Safe by design: it never touches Windows, drivers, Windows Update, games or other
#  programs. It can only stop Python, Ollama and the app's own Edge window.
#  Cmdlets and built-in Windows tools only (robocopy), so it works under Smart App Control.
# =============================================================================
param([string]$ProjectDir = "", [string]$Mode = "")

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
$script:OnWindows = ($env:OS -eq "Windows_NT")
$BackupRoot = ($env:SystemDrive + "\AI-Testcase-Migrator-Backups")
$DefaultProject = ($env:SystemDrive + "\AI-Testcase-Migrator")
$ModelName = "qwen2.5:7b"
$ModelManifest = "manifests\registry.ollama.ai\library\qwen2.5\7b"

# ----------------------------------------------------------------------------- helpers
function Say([string]$t, [string]$c = "Gray") { Write-Host $t -ForegroundColor $c }
function Title([string]$t) { Say ""; Say ("=" * 70) "DarkCyan"; Say ("  " + $t) "Cyan"; Say ("=" * 70) "DarkCyan" }
function Ok([string]$t)   { Say ("  [OK]   " + $t) "Green" }
function Warn([string]$t) { Say ("  [!]    " + $t) "Yellow" }
function Bad([string]$t)  { Say ("  [X]    " + $t) "Red" }
function Info([string]$t) { Say ("         " + $t) "Gray" }
function Ask([string]$q) {
    while ($true) {
        $a = Read-Host ("  " + $q + " [Y/N]")
        if ($a -match '^(y|yes)$') { return $true }
        if ($a -match '^(n|no)$') { return $false }
    }
}
function Norm([string]$p) {
    if (-not $p) { return "" }
    $p = $p.Trim().Trim('"') -replace '/', '\'
    while ($p.Contains('\.\')) { $p = $p.Replace('\.\', '\') }
    if ($p.EndsWith('\.')) { $p = $p.Substring(0, $p.Length - 2) }
    while ($p.Length -gt 3 -and $p.EndsWith('\')) { $p = $p.Substring(0, $p.Length - 1) }
    return $p
}
function Size-Of([string]$path) {
    try {
        if (Test-Path -LiteralPath $path -PathType Leaf) { return (Get-Item -LiteralPath $path -Force).Length }
        $m = Get-ChildItem -LiteralPath $path -Recurse -Force -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum
        if ($m.Sum) { return [long]$m.Sum }
    } catch {}
    return 0
}
function Nice-Size([double]$b) {
    if ($b -ge 1GB) { return ("{0:N1} GB" -f ($b / 1GB)) }
    if ($b -ge 1MB) { return ("{0:N1} MB" -f ($b / 1MB)) }
    if ($b -ge 1KB) { return ("{0:N0} KB" -f ($b / 1KB)) }
    return ("{0} bytes" -f $b)
}
function Free-Space([string]$path) {
    try { $d = Get-PSDrive -Name ($path.Substring(0, 1)) -ErrorAction Stop; return [long]$d.Free } catch { return [long]0 }
}
function Copy-Tree([string]$src, [string]$dst, [string[]]$excludeDirs = @(), [string[]]$excludeFiles = @()) {
    # robocopy = built into Windows, copies big files safely and retries on busy files
    New-Item -ItemType Directory -Path $dst -Force | Out-Null
    $a = @($src, $dst, "/E", "/R:2", "/W:1", "/NFL", "/NDL", "/NJH", "/NJS", "/NP")
    if ($excludeDirs.Count -gt 0) { $a += "/XD"; $a += $excludeDirs }
    if ($excludeFiles.Count -gt 0) { $a += "/XF"; $a += $excludeFiles }
    & robocopy.exe @a | Out-Null
    return ($LASTEXITCODE -lt 8)
}
function Is-Project-Folder([string]$dir) {
    return (Test-Path -LiteralPath ($dir + "\launcher.pyw")) -and (Test-Path -LiteralPath ($dir + "\migrator\pipeline.py")) -and (Test-Path -LiteralPath ($dir + "\app.py"))
}
function Find-Project {
    if ($ProjectDir) { $p = Norm $ProjectDir; if (Is-Project-Folder $p) { return $p } }
    if (Is-Project-Folder $DefaultProject) { return $DefaultProject }
    return ""
}
function Stop-App([string]$proj, [bool]$ollama) {
    if (-not $script:OnWindows) { return }
    # ONLY these programs can be stopped - never Explorer, drivers or anything else
    $allowed = @("python.exe", "pythonw.exe", "py.exe", "pyw.exe", "ollama.exe", "ollama app.exe", "msedge.exe")
    $procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $allowed -contains ("" + $_.Name).ToLower() }
    foreach ($pr in $procs) {
        $cl = ("" + $pr.CommandLine).ToLower(); $kill = $false
        if ($pr.Name -ieq "msedge.exe") { if ($proj -and $cl.Contains(($proj + "\.app-window").ToLower())) { $kill = $true } }
        elseif ($pr.Name -like "ollama*") { $kill = $ollama }
        elseif ($proj -and ($cl.Contains($proj.ToLower()))) { $kill = $true }
        if ($kill -and $pr.ProcessId -ne $PID) { try { Stop-Process -Id $pr.ProcessId -Force -ErrorAction Stop; Ok ("Stopped " + $pr.Name) } catch {} }
    }
    Start-Sleep -Seconds 2
}
function Find-Python {
    # a real Python 3.10+ (not the Microsoft Store shortcut). Returns the python.exe path or "".
    $c = @()
    foreach ($v in @("313", "312", "311", "310")) {
        $c += ($env:LOCALAPPDATA + "\Programs\Python\Python" + $v + "\python.exe")
        $c += ($env:ProgramFiles + "\Python" + $v + "\python.exe")
    }
    foreach ($x in $c) { if (Test-Path -LiteralPath $x) { return $x } }
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        $out = & $py.Source -3 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $out -and ($out -notmatch 'WindowsApps')) { return ("" + $out).Trim() }
    }
    return ""
}
function Ollama-Exe {
    $p = $env:LOCALAPPDATA + "\Programs\Ollama\ollama.exe"
    if (Test-Path -LiteralPath $p) { return $p }
    $g = Get-Command ollama.exe -ErrorAction SilentlyContinue
    if ($g) { return $g.Source }
    return ""
}
function Model-Present { return (Test-Path -LiteralPath ($env:USERPROFILE + "\.ollama\models\" + $ModelManifest)) }
function Venv-OK([string]$proj) {
    $vp = $proj + "\.venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $vp)) { return $false }
    & $vp -c "import flask, docx, openpyxl, requests" 2>$null | Out-Null
    return ($LASTEXITCODE -eq 0)
}
function Build-Venv([string]$proj, [string]$wheels) {
    $py = Find-Python
    if (-not $py) { Bad "Python is not installed. Restore it from a backup (option 2) or install Python 3.13 from python.org."; return $false }
    Info ("Using " + $py)
    $venv = $proj + "\.venv"
    if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force -ErrorAction SilentlyContinue }
    & $py -m venv $venv
    $vp = $venv + "\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $vp)) { Bad "Could not create the Python environment."; return $false }
    $req = $proj + "\requirements.txt"
    if ($wheels -and (Test-Path -LiteralPath $wheels) -and (Get-ChildItem -LiteralPath $wheels -Filter *.whl -ErrorAction SilentlyContinue)) {
        Info "Installing packages from the backup (no internet needed)..."
        & $vp -m pip install --no-index --find-links $wheels -r $req
    }
    if (-not (Venv-OK $proj)) {
        Info "Installing packages from the internet..."
        & $vp -m pip install -r $req
    }
    if (Venv-OK $proj) { Ok "Python environment is ready"; return $true }
    Bad "Package install failed. Check the internet connection and try again."
    return $false
}
function List-Backups {
    if (-not (Test-Path -LiteralPath $BackupRoot)) { return @() }
    return @(Get-ChildItem -LiteralPath $BackupRoot -Directory -ErrorAction SilentlyContinue |
             Where-Object { Test-Path -LiteralPath ($_.FullName + "\manifest.txt") } | Sort-Object Name -Descending)
}
function Read-Manifest([string]$dir) {
    $m = @{}
    foreach ($line in (Get-Content -LiteralPath ($dir + "\manifest.txt") -ErrorAction SilentlyContinue)) {
        if ($line -match '^([A-Za-z]+)=(.*)$') { $m[$matches[1]] = $matches[2] }
    }
    return $m
}
function Install-Recovery-Kit {
    # a copy of this tool inside the backup folder, so restore works even without the app folder
    New-Item -ItemType Directory -Path $BackupRoot -Force | Out-Null
    if ($PSCommandPath) { Copy-Item -LiteralPath $PSCommandPath -Destination ($BackupRoot + "\recovery.ps1") -Force -ErrorAction SilentlyContinue }
    $bat = @(
        "@echo off",
        "title AI Test Case Migrator - Recovery",
        "copy /y ""%~dp0recovery.ps1"" ""%TEMP%\aitm-recovery.ps1"" >nul",
        "cd /d ""%TEMP%""",
        "start ""AI Test Case Migrator - Recovery"" /D ""%TEMP%"" powershell.exe -NoProfile -ExecutionPolicy Bypass -File ""%TEMP%\aitm-recovery.ps1""",
        "exit")
    $bat | Set-Content -LiteralPath ($BackupRoot + "\recovery.bat") -Encoding ASCII
    @("AI Test Case Migrator - recovery backups",
      "",
      "Each folder here is one backup (date_time).",
      "To restore: double-click recovery.bat in THIS folder, choose 2 (Restore).",
      "This works even if the app folder, Python or Ollama were removed.",
      "",
      "Safe to delete when you no longer need the backups.") | Set-Content -LiteralPath ($BackupRoot + "\README.txt") -Encoding ASCII
}

# ----------------------------------------------------------------------------- 1 BACKUP
function Do-Backup([bool]$quick) {
    Title "Back up"
    $proj = Find-Project
    if (-not $proj) { Bad ("The app folder was not found (" + $DefaultProject + "). Nothing to back up."); return "" }
    Info ("App folder: " + $proj)
    $stamp = Get-Date -Format "yyyy-MM-dd_HHmmss"
    $dir = $BackupRoot + "\" + $stamp
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
    $inc = @()

    # data: accounts, activity log, results, uploaded files
    New-Item -ItemType Directory -Path ($dir + "\data") -Force | Out-Null
    foreach ($f in @("users.txt", "activity_log.txt")) {
        if (Test-Path -LiteralPath ($proj + "\" + $f)) { Copy-Item -LiteralPath ($proj + "\" + $f) -Destination ($dir + "\data\" + $f) -Force; Ok ("Saved " + $f) }
    }
    foreach ($d in @("runs", "uploads")) {
        if (Test-Path -LiteralPath ($proj + "\" + $d)) {
            if (Copy-Tree ($proj + "\" + $d) ($dir + "\data\" + $d)) { Ok ("Saved " + $d + " folder  (" + (Nice-Size (Size-Of ($dir + "\data\" + $d))) + ")") } else { Warn ("Could not copy all of " + $d) }
        }
    }
    $inc += "data"

    # the app itself (as a zip, without the Python environment - that is rebuilt on restore)
    $stage = $env:TEMP + "\aitm-stage\AI-Testcase-Migrator"
    if (Test-Path -LiteralPath ($env:TEMP + "\aitm-stage")) { Remove-Item -LiteralPath ($env:TEMP + "\aitm-stage") -Recurse -Force -ErrorAction SilentlyContinue }
    [void](Copy-Tree $proj $stage @(".venv", ".app-window", "runs", "uploads", "__pycache__") @("users.txt", "activity_log.txt", "*.pyc", "users.tmp"))
    New-Item -ItemType Directory -Path ($dir + "\app") -Force | Out-Null
    try {
        Compress-Archive -Path $stage -DestinationPath ($dir + "\app\AI-Testcase-Migrator.zip") -Force -ErrorAction Stop
        Ok ("Saved the app  (" + (Nice-Size (Size-Of ($dir + "\app\AI-Testcase-Migrator.zip"))) + ")"); $inc += "app"
    } catch { Warn ("Could not zip the app: " + $_.Exception.Message) }
    Remove-Item -LiteralPath ($env:TEMP + "\aitm-stage") -Recurse -Force -ErrorAction SilentlyContinue

    if (-not $quick) {
        # Python packages, so the environment can be rebuilt without internet
        $vp = $proj + "\.venv\Scripts\python.exe"
        if ((Test-Path -LiteralPath $vp) -and (Ask "Save the Python packages too (about 15 MB, restore without internet)?")) {
            & $vp -m pip download -r ($proj + "\requirements.txt") -d ($dir + "\wheels") --only-binary=:all: 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { Ok "Saved Python packages"; $inc += "wheels" } else { Warn "Could not download the packages (no internet?). Skipped."; Remove-Item -LiteralPath ($dir + "\wheels") -Recurse -Force -ErrorAction SilentlyContinue }
        }
        # installers, so Python / Ollama can be reinstalled without internet
        $inst = @()
        foreach ($folder in @(($env:USERPROFILE + "\Downloads"), ($env:USERPROFILE + "\Desktop"))) {
            if (Test-Path -LiteralPath $folder) {
                Get-ChildItem -LiteralPath $folder -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^python-3\.13.*-amd64\.exe$' -or $_.Name -match '^OllamaSetup.*\.exe$' } | ForEach-Object { $inst += $_.FullName }
            }
        }
        $cache = $env:LOCALAPPDATA + "\Package Cache"      # Windows keeps the Python installer here
        if (-not ($inst | Where-Object { $_ -match 'python-3' }) -and (Test-Path -LiteralPath $cache)) {
            $hit = Get-ChildItem -LiteralPath $cache -Recurse -Depth 1 -Filter "python-3.13*-amd64.exe" -File -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($hit) { $inst += $hit.FullName }
        }
        if ($inst.Count -gt 0) {
            $sz = 0; foreach ($i in $inst) { $sz += (Size-Of $i) }
            Info "Installers found:"; foreach ($i in $inst) { Info ("  - " + $i) }
            if (Ask ("Save these installers too (" + (Nice-Size $sz) + ")?")) {
                New-Item -ItemType Directory -Path ($dir + "\installers") -Force | Out-Null
                foreach ($i in $inst) { Copy-Item -LiteralPath $i -Destination ($dir + "\installers\") -Force }
                Ok "Saved installers"; $inc += "installers"
            }
        } else { Info "No Python / Ollama installer found in Downloads. Restore will need internet for those." }
        # the AI model (~4.7 GB), so it does not have to be downloaded again
        $models = $env:USERPROFILE + "\.ollama\models"
        if (Model-Present) {
            $ms = Size-Of $models; $free = Free-Space $BackupRoot
            Info ("AI model size: " + (Nice-Size $ms) + "   free space on the disk: " + (Nice-Size $free))
            if ($free -gt ($ms + 2GB)) {
                if (Ask "Save the AI model too (no 5 GB download after restore)?") {
                    Info "Copying the AI model... (1-3 minutes)"
                    Stop-App "" $true
                    if (Copy-Tree $models ($dir + "\model\models")) { Ok "Saved the AI model"; $inc += "model" } else { Warn "Could not copy the AI model" }
                }
            } else { Warn "Not enough free disk space to save the AI model. Skipped." }
        }
    }

    $py = Find-Python; $pyv = ""; if ($py) { $pyv = ("" + (& $py --version 2>&1)).Trim() }
    $ov = ""; $oe = Ollama-Exe; if ($oe) { $ov = ("" + (& $oe --version 2>&1 | Select-Object -Last 1)).Trim() }
    $users = 0; if (Test-Path -LiteralPath ($proj + "\users.txt")) { $users = @(Get-Content -LiteralPath ($proj + "\users.txt") | Where-Object { $_ -and -not $_.StartsWith("#") }).Count }
    $runs = 0; if (Test-Path -LiteralPath ($proj + "\runs")) { $runs = @(Get-ChildItem -LiteralPath ($proj + "\runs") -Directory -ErrorAction SilentlyContinue).Count }
    @(("Created=" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss")),
      ("ProjectDir=" + $proj),
      ("Includes=" + ($inc -join ",")),
      ("Accounts=" + $users),
      ("Runs=" + $runs),
      ("Python=" + $pyv),
      ("Ollama=" + $ov),
      ("Model=" + $ModelName)) | Set-Content -LiteralPath ($dir + "\manifest.txt") -Encoding ASCII
    Install-Recovery-Kit
    Say ""
    Ok ("Backup complete: " + $dir + "  (" + (Nice-Size (Size-Of $dir)) + ")")
    Info ("Contains: " + ($inc -join ", ") + "  |  " + $users + " account(s), " + $runs + " run(s)")
    Info ("To restore later: open " + $BackupRoot + " and double-click recovery.bat")
    return $dir
}

# ----------------------------------------------------------------------------- 2 RESTORE
function Do-Restore {
    Title "Restore from a backup"
    $list = List-Backups
    if ($list.Count -eq 0) { Bad ("No backups found in " + $BackupRoot); return }
    for ($i = 0; $i -lt $list.Count; $i++) {
        $m = Read-Manifest $list[$i].FullName
        Info ("" + ($i + 1) + "  " + $m["Created"] + "   " + $m["Accounts"] + " account(s), " + $m["Runs"] + " run(s)   [" + $m["Includes"] + "]   " + (Nice-Size (Size-Of $list[$i].FullName)))
    }
    $n = Read-Host "  Type the number of the backup to restore (Enter = 1, the newest)"
    if (-not $n) { $n = "1" }
    if (-not ($n -match '^\d+$') -or [int]$n -lt 1 -or [int]$n -gt $list.Count) { Say "  Cancelled." "Yellow"; return }
    $b = $list[[int]$n - 1].FullName
    $m = Read-Manifest $b
    $proj = Find-Project
    if (-not $proj) { $proj = Norm $m["ProjectDir"]; if (-not $proj) { $proj = $DefaultProject } }
    Info ("Backup: " + $b); Info ("Restore into: " + $proj)
    if (-not (Ask "Start the restore?")) { Say "  Cancelled." "Yellow"; return }
    Stop-App $proj $false

    # Python
    Title "Python"
    if (Find-Python) { Ok ("Python is installed: " + (Find-Python)) }
    else {
        $pi = Get-ChildItem -LiteralPath ($b + "\installers") -Filter "python-3*.exe" -File -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($pi) {
            Info "Installing Python from the backup (a small window shows progress)..."
            Start-Process -FilePath $pi.FullName -ArgumentList "/passive InstallAllUsers=0 PrependPath=1 Include_launcher=1 InstallLauncherAllUsers=0 Include_test=0" -Wait
            if (Find-Python) { Ok "Python installed" } else { Bad "Python install did not finish." }
        } else { Warn "Python is not installed and this backup has no installer. Install Python 3.13 from python.org, then run Restore again." }
    }

    # Ollama
    Title "Ollama (AI engine)"
    if (Ollama-Exe) { Ok "Ollama is installed" }
    else {
        $oi = Get-ChildItem -LiteralPath ($b + "\installers") -Filter "OllamaSetup*.exe" -File -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($oi) {
            Info "Installing Ollama from the backup..."
            Start-Process -FilePath $oi.FullName -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -Wait
            for ($i = 0; $i -lt 30 -and -not (Ollama-Exe); $i++) { Start-Sleep -Seconds 2 }
            if (Ollama-Exe) { Ok "Ollama installed" } else { Bad "Ollama install did not finish." }
        } else { Warn "Ollama is not installed and this backup has no installer. Install it from ollama.com, then run Restore again." }
    }
    if ((Ollama-Exe) -and $script:OnWindows) { setx.exe OLLAMA_NUM_PARALLEL 4 2>$null | Out-Null }

    # AI model
    Title "AI model"
    if (Model-Present) { Ok ("AI model " + $ModelName + " is already there") }
    elseif (Test-Path -LiteralPath ($b + "\model\models")) {
        Info "Copying the AI model back... (1-3 minutes)"
        Stop-App "" $true
        if (Copy-Tree ($b + "\model\models") ($env:USERPROFILE + "\.ollama\models")) { Ok "AI model restored" } else { Bad "Could not copy the AI model back" }
    } else { Info "The model is not in this backup. When the app starts it shows a 'Download AI model' button (needs internet once)." }

    # the app
    Title "The app"
    $zip = $b + "\app\AI-Testcase-Migrator.zip"
    if (Is-Project-Folder $proj) { Ok ("App folder is there: " + $proj) }
    elseif (Test-Path -LiteralPath $zip) {
        $tmp = $env:TEMP + "\aitm-restore"
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
        Expand-Archive -LiteralPath $zip -DestinationPath $tmp -Force
        $inner = $tmp + "\AI-Testcase-Migrator"
        if (Is-Project-Folder $inner) {
            if (Copy-Tree $inner $proj) { Ok ("App restored to " + $proj) } else { Bad "Could not copy the app back" }
        } else { Bad "The app zip in the backup looks damaged." }
        Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
    } else { Bad "The app folder is missing and this backup has no copy of the app. Extract the app zip again, then run Restore." }

    # data
    if (Is-Project-Folder $proj) {
        Title "Accounts, activity log and results"
        $hasData = (Test-Path -LiteralPath ($proj + "\users.txt")) -or (Test-Path -LiteralPath ($proj + "\activity_log.txt"))
        $go = $true
        if ($hasData) {
            Warn "The app already has accounts / activity. The backup version will replace them."
            Info "(Your current data is saved first in a new backup, so nothing is lost.)"
            $go = Ask "Replace with the backup data?"
            if ($go) { Info "Saving the current data first..."; [void](Do-Backup $true) }
        }
        if ($go) {
            foreach ($f in @("users.txt", "activity_log.txt")) {
                if (Test-Path -LiteralPath ($b + "\data\" + $f)) { Copy-Item -LiteralPath ($b + "\data\" + $f) -Destination ($proj + "\" + $f) -Force; Ok ("Restored " + $f) }
            }
            foreach ($d in @("runs", "uploads")) {
                if (Test-Path -LiteralPath ($b + "\data\" + $d)) { if (Copy-Tree ($b + "\data\" + $d) ($proj + "\" + $d)) { Ok ("Restored " + $d) } }
            }
        }
        Title "Python environment"
        if (Venv-OK $proj) { Ok "Python environment is fine" } else { [void](Build-Venv $proj ($b + "\wheels")) }
    }
    Verify $proj
}

# ----------------------------------------------------------------------------- 3 REPAIR
function Do-Repair {
    Title "Repair"
    $proj = Find-Project
    if (-not $proj) { Bad ("The app folder was not found (" + $DefaultProject + "). Use 2 (Restore) or extract the app zip again."); return }
    Info ("App folder: " + $proj)
    Info "1/6  Stopping stuck app windows and background processes..."
    Stop-App $proj (Ask "Also restart the AI engine (Ollama)? Recommended if the AI is stuck")
    Info "2/6  Resetting the app window..."
    $aw = $proj + "\.app-window"
    if (Test-Path -LiteralPath $aw) { Remove-Item -LiteralPath $aw -Recurse -Force -ErrorAction SilentlyContinue; Ok "App window reset (it is rebuilt on the next start)" } else { Ok "Nothing to reset" }
    Get-ChildItem -LiteralPath $proj -Filter "*.tmp" -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
    Info "3/6  Checking the Python environment..."
    if (Venv-OK $proj) { Ok "Python environment is fine" }
    else { Warn "The Python environment is missing or broken."; if (Ask "Rebuild it now (needs internet unless a backup has the packages)?") { $w = ""; $l = List-Backups; foreach ($x in $l) { if (Test-Path -LiteralPath ($x.FullName + "\wheels")) { $w = $x.FullName + "\wheels"; break } }; [void](Build-Venv $proj $w) } }
    Info "4/6  Checking the AI engine..."
    if (Ollama-Exe) { Ok "Ollama is installed" } else { Bad "Ollama is not installed. Use 2 (Restore) or install it from ollama.com." }
    if (Model-Present) { Ok ("AI model " + $ModelName + " is there") } else { Warn "The AI model is missing. Start the app and click 'Download AI model', or restore a backup that has the model." }
    Info "5/6  Checking that the ports are free..."
    if ($script:OnWindows) {
        foreach ($port in @(8501, 8599)) {
            $c = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($c) { $pn = (Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue).ProcessName; Warn ("Port " + $port + " is used by '" + $pn + "'. Close that program or restart the laptop.") } else { Ok ("Port " + $port + " is free") }
        }
    }
    Info "6/6  Checking the accounts file..."
    $uf = $proj + "\users.txt"
    if (Test-Path -LiteralPath $uf) {
        $lines = @(Get-Content -LiteralPath $uf | Where-Object { $_ -and -not $_.StartsWith("#") })
        $bad = @($lines | Where-Object { ($_.Split('|')).Count -ne 6 })
        if ($bad.Count -eq 0) { Ok ("users.txt is fine (" + $lines.Count + " account(s))") }
        else {
            Warn ("" + $bad.Count + " damaged line(s) in users.txt. These accounts cannot sign in:")
            foreach ($x in $bad) { Info ("  " + $x.Substring(0, [Math]::Min(60, $x.Length))) }
            Info "Fix: restore a backup (2), or delete those lines in Notepad and create the account again."
        }
    } else { Ok "No accounts yet (users.txt is created when the first account is made)" }
    Verify $proj
}

# ----------------------------------------------------------------------------- 4 PASSWORD
function Do-Password {
    Title "Reset a forgotten password"
    $proj = Find-Project
    if (-not $proj) { Bad "The app folder was not found."; return }
    $vp = $proj + "\.venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $vp)) { Bad "The Python environment is missing. Run 3 (Repair) first."; return }
    Stop-App $proj $false
    Info "The app was closed so the accounts file can be changed safely."
    & $vp ($proj + "\tools\reset_password.py")
}

# ----------------------------------------------------------------------------- final check
function Verify([string]$proj) {
    Title "Final check"
    $all = $true
    if (Find-Python) { Ok "Python" } else { Bad "Python is not installed"; $all = $false }
    if (Ollama-Exe) { Ok "Ollama (AI engine)" } else { Bad "Ollama is not installed"; $all = $false }
    if (Model-Present) { Ok ("AI model " + $ModelName) } else { Warn "AI model not downloaded yet (the app can download it)" }
    if ($proj -and (Is-Project-Folder $proj)) { Ok ("App folder " + $proj) } else { Bad "App folder missing"; $all = $false }
    if ($proj -and (Venv-OK $proj)) { Ok "Python environment and packages" } else { Bad "Python environment not ready"; $all = $false }
    if ($proj -and (Test-Path -LiteralPath ($proj + "\users.txt"))) {
        $n = @(Get-Content -LiteralPath ($proj + "\users.txt") | Where-Object { $_ -and -not $_.StartsWith("#") }).Count
        Ok ("" + $n + " account(s)")
    }
    Say ""
    if ($all) { Say "  RESULT: READY - start the app with your 'AI Test Case Migrator' shortcut (or launcher.pyw)." "Green" }
    else { Say "  RESULT: not complete yet - see the [X] lines above." "Yellow" }
}

# ----------------------------------------------------------------------------- main
function Main {
    try { $Host.UI.RawUI.WindowTitle = "AI Test Case Migrator - Recovery" } catch {}
    if ($env:TEMP) { Set-Location -LiteralPath $env:TEMP }
    if ($Mode -eq "backup") { [void](Do-Backup $false); return }       # called by the uninstaller
    while ($true) {
        Title "AI Test Case Migrator - Recovery"
        Info "It never touches Windows, drivers, games or other programs."
        $n = @(List-Backups).Count
        Info ("Backups: " + $n + " in " + $BackupRoot)
        Say ""
        Info "1  Back up now        (accounts, activity log, results, app, optional AI model)"
        Info "2  Restore            (from a backup - also after a deep clean)"
        Info "3  Repair             (app does not start, stuck, 'folder in use', broken setup)"
        Info "4  Reset a forgotten password"
        Info "5  Close"
        $c = ""
        while ($c -notmatch '^[1-5]$') { $c = Read-Host "  Type 1, 2, 3, 4 or 5" }
        if ($c -eq "1") { [void](Do-Backup $false) }
        elseif ($c -eq "2") { Do-Restore }
        elseif ($c -eq "3") { Do-Repair }
        elseif ($c -eq "4") { Do-Password }
        else { return }
        Say ""; Read-Host "  Press Enter to go back to the menu" | Out-Null
    }
}

if ($env:AITM_NO_MAIN -ne "1") {
    Main
    if ($Mode -ne "backup") {
        try { if ($PSCommandPath -and $env:TEMP -and ($PSCommandPath -like ($env:TEMP + "\*"))) { Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue } } catch {}
    }
}
