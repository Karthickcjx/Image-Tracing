param([string]$Edition='Advanced')
Set-Location $PSScriptRoot
if ($Edition -notmatch '^[a-zA-Z0-9_-]+$') { throw "Invalid edition" }
$target = Join-Path $PSScriptRoot "dist\$Edition\Filigree\Filigree.exe"
if (Get-Process -Name Filigree -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $target }) {
    throw 'Save your work and close the Advanced copy of Filigree before rebuilding it.'
}
$optional = @()
if ($Edition -eq 'Guided') {
    $models = (Get-Content models/registry.yaml -Raw | ConvertFrom-Json).models
    foreach ($name in 'mobile-sam-encoder.onnx','mobile-sam-decoder.onnx') {
        if (!(Test-Path build/ai/sam/LICENSE) -or !(Test-Path "build/ai/sam/$name") -or
            (Get-FileHash "build/ai/sam/$name").Hash -ne $models.$name.sha256) {
            throw "Missing licence or invalid local model $name"
        }
    }
}
if (Test-Path build/ai/sam/LICENSE) {
    foreach ($name in 'mobile-sam-encoder.onnx','mobile-sam-decoder.onnx','LICENSE') {
        if (Test-Path "build/ai/sam/$name") { $optional += @('--add-data',"build/ai/sam/${name}:models/sam") }
    }
}
& .\.venv\Scripts\python.exe -m PyInstaller --distpath "dist/$Edition" --noconfirm --windowed --onedir --name Filigree --collect-all rhino3dm --add-data "engine/parts_risk_v1.json:engine" --add-data "models/registry.yaml:models" --add-data "models/base.json.gz:models" @optional --collect-binaries onnxruntime --add-data ".venv/Lib/site-packages/onnxruntime/LICENSE:onnxruntime" --add-data "ui:ui" --exclude-module pytestqt --exclude-module pytest app.py
if ($LASTEXITCODE -ne 0) { throw "Packaging failed" }
Copy-Item .venv/Lib/site-packages/onnxruntime/ThirdPartyNotices.txt "dist/$Edition/Filigree/_internal/onnxruntime/"

