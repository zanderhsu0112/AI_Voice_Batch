"""啟動本機專用的 Qwen3-TTS 服務，其他位址沿用原有連線流程。"""

import json
import os
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from app_config import get_app_config


def ready():
    try:
        with urlopen("http://127.0.0.1:8189/system_stats", timeout=2) as response:
            return "system" in json.load(response)
    except (OSError, URLError, ValueError):
        return False


def main():
    script_setting = os.environ.get("AVB_QWEN_START_SCRIPT", "").strip()
    if not script_setting:
        return
    if get_app_config().get("comfy.server") not in ("127.0.0.1:8189", "localhost:8189"):
        return
    if ready():
        return
    # 直接呼叫批次檔背後的腳本，略過批次檔結尾的 pause。
    script = Path(script_setting).expanduser().resolve()
    print(f"Starting ComfyUI with {script} ...", flush=True)
    process = subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        cwd=script.parent,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if ready():
            return
        if process.poll() is not None:
            raise RuntimeError(f"ComfyUI exited with code {process.returncode}")
        time.sleep(1)
    raise TimeoutError("ComfyUI did not become ready on port 8189 within 180 seconds")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        from webui.jobs import job_manager

        job_manager.write_webui_error(str(exc))
        raise
