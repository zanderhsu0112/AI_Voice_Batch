# 使用專案內獨立環境，沿用現有 ComfyUI 8189 與 Qwen 音色設計。
param([switch]$Install)
$ErrorActionPreference = 'Stop'
$env:AVB_INDEX_ROOT = $PSScriptRoot
# 路徑可由 config/local_env.bat 指定（AVB_QWEN_ROOT、AVB_COMFY_CORE）；未指定時用預設位置。
$comfy = if ($env:AVB_QWEN_ROOT) { $env:AVB_QWEN_ROOT } else { Join-Path $HOME 'ComfyUI-Qwen3TTS' }
$comfyCore = if ($env:AVB_COMFY_CORE) { $env:AVB_COMFY_CORE } else { Join-Path $HOME 'ComfyUI-Installs/ComfyUI/ComfyUI/main.py' }
$source = Join-Path $PSScriptRoot 'index-tts'
if ($Install) {
    if (!(Test-Path $source)) {
        git clone https://github.com/index-tts/index-tts.git $source
        if ($LASTEXITCODE) { throw 'Git clone failed' }
    }
    Push-Location $source
    try {
        uv sync --frozen --no-dev --python 3.10
        if ($LASTEXITCODE) { throw 'uv sync failed' }
        uvx --from huggingface_hub hf download IndexTeam/IndexTTS-2.5 --local-dir checkpoints
        if ($LASTEXITCODE) { throw 'Model download failed' }
    } finally { Pop-Location }
}
if (!(Test-Path "$source/checkpoints/config.yaml")) { throw 'Run with -Install first' }
# 切換工作流時釋放上一個流程的節點快取，避免兩個模型同時佔用顯卡。
$node = Join-Path $comfy 'custom_nodes/avb_index'
if (!(Test-Path $node)) {
    New-Item -ItemType Junction -Path $node -Target "$PSScriptRoot/tools/avb_index" | Out-Null
}
Set-Location $comfy
& "$comfy/.venv/Scripts/python.exe" -B "$comfyCore" --base-directory $comfy --models-directory "$comfy/models" --listen 127.0.0.1 --port 8189 --disable-all-custom-nodes --whitelist-custom-nodes qwen3-tts avb_index --disable-assets --disable-auto-launch --preview-method none --cache-classic
