# 使用專案內獨立環境，沿用現有 ComfyUI 8189 與 Qwen 音色設計。
param([switch]$Install)
$ErrorActionPreference = 'Stop'
$env:AVB_INDEX_ROOT = $PSScriptRoot
$comfy = Join-Path $HOME 'ComfyUI-Qwen3TTS'
$source = Join-Path $PSScriptRoot 'index-tts'
if ($Install) {
    if (!(Test-Path $source)) {
        git clone https://github.com/index-tts/index-tts.git $source
        if ($LASTEXITCODE) { throw 'Git clone failed' }
    }
    Push-Location $source
    try {
        uv sync --all-extras
        if ($LASTEXITCODE) { throw 'uv sync failed' }
        uvx --from huggingface_hub hf download IndexTeam/IndexTTS-2.5 --local-dir checkpoints
        if ($LASTEXITCODE) { throw 'Model download failed' }
    } finally { Pop-Location }
}
if (!(Test-Path "$source/checkpoints/config.yaml")) { throw 'Run with -Install first' }

New-Item -ItemType Directory -Force "$PSScriptRoot/out/trash" | Out-Null
$node = Join-Path $comfy 'custom_nodes/avb_index'
if (!(Test-Path $node)) {
    New-Item -ItemType Junction -Path $node -Target "$PSScriptRoot/tools/avb_index" | Out-Null
}
Set-Location $comfy
& "$comfy/.venv/Scripts/python.exe" -B "$HOME/ComfyUI-Installs/ComfyUI/ComfyUI/main.py" --base-directory $comfy --models-directory "$comfy/models" --listen 127.0.0.1 --port 8189 --disable-all-custom-nodes --whitelist-custom-nodes qwen3-tts avb_index --disable-assets --disable-auto-launch --preview-method none
