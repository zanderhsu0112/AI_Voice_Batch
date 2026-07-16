# SETUP — 新電腦從零到聽見第一個 wav

> 適用：Windows 10/11。目標：`git clone` → 環境就緒 → `check`（doctor）全綠 → 生成第一個 wav。
> 全程約 30–60 分鐘（多數時間在下載模型）。

---

## 前置需求

| 項目 | 說明 |
|---|---|
| Git | https://git-scm.com/ |
| Anaconda 或 Miniconda | https://www.anaconda.com/download （裝到預設位置即可，`run_webui.bat` 會自動搜尋 PATH、LOCALAPPDATA、USERPROFILE、ProgramData 下的安裝） |
| ComfyUI（桌面版或可攜版）＋ Qwen3-TTS 自訂節點包 | 可裝在**本機或區網另一台機器**；節點包需提供 `Qwen3TTSLoader`／`Qwen3TTSVoiceDesign`／`Qwen3TTSVoiceClone` 等節點 |
| （選用）NVIDIA GPU | 冒煙測試本機直跑 Qwen3-TTS 時使用；兩階段管線的生成負載在 ComfyUI 那端 |

---

## 第 1 步：取得專案

```powershell
git clone <你的 repo 位址> AI_Voice_Batch
cd AI_Voice_Batch
```

**失敗排解**：`git` 不是內部或外部命令 → 未安裝 Git 或未加入 PATH，重裝時勾選「Git from the command line」。

## 第 2 步：建立 conda 環境（使用 environment.yml 鎖版）

```powershell
conda env create -f environment.yml
conda activate qwen3-tts
```

> **為什麼用 environment.yml 而不是完整 pip freeze**：本檔鎖定 Python 版本與所有「直接依賴」的實測版本，重現性足夠；不鎖數百個轉依賴，避免跨平台或不同 CUDA 機器時反而安裝失敗。`requirements.txt` 保留為不鎖版的後備（`pip install -r requirements.txt`）。

**失敗排解**：
- `conda` 不是命令 → 用「Anaconda Prompt」執行，或重開 PowerShell。
- 環境已存在 → `conda env remove -n qwen3-tts` 後重建。
- pip 安裝逾時 → 重跑一次 `conda env update -f environment.yml`（可續傳）。

## 第 3 步：（有 NVIDIA GPU 才需要）改裝 CUDA 版 torch

`environment.yml` 直裝的 `torch` 是 CPU 版，只影響「單句冒煙測試」速度，兩階段管線不受影響。要在本機 GPU 跑冒煙測試時：

```powershell
conda activate qwen3-tts
pip uninstall -y torch
pip install torch --index-url https://download.pytorch.org/whl/cu128
```

（`cu128` 依你的 CUDA 版本調整，見 https://pytorch.org/get-started/locally/ ）

## 第 4 步：機器設定（config/app_config.json）

ComfyUI 在**本機預設埠（8000/8188/8189/8190）**時可跳過本步——內建預設會自動偵測。

其他情況（不同埠、不同安裝位置、區網另一台機器）：

```powershell
copy config\app_config.example.json config\app_config.json
notepad config\app_config.json
```

- 每個欄位的中文說明就寫在檔案裡（`_` 開頭的鍵）；留 `null` ＝使用內建預設。
- 常見兩種改法：
  - **指定位址**：`"server": "192.168.1.50:8188"`
  - **加探測位址**：`"probe_hosts": ["127.0.0.1:8188", "192.168.1.50:8188"]`
- 也可以之後在 Web 控制台的 工具抽屜 →「連線與路徑」用表單設定（含「測試連線與上傳」按鈕）。

**安全註記**：webui 只綁 `127.0.0.1` 不對外；但把 ComfyUI 位址指向別台機器屬對外連線（ComfyUI API 無認證），僅建議在可信任區網內使用。

## 第 5 步：啟動 ComfyUI 並跑 doctor（check）

先啟動 ComfyUI（本機或遠端那台），確認其已安裝 Qwen3-TTS 節點包，然後：

```powershell
run_pipeline.bat check
```

逐區確認：

| 區塊 | 應該看到 |
|---|---|
| ComfyUI | `[OK] server: ...`、queue 狀態、`[OK] ref 上傳（http）round-trip 正常／就緒` |
| Workflows | 兩份 workflow JSON `[OK]` |
| CSV | 三張表 `[OK]`（新專案的 ref wav 警告屬正常，定音後消失） |
| 環境與依賴 | Python／conda 環境／必要依賴全 `[OK]` |
| 設定 | 每一項設定的生效值與來源層（CLI／環境變數／config 檔／內建預設） |

**失敗排解**：
- `找不到可連線的 ComfyUI` → ComfyUI 沒開；或埠不在探測清單 → 回第 4 步設定 `server`／`probe_hosts`；防火牆擋區網 → 在 ComfyUI 那台放行埠。
- `ref 上傳（http）round-trip 失敗` → ComfyUI 版本過舊不支援 `/upload/image` → 把 `ref_upload_mode` 改 `"copy"` 並填 `input_dir`（僅限 ComfyUI 在本機時可用）。
- `缺依賴 ...` → 依訊息在 `qwen3-tts` 環境內 `pip install -r requirements.txt`。
- workflow `[缺檔]` → 確認 clone 完整，`workflows/` 下應有兩份 JSON。

## 第 6 步：啟動 Web 控制台

```powershell
run_webui.bat
```

瀏覽器自動開 `http://127.0.0.1:8765/`。首次啟動若尚未建立機器設定檔，總覽會顯示引導橫幅，可直達「連線與路徑」。

**失敗排解**：
- 停在「找不到 conda」→ 依畫面中文指引確認 Anaconda 安裝位置。
- 埠被占用 → `run_webui.bat --port 8766`。

## 第 7 步：冒煙測試（聽見第一個 wav）

二選一：

- **走兩階段管線（建議，驗證 ComfyUI 全鏈路）**：在 Web 控制台按「＋ 新增角色」，精靈四步（命名→描述＋試音句→生成試聽→定音），過程會經 ComfyUI 生成候選 wav 並可直接試聽。
- **本機單句冒煙（需 torch＋qwen-tts，首次會下載模型）**：工具抽屜 → 維護 →「開始冒煙測試」，或 CLI：`python src\test_one_line.py`，輸出 `out\test_one_line.wav`。

**失敗排解**：
- 生成報「音訊過長，疑似生成雜音」→ 屬防呆機制，重跑該句即可（seed 固定、已成品不會被覆蓋）。
- 冒煙測試拒絕啟動 → `out\test_one_line.wav` 已存在（不覆蓋規則），移走舊檔再試。

---

## 完成檢查清單

- [ ] `run_pipeline.bat check` 無 `[失敗]`／`[缺檔]`／`[缺依賴]`
- [ ] Web 控制台可開啟、「測試連線與上傳」通過
- [ ] 聽見第一個 wav（精靈候選或 `out\test_one_line.wav`）
