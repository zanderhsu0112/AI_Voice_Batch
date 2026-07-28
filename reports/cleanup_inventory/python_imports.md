# Python import 與入口關係

> 由 `tools/cleanup_inventory.py` 靜態 AST 產生；動態 import 仍需人工覆核。

| 模組 | 內部 imports | 外部／標準庫 imports |
|---|---|---|
| `app_config` | — | `__future__`, `json`, `os`, `pathlib`, `typing` |
| `batch_generate_from_profile` | `app_config`, `comfy_client`, `engines`, `pipeline_common` | `__future__`, `argparse`, `csv`, `datetime`, `json`, `pathlib`, `traceback`, `typing` |
| `batch_voice_design` | `app_config`, `comfy_client`, `engines`, `pipeline_common`, `voice_design_rules` | `__future__`, `argparse`, `csv`, `datetime`, `json`, `pathlib`, `traceback`, `typing` |
| `clone_preview` | `app_config`, `comfy_client`, `engines`, `pipeline_common`, `webui.security` | `__future__`, `argparse`, `csv`, `datetime`, `hashlib`, `json`, `pathlib`, `soundfile`, `traceback`, `typing` |
| `comfy_client` | `app_config` | `__future__`, `collections.abc`, `copy`, `json`, `mimetypes`, `typing`, `urllib.error`, `urllib.parse`, `urllib.request`, `uuid`, `websocket` |
| `engines.__init__` | `engines.base`, `engines.registry` | `__future__` |
| `engines.base` | — | `__future__`, `abc`, `dataclasses`, `pathlib` |
| `engines.comfy_workflow` | `comfy_client`, `engines.base`, `engines.qwen3_comfy` | `__future__`, `copy`, `json`, `pathlib`, `typing` |
| `engines.qwen3_comfy` | `app_config`, `comfy_client`, `engines.base`, `pipeline_common` | `__future__`, `hashlib`, `json`, `pathlib`, `shutil`, `soundfile`, `typing`, `uuid` |
| `engines.registry` | `engines.base`, `engines.comfy_workflow`, `engines.qwen3_comfy` | `__future__`, `dataclasses`, `json`, `os`, `pathlib`, `typing` |
| `engines.stub_api_engine` | `engines.base`, `pipeline_common` | `__future__`, `pathlib` |
| `pipeline_common` | `webui.trash` | `__future__`, `hashlib`, `pathlib`, `re`, `typing`, `wave` |
| `run_pipeline` | `app_config`, `comfy_client`, `engines.registry` | `__future__`, `argparse`, `collections`, `csv`, `datetime`, `hashlib`, `html`, `importlib.util`, `json`, `os`, `pathlib`, `shutil`, `subprocess`, `sys`, `typing`, `urllib.error`, `urllib.request`, `uuid`, `wave` |
| `test_one_line` | — | `__future__`, `pathlib`, `qwen_tts`, `soundfile`, `torch` |
| `voice_design_rules` | — | `__future__` |
| `webui.__init__` | — | — |
| `webui.app` | `app_config`, `engines.base`, `engines.registry`, `pipeline_common`, `run_pipeline`, `webui.character_rename`, `webui.csv_store`, `webui.jobs`, `webui.projects`, `webui.ref_audio`, `webui.scan`, `webui.security`, `webui.settings`, `webui.storage`, `webui.trash` | `__future__`, `asyncio`, `contextlib`, `csv`, `datetime`, `fastapi`, `fastapi.responses`, `json`, `mimetypes`, `os`, `pathlib`, `stat`, `typing` |
| `webui.character_rename` | `pipeline_common`, `webui.csv_store`, `webui.projects` | `__future__`, `csv`, `dataclasses`, `os`, `pathlib`, `re`, `threading`, `typing`, `unicodedata`, `uuid` |
| `webui.csv_store` | `voice_design_rules` | `__future__`, `csv`, `dataclasses`, `datetime`, `os`, `pathlib`, `shutil`, `src.voice_design_rules`, `typing`, `unicodedata`, `uuid` |
| `webui.jobs` | `webui.trash` | `__future__`, `asyncio`, `collections`, `csv`, `datetime`, `inspect`, `json`, `os`, `pathlib`, `secrets`, `signal`, `subprocess`, `sys`, `threading`, `traceback`, `typing`, `urllib.request`, `uuid` |
| `webui.projects` | — | `__future__`, `copy`, `csv`, `datetime`, `json`, `os`, `pathlib`, `shutil`, `threading`, `typing`, `unicodedata`, `uuid` |
| `webui.ref_audio` | `pipeline_common`, `webui.security` | `__future__`, `email`, `email.parser`, `hashlib`, `io`, `numpy`, `os`, `pathlib`, `shutil`, `soundfile`, `subprocess`, `typing`, `uuid` |
| `webui.scan` | `pipeline_common`, `webui.trash` | `__future__`, `collections`, `csv`, `hashlib`, `json`, `os`, `pathlib`, `re`, `soundfile`, `typing`, `uuid` |
| `webui.security` | — | `__future__`, `pathlib`, `typing` |
| `webui.settings` | — | `__future__`, `json`, `os`, `pathlib`, `typing` |
| `webui.storage` | `app_config`, `webui.scan` | `__future__`, `datetime`, `os`, `pathlib`, `shutil`, `typing` |
| `webui.trash` | `pipeline_common`, `webui.csv_store`, `webui.security` | `__future__`, `datetime`, `hashlib`, `json`, `os`, `pathlib`, `shutil`, `typing`, `uuid` |
| `webui_app` | `webui.app` | `__future__`, `argparse`, `pathlib`, `socket`, `sys`, `threading`, `uvicorn`, `webbrowser` |

## 執行入口

```text
run_webui.bat → src/webui_app.py → uvicorn → webui.app:create_app
run_pipeline.bat → src/run_pipeline.py → 六個 CLI 子指令
voice-design → src/batch_voice_design.py → engines → comfy_client
production → src/batch_generate_from_profile.py → engines → comfy_client
Web clone preview job → src/clone_preview.py → engines → comfy_client
```

## 靜態解析警告

- 無 Python AST parse error。
