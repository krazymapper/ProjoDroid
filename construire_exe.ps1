# Construit Hlemi.exe (Windows 10/11, 64 bits) et le zip à distribuer aux collègues.
# Usage : double-cliquer sur construire_exe.bat (ou lancer ce script dans PowerShell).
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

function Etape($msg) { Write-Host "`n=== $msg ===" -ForegroundColor Cyan }
function Echec($msg) { Write-Host "`nERREUR : $msg" -ForegroundColor Red; exit 1 }

# 1. Environnement Python isolé
Etape "Environnement Python (.venv)"
if (-not (Test-Path ".venv\Scripts\python.exe")) { python -m venv .venv; if ($LASTEXITCODE) { Echec "Python introuvable." } }
$py = Resolve-Path ".venv\Scripts\python.exe"
& $py -m pip install --upgrade --quiet pip
& $py -m pip install --quiet -r requirements.txt pyinstaller pytest
if ($LASTEXITCODE) { Echec "Installation des dépendances impossible (connexion Internet ?)." }

# 2. Tests : on ne livre pas un exécutable dont les tests échouent
Etape "Tests"
& $py -m pytest -q tests
if ($LASTEXITCODE) { Echec "Des tests échouent : exécutable NON construit." }

# 3. scrcpy à embarquer : la version la plus récente présente dans tools\
Etape "Recherche de scrcpy dans tools\"
$scrcpy = Get-ChildItem tools -Directory -Filter "scrcpy-win64-*" -ErrorAction SilentlyContinue |
    Where-Object { Test-Path (Join-Path $_.FullName "scrcpy.exe") } |
    Sort-Object { [version](($_.Name -replace '^scrcpy-win64-v', '') -replace '[^0-9.]', '') } -Descending |
    Select-Object -First 1
if (-not $scrcpy) { Echec "Aucun dossier tools\scrcpy-win64-vX.Y.Z avec scrcpy.exe. Décompressez la release scrcpy dans tools\." }
Write-Host "scrcpy embarqué : $($scrcpy.Name)"

# 4. Construction (mode dossier : démarrage rapide, moins de faux positifs antivirus que --onefile)
Etape "PyInstaller"
$version = (& $py -c "import hlemi; print(hlemi.__version__)").Trim()
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
& $py -m PyInstaller --noconfirm --clean --windowed `
    --name Hlemi `
    --icon assets\hlemi.ico `
    --add-data "assets;assets" `
    --add-data "tools\$($scrcpy.Name);tools\$($scrcpy.Name)" `
    --exclude-module tkinter --exclude-module pytest `
    lancer.py
if ($LASTEXITCODE) { Echec "PyInstaller a échoué (voir les messages ci-dessus)." }

# 5. Guide pour les collègues + archive
Etape "Archive à distribuer"
Copy-Item LISEZ-MOI-COLLEGUES.txt "dist\Hlemi\LISEZ-MOI.txt"
$zip = "Hlemi-$version-win64.zip"
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -Path "dist\Hlemi" -DestinationPath $zip
$taille = "{0:N0} Mo" -f ((Get-Item $zip).Length / 1MB)

Write-Host "`nOK : dist\Hlemi\Hlemi.exe" -ForegroundColor Green
Write-Host "OK : $zip ($taille) -> à envoyer aux collègues" -ForegroundColor Green
Write-Host "Avant diffusion : testez le zip sur un PC SANS Python." -ForegroundColor Yellow
