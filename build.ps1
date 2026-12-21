Set-Location $PSScriptRoot
$target = Join-Path $PSScriptRoot 'dist\Advanced\Filigree\Filigree.exe'
if (Get-Process -Name Filigree -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $target }) {
    throw 'Save your work and close the Advanced copy of Filigree before rebuilding it.'
}
& .\.venv\Scripts\python.exe -m PyInstaller --distpath dist/Advanced --noconfirm --windowed --onedir --name Filigree --collect-all rhino3dm --add-data "engine/parts_risk_v1.json:engine" --exclude-module pytest app.py
if ($LASTEXITCODE -ne 0) { throw "Packaging failed" }

