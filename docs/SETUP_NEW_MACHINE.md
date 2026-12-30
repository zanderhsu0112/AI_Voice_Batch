# 新電腦安裝指南

本文說明如何在另一台 Windows 電腦上，從版本庫把 AI Voice 專案準備到可以使用。

## 1. 版本庫內與版本庫外的內容

| 內容 | 位置 | 如何取得 |
|---|---|---|
| 專案程式、Web 控制台、工作流 JSON、文件 | 版本庫 | `git clone` |
| 依賴清單、設定範本（`*.example.*`） | 版本庫 | `git clone` |
| 安裝與下載腳本 | `scripts/setup_machine.ps1`、`scripts/download_models.py` | `git clone` |
| 模型權重（約 12.5 GB 必要） | `index-tts/checkpoints`、ComfyUI 的 `models/TTS/Qwen` | 腳本從 Hugging Face 下載 |
| IndexTTS 程式（`index-tts/`） | 不在版本庫內 | 腳本從上游 GitHub 取得 |
| ComfyUI 本體與 Qwen3-TTS 節點 | 不在版本庫內 | 見第 2 節 |
| 本機設定（`config/app_config.json`、`config/local_env.bat`） | 不進版本庫 | 腳本從範本產生 |
| 語音參考音檔、製作資料、產出音訊（`data/`、`out/`、`logs/`） | 不在此流程內 | 需從原機器另行備份，見第 6 節 |

## 2. 前置工具

1. **NVIDIA 顯示卡與驅動程式**：IndexTTS 與 Qwen3-TTS 都需要 CUDA。
2. **Git**：`winget install Git.Git`
3. **Python 3.10 以上**：用於專案依賴與下載腳本。
4. **uv**：`winget install astral-sh.uv`。IndexTTS 會用 uv 建立 Python 3.10 環境。
5. **ComfyUI 與 Qwen3-TTS 節點**（需手動）：
   - ComfyUI 本體：預期路徑為 `%USERPROFILE%\ComfyUI-Installs\ComfyUI\ComfyUI\main.py`。`start_indextts.ps1` 目前寫死此路徑。
   - Qwen3-TTS 獨立環境：預期目錄為 `%USERPROFILE%\ComfyUI-Qwen3TTS`，內含 `.venv`（Python 3.12）、`custom_nodes\qwen3-tts`、`models\TTS\Qwen`。可以從原機器複製 `custom_nodes\qwen3-tts` 目錄，並用 `requirements.lock.txt` 建立 `.venv`。
   - 原機器上的 `start_qwen3tts.ps1` 也寫死了 `C:/Users/zander.hsu/...` 的 ComfyUI 路徑。複製到新電腦後，要把那一行改成新電腦的實際路徑。

## 3. 一鍵準備

在專案根目錄執行：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_machine.ps1
```

腳本依序做：

1. 檢查 python、git、uv 是否可用。
2. `pip install -r requirements.txt`。
3. 從範本建立 `config/app_config.json` 與 `config/local_env.bat`（已存在則不覆蓋）。
4. 若沒有 `index-tts/`，從上游 clone 並執行 `uv sync`。
5. 呼叫 `scripts/download_models.py` 下載模型，已完整的檔案會略過。

常用參數：

- `-IncludeOptional`：連 1.7B Base、1.7B CustomVoice 一起下載（各約 4.5 GB，目前工作流未使用）。
- `-ComfyRoot "D:\ComfyUI-Qwen3TTS"`：Qwen3-TTS 目錄不在預設位置時指定。
- `-SkipIndexTTS`、`-SkipModels`：略過對應步驟。

## 4. 檢查

```powershell
python scripts\download_models.py --check
```

每個模型都應顯示「完整」。若顯示不完整，直接重新執行 `download_models.py` 即可補齊。

## 5. 啟動

1. IndexTTS 與 ComfyUI 節點：`start_indextts.ps1`。第一次執行會建立 `avb_index` 節點的 Junction。
2. Web 控制台：雙擊 `run_webui.bat`，預設位址 `http://127.0.0.1:8189`。

第一次推論時，IndexTTS 會自動下載 `hf_cache` 內的輔助模型（w2v-bert、bigvgan、semantic codec、campplus），需要網路。

## 6. 不會隨版本庫移動的資料

以下內容**不在本流程內**，要換機器時需另行備份，例如用外接硬碟或私有雲端：

- `data/ref_audio/`：參考音檔。
- `data/*.csv`、`data/*.json`：角色、台詞、批次與佇列紀錄。
- `out/`、`logs/`：生成的音訊與紀錄。

## 7. 已知限制

- 腳本在目前這台電腦上只跑過模型檢查，沒有在乾淨的電腦上做完整安裝測試。
- ComfyUI 本體與 Qwen3-TTS 節點的來源未寫入版本庫，仍需人工搬移。
- `start_indextts.ps1` 與 `start_qwen3tts.ps1` 的 ComfyUI 路徑寫死，換機器時需要修改。
