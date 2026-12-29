#!/usr/bin/env pwsh
# Runtime smoke test for the FireFox Air Windows installer.
# Runs on Windows (GitHub Actions windows-latest): silent install, verifies the
# installed files, launches the launcher in headless screenshot mode using its
# default isolated profile, then silently uninstalls and checks cleanup/profile
# preservation. Refuses to overwrite an existing install/profile unless -Force
# is passed; when it runs, it also deletes the test profile on exit.

[CmdletBinding()]
param(
    [string]$Installer = (Join-Path $PSScriptRoot '..\dist\FireFox-Air-162.0.2-win64-setup.exe'),
    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw 'smoke-windows.ps1 only runs on Windows.'
}

$repo = Split-Path -Parent $PSScriptRoot
if (-not [IO.Path]::IsPathRooted($Installer)) {
    $Installer = Join-Path $repo $Installer
}
$Installer = (Resolve-Path $Installer).Path

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
    Write-Host "PASS  $Message"
}

function Get-Sha256 {
    param([string]$Path)
    return (Get-FileHash -Algorithm SHA256 -Path $Path).Hash.ToLowerInvariant()
}

function Get-InstalledFirefoxProcesses {
    param([string]$InstallDir)
    $prefix = $InstallDir.TrimEnd('\') + '\'
    Get-CimInstance Win32_Process -Filter "Name = 'firefox.exe'" -ErrorAction SilentlyContinue |
        Where-Object {
            $_.ExecutablePath -and $_.ExecutablePath.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)
        }
}

Write-Host "==> Verifying installer sidecar"
$sidecar = "$Installer.sha256"
Assert-True (Test-Path -LiteralPath $sidecar) 'installer .sha256 sidecar exists'
$parts = (Get-Content -Raw -LiteralPath $sidecar).Trim() -split '\s+', 2
Assert-True ($parts.Count -eq 2 -and $parts[1] -eq (Split-Path -Leaf $Installer)) 'sidecar names the installer'
$actualHash = Get-Sha256 $Installer
Assert-True ($parts[0].ToLowerInvariant() -eq $actualHash) 'installer matches its SHA-256 sidecar'

$installDir = Join-Path $env:LOCALAPPDATA 'Programs\FireFox Air'
$launcher = Join-Path $installDir 'FireFox Air.exe'
$uninstaller = Join-Path $installDir 'uninstall.exe'
$profileDir = Join-Path $env:APPDATA 'FireFox Air\Profile'
$startMenuShortcut = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\FireFox Air\FireFox Air.lnk'
$desktopShortcut = Join-Path ([Environment]::GetFolderPath('Desktop')) 'FireFox Air.lnk'
$uninstallRegKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\FireFoxAir'
$tempFiles = [System.Collections.Generic.List[string]]::new()

$existing = [System.Collections.Generic.List[string]]::new()
foreach ($candidate in @($installDir, $profileDir)) {
    if (Test-Path -LiteralPath $candidate) { $existing.Add($candidate) }
}
if (Test-Path -LiteralPath $uninstallRegKey) { $existing.Add($uninstallRegKey) }
if ($existing.Count -gt 0 -and -not $Force) {
    throw ("Refusing to overwrite an existing FireFox Air install/profile: " +
        ($existing -join ', ') +
        "`nPass -Force to remove them and run the destructive smoke test.")
}

