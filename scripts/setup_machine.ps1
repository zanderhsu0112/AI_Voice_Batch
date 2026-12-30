# 新電腦準備腳本：專案依賴、設定範本、IndexTTS 程式與模型。
# ComfyUI 本體與 Qwen3-TTS 節點需另行安裝，請見 docs/SETUP_NEW_MACHINE.md。
#
# 用法（在專案根目錄執行）：
#   powershell -ExecutionPolicy Bypass -File scripts\setup_machine.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\setup_machine.ps1 -IncludeOptional
param(
    [string]$ComfyRoot = (Join-Path $HOME 'ComfyUI-Qwen3TTS'),
    [switch]$IncludeOptional,
    [switch]$SkipIndexTTS,
    [switch]$SkipModels
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

function Write-Step([string]$msg) { Write-Host "`n== $msg ==" -ForegroundColor Cyan }

# 1. 前置工具 ---------------------------------------------------------------
Write-Step '1/5 檢查前置工具'
$missing = @()
foreach ($cmd in 'python', 'git', 'uv') {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { $missing += $cmd }
}
if ($missing) {
    throw "缺少工具：$($missing -join ', ')。請先安裝：Python 3.10+、Git、uv（winget install astral-sh.uv）。"
}
Write-Host "python: $(python --version)"
Write-Host "git:    $(git --version)"
Write-Host "uv:     $(uv --version)"

# 2. 專案 Python 依賴 -------------------------------------------------------
Write-Step '2/5 安裝專案依賴（requirements.txt）'
python -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw 'pip install 失敗' }

# 3. 設定檔範本（只在缺少時建立，不覆蓋既有設定）--------------------------
Write-Step '3/5 建立本機設定檔'
$appCfg = Join-Path $root 'config\app_config.json'
if (-not (Test-Path $appCfg)) {
    Copy-Item (Join-Path $root 'config\app_config.example.json') $appCfg
    Write-Host "已建立 config\app_config.json（使用預設值，ComfyUI 位址自動偵測）"
} else { Write-Host 'config\app_config.json 已存在，略過' }

$localEnv = Join-Path $root 'config\local_env.bat'
if (-not (Test-Path $localEnv)) {
    $startScript = Join-Path $ComfyRoot 'start_qwen3tts.ps1'
    $lines = @('@echo off', 'rem 由 scripts/setup_machine.ps1 產生；可手動修改。')
    if (Test-Path $startScript) {
        $lines += "set `"AVB_QWEN_START_SCRIPT=$startScript`""
    } else {
        $lines += 'rem 找不到 start_qwen3tts.ps1，請安裝 ComfyUI-Qwen3TTS 後再設定此行：'
        $lines += 'rem set "AVB_QWEN_START_SCRIPT=C:\path\to\start_qwen3tts.ps1"'
    }
    Set-Content -Path $localEnv -Value $lines -Encoding ascii
    Write-Host '已建立 config\local_env.bat'
} else { Write-Host 'config\local_env.bat 已存在，略過' }

# 4. IndexTTS 程式（index-tts 目錄不在版本庫內，需要從上游取得）-------------
Write-Step '4/5 IndexTTS 程式'
$indexDir = Join-Path $root 'index-tts'
if ($SkipIndexTTS) {
    Write-Host '已指定 -SkipIndexTTS，略過'
} elseif (Test-Path (Join-Path $indexDir '.venv')) {
    Write-Host 'index-tts\.venv 已存在，略過 uv sync'
} else {
    if (-not (Test-Path $indexDir)) {
        git clone https://github.com/index-tts/index-tts.git $indexDir
        if ($LASTEXITCODE) { throw 'git clone index-tts 失敗' }
    }
    Push-Location $indexDir
    try {
        uv sync --frozen --no-dev --python 3.10
        if ($LASTEXITCODE) { throw 'uv sync 失敗' }
    } finally { Pop-Location }
}

# 5. 模型權重 ----------------------------------------------------------------
Write-Step '5/5 模型權重'
if ($SkipModels) {
    Write-Host '已指定 -SkipModels，略過下載'
} else {
    $dlArgs = @('scripts/download_models.py', '--comfy-root', $ComfyRoot)
    if ($IncludeOptional) { $dlArgs += '--include-optional' }
    python @dlArgs
    if ($LASTEXITCODE) { Write-Warning '部分模型未完成，請看上方訊息後重新執行本腳本。' }
}

Write-Host "`n完成。接下來："
Write-Host "  1. 確認 ComfyUI-Qwen3TTS 已安裝於 $ComfyRoot（見 docs/SETUP_NEW_MACHINE.md 第 2 節）"
Write-Host '  2. 檢查模型：python scripts/download_models.py --check --include-optional'
Write-Host '  3. 啟動：start_indextts.ps1（IndexTTS）與 run_webui.bat（Web 控制台）'
