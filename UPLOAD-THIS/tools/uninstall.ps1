# =============================================================================
#  AI Test Case Migrator - Deep clean uninstaller
#
#  Removes ONLY what this project added to the laptop:
#    1. The project folder, its shortcuts and other copies of it
#    2. Ollama (the AI engine) and the downloaded AI model (~5 GB)
#    3. Python (only the versions you confirm), its pip cache and PATH entries
#    4. Optional: the downloaded installers / zip files in Downloads
#
#  It NEVER touches: Windows system files, drivers (NVIDIA / Intel / audio ...),
#  Windows Update, other programs, games, browsers or your personal files.
#
#  Safety rules used everywhere in this script:
#    - every folder is checked before deleting (it must look exactly like the thing we expect)
#    - Windows, Program Files, your user folder, Desktop, Downloads ... can never be deleted
#    - programs are removed with their own official uninstaller
#    - only YOUR user PATH is edited, a backup is saved in the report
#    - nothing is deleted before you type DELETE
#
#  Written with cmdlets only, so it also works under Smart App Control.
#  Start it with uninstall.bat (double-click).
# =============================================================================
param([string]$ProjectDir = "")

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
$script:Log = @()
$script:OnWindows = ($env:OS -eq "Windows_NT")
$script:DryRun = ($env:AITM_DRY_RUN -eq "1")      # developer test only

# ----------------------------------------------------------------------------- output helpers
function Say([string]$text, [string]$color = "Gray") { Write-Host $text -ForegroundColor $color; $script:Log += $text }
function Title([string]$text) { Say ""; Say ("=" * 70) "DarkCyan"; Say ("  " + $text) "Cyan"; Say ("=" * 70) "DarkCyan" }
function Ok([string]$text)   { Say ("  [OK]   " + $text) "Green" }
function Warn([string]$text) { Say ("  [!]    " + $text) "Yellow" }
function Bad([string]$text)  { Say ("  [X]    " + $text) "Red" }
function Info([string]$text) { Say ("         " + $text) "Gray" }
function Ask([string]$question) {
    while ($true) {
        $a = Read-Host ("  " + $question + " [Y/N]")
        if ($a -match '^(y|yes)$') { $script:Log += ("  > " + $question + " YES"); return $true }
        if ($a -match '^(n|no)$')  { $script:Log += ("  > " + $question + " NO");  return $false }
    }
}