try {
    if (Test-Path -LiteralPath $uninstaller) {
        Start-Process -FilePath $uninstaller -ArgumentList '/S' -Wait | Out-Null
        Start-Sleep -Seconds 2
    }
    if (Test-Path -LiteralPath $installDir) { Remove-Item -Recurse -Force -LiteralPath $installDir }
    if (Test-Path -LiteralPath $profileDir) { Remove-Item -Recurse -Force -LiteralPath $profileDir }

    Write-Host '==> Silent install'
    $installProc = Start-Process -FilePath $Installer -ArgumentList '/S' -Wait -PassThru
    Assert-True ($installProc.ExitCode -eq 0) "installer exited 0 (got $($installProc.ExitCode))"
    Assert-True (Test-Path -LiteralPath $launcher) 'launcher installed'
    Assert-True (Test-Path -LiteralPath (Join-Path $installDir 'firefox.exe')) 'firefox.exe installed'
    Assert-True (Test-Path -LiteralPath $uninstaller) 'uninstaller installed'
    Assert-True (Test-Path -LiteralPath (Join-Path $installDir '.firefox-air-install')) 'install marker written'
    Assert-True (Test-Path -LiteralPath $startMenuShortcut) 'Start Menu shortcut created'
    Assert-True (Test-Path -LiteralPath $desktopShortcut) 'Desktop shortcut created'
    Assert-True (Test-Path $uninstallRegKey) 'uninstall registry entry created'
    Assert-True (-not (Test-Path -LiteralPath (Join-Path $installDir 'onnxruntime.dll'))) 'onnxruntime.dll not installed'
    Assert-True (-not (Test-Path -LiteralPath (Join-Path $installDir 'updater.exe'))) 'updater.exe not installed'

    foreach ($rel in @('mozilla.cfg', 'defaults\pref\autoconfig.js', 'distribution\policies.json')) {
        $installed = Join-Path $installDir $rel
        $source = Join-Path (Join-Path $repo 'config') (Split-Path -Leaf $rel)
        if ($rel -eq 'defaults\pref\autoconfig.js') { $source = Join-Path $repo 'config\autoconfig.js' }
        Assert-True (Test-Path -LiteralPath $installed) "$rel installed"
        Assert-True ((Get-Sha256 $installed) -eq (Get-Sha256 $source)) "$rel matches workspace config"
    }
    $xpi = Join-Path $installDir 'distribution\extensions\uBlock0@raymondhill.net.xpi'
    Assert-True ((Get-Sha256 $xpi) -eq '8e2ab7a53250b3543318fe5bf98c5017333296b5d24d6070add67142818d10fe') 'bundled uBlock Origin XPI matches pinned 1.78.2 hash'

    Write-Host '==> Launching installed launcher in headless screenshot mode'
    $runId = [Guid]::NewGuid().ToString('N')
    $shot = Join-Path $env:TEMP "ffa-smoke-$runId.png"
    $html = Join-Path $env:TEMP "ffa-smoke-$runId.html"
    $tempFiles.Add($shot)
    $tempFiles.Add($html)
    Set-Content -LiteralPath $html -Encoding Ascii -Value '<!doctype html><meta charset="utf-8"><title>FireFox Air smoke</title><h1>FireFox Air smoke</h1>'
    $url = ([System.Uri]$html).AbsoluteUri

    $launchProc = Start-Process -FilePath $launcher -PassThru -ArgumentList @(
        '--headless', '--no-remote', '--screenshot', "`"$shot`"", $url
    )
    $null = $launchProc.WaitForExit(15000)
    Assert-True ($launchProc.HasExited -and $launchProc.ExitCode -eq 0) 'launcher exited 0 after spawning firefox.exe'
    Assert-True (Test-Path -LiteralPath $profileDir) 'default isolated profile directory was created'

    $deadline = (Get-Date).AddSeconds(90)
    $shotOk = $false
    while ((Get-Date) -lt $deadline) {
        if (Test-Path -LiteralPath $shot) {
            try {
                $bytes = [IO.File]::ReadAllBytes($shot)
                if ($bytes.Length -gt 100 -and $bytes[0] -eq 0x89 -and $bytes[1] -eq 0x50 -and $bytes[2] -eq 0x4E -and $bytes[3] -eq 0x47) {
                    $shotOk = $true
                    break
                }
            } catch {
                # Screenshot may still be open by Firefox; retry.
            }
        }
        Start-Sleep -Milliseconds 500
    }
    if (-not $shotOk) {
        Get-InstalledFirefoxProcesses $installDir | ForEach-Object {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        }
        throw 'headless screenshot was not produced within 90 seconds'
    }
    Assert-True $shotOk 'launcher started Firefox headless and rendered a PNG screenshot'

    $deadline = (Get-Date).AddSeconds(20)
    $profileInitialized = $false
    while ((Get-Date) -lt $deadline) {
        $marker = Get-ChildItem -LiteralPath $profileDir -File -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -in @('prefs.js', 'times.json', 'compatibility.ini') }
        if ($marker) {
            $profileInitialized = $true
            break
        }
        Start-Sleep -Milliseconds 500
    }
    Assert-True $profileInitialized 'Firefox initialized the default isolated profile'

    Write-Host '==> Silent uninstall'
    Get-InstalledFirefoxProcesses $installDir | ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
    $uninstallProc = Start-Process -FilePath $uninstaller -ArgumentList '/S' -Wait -PassThru
    Assert-True ($uninstallProc.ExitCode -eq 0) "uninstaller exited 0 (got $($uninstallProc.ExitCode))"
    $deadline = (Get-Date).AddSeconds(30)
    while ((Test-Path -LiteralPath $installDir) -and (Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
    }
    Assert-True (-not (Test-Path -LiteralPath $installDir)) 'uninstaller removed the install directory'
    Assert-True (-not (Test-Path -LiteralPath $startMenuShortcut)) 'uninstaller removed the Start Menu shortcut'
    Assert-True (-not (Test-Path -LiteralPath $desktopShortcut)) 'uninstaller removed the Desktop shortcut'
    Assert-True (-not (Test-Path $uninstallRegKey)) 'uninstaller removed the uninstall registry entry'
    Assert-True (Test-Path -LiteralPath $profileDir) 'uninstaller preserved the user profile'

    Write-Host 'Windows smoke test: PASS'
} finally {
    Get-InstalledFirefoxProcesses $installDir | ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
    }
    foreach ($path in $tempFiles) {
        Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path -LiteralPath $profileDir) {
        Remove-Item -Recurse -Force -LiteralPath $profileDir -ErrorAction SilentlyContinue
    }
    $profileParent = Split-Path -Parent $profileDir
    if (Test-Path -LiteralPath $profileParent) {
        Remove-Item -Recurse -Force -LiteralPath $profileParent -ErrorAction SilentlyContinue
    }
}
