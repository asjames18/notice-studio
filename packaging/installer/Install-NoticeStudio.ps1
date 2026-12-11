<#
  Notice Studio installer (no admin needed). Run it with Install-NoticeStudio.cmd (double-click).
  Installs to %LOCALAPPDATA%\NoticeStudio:
    runtime\  a private copy of Python (bundled in this download: nothing else to install, no internet needed)
    app\      the code (updates replace only this)
    data\     your drafts, templates, settings and exports (never touched by updates or a reinstall)
  Running it again is safe: it upgrades or repairs the app and keeps your data.

  Test / sandbox example (touches nothing real):
    Install-NoticeStudio.cmd -InstallRoot "%TEMP%\NSTest" -ShortcutName "Notice Studio TEST" -DesktopDir "%TEMP%\NSTest\desk"
      -StartMenuDir "%TEMP%\NSTest\start" -NoHotkey -NoLaunch -Quiet
#>
param(
  [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA "NoticeStudio"),
  [string]$ShortcutName = "Notice Studio",
  [string]$DesktopDir = [Environment]::GetFolderPath("Desktop"),
  [string]$StartMenuDir = (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"),
  [string]$Hotkey = "Ctrl+Alt+B",
  [switch]$NoHotkey,
  [switch]$NoLaunch,
  [switch]$Quiet
)
$ErrorActionPreference = "Stop"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $Here "SetupCommon.ps1")
$PkgRoot = Split-Path -Parent $Here
$Src = Join-Path $PkgRoot "app"
$InstallRoot = [IO.Path]::GetFullPath($InstallRoot)
$AppDir = Join-Path $InstallRoot "app"
$DataDir = Join-Path $InstallRoot "data"
$RtDir = Join-Path $InstallRoot "runtime"
$T0 = Get-Date
# The bundled Python (official python.org "embeddable package"). The download is checked against this pinned SHA-256 before it is unpacked.
$Embed = @{ Version = "3.13.17"; File = "python-3.13.17-embed-amd64.zip"; Sha256 = "9E35319BFFEDAB8B36AD44D8F377CB4F1733BCEC257A0B6D04D94F01486DDB38"; Pth = "python313._pth" }

function Finish($code) {
  $secs = [int]((Get-Date) - $T0).TotalSeconds
  Say ("  (took {0} min {1} s)" -f [math]::Floor($secs / 60), ($secs % 60))
  if (-not $Quiet) { Write-Host ""; Read-Host "Press Enter to close" | Out-Null }
  exit $code
}

Say ""
Say "  Notice Studio setup" Cyan
Say "  -------------------"
if (-not (Test-Path -LiteralPath (Join-Path $Src "notice_studio.pyw"))) {
  Say "  Can't find the app files next to this installer." Red
  Say "  Right-click the downloaded zip, choose 'Extract All...', then run Install-NoticeStudio.cmd from the extracted folder."
  Finish 1
}
$Version = "?"
$m = Select-String -LiteralPath (Join-Path $Src "ns_paths.py") -Pattern 'VERSION = "([^"]+)"' | Select-Object -First 1
if ($m) { $Version = $m.Matches[0].Groups[1].Value }
Say "  Version $Version  ->  $InstallRoot"
Test-PathLength $InstallRoot
if (-not (Assert-FreeSpace $InstallRoot 80 "Notice Studio")) { Finish 1 }

