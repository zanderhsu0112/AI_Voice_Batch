from __future__ import annotations

import argparse
import socket
import sys
import threading
import webbrowser
from pathlib import Path


# 讓本檔可直接以 python src/webui_app.py 執行：把 src 加進匯入路徑。
SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

# 僅綁定本機；Web 控制台不提供遠端存取。
HOST = "127.0.0.1"
DEFAULT_PORT = 8765


def parse_args() -> argparse.Namespace:
    """解析 Web 控制台啟動參數。"""
    parser = argparse.ArgumentParser(description="AI_Voice_Batch Web 控制台（本機專用）")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"HTTP 埠號，預設 {DEFAULT_PORT}")
    parser.add_argument("--no-browser", action="store_true", help="啟動時不自動開啟瀏覽器")
    return parser.parse_args()


def port_available(host: str, port: int) -> bool:
    """檢查埠號是否可綁定，避免 uvicorn 啟動到一半才失敗。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def open_browser_later(url: str) -> None:
    """延遲一秒開啟瀏覽器，讓伺服器先完成啟動。"""
    threading.Timer(1.0, lambda: webbrowser.open(url)).start()


def main() -> None:
    """啟動 Web 控制台伺服器。"""
    args = parse_args()

    if not (1 <= args.port <= 65535):
        print(f"埠號必須介於 1 到 65535：{args.port}")
        sys.exit(1)

    if not port_available(HOST, args.port):
        print(f"埠 {args.port} 已被其他程式占用，無法啟動 Web 控制台。")
        print(f"請改用其他埠號再試一次，例如：run_webui.bat --port {args.port + 1}")
        sys.exit(1)

    # 依賴檢查放在埠檢查之後，訊息才不會混在 traceback 裡。
    try:
        import uvicorn
    except ModuleNotFoundError:
        print("找不到 fastapi / uvicorn 套件，請先安裝依賴：pip install -r requirements.txt")
        sys.exit(1)

    from webui.app import create_app

    url = f"http://{HOST}:{args.port}/"
    print(f"Web 控制台啟動中：{url}（按 Ctrl+C 結束）")

    if not args.no_browser:
        open_browser_later(url)

    uvicorn.run(create_app(), host=HOST, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
