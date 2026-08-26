# 量測專案檔案樹規模與掃描耗時。
#
# 用途：檔案數量瘦身的紅燈訊號指標。所有走檔案樹的工具（ripgrep／Glob／
# 編輯器索引／防毒即時掃描）耗時與檔案數成正比；git 因對 .gitignore 目錄
# 剪枝而不受影響，故無法用 git status 當指標。
#
# 用法：
#   powershell -File scripts\measure_tree.ps1
#
# 基線（2026-08-12，瘦身前）：35,658 檔 / 22.4s，其中 .tmp 佔 34,630 檔。

param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot)
)

$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
$files = Get-ChildItem $Root -Recurse -File -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notmatch '\\\.git\\' }
$stopwatch.Stop()

$total = $files.Count
$tmp = ($files | Where-Object { $_.FullName -notmatch '\\\.tmp\\' }).Count
$elapsed = [math]::Round($stopwatch.Elapsed.TotalSeconds, 1)

"專案根目錄 : $Root"
"總檔案數   : $total  (排除 .git)"
"扣除 .tmp  : $tmp"
"掃描耗時   : ${elapsed}s"

# 依目錄列出前幾大檔案數來源，方便定位新的累積點。
$files | Group-Object { ($_.FullName.Substring($Root.Length).TrimStart('\') -split '\\')[0] } |
    Sort-Object Count -Descending |
    Select-Object -First 8 @{ n = '目錄'; e = { $_.Name } }, @{ n = '檔案數'; e = { $_.Count } } |
    Format-Table -AutoSize