# ---- 1. check the bundled Python before touching anything ----
$embedZip = Join-Path $PkgRoot ("runtime\" + $Embed.File)
if (-not (Test-Path -LiteralPath $embedZip)) { Say "  The bundled Python ($($Embed.File)) is missing from this download. Please download Notice Studio again." Red; Finish 1 }
$got = (Get-FileHash -LiteralPath $embedZip -Algorithm SHA256).Hash
if ($got -ne $Embed.Sha256) { Say "  The bundled Python failed its checksum, so the download is damaged or was changed. Please download Notice Studio again. Nothing was installed." Red; Finish 1 }
Say "  Bundled Python $($Embed.Version) checked" Green

# ---- 2. stop a running copy (upgrade) ----
Stop-AppProcesses $InstallRoot
New-Item -ItemType Directory -Force -Path $InstallRoot, $DataDir | Out-Null

# ---- 3. runtime (kept if it's already this version and works) ----
$pyExe = Join-Path $RtDir "python.exe"; $pywExe = Join-Path $RtDir "pythonw.exe"; $marker = Join-Path $RtDir ".bundled-version"
$haveRt = (Test-Path -LiteralPath $pyExe) -and (Test-Path -LiteralPath $marker) -and ((Get-Content -LiteralPath $marker -Raw).Trim() -eq $Embed.Version)
if (-not $haveRt) {
  if (Test-Path -LiteralPath $RtDir) { Remove-Item -LiteralPath $RtDir -Recurse -Force }
  $tmpRt = Join-Path $InstallRoot "runtime.new"
  if (Test-Path -LiteralPath $tmpRt) { Remove-Item -LiteralPath $tmpRt -Recurse -Force }
  Expand-Archive -LiteralPath $embedZip -DestinationPath $tmpRt -Force
  # let the bundled Python import the app's modules (an embedded Python ignores the script folder and PYTHONPATH on purpose)
  $pth = Join-Path $tmpRt $Embed.Pth
  Write-Utf8NoBom $pth ("python313.zip`r`n.`r`n..\app`r`n")
  foreach ($exe in @("python.exe", "pythonw.exe")) {
    $sig = Get-AuthenticodeSignature -LiteralPath (Join-Path $tmpRt $exe)
    $st = [string]$sig.Status
    if ($st -eq "HashMismatch" -or $st -eq "NotSigned" -or ($st -eq "Valid" -and $sig.SignerCertificate.Subject -notlike "*Python Software Foundation*")) {
      Remove-Item -LiteralPath $tmpRt -Recurse -Force
      Say "  $exe in the bundled Python isn't signed by the Python Software Foundation ($st). Nothing was installed." Red; Finish 1
    }
  }
  Write-Utf8NoBom (Join-Path $tmpRt ".bundled-version") $Embed.Version
  Move-Item -LiteralPath $tmpRt -Destination $RtDir
  Say "  Python runtime installed ($RtDir)" Green
} else { Say "  Python runtime already in place" Green }

# ---- 4. the app (code only; data\ is never touched) ----
if (Test-Path -LiteralPath $AppDir) { Remove-Item -LiteralPath $AppDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
Copy-Item -Path (Join-Path $Src "*") -Destination $AppDir -Recurse -Force
foreach ($f in @("Uninstall-NoticeStudio.ps1", "SetupCommon.ps1")) { Copy-Item -LiteralPath (Join-Path $Here $f) -Destination (Join-Path $InstallRoot $f) -Force }
Get-ChildItem -LiteralPath $InstallRoot -Recurse -File -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notlike "$DataDir*" } | Unblock-File -ErrorAction SilentlyContinue
$info = [ordered]@{ data_dir = "..\data"; version = $Version; installed = (Get-Date -Format s); python = $pywExe; shortcut = $ShortcutName }
Write-Utf8NoBom (Join-Path $AppDir "installed.json") ($info | ConvertTo-Json)
Say "  App copied to $AppDir" Green
Say "  Your data lives in $DataDir (updates never touch it)"

# ---- 5. prove it starts: import every module with the bundled Python ----
$probe = & $pyExe -c "import http.server, json, ssl, sqlite3; import ns_paths, ns_checks, ns_store, ns_ai, ns_export; print('ok ' + ns_paths.VERSION)" 2>&1
if ("$probe" -notlike "ok *") { Say "  The bundled Python couldn't load the app: $probe" Red; Finish 1 }
Say "  Self-test passed ($probe)" Green

# ---- 6. shortcuts ----
$Ico = Join-Path $AppDir "notice.ico"
$appArgs = '"' + (Join-Path $AppDir "notice_studio.pyw") + '"'
New-Item -ItemType Directory -Force -Path $DesktopDir, $StartMenuDir | Out-Null
function Get-LinkPath($dir, $name) {
  # Never overwrite someone else's shortcut with the same name.
  $p = Join-Path $dir "$name.lnk"
  if (Test-Path -LiteralPath $p) {
    try { $l = (New-Object -ComObject WScript.Shell).CreateShortcut($p); if (($l.Arguments + $l.TargetPath) -notlike "*$InstallRoot*") { $p = Join-Path $dir "$name (installed).lnk" } } catch { }
  }
  return $p
}
$desk = Get-LinkPath $DesktopDir $ShortcutName
$start = Get-LinkPath $StartMenuDir $ShortcutName
$hot = $null
if (-not $NoHotkey) {
  $taken = Find-HotkeyClash $Hotkey (Get-ShortcutDirs $DesktopDir $StartMenuDir) @($desk, $start)
  if ($taken) { Say "  Note: '$(Split-Path $taken -Leaf)' already uses $Hotkey, so the new shortcut has no hotkey." Yellow } else { $hot = $Hotkey }
}
$desc = "Notice Studio: write notices in English and Spanish"
New-AppShortcut $desk $pywExe $appArgs $AppDir $Ico $hot $desc
New-AppShortcut $start $pywExe $appArgs $AppDir $Ico $null $desc
$unArgs = '-NoProfile -ExecutionPolicy Bypass -File "' + (Join-Path $InstallRoot "Uninstall-NoticeStudio.ps1") + '" -InstallRoot "' + $InstallRoot + '" -ShortcutName "' + $ShortcutName + '" -DesktopDir "' + $DesktopDir + '" -StartMenuDir "' + $StartMenuDir + '"'
New-AppShortcut (Join-Path $StartMenuDir "Uninstall $ShortcutName.lnk") "powershell.exe" $unArgs $InstallRoot $Ico $null "Uninstall Notice Studio"
$hotMsg = ""; if ($hot) { $hotMsg = " (hotkey $hot)" }
Say ("  Shortcuts: Desktop + Start menu" + $hotMsg) Green

# ---- 7. launch ----
if (-not $NoLaunch) {
  Start-Process -FilePath $pywExe -ArgumentList $appArgs -WorkingDirectory $AppDir
  Say "  Opening Notice Studio. It needs Ollama running to draft and translate; writing, checking and exporting work without it." Cyan
}
"installed $Version $(Get-Date -Format s) python=$($Embed.Version) bundled" | Add-Content -LiteralPath (Join-Path $DataDir "install.log")
Say ""
Say "  Done!" Green
Finish 0