# ----------------------------------------------------------------------------- paths
function Norm([string]$p) {
    # full path, no trailing backslash, works in Constrained Language Mode
    if (-not $p) { return "" }
    $p = $p.Trim().Trim('"')
    if ($p -eq "") { return "" }
    $p = $p -replace '/', '\'
    while ($p.Contains('\.\')) { $p = $p.Replace('\.\', '\') }
    if ($p.EndsWith('\.')) { $p = $p.Substring(0, $p.Length - 2) }
    while ($p.Length -gt 3 -and $p.EndsWith('\')) { $p = $p.Substring(0, $p.Length - 1) }
    return $p
}
function Is-Under([string]$child, [string]$parent) {
    $c = Norm $child; $p = Norm $parent
    if (-not $c -or -not $p) { return $false }
    return ($c -ieq $p) -or $c.ToLower().StartsWith($p.ToLower() + '\')
}

$UserHome   = Norm $env:USERPROFILE
$LocalApp   = Norm $env:LOCALAPPDATA
$RoamingApp = Norm $env:APPDATA
$TempDir    = Norm $env:TEMP
function Shell-Folder([string]$name, [string]$fallback) {
    try {
        $v = (Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders" -Name $name -ErrorAction Stop).$name
        if ($v) { return (Norm $v) }
    } catch {}
    return (Norm $fallback)
}
$Desktop   = Shell-Folder "Desktop" ($UserHome + "\Desktop")
$Documents = Shell-Folder "Personal" ($UserHome + "\Documents")
$Downloads = Shell-Folder "{374DE290-123F-4565-9164-39C4925E467B}" ($UserHome + "\Downloads")
$StartMenu = Norm ($RoamingApp + "\Microsoft\Windows\Start Menu\Programs")
$Startup   = Norm ($StartMenu + "\Startup")
$PublicDesktop = Norm ($env:PUBLIC + "\Desktop")

# Folders that can NEVER be deleted, whatever happens
$NeverDelete = @(
    ($env:SystemDrive + "\"), $env:SystemRoot, $env:windir, $env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:ProgramW6432,
    $env:ProgramData, $env:PUBLIC, $UserHome, $LocalApp, $RoamingApp, $TempDir, $Desktop, $Documents, $Downloads,
    $StartMenu, $Startup, $PublicDesktop, ($LocalApp + "\Programs"), ($LocalApp + "\Programs\Python"),
    ($RoamingApp + "\Python"), ($UserHome + "\OneDrive"), ($LocalApp + "\Microsoft"), ($RoamingApp + "\Microsoft")
) | Where-Object { $_ } | ForEach-Object { Norm $_ }

function Is-Safe-To-Delete([string]$path) {
    $p = Norm $path
    if (-not $p) { return $false }
    if ($p.Length -lt 8) { return $false }                       # e.g. C:\ or C:\Users
    if ($p -match '^[A-Za-z]:\\?$') { return $false }            # a whole drive
    foreach ($n in $NeverDelete) { if ($p -ieq $n) { return $false } }
    if ($env:SystemRoot -and (Is-Under $p $env:SystemRoot)) { return $false }        # C:\Windows\...
    # never anything that belongs to drivers, GPU software, game launchers or Windows apps
    foreach ($sys in @("\System32\", "\SysWOW64\", "\WindowsApps\", "\NVIDIA", "\Intel\", "\AMD\", "\Steam", "\Epic Games", "\Riot Games", "\DriverStore")) {
        if ($p.ToLower().Contains($sys.ToLower())) { return $false }
    }
    return $true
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

function Remove-Safely([string]$path, [string]$what) {
    $p = Norm $path
    if (-not (Test-Path -LiteralPath $p)) { return $true }
    if (-not (Is-Safe-To-Delete $p)) { Bad ("Refused to delete a protected location: " + $p); return $false }
    $size = Size-Of $p
    for ($i = 1; $i -le 4; $i++) {
        try {
            Remove-Item -LiteralPath $p -Recurse -Force -ErrorAction Stop
        } catch {
            if ($script:OnWindows -and (Test-Path -LiteralPath $p -PathType Container)) { cmd.exe /c rd /s /q "`"$p`"" 2>$null | Out-Null }
        }
        if (-not (Test-Path -LiteralPath $p)) { Ok ("Deleted " + $what + "  (" + (Nice-Size $size) + ")"); Info $p; return $true }
        Start-Sleep -Seconds 2
    }
    Bad ("Could not delete " + $what + ": " + $p)
    Info "A program may still be using it. Restart the laptop and run the uninstaller again."
    return $false
}

# ----------------------------------------------------------------------------- what to look for
function Is-Project-Folder([string]$dir) {
    # must contain the project's own files - protects any other folder from being deleted by mistake
    return (Test-Path -LiteralPath ($dir + "\launcher.pyw")) -and (Test-Path -LiteralPath ($dir + "\migrator\pipeline.py")) -and
           (Test-Path -LiteralPath ($dir + "\app.py"))
}

function Find-Project-Folders {
    $found = @()
    if ($ProjectDir) { $pd = Norm $ProjectDir; if (Is-Project-Folder $pd) { $found += $pd } }
    $roots = @(($env:SystemDrive + "\"), $Desktop, $Downloads, $Documents, $UserHome) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }
    foreach ($r in $roots) {
        $level1 = Get-ChildItem -LiteralPath $r -Directory -Force -ErrorAction SilentlyContinue |
                  Where-Object { $_.Name -notmatch '^(Windows|Program Files.*|ProgramData|\$.*|System Volume Information|Recovery|PerfLogs|AppData|OneDrive.*)$' }
        foreach ($d in $level1) {
            if (Is-Project-Folder $d.FullName) { $found += (Norm $d.FullName) }
            elseif ($d.Name -match 'migrator|testcase|test-case|test_case') {
                Get-ChildItem -LiteralPath $d.FullName -Directory -Force -ErrorAction SilentlyContinue | ForEach-Object {
                    if (Is-Project-Folder $_.FullName) { $found += (Norm $_.FullName) }
                }
            }
        }
    }
    return @($found | Sort-Object -Unique)
}

function Find-Shortcuts([string[]]$projects) {
    $places = @($Desktop, $PublicDesktop, $StartMenu, $Startup,
                ($RoamingApp + "\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar")) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }
    $out = @()
    foreach ($pl in $places) {
        $depth = if ($pl -ieq $StartMenu) { 2 } else { 0 }
        $lnks = Get-ChildItem -LiteralPath $pl -Filter *.lnk -Recurse -Depth $depth -Force -ErrorAction SilentlyContinue
        foreach ($l in $lnks) {
            $hit = $false
            if ($l.Name -match 'AI Test ?Case Migrator|AI-Testcase-Migrator') { $hit = $true }
            if (-not $hit) {
                # a .lnk keeps its target path inside the file (ANSI and/or Unicode)
                foreach ($enc in @("Unicode", "UTF8")) {
                    if (Select-String -LiteralPath $l.FullName -Pattern 'launcher.pyw' -SimpleMatch -Encoding $enc -Quiet -ErrorAction SilentlyContinue) { $hit = $true }
                    foreach ($p in $projects) {
                        if (Select-String -LiteralPath $l.FullName -Pattern $p -SimpleMatch -Encoding $enc -Quiet -ErrorAction SilentlyContinue) { $hit = $true }
                    }
                }
            }
            if ($hit) { $out += $l.FullName }
        }
    }
    return @($out | Sort-Object -Unique)
}

function Uninstall-Entries([string]$namePattern) {
    $keys = @("HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall",
              "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall",
              "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")
    $out = @()
    foreach ($k in $keys) {
        if (-not (Test-Path $k)) { continue }
        Get-ChildItem $k -ErrorAction SilentlyContinue | ForEach-Object {
            $p = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
            if ($p -and $p.DisplayName -and ($p.DisplayName -match $namePattern)) {
                $out += [pscustomobject]@{ Name = $p.DisplayName; Version = $p.DisplayVersion; Key = $_.PSPath;
                    Uninstall = $p.UninstallString; Quiet = $p.QuietUninstallString; Location = $p.InstallLocation;
                    System = ($p.SystemComponent -eq 1); AllUsers = ($k -like "HKLM*"); Date = $p.InstallDate }
            }
        }
    }
    return $out
}

function Python-Installs {
    # one item per Python version (e.g. 3.13), from the python.org installer
    $list = @()
    foreach ($e in (Uninstall-Entries '^Python 3\.\d+\.\d+.*\((64|32)-bit\)$')) {
        if ($e.System) { continue }
        $tag = ($e.Version -replace '^(\d+)\.(\d+).*$', '$1.$2')
        $folder = ""
        foreach ($hive in @("HKCU", "HKLM")) {
            foreach ($sub in @("Software\Python\PythonCore\$tag\InstallPath", "Software\Python\PythonCore\$tag-32\InstallPath")) {
                try { $v = (Get-ItemProperty -Path ($hive + ":\" + $sub) -ErrorAction Stop).'(default)'; if ($v -and -not $folder) { $folder = Norm $v } } catch {}
            }
        }
        if (-not $folder) {
            $guess = $LocalApp + "\Programs\Python\Python" + ($tag -replace '\.', '')
            if (Test-Path -LiteralPath $guess) { $folder = $guess }
        }
        $list += [pscustomobject]@{ Tag = $tag; Entry = $e; Folder = $folder }
    }
    # python folders whose uninstall entry is gone (half-removed leftovers)
    $base = $LocalApp + "\Programs\Python"
    if (Test-Path -LiteralPath $base) {
        Get-ChildItem -LiteralPath $base -Directory -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^Python3\d+(-32)?$' } | ForEach-Object {
            $f = Norm $_.FullName
            if (-not ($list | Where-Object { $_.Folder -ieq $f })) {
                $t = ($_.Name -replace '^Python3(\d+).*$', '3.$1')
                $list += [pscustomobject]@{ Tag = $t; Entry = $null; Folder = $f }
            }
        }
    }
    return $list
}

function Ollama-Paths {
    return @{
        Program = Norm ($LocalApp + "\Programs\Ollama")
        AppData = Norm ($LocalApp + "\Ollama")
        Models  = Norm ($UserHome + "\.ollama")
        Links   = @(($Startup + "\Ollama.lnk"), ($StartMenu + "\Ollama.lnk")) | Where-Object { Test-Path -LiteralPath $_ }
    }
}

function Ollama-Temp-Folders {
    if (-not (Test-Path -LiteralPath $TempDir)) { return @() }
    return @(Get-ChildItem -LiteralPath $TempDir -Directory -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^ollama' } | ForEach-Object { $_.FullName })
}

function User-Path-Raw {
    # read the user PATH exactly as stored (keeps %VARIABLES% unexpanded)
    if (-not $script:OnWindows) { return @{ Value = $env:AITM_TEST_USERPATH; Kind = "ExpandString" } }
    $out = reg.exe query "HKCU\Environment" /v Path 2>$null
    foreach ($line in $out) {
        if ($line -match '^\s+Path\s+(REG_EXPAND_SZ|REG_SZ)\s+(.*)$') {
            $kind = "String"; if ($matches[1] -eq "REG_EXPAND_SZ") { $kind = "ExpandString" }
            return @{ Value = $matches[2]; Kind = $kind }
        }
    }
    return @{ Value = ""; Kind = "ExpandString" }
}
function Expand-Env([string]$s) {
    $out = $s
    for ($i = 0; $i -lt 10; $i++) {
        if (-not ($out -match '%([^%]+)%')) { break }
        $name = $matches[1]
        $v = (Get-Item -LiteralPath ("env:" + $name) -ErrorAction SilentlyContinue).Value
        if (-not $v) { break }
        $out = $out.Replace("%" + $name + "%", $v)
    }
    return $out
}
function Path-Entries-For([string[]]$dirs) {
    $raw = (User-Path-Raw).Value
    if (-not $raw) { return @() }
    $hits = @()
    foreach ($entry in $raw.Split(';')) {
        if (-not $entry) { continue }
        $e = Norm (Expand-Env $entry)
        foreach ($d in $dirs) { if ($d -and (Is-Under $e $d)) { $hits += $entry; break } }
    }
    return $hits
}

function Run-Uninstaller($entry, [string]$label) {
    $cmd = $entry.Quiet; if (-not $cmd) { $cmd = $entry.Uninstall }
    if (-not $cmd) { Warn ("No uninstaller registered for " + $label); return $false }
    $exe = ""; $argList = ""
    if ($cmd -match '(?i)msiexec') {
        if ($cmd -match '(\{[0-9A-Fa-f\-]{36}\})') { $exe = "msiexec.exe"; $argList = "/x " + $matches[1] + " /passive /norestart" }
    } elseif ($cmd.StartsWith('"')) {
        $end = $cmd.IndexOf('"', 1); $exe = $cmd.Substring(1, $end - 1); $argList = $cmd.Substring($end + 1).Trim()
    } elseif ($cmd -match '^(.+?\.exe)\s*(.*)$') {
        $exe = $matches[1]; $argList = $matches[2]
    }
    if (-not $exe) { Warn ("Could not read the uninstaller of " + $label); return $false }
    if ($exe -ne "msiexec.exe" -and -not (Test-Path -LiteralPath $exe)) { Warn ("The official uninstaller of " + $label + " is missing: " + $exe); return $false }
    if ($exe -match 'unins\d+\.exe$') { $argList = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" }                       # Ollama (Inno Setup)
    if ($exe -match 'python-3.*\.exe$' -and $argList -notmatch '/uninstall') { $argList = "/uninstall /passive" }      # Python bundle
    if ($exe -match 'python-3.*\.exe$') { $argList = ($argList -replace '/quiet', '/passive') }
    Info ("Running the official uninstaller of " + $label + " ...")
    if ($entry.AllUsers) { Info "Windows may ask for permission (it was installed for all users). Click Yes." }
    if ($script:DryRun) { Info ("(test) would run: " + $exe + " " + $argList); return $true }
    try { $p = Start-Process -FilePath $exe -ArgumentList $argList -Wait -PassThru -ErrorAction Stop; Info ("Uninstaller finished (code " + $p.ExitCode + ")") }
    catch { Warn ("The uninstaller did not run: " + $_.Exception.Message); return $false }
    for ($i = 0; $i -lt 90; $i++) {                         # some uninstallers continue in the background
        if (-not (Test-Path $entry.Key)) { return $true }
        Start-Sleep -Seconds 2
    }
    return (-not (Test-Path $entry.Key))
}

function Stop-Related([string[]]$projects, [string[]]$pythonDirs, [bool]$ollama) {
    if (-not $script:OnWindows) { return }
    # ONLY these programs can ever be stopped. Windows Explorer, the desktop, drivers and
    # everything else are never touched (stopping Explorer would make the screen go blank).
    $allowed = @("python.exe", "pythonw.exe", "py.exe", "pyw.exe", "ollama.exe", "ollama app.exe", "msedge.exe")
    $procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $allowed -contains ("" + $_.Name).ToLower() }
    foreach ($pr in $procs) {
        $kill = $false; $why = ""
        if ($pr.Name -ieq "msedge.exe") {          # only the app's own window (its profile is inside the project folder)
            $isApp = $false
            foreach ($p in $projects) { if (("" + $pr.CommandLine).ToLower().Contains(($p + "\.app-window").ToLower())) { $isApp = $true } }
            if (-not $isApp) { continue }
        }
        $cl = "" + $pr.CommandLine; $ep = "" + $pr.ExecutablePath
        if ($ollama -and ($pr.Name -ieq "ollama app.exe" -or $pr.Name -ieq "ollama.exe")) { $kill = $true; $why = "AI engine" }
        foreach ($p in $projects) {
            if ($cl -and $cl.ToLower().Contains($p.ToLower())) { $kill = $true; $why = "uses the project folder" }
            if ($ep -and (Is-Under $ep $p)) { $kill = $true; $why = "runs from the project folder" }
        }
        foreach ($d in $pythonDirs) { if ($ep -and (Is-Under $ep $d)) { $kill = $true; $why = "runs from Python being removed" } }
        if ($kill -and $pr.ProcessId -ne $PID) {
            try { Stop-Process -Id $pr.ProcessId -Force -ErrorAction Stop; Ok ("Stopped " + $pr.Name + " (" + $why + ")") } catch {}
        }
    }
    Start-Sleep -Seconds 2
}

function Port-Open([int]$port) {
    if (-not $script:OnWindows) { return $false }
    try { return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction Stop) } catch { return $false }
}

# ----------------------------------------------------------------------------- Windows traces (registry)
# Small records Windows keeps about programs that have run. We remove ONLY records whose
# name/target is inside a folder this uninstaller removed. Only YOUR user part of the
# registry (HKCU) is touched - never the system part, never anything else.
$TraceKeys = @(
    @("HKCU:\Software\Classes\Local Settings\Software\Microsoft\Windows\Shell\MuiCache", "Program name cache"),
    @("HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Compatibility Assistant\Store", "Program compatibility record"),
    @("HKCU:\Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers", "Program compatibility setting"))
$PyProgIds = @("Python.File", "Python.NoConFile", "Python.CompiledFile", "Python.ArchiveFile", "Python.NoConArchiveFile", "Python.Extension")

function Starts-With-Any([string]$text, [string[]]$dirs) {
    $x = $text.ToLower()
    foreach ($d in $dirs) { if ($d -and $x.StartsWith(((Norm $d) + "\").ToLower())) { return $true } }
    return $false
}
function Find-Traces([string[]]$dirs) {
    $out = @()
    if (-not $script:OnWindows -or -not $dirs -or $dirs.Count -eq 0) { return $out }
    foreach ($tk in $TraceKeys) {
        if (-not (Test-Path -LiteralPath $tk[0])) { continue }
        $names = (Get-Item -LiteralPath $tk[0] -ErrorAction SilentlyContinue).Property
        foreach ($n in $names) {
            if (Starts-With-Any $n $dirs) { $out += [pscustomobject]@{ Group = "Traces"; Name = $tk[1]; Path = $n; Key = $tk[0]; Value = $n; Size = 0 } }
        }
    }
    # file-type links (.py files) that point to a removed Python
    foreach ($pid2 in $PyProgIds) {
        $k = "HKCU:\Software\Classes\" + $pid2 + "\shell\open\command"
        if (Test-Path -LiteralPath $k) {
            $cmd = "" + (Get-ItemProperty -LiteralPath $k -ErrorAction SilentlyContinue).'(default)'
            $exe = $cmd.Trim(); if ($exe.StartsWith('"')) { $exe = $exe.Substring(1, $exe.IndexOf('"', 1) - 1) }
            if ($exe -and (Starts-With-Any $exe $dirs)) {
                $out += [pscustomobject]@{ Group = "Traces"; Name = "File type link " + $pid2; Path = "HKCU\Software\Classes\" + $pid2; Key = ("HKCU:\Software\Classes\" + $pid2); Value = ""; Size = 0 }
            }
        }
    }
    return $out
}
function Clean-Traces([string[]]$dirs) {
    $n = 0
    foreach ($tr in (Find-Traces $dirs)) {
        if ($tr.Value) { Remove-ItemProperty -LiteralPath $tr.Key -Name $tr.Value -ErrorAction SilentlyContinue }
        elseif ($tr.Key -like "HKCU:\Software\Classes\Python.*") { Remove-Item -LiteralPath $tr.Key -Recurse -Force -ErrorAction SilentlyContinue }
        $n++
    }
    if ($n -gt 0) { Ok ("Cleaned " + $n + " Windows record(s) that pointed to the removed folders") } else { Ok "No Windows records left behind" }
}
function Firewall-Rules([string[]]$dirs) {
    # report only - changing firewall rules needs administrator rights
    $out = @()
    if (-not $script:OnWindows) { return $out }
    try {
        Get-NetFirewallApplicationFilter -ErrorAction Stop | Where-Object { $_.Program -and (Starts-With-Any $_.Program $dirs) } | ForEach-Object {
            $r = $_ | Get-NetFirewallRule -ErrorAction SilentlyContinue
            if ($r) { $out += [pscustomobject]@{ Group = "Traces"; Name = "Firewall rule '" + $r.DisplayName + "' (remove in Windows Defender Firewall)"; Path = $_.Program; Size = 0 } }
        }
    } catch {}
    return $out
}

# ----------------------------------------------------------------------------- scan / verify
function Scan([bool]$withPython, [string[]]$pythonTags) {
    # returns a list of things that still exist. Name, Path, Size, Group
    $items = @()
    $projects = Find-Project-Folders
    foreach ($p in $projects) { $items += [pscustomobject]@{ Group = "Project"; Name = "Project folder"; Path = $p; Size = (Size-Of $p) } }
    foreach ($s in (Find-Shortcuts $projects)) { $items += [pscustomobject]@{ Group = "Project"; Name = "Shortcut"; Path = $s; Size = 0 } }

    $o = Ollama-Paths
    foreach ($e in (Uninstall-Entries '^Ollama')) { $items += [pscustomobject]@{ Group = "Ollama"; Name = "Ollama program (installed " + $e.Version + ")"; Path = $e.Key; Size = 0 } }
    if (Test-Path -LiteralPath $o.Program) { $items += [pscustomobject]@{ Group = "Ollama"; Name = "Ollama program folder"; Path = $o.Program; Size = (Size-Of $o.Program) } }
    if (Test-Path -LiteralPath $o.Models)  { $items += [pscustomobject]@{ Group = "Ollama"; Name = "AI models (qwen2.5)"; Path = $o.Models; Size = (Size-Of $o.Models) } }
    if (Test-Path -LiteralPath $o.AppData) { $items += [pscustomobject]@{ Group = "Ollama"; Name = "Ollama logs and settings"; Path = $o.AppData; Size = (Size-Of $o.AppData) } }
    foreach ($l in $o.Links) { $items += [pscustomobject]@{ Group = "Ollama"; Name = "Ollama shortcut"; Path = $l; Size = 0 } }
    foreach ($t in (Ollama-Temp-Folders)) { $items += [pscustomobject]@{ Group = "Ollama"; Name = "Ollama temp files"; Path = $t; Size = (Size-Of $t) } }
    foreach ($pe in (Path-Entries-For @($o.Program))) { $items += [pscustomobject]@{ Group = "Ollama"; Name = "PATH entry"; Path = $pe; Size = 0 } }
    if ($script:OnWindows) {
        Get-ChildItem env: | Where-Object { $_.Name -like "OLLAMA_*" } | ForEach-Object {
            $uv = $null; try { $uv = (Get-ItemProperty -Path "HKCU:\Environment" -Name $_.Name -ErrorAction Stop).($_.Name) } catch {}
            if ($uv) { $items += [pscustomobject]@{ Group = "Ollama"; Name = "Setting " + $_.Name; Path = "HKCU\Environment\" + $_.Name; Size = 0 } }
        }
        try {
            $run = Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -ErrorAction Stop
            $run.PSObject.Properties | Where-Object { $_.Name -notmatch '^PS' -and ("" + $_.Value) -match '(?i)ollama' } | ForEach-Object {
                $items += [pscustomobject]@{ Group = "Ollama"; Name = "Starts with Windows: " + $_.Name; Path = "HKCU\...\Run\" + $_.Name; Size = 0 } }
        } catch {}
        if (Get-Process -Name "ollama", "ollama app" -ErrorAction SilentlyContinue) { $items += [pscustomobject]@{ Group = "Ollama"; Name = "Ollama is running"; Path = "process"; Size = 0 } }
        if (Port-Open 11434) { $items += [pscustomobject]@{ Group = "Ollama"; Name = "Something listens on the Ollama port 11434"; Path = "port 11434"; Size = 0 } }
    }

    if ($withPython) {
        foreach ($py in (Python-Installs)) {
            if (-not ($pythonTags -contains $py.Tag)) { continue }
            if ($py.Entry) { $items += [pscustomobject]@{ Group = "Python"; Name = $py.Entry.Name; Path = $py.Entry.Key; Size = 0 } }
            if ($py.Folder -and (Test-Path -LiteralPath $py.Folder)) { $items += [pscustomobject]@{ Group = "Python"; Name = "Python " + $py.Tag + " folder"; Path = $py.Folder; Size = (Size-Of $py.Folder) } }
        }
        foreach ($t in $pythonTags) {
            $nn = ($t -replace '\.', '')
            $leftDirs = @(($LocalApp + "\Programs\Python\Python" + $nn), ($RoamingApp + "\Python\Python" + $nn), ($StartMenu + "\Python " + $t))
            foreach ($d in $leftDirs) { if (Test-Path -LiteralPath $d) { $items += [pscustomobject]@{ Group = "Python"; Name = "Python " + $t + " leftover"; Path = $d; Size = (Size-Of $d) } } }
            foreach ($pe in (Path-Entries-For @(($LocalApp + "\Programs\Python\Python" + $nn)))) { $items += [pscustomobject]@{ Group = "Python"; Name = "PATH entry"; Path = $pe; Size = 0 } }
            if ($script:OnWindows -and (Test-Path ("HKCU:\Software\Python\PythonCore\" + $t))) { $items += [pscustomobject]@{ Group = "Python"; Name = "Python " + $t + " registry info"; Path = "HKCU\Software\Python\PythonCore\" + $t; Size = 0 } }
        }
        $pip = $LocalApp + "\pip"
        if (Test-Path -LiteralPath $pip) { $items += [pscustomobject]@{ Group = "Python"; Name = "pip download cache"; Path = $pip; Size = (Size-Of $pip) } }
    }
    return $items
}

function Show-Items($items) {
    if (-not $items -or $items.Count -eq 0) { Ok "Nothing found."; return }
    foreach ($g in @("Project", "Ollama", "Python", "Traces", "Downloads")) {
        $gi = @($items | Where-Object { $_.Group -eq $g })
        if ($gi.Count -eq 0) { continue }
        Say ("  " + $g) "White"
        foreach ($i in $gi) {
            $sz = ""; if ($i.Size -gt 0) { $sz = "  (" + (Nice-Size $i.Size) + ")" }
            Say ("    - " + $i.Name + $sz) "Yellow"
            Info ("  " + $i.Path)
        }
    }
    $total = ($items | Measure-Object -Property Size -Sum).Sum
    if ($total) { Say ("  Disk space used: " + (Nice-Size $total)) "White" }
}

function Save-Report([string]$pathBackup) {
    $f = $Desktop + "\AI-Testcase-Migrator removal report.txt"
    try {
        $hdr = @("AI Test Case Migrator - removal report", ("Date: " + (Get-Date -Format "yyyy-MM-dd HH:mm:ss")), ("Computer: " + $env:COMPUTERNAME), "")
        if ($pathBackup) { $hdr += @("Backup of your user PATH before the change (to restore if ever needed):", $pathBackup, "") }
        ($hdr + $script:Log) | Set-Content -LiteralPath $f -Encoding UTF8
        return $f
    } catch { return "" }
}

# ----------------------------------------------------------------------------- main
function Main {
    try { $Host.UI.RawUI.WindowTitle = "AI Test Case Migrator - Deep clean" } catch {}
    Set-Location -LiteralPath $TempDir              # never keep the project folder busy
    Title "AI Test Case Migrator - Deep clean uninstaller"
    Say "  This removes ONLY what this project added:" "White"
    Info "the project folder, Ollama + the AI model, and Python (you choose which version)."
    Say "  It does NOT touch:" "White"
    Info "Windows, drivers (NVIDIA / Intel / audio / display), Windows Update, games,"
    Info "browsers, other programs or your personal files."
    Info "Nothing is deleted until you type DELETE."

    Title "Step 1 - Checking what is on this laptop"
    $pys = @(Python-Installs)
    $items = Scan $true @($pys | ForEach-Object { $_.Tag })
    Show-Items $items
    if ($pys.Count -gt 0) {
        Say ""; Say "  Python versions found:" "White"
        foreach ($p in $pys) { $n = "Python " + $p.Tag; if ($p.Entry) { $n = $p.Entry.Name }; Info ("- " + $n + "   " + $p.Folder) }
    }
    $store = $null
    if ($script:OnWindows) { $store = Get-AppxPackage -Name "PythonSoftwareFoundation.Python*" -ErrorAction SilentlyContinue }
    if ($store) { Info "- Microsoft Store Python is also installed. It was not installed by this project and is NOT touched." }

    Say ""
    Say "  What do you want to do?" "White"
    Info "1  Check only - show leftovers, change nothing"
    Info "2  FULL deep clean - project + Ollama + AI model + Python"
    Info "3  Remove the project only - keep Ollama and Python"
    Info "4  Cancel"
    $choice = ""
    while ($choice -notmatch '^[1-4]$') { $choice = Read-Host "  Type 1, 2, 3 or 4" }
    $script:Log += ("  > choice " + $choice)
    if ($choice -eq "4") { Say "  Cancelled. Nothing was changed." "Green"; return }
    if ($choice -eq "1") {
        if ($items.Count -eq 0) { Ok "No leftovers. This laptop is clean." } else { Warn ("" + $items.Count + " item(s) found (listed above). Nothing was changed.") }
        $r = Save-Report ""; if ($r) { Info ("Report saved: " + $r) }
        return
    }
    $full = ($choice -eq "2")

    # --- choose Python versions
    $pyRemove = @()
    if ($full -and $pys.Count -gt 0) {
        Title "Step 2 - Choose which Python to remove"
        Info "This project installed Python 3.13. If another program or game on this laptop"
        Info "uses Python, answer N for that version."
        foreach ($p in $pys) {
            $n = "Python " + $p.Tag; if ($p.Entry) { $n = $p.Entry.Name }
            if (Ask ("Remove " + $n + "?")) { $pyRemove += $p }
        }
    }
    $pyTags = @($pyRemove | ForEach-Object { $_.Tag })
    $pyDirs = @($pyRemove | Where-Object { $_.Folder } | ForEach-Object { $_.Folder })
    $removeLauncher = $false
    $launcher = @(Uninstall-Entries '^Python Launcher$')
    if ($full -and $launcher.Count -gt 0 -and $pyRemove.Count -gt 0 -and $pyRemove.Count -eq $pys.Count) {
        $removeLauncher = Ask "Also remove the 'Python Launcher' (py command)? No Python will be left"
    }

    # --- downloaded files
    $dl = @()
    if ($full) {
        foreach ($folder in @($Downloads, $Desktop)) {
            if (-not (Test-Path -LiteralPath $folder)) { continue }
            Get-ChildItem -LiteralPath $folder -File -Force -ErrorAction SilentlyContinue | Where-Object {
                $_.Name -match '^AI-Testcase-Migrator.*\.zip$' -or $_.Name -match '^OllamaSetup.*\.exe$' -or
                ($pyTags.Count -gt 0 -and $_.Name -match '^python-3\.\d+.*-amd64\.exe$')
            } | ForEach-Object { $dl += $_.FullName }
        }
    } else {
        foreach ($folder in @($Downloads, $Desktop)) {
            if (Test-Path -LiteralPath $folder) { Get-ChildItem -LiteralPath $folder -File -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^AI-Testcase-Migrator.*\.zip$' } | ForEach-Object { $dl += $_.FullName } }
        }
    }
    $removeDl = $false
    if ($dl.Count -gt 0) {
        Say ""; Say "  Downloaded files found:" "White"
        foreach ($d in $dl) { Info ("- " + $d + "  (" + (Nice-Size (Size-Of $d)) + ")") }
        $removeDl = Ask "Delete these downloaded files too?"
    }

    # --- project copies
    $projects = @(Find-Project-Folders)
    if ($projects.Count -gt 1) {
        Say ""; Say ("  " + $projects.Count + " copies of the project were found:") "White"
        $chosen = @()
        foreach ($p in $projects) { if (Ask ("Delete " + $p + "?")) { $chosen += $p } }
        $projects = $chosen
    }

    # --- recovery backup (lets you undo this later with recovery.bat)
    $BackupRoot = $env:SystemDrive + "\AI-Testcase-Migrator-Backups"
    $madeBackup = $false
    $rec = ""; $recProj = ""
    foreach ($p in $projects) { if (Test-Path -LiteralPath ($p + "\tools\recovery.ps1")) { $rec = $p + "\tools\recovery.ps1"; $recProj = $p; break } }
    if ($rec) {
        Say ""
        Say "  Recovery backup" "White"
        Info "A backup lets you bring everything back later (accounts, results, the app,"
        Info "and optionally the AI model and installers) with recovery.bat."
        if (Ask "Make a recovery backup first? (recommended)") {
            & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $rec -Mode backup -ProjectDir $recProj
            $madeBackup = $true
            $script:Log += ("  > recovery backup made in " + $BackupRoot)
        }
    }
    $removeBackups = $false
    if ($full -and -not $madeBackup -and (Test-Path -LiteralPath ($BackupRoot + "\recovery.ps1"))) {
        Say ""
        Info ("Old recovery backups found: " + $BackupRoot + "  (" + (Nice-Size (Size-Of $BackupRoot)) + ")")
        $removeBackups = Ask "Delete the recovery backups too? (N = keep them so you can restore later)"
    }

    # --- final confirmation
    Title "Step 3 - Confirm"
    Say "  Will be removed:" "White"
    Info "- Project folder(s), shortcuts, settings, accounts (users.txt) and results"
    if ($full) {
        Info "- Ollama program, AI model (~5 GB), Ollama logs, startup shortcut"
        foreach ($p in $pyRemove) { $n = "Python " + $p.Tag; if ($p.Entry) { $n = $p.Entry.Name }; Info ("- " + $n + " and its leftovers") }
        if ($pyRemove.Count -gt 0) { Info "- pip download cache" }
        if ($removeLauncher) { Info "- Python Launcher" }
    }
    if ($removeDl) { Info "- The downloaded files listed above" }
    if ($removeBackups) { Info ("- Recovery backups in " + $BackupRoot) }
    elseif (Test-Path -LiteralPath $BackupRoot) { Info ("  (kept: recovery backups in " + $BackupRoot + ")") }
    Say ""
    Say "  Tip: copy anything you want to keep (e.g. the runs folder) before you continue." "Yellow"
    $c = Read-Host "  Type DELETE (capital letters) to start, or anything else to cancel"
    if ($c -cne "DELETE") { Say "  Cancelled. Nothing was changed." "Green"; return }
    $script:Log += "  > confirmed DELETE"

    $pathBackup = (User-Path-Raw).Value

    Title "Step 4 - Stopping the app and the AI engine"
    Stop-Related $projects $pyDirs $full
    Ok "Done"

    Title "Step 5 - Removing the project"
    if ($projects.Count -gt 0) { foreach ($s in (Find-Shortcuts $projects)) { [void](Remove-Safely $s "shortcut") } }
    foreach ($p in $projects) {
        if (Is-Project-Folder $p) { [void](Remove-Safely $p "project folder") } else { Warn ("Skipped (not the project): " + $p) }
    }

    if ($full) {
        Title "Step 6 - Removing Ollama and the AI model"
        foreach ($e in (Uninstall-Entries '^Ollama')) { if (Run-Uninstaller $e "Ollama") { Ok "Ollama uninstalled" } }
        Stop-Related @() @() $true
        $o = Ollama-Paths
        [void](Remove-Safely $o.Program "Ollama program folder")
        [void](Remove-Safely $o.Models "AI model folder (.ollama)")
        [void](Remove-Safely $o.AppData "Ollama logs and settings")
        foreach ($l in @(($Startup + "\Ollama.lnk"), ($StartMenu + "\Ollama.lnk"))) { [void](Remove-Safely $l "Ollama shortcut") }
        foreach ($t in (Ollama-Temp-Folders)) { [void](Remove-Safely $t "Ollama temp files") }
        foreach ($e in (Uninstall-Entries '^Ollama')) {           # entry left behind although the program is gone
            if (-not (Test-Path -LiteralPath $o.Program) -and $e.Key -like "*HKEY_CURRENT_USER*") { Remove-Item -Path $e.Key -Recurse -Force -ErrorAction SilentlyContinue; Ok "Removed old Ollama entry from Apps list" }
        }
        if ($script:OnWindows) {
            Get-ChildItem env: | Where-Object { $_.Name -like "OLLAMA_*" } | ForEach-Object {
                try { Remove-ItemProperty -Path "HKCU:\Environment" -Name $_.Name -ErrorAction Stop; Ok ("Removed setting " + $_.Name) } catch {} }
            try {
                $run = Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -ErrorAction Stop
                $run.PSObject.Properties | Where-Object { $_.Name -notmatch '^PS' -and ("" + $_.Value) -match '(?i)ollama' } | ForEach-Object {
                    Remove-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name $_.Name -ErrorAction SilentlyContinue; Ok ("Removed Ollama from Windows startup") }
            } catch {}
        }

        if ($pyRemove.Count -gt 0) {
            Title "Step 7 - Removing Python"
            Stop-Related @() $pyDirs $false
            foreach ($p in $pyRemove) {
                $n = "Python " + $p.Tag
                if ($p.Entry) {
                    $n = $p.Entry.Name
                    $okU = Run-Uninstaller $p.Entry $n
                    if (-not $okU) {
                        # fall back to the parts of the installation (each has its own official uninstaller)
                        $parts = @(Uninstall-Entries ('^Python ' + ($p.Entry.Version -replace '\.', '\.') + ' ') | Where-Object { $_.System })
                        foreach ($part in $parts) { [void](Run-Uninstaller $part $part.Name) }
                    }
                    if (-not (Test-Path $p.Entry.Key)) { Ok ($n + " uninstalled") } else { Warn ($n + " is still listed in Apps") }
                }
                $nn = ($p.Tag -replace '\.', '')
                foreach ($d in @($p.Folder, ($LocalApp + "\Programs\Python\Python" + $nn), ($RoamingApp + "\Python\Python" + $nn), ($StartMenu + "\Python " + $p.Tag))) {
                    if ($d -and (Test-Path -LiteralPath $d)) {
                        $looksRight = ($d -match '\\Python3\d+(-32)?$') -or ($d -match '\\Start Menu\\Programs\\Python 3\.\d+$')
                        if ($looksRight) { [void](Remove-Safely $d ("Python " + $p.Tag + " leftover")) } else { Warn ("Skipped unexpected folder: " + $d) }
                    }
                }
                if ($script:OnWindows -and (Test-Path ("HKCU:\Software\Python\PythonCore\" + $p.Tag))) {
                    Remove-Item -Path ("HKCU:\Software\Python\PythonCore\" + $p.Tag) -Recurse -Force -ErrorAction SilentlyContinue; Ok ("Removed Python " + $p.Tag + " registry info") }
            }
            if ($removeLauncher) { foreach ($l in (Uninstall-Entries '^Python Launcher$')) { if (Run-Uninstaller $l "Python Launcher") { Ok "Python Launcher uninstalled" } } }
            [void](Remove-Safely ($LocalApp + "\pip") "pip download cache")
            foreach ($empty in @(($LocalApp + "\Programs\Python"), ($RoamingApp + "\Python"))) {
                if ((Test-Path -LiteralPath $empty) -and -not (Get-ChildItem -LiteralPath $empty -Force -ErrorAction SilentlyContinue)) {
                    Remove-Item -LiteralPath $empty -Force -ErrorAction SilentlyContinue; Ok ("Removed empty folder " + $empty) }
            }
        }

        # --- user PATH: remove only entries that point to what was removed
        $dirsGone = @($o.Program) + @($pyRemove | ForEach-Object { $LocalApp + "\Programs\Python\Python" + ($_.Tag -replace '\.', '') }) + $pyDirs
        $pathNow = User-Path-Raw
        if ($pathNow.Value) {
            $keep = @(); $removed = @()
            foreach ($e in $pathNow.Value.Split(';')) {
                if (-not $e) { continue }
                $x = Norm (Expand-Env $e)
                if (($dirsGone | Where-Object { $_ -and (Is-Under $x $_) }).Count -gt 0) { $removed += $e } else { $keep += $e }
            }
            if ($removed.Count -gt 0) {
                $newPath = ($keep -join ';')
                if ($script:OnWindows) {
                    if ($newPath) { Set-ItemProperty -Path "HKCU:\Environment" -Name "Path" -Value $newPath -Type $pathNow.Kind }
                    else { Remove-ItemProperty -Path "HKCU:\Environment" -Name "Path" -ErrorAction SilentlyContinue }
                    setx.exe AITM_REFRESH 1 2>$null | Out-Null                         # tells Windows the settings changed
                    Remove-ItemProperty -Path "HKCU:\Environment" -Name "AITM_REFRESH" -ErrorAction SilentlyContinue
                } else { $env:AITM_TEST_USERPATH = $newPath }
                foreach ($r in $removed) { Ok ("Removed from your PATH: " + $r) }
                Info "A backup of the old PATH is in the report on your Desktop."
            }
        }
    }

    # --- Windows traces that point to the removed folders
    Title "Cleaning Windows traces"
    $script:GoneDirs = @($projects)
    if ($full) {
        $script:GoneDirs += @($o.Program, $o.Models, $o.AppData)
        $script:GoneDirs += @($pyRemove | ForEach-Object { $LocalApp + "\Programs\Python\Python" + ($_.Tag -replace '\.', '') })
        $script:GoneDirs += $pyDirs
    }
    $script:GoneDirs = @($script:GoneDirs | Where-Object { $_ -and -not (Test-Path -LiteralPath $_) })
    Clean-Traces $script:GoneDirs
    foreach ($fw in (Firewall-Rules $script:GoneDirs)) { Warn $fw.Name; Info ("  program: " + $fw.Path) }

    if ($removeDl) {
        Title "Removing downloaded files"
        foreach ($d in $dl) { [void](Remove-Safely $d "downloaded file") }
    }

    if ($removeBackups -and (Test-Path -LiteralPath ($BackupRoot + "\recovery.ps1"))) {
        Title "Removing recovery backups"
        [void](Remove-Safely $BackupRoot "recovery backups")
    }

    # --- verification
    Title "Final check - looking for leftovers"
    Start-Sleep -Seconds 2
    $left = @(Scan ($full -and $pyTags.Count -gt 0) $pyTags)
    if (-not $full) { $left = @($left | Where-Object { $_.Group -eq "Project" }) }
    # copies of the project you chose to keep are not leftovers
    $left = @($left | Where-Object { $_.Group -ne "Project" -or $_.Name -ne "Project folder" -or ($projects -contains $_.Path) })
    $leftDl = @($dl | Where-Object { $removeDl -and (Test-Path -LiteralPath $_) })
    $left += @(Find-Traces $script:GoneDirs)
    $checks = @(
        @("Project folder and shortcuts", "Project"),
        @("Ollama program, AI model, logs, startup", "Ollama"),
        @("Python and its leftovers", "Python"),
        @("Windows traces in the registry", "Traces"))
    foreach ($ch in $checks) {
        if (-not $full -and $ch[1] -ne "Project" -and $ch[1] -ne "Traces") { continue }
        if ($ch[1] -eq "Python" -and $pyRemove.Count -eq 0) { Info ("-      " + $ch[0] + ": kept (you chose to keep Python)"); continue }
        $n = @($left | Where-Object { $_.Group -eq $ch[1] }).Count
        if ($n -eq 0) { Ok ($ch[0] + ": nothing left") } else { Bad ($ch[0] + ": " + $n + " item(s) left") }
    }
    if ($removeDl) { if ($leftDl.Count -eq 0) { Ok "Downloaded files: nothing left" } else { Bad ("Downloaded files: " + $leftDl.Count + " left") } }
    if ($left.Count -gt 0) { Say ""; Show-Items $left }
    Say ""
    if ($left.Count -eq 0 -and $leftDl.Count -eq 0) {
        Say "  RESULT: CLEAN - nothing from this project is left on the laptop." "Green"
        Info "Windows, drivers and your other programs were not touched."
        if (Test-Path -LiteralPath $BackupRoot) {
            Info ("Kept on purpose: your recovery backups in " + $BackupRoot)
            Info "To bring everything back: open that folder and double-click recovery.bat."
        }
    } else {
        Say "  RESULT: a few items are still there (listed above)." "Yellow"
        Info "Usually a file was still in use. Restart the laptop, then run uninstall again"
        Info "(save uninstall.bat + uninstall.ps1 from the zip first) and choose 1 or 2."
    }
    $rep = Save-Report $pathBackup
    if ($rep) { Info ("Report saved on your Desktop: " + $rep) }
}

if ($env:AITM_NO_MAIN -ne "1") {
    Main
    Say ""
    Read-Host "  Press Enter to close this window" | Out-Null
    try { if ($PSCommandPath -and ($PSCommandPath -like ($TempDir + "\*"))) { Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue } } catch {}
}
