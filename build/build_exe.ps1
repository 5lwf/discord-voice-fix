# Build DiscordVoiceFix.exe (single file, no console window).
# Usage:  ./build/build_exe.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = "python"
# Prefer the known full interpreter if present.
$full = "$env:LOCALAPPDATA\Programs\Python\Python314\python.exe"
if (Test-Path $full) { $py = $full }

& $py -m PyInstaller `
    --noconfirm --clean `
    --onefile --windowed `
    --name DiscordVoiceFix `
    --icon assets/app.ico `
    --add-data "assets/app.ico;assets" `
    --add-data "assets/app.png;assets" `
    --paths src `
    --collect-submodules dvf `
    --collect-data customtkinter `
    --workpath build/_work `
    --specpath build `
    run.py

Write-Host ""
Write-Host "Built: $root\dist\DiscordVoiceFix.exe"
