# 新電腦一鍵準備：專案 .venv、CUDA 版 torch、ComfyUI、Qwen3-TTS 節點、IndexTTS 與模型。
# 外部元件版本見 config/external_versions.json；安裝說明見 docs/SETUP_NEW_MACHINE.md。
#
# 用法（在專案根目錄執行）：
#   powershell -ExecutionPolicy Bypass -File scripts\setup_machine.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\setup_machine.ps1 -DryRun        只列出計畫，不執行
#   powershell -ExecutionPolicy Bypass -File scripts\setup_machine.ps1 -IncludeOptional
param(
    [string]$InstallRoot = $HOME,
    # 既有 ComfyUI 核心目錄（內含 main.py）。指定後不再 clone，並寫入 config\local_env.bat
    [string]$ComfyCoreDir,
    # 既有 ComfyUI-Qwen3TTS 目錄（含 .venv 與 custom_nodes）。未指定時為 InstallRoot\ComfyUI-Qwen3TTS
    [string]$QwenRoot,
    [string]$TorchIndexUrl = 'https://download.pytorch.org/whl/cu130',
    [switch]$IncludeOptional,
    [switch]$SkipComfy,
    [switch]$SkipIndexTTS,
    [switch]$SkipModels,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

$versions = Get-Content (Join-Path $root 'config\external_versions.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$comfyDir = if ($ComfyCoreDir) { $ComfyCoreDir } else { Join-Path $InstallRoot $versions.comfyui.dir }
$comfyQwenRoot = if ($QwenRoot) { $QwenRoot } else { Join-Path $InstallRoot 'ComfyUI-Qwen3TTS' }
$qwenNodeDir = Join-Path $comfyQwenRoot 'custom_nodes\qwen3-tts'
$qwenVenv = Join-Path $comfyQwenRoot '.venv'
$indexDir = Join-Path $root $versions.index_tts.dir

function Write-Step([string]$msg) { Write-Host "`n== $msg ==" -ForegroundColor Cyan }

# 統一處理「列出計畫」與「實際執行」；DryRun 時只印出描述
function Invoke-Action([string]$desc, [scriptblock]$action) {
    if ($DryRun) { Write-Host "  [計畫] $desc" -ForegroundColor DarkGray; return }
    Write-Host "  $desc"
    & $action
}

# 依固定版本 clone 外部倉庫；已存在則略過（不覆蓋使用者既有目錄）
function Install-PinnedRepo($spec, [string]$target) {
    if (Test-Path $target) { Write-Host "  已存在，略過：$target"; return }
    Invoke-Action "clone $($spec.repo) -> $target" {
        git clone $spec.repo $target
        if ($LASTEXITCODE) { throw "git clone 失敗：$($spec.repo)" }
    }
    Invoke-Action "checkout $($spec.commit)" {
        git -C $target checkout --quiet $spec.commit
        if ($LASTEXITCODE) { throw "checkout 失敗：$($spec.commit)" }
    }
}

# 1. 前置工具 ---------------------------------------------------------------
Write-Step '1/7 檢查前置工具'
$missing = @()
foreach ($cmd in 'python', 'git', 'uv') {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { $missing += $cmd }
}
# uv 只有 IndexTTS 那一步需要；DryRun 或已略過 IndexTTS 時只警告
if ($missing -contains 'uv' -and ($SkipIndexTTS -or $DryRun)) {
    Write-Warning '未安裝 uv（winget install astral-sh.uv），實際安裝 IndexTTS 前需要。'
    $missing = @($missing | Where-Object { $_ -ne 'uv' })
}
if ($missing) {
    throw "缺少工具：$($missing -join ', ')。請先安裝：Python 3.10+、Git、uv（winget install astral-sh.uv）。"
}
Write-Host "python: $(python --version)"
Write-Host "git:    $(git --version)"
if (Get-Command uv -ErrorAction SilentlyContinue) { Write-Host "uv:     $(uv --version)" } else { Write-Host 'uv:     未安裝' }
# 用 cmd 包一層，避免 PowerShell 5.1 把 py 的 stderr 當成錯誤
cmd /c "py -3.12 --version >nul 2>&1"
$hasPy312 = ($LASTEXITCODE -eq 0)
$hasUv = [bool](Get-Command uv -ErrorAction SilentlyContinue)
# Qwen3-TTS 環境需要 3.12：有 uv 就能自動取得，否則需要 py launcher 已有 3.12
if (-not $hasPy312 -and -not $hasUv) { throw '找不到 Python 3.12，且沒有 uv 可自動取得。請先安裝 uv（winget install astral-sh.uv）或 Python 3.12。' }

# 2. 專案 .venv 與 CUDA 版 torch ------------------------------------------
Write-Step '2/7 專案 .venv（WebUI 使用）'
$projVenvPy = Join-Path $root '.venv\Scripts\python.exe'
Invoke-Action '建立 .venv' {
    if (-not (Test-Path $projVenvPy)) { python -m venv (Join-Path $root '.venv'); if ($LASTEXITCODE) { throw '建立 .venv 失敗' } }
}
Invoke-Action "安裝 CUDA 版 torch（$TorchIndexUrl）" {
    & $projVenvPy -m pip install --index-url $TorchIndexUrl 'torch==2.11.0+cu130' 'torchaudio==2.11.0+cu130'
    if ($LASTEXITCODE) { throw 'torch 安裝失敗' }
}
Invoke-Action '安裝 requirements.txt' {
    & $projVenvPy -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'requirements.txt 安裝失敗' }
}

# 3. 設定檔範本（只在缺少時建立，不覆蓋既有設定）--------------------------
Write-Step '3/7 建立本機設定檔'
$appCfg = Join-Path $root 'config\app_config.json'
if (-not (Test-Path $appCfg)) {
    Invoke-Action '建立 config\app_config.json（預設值，ComfyUI 位址自動偵測）' {
        Copy-Item (Join-Path $root 'config\app_config.example.json') $appCfg
    }
} else { Write-Host '  config\app_config.json 已存在，略過' }

# 寫入機器專屬路徑到 config\local_env.bat。
# 只更新本腳本負責的鍵；其他手動加的設定原樣保留。
# 鍵已存在且未指定參數時不覆蓋，讓使用者的手動設定優先。
function Set-LocalEnvValue {
    param([string]$key, [string]$value, [bool]$force)
    $path = Join-Path $root 'config\local_env.bat'
    $lines = @()
    if (Test-Path $path) { $lines = @(Get-Content $path -Encoding ascii) }
    $existing = $lines | Where-Object { $_ -match "^\s*set\s+""?$key=" }
    if ($existing -and -not $force) { Write-Host "  $key 已設定，保留現有值"; return }
    if ($DryRun) { Write-Host "  [計畫] 寫入 $key=$value"; return }
    $kept = @($lines | Where-Object { $_ -notmatch "^\s*set\s+""?$key=" })
    # 寫入 ASCII：批次檔的中文註解在 cmd 下會亂碼，所以註解用英文
    if (-not $kept) { $kept = @('@echo off', 'rem Generated by scripts/setup_machine.ps1; edit as needed.') }
    Set-Content -Path $path -Value ($kept + "set ""$key=$value""") -Encoding ascii
    Write-Host "  已寫入 $key"
}

if (-not $DryRun -and $ComfyCoreDir -and -not (Test-Path (Join-Path $comfyDir 'main.py'))) {
    throw "-ComfyCoreDir 指定的目錄找不到 main.py：$comfyDir"
}
Set-LocalEnvValue -key 'AVB_COMFY_CORE' -value (Join-Path $comfyDir 'main.py') -force ([bool]$ComfyCoreDir)
Set-LocalEnvValue -key 'AVB_QWEN_ROOT' -value $comfyQwenRoot -force ([bool]$QwenRoot)
$startScript = Join-Path $comfyQwenRoot 'start_qwen3tts.ps1'
if (Test-Path $startScript) { Set-LocalEnvValue -key 'AVB_QWEN_START_SCRIPT' -value $startScript -force $false }

# 4. ComfyUI 本體（固定版本）---------------------------------------------
Write-Step '4/7 ComfyUI 本體'
if ($SkipComfy) {
    Write-Host '  已指定 -SkipComfy，略過'
} else {
    Install-PinnedRepo $versions.comfyui $comfyDir
}

# 5. Qwen3-TTS 獨立環境與節點（固定版本）-----------------------------------
Write-Step '5/7 Qwen3-TTS 環境與節點'
if ($SkipComfy) {
    Write-Host '  已指定 -SkipComfy，略過'
} else {
    Invoke-Action "建立 $comfyQwenRoot 與 .venv（Python 3.12）" {
        New-Item -ItemType Directory -Force -Path $comfyQwenRoot | Out-Null
        if (-not (Test-Path (Join-Path $qwenVenv 'Scripts\python.exe'))) {
            if ($hasUv) {
                # uv 會自動取得 Python 3.12（若尚未安裝），並附帶 pip
                uv venv --seed --python 3.12 $qwenVenv
            } else {
                py -3.12 -m venv $qwenVenv
            }
            if ($LASTEXITCODE) { throw '建立 Qwen3-TTS .venv 失敗（需要 Python 3.12）' }
        }
    }
    Invoke-Action '依 config\comfy_qwen3tts.lock.txt 安裝套件（含 CUDA 版 torch）' {
        & (Join-Path $qwenVenv 'Scripts\python.exe') -m pip install -r (Join-Path $root 'config\comfy_qwen3tts.lock.txt') --extra-index-url $TorchIndexUrl
        if ($LASTEXITCODE) { throw 'Qwen3-TTS 套件安裝失敗' }
    }
    Install-PinnedRepo $versions.qwen3_tts_node $qwenNodeDir
}

# 6. IndexTTS 程式（固定版本）-------------------------------------------
Write-Step '6/7 IndexTTS 程式'
if ($SkipIndexTTS) {
    Write-Host '  已指定 -SkipIndexTTS，略過'
} elseif (Test-Path (Join-Path $indexDir '.venv')) {
    Write-Host '  index-tts\.venv 已存在，略過 uv sync'
} else {
    Install-PinnedRepo $versions.index_tts $indexDir
    Invoke-Action 'uv sync（index-tts，Python 3.10）' {
        Push-Location $indexDir
        try {
            uv sync --frozen --no-dev --python 3.10
            if ($LASTEXITCODE) { throw 'uv sync 失敗' }
        } finally { Pop-Location }
    }
}

# 7. 模型權重 ----------------------------------------------------------------
Write-Step '7/7 模型權重'
if ($SkipModels) {
    Write-Host '  已指定 -SkipModels，略過下載'
} else {
    $dlArgs = @('scripts/download_models.py', '--comfy-root', $comfyQwenRoot)
    if ($IncludeOptional) { $dlArgs += '--include-optional' }
    Invoke-Action "下載模型到 $comfyQwenRoot 與 index-tts\checkpoints" {
        & $projVenvPy @dlArgs
        if ($LASTEXITCODE) { Write-Warning '部分模型未完成，請看上方訊息後重新執行本腳本。' }
    }
}

if ($DryRun) { Write-Host "`n以上為計畫，未做任何變更。移除 -DryRun 以實際執行。"; return }

# 結尾檢查：列出仍缺的項目 ---------------------------------------------------
Write-Host "`n== 安裝結果 =="
$checks = @(
    @{ 名稱 = 'WebUI .venv';            路徑 = $projVenvPy },
    @{ 名稱 = 'ComfyUI 本體';           路徑 = (Join-Path $comfyDir 'main.py') },
    @{ 名稱 = 'Qwen3-TTS .venv';        路徑 = (Join-Path $qwenVenv 'Scripts\python.exe') },
    @{ 名稱 = 'Qwen3-TTS 節點';         路徑 = (Join-Path $qwenNodeDir 'nodes.py') },
    @{ 名稱 = 'IndexTTS 程式';          路徑 = (Join-Path $indexDir 'indextts') },
    @{ 名稱 = 'IndexTTS 模型';          路徑 = (Join-Path $indexDir 'checkpoints\config.yaml') }
)
$未完成 = 0
foreach ($c in $checks) {
    if (Test-Path $c.路徑) { Write-Host "  [OK]   $($c.名稱)" -ForegroundColor Green }
    else { Write-Host "  [缺少] $($c.名稱)  ($($c.路徑))" -ForegroundColor Yellow; $未完成++ }
}
if ($未完成 -eq 0) {
    Write-Host "`n全部就緒。接著執行 python scripts\download_models.py --check 確認模型完整，再雙擊 run_webui.bat。"
} else {
    Write-Host "`n有 $未完成 項未完成，請依上方訊息處理後重新執行本腳本（已完成的步驟會自動略過）。"
}
