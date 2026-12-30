# 新電腦安裝指南

本文說明如何在另一台 Windows 電腦上，從版本庫把 AI Voice 專案準備到可以使用。

## 1. 版本庫內與版本庫外的內容

| 內容 | 位置 | 如何取得 |
|---|---|---|
| 專案程式、Web 控制台、工作流 JSON、文件 | 版本庫 | `git clone` |
| 安裝腳本、依賴鎖定清單、外部元件版本 | `scripts/setup_machine.ps1`、`config/comfy_qwen3tts.lock.txt`、`config/external_versions.json` | `git clone` |
| 專案 `.venv`（WebUI） | 專案根目錄 | 腳本建立 |
| ComfyUI 本體 | `%USERPROFILE%\ComfyUI-Installs\ComfyUI\ComfyUI` | 腳本依固定版本 clone |
| Qwen3-TTS 環境與節點 | `%USERPROFILE%\ComfyUI-Qwen3TTS` | 腳本建立 `.venv`，並依固定版本 clone 節點 |
| IndexTTS 程式（`index-tts/`） | 專案根目錄 | 腳本依固定版本 clone |
| 模型權重（約 12.5 GB 必要） | `index-tts\checkpoints`、`ComfyUI-Qwen3TTS\models\TTS\Qwen` | 腳本從 Hugging Face 下載 |
| 本機設定（`config/app_config.json`、`config/local_env.bat`） | 不進版本庫 | 腳本從範本產生 |
| 語音參考音檔、製作資料、產出音訊（`data/`、`out/`、`logs/`） | 不在此流程內 | 需從原機器另行備份，見第 6 節 |

## 2. 前置工具

1. **NVIDIA 顯示卡與驅動程式**：需支援 CUDA 13.0（torch 使用 cu130 版本）。
2. **Git**：`winget install Git.Git`
3. **Python 3.12**：Qwen3-TTS 環境需要（`py -3.12` 必須可用）。
4. **Python 3.10 以上**：專案 `.venv` 使用。
5. **uv**：`winget install astral-sh.uv`。IndexTTS 會用 uv 建立 Python 3.10 環境。

## 3. 一鍵準備

在專案根目錄執行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_machine.ps1
```

腳本依序做：

1. 檢查 python、git、uv、Python 3.12。
2. 建立專案 `.venv`，安裝 CUDA 版 torch 2.11.0 與 `requirements.txt`。
3. 從範本建立 `config/app_config.json` 與 `config/local_env.bat`（已存在則不覆蓋）。
4. 依 `config/external_versions.json` 的固定版本 clone ComfyUI 本體（已存在則略過）。
5. 建立 `ComfyUI-Qwen3TTS\.venv`（Python 3.12），依 `config/comfy_qwen3tts.lock.txt` 安裝套件，並 clone Qwen3-TTS 節點至 `custom_nodes\qwen3-tts`。
6. 依固定版本 clone IndexTTS 並執行 `uv sync`。
7. 呼叫 `scripts/download_models.py` 下載模型，已完整的檔案會略過。

最後會列出各項是否就緒。未完成的項目修正後，重新執行腳本即可；已完成的步驟會自動略過。

常用參數：

- `-DryRun`：只列出計畫，不做任何變更。建議第一次先用這個參數看一遍。
- `-IncludeOptional`：連 1.7B Base、1.7B CustomVoice 一起下載（各約 4.5 GB，目前工作流未使用）。
- `-InstallRoot "D:\AI"`：把新安裝的 ComfyUI 與 Qwen3-TTS 環境放到其他目錄（預設為使用者目錄）。
- `-ComfyCoreDir "D:\ComfyUI\ComfyUI"`：**已經裝好 ComfyUI 的機器用這個**。指定含 `main.py` 的目錄後不會再 clone，路徑會寫入 `config\local_env.bat` 的 `AVB_COMFY_CORE`。
- `-QwenRoot "D:\ComfyUI-Qwen3TTS"`：指定既有的 Qwen3-TTS 目錄（含 `.venv`、`custom_nodes`、`models`），寫入 `AVB_QWEN_ROOT`。

路徑設定的規則：
- 腳本只更新它負責的鍵（`AVB_COMFY_CORE`、`AVB_QWEN_ROOT`），`config\local_env.bat` 裡手動加的其他設定會保留。
- 已經寫入的鍵不會被覆蓋，除非再次執行時明確帶了對應參數。
- `start_indextts.ps1` 會讀取這兩個環境變數，沒有設定時使用預設位置。
- `-TorchIndexUrl`：torch 的索引網址，預設為 cu130。
- `-SkipComfy`、`-SkipIndexTTS`、`-SkipModels`：略過對應步驟。

## 4. 檢查

```powershell
python scripts\download_models.py --check
```

三個必要模型都應顯示「完整」。若要連選用模型一起檢查，加上 `--include-optional`；選用模型預設不會下載，所以那時會顯示未完成，屬正常情況。

## 5. 啟動

1. IndexTTS 與 ComfyUI 節點：`start_indextts.ps1`。第一次執行會建立 `avb_index` 節點的 Junction。
2. Web 控制台：雙擊 `run_webui.bat`，預設位址 `http://127.0.0.1:8189`。`run_webui.bat` 會優先使用 conda 的 `qwen3-tts` 環境，找不到時改用專案 `.venv`。

第一次推論時，IndexTTS 會自動下載 `hf_cache` 內的輔助模型（w2v-bert、bigvgan、semantic codec、campplus），需要網路。

## 6. 不會隨版本庫移動的資料

以下內容**不在本流程內**，要換機器時需另行備份，例如用外接硬碟或私有雲端：

- `data/ref_audio/`：參考音檔。
- `data/*.csv`、`data/*.json`：角色、台詞、批次與佇列紀錄。
- `out/`、`logs/`：生成的音訊與紀錄。

## 7. 已知限制

- 目前只完成「計畫模式」（`-DryRun`）的實測與腳本語法檢查，**完整安裝尚未在乾淨電腦上跑過**。
- 外部元件的版本是經驗證過的固定提交。升級時要修改 `config/external_versions.json` 並重新測試。
- `start_indextts.ps1` 的 ComfyUI 路徑仍是使用者目錄下的固定位置。
