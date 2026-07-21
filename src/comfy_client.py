from __future__ import annotations

import copy
import json
import mimetypes
import uuid
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from app_config import get_app_config

if TYPE_CHECKING:
    # 只供型別註解使用；執行期在 open_websocket 內延遲匯入，缺套件時給中文指引。
    import websocket


# ComfyUI API 預設位置；可由 batch 腳本的參數覆寫。
DEFAULT_SERVER = "127.0.0.1:8188"


class ComfyUIError(RuntimeError):
    """ComfyUI 呼叫失敗時使用的例外。"""


def normalize_server(server: str) -> str:
    """整理 ComfyUI server 位址，讓後續組 URL 時格式一致。"""
    server = server.strip().rstrip("/")
    if server.startswith("http://"):
        return server.removeprefix("http://")
    if server.startswith("https://"):
        return server.removeprefix("https://")
    return server


def http_json(server: str, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """送出 HTTP JSON 請求並回傳解析後的 JSON；逾時秒數由 app_config 的 comfy.timeout_seconds 控制。"""
    normalized_server = normalize_server(server)
    url = f"http://{normalized_server}{path}"
    body = None
    headers = {"Accept": "application/json"}

    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = Request(url, data=body, headers=headers, method=method)

    try:
        with urlopen(request, timeout=get_app_config().get("comfy.timeout_seconds")) as response:
            response_body = response.read().decode("utf-8")
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise ComfyUIError(f"HTTP {error.code} {path}: {detail}") from error
    except URLError as error:
        raise ComfyUIError(f"無法連線到 ComfyUI {url}: {error.reason}") from error

    if not response_body:
        return {}

    try:
        return json.loads(response_body)
    except json.JSONDecodeError as error:
        raise ComfyUIError(f"ComfyUI 回傳不是合法 JSON: {response_body[:500]}") from error


def post_prompt(server: str, workflow: dict[str, Any], client_id: str) -> str:
    """POST workflow 到 /prompt，回傳 prompt_id。"""
    response = http_json(server, "POST", "/prompt", {"prompt": workflow, "client_id": client_id})
    prompt_id = response.get("prompt_id")
    if not prompt_id:
        raise ComfyUIError(f"/prompt 回傳缺少 prompt_id: {response}")
    return str(prompt_id)


def open_websocket(server: str, client_id: str) -> websocket.WebSocket:
    """先建立 /ws 連線，避免送出 prompt 後漏接快速完成的事件。"""
    normalized_server = normalize_server(server)
    ws_url = f"ws://{normalized_server}/ws?clientId={quote(client_id)}"

    try:
        import websocket

        # 模型首次下載或載入可能很久，批次流程需要等到 ComfyUI 回報 prompt 完成。
        return websocket.create_connection(ws_url, timeout=3600)
    except ModuleNotFoundError as error:
        raise ComfyUIError("需要安裝 websocket-client 才能連線到 ComfyUI") from error
    except Exception as error:
        raise ComfyUIError(f"無法連線到 ComfyUI WebSocket {ws_url}: {error}") from error


# UX3.2：相位標記用的模組級掛鉤。用掛鉤而非改 run_workflow 簽章，
# 是為了讓 src/engines/* 完全不必更動（引擎介面維持原狀）。
_execution_start_hook: Callable[[str], None] | None = None


def set_execution_start_hook(hook: Callable[[str], None] | None) -> None:
    """註冊「ComfyUI 開始執行某個 prompt」時要呼叫的回呼；傳 None 取消註冊。"""
    global _execution_start_hook
    _execution_start_hook = hook


def _notify_execution_start(prompt_id: str) -> None:
    """通知掛鉤；回呼自身的例外絕不可影響生成流程。"""
    hook = _execution_start_hook
    if hook is None:
        return
    try:
        hook(prompt_id)
    except Exception:  # noqa: BLE001 - 進度回報失敗不得中斷生成
        pass


def wait_for_prompt_on_websocket(ws: websocket.WebSocket, prompt_id: str) -> None:
    """透過既有 WebSocket 連線等待指定 prompt 執行完成。"""
    notified = False
    while True:
        raw_message = ws.recv()
        if isinstance(raw_message, bytes):
            continue

        try:
            message = json.loads(raw_message)
        except json.JSONDecodeError:
            continue

        message_type = message.get("type")
        data = message.get("data", {})

        if message_type == "execution_error" and data.get("prompt_id") == prompt_id:
            node_id = data.get("node_id", "")
            error_message = data.get("exception_message", data)
            raise ComfyUIError(f"ComfyUI workflow 執行失敗 node={node_id}: {error_message}")

        if message_type == "executing" and data.get("prompt_id") == prompt_id:
            # UX3.2：第一則 executing＝ComfyUI 已接手並開始跑這張圖（模型載入發生在節點內部，
            # 因此這裡只敢說「已開始執行」，不宣稱「模型已載入完成」）。
            if not notified:
                notified = True
                _notify_execution_start(prompt_id)
            # ComfyUI 在目前 prompt 最後一個節點完成後，會送 executing 且 node 為 None。
            if data.get("node") is None:
                return


def wait_for_prompt(server: str, client_id: str, prompt_id: str) -> None:
    """透過 /ws 等待指定 prompt 執行完成。"""
    ws = open_websocket(server, client_id)
    try:
        wait_for_prompt_on_websocket(ws, prompt_id)
    finally:
        ws.close()


def get_history(server: str, prompt_id: str) -> dict[str, Any]:
    """查詢 /history/{prompt_id} 並回傳該 prompt 的 history。"""
    response = http_json(server, "GET", f"/history/{quote(prompt_id)}")
    history = response.get(prompt_id)
    if not isinstance(history, dict):
        raise ComfyUIError(f"/history/{prompt_id} 找不到輸出結果: {response}")
    return history


def replace_workflow_fields(
    workflow: dict[str, Any],
    text: str,
    filename_prefix: str,
    extra_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """複製 workflow，遞迴替換文字、檔名前綴與額外指定的 input 欄位。"""
    workflow_copy = copy.deepcopy(workflow)
    replacements: dict[str, Any] = {
        "text": text,
        "filename_prefix": filename_prefix,
    }
    if extra_inputs:
        replacements.update(extra_inputs)

    def replace_value(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: replacements[key] if key in replacements else replace_value(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [replace_value(item) for item in value]
        return value

    replaced_workflow = replace_value(workflow_copy)
    if not isinstance(replaced_workflow, dict):
        raise ComfyUIError("workflow 替換後不是 JSON object")
    return replaced_workflow


def extract_output_files(history: dict[str, Any]) -> list[dict[str, str]]:
    """從 ComfyUI history 取出輸出檔資訊，保留 /view 下載需要的欄位。"""
    output_files: list[dict[str, str]] = []
    outputs = history.get("outputs", {})
    if not isinstance(outputs, dict):
        return output_files

    for node_output in outputs.values():
        if not isinstance(node_output, dict):
            continue

        for output_key in ("audio", "images", "videos", "gifs"):
            items = node_output.get(output_key, [])
            if not isinstance(items, list):
                continue

            for item in items:
                if not isinstance(item, dict):
                    continue

                filename = item.get("filename")
                if not filename:
                    continue

                subfolder = str(item.get("subfolder", "")).strip("/")
                output_files.append(
                    {
                        "filename": str(filename),
                        "subfolder": subfolder,
                        "type": str(item.get("type", "output") or "output"),
                        "kind": output_key,
                    }
                )

    return output_files


def download_output_file(server: str, output_file: dict[str, str]) -> bytes:
    """透過 ComfyUI /view 下載單一輸出檔的原始位元組。"""
    normalized_server = normalize_server(server)
    query = urlencode(
        {
            "filename": output_file["filename"],
            "subfolder": output_file.get("subfolder", ""),
            "type": output_file.get("type", "output") or "output",
        }
    )
    url = f"http://{normalized_server}/view?{query}"

    try:
        with urlopen(url, timeout=60) as response:
            return response.read()
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise ComfyUIError(f"HTTP {error.code} /view: {detail}") from error
    except URLError as error:
        raise ComfyUIError(f"無法下載 ComfyUI 輸出檔 {url}: {error.reason}") from error


def get_input_file_size(server: str, filename: str) -> int | None:
    """查詢 ComfyUI input 目錄同名檔的大小；檔案不存在時回傳 None。

    供上傳前防呆：同名同大小→沿用不重傳；同名不同大小→由呼叫端報錯（不覆蓋）。
    """
    normalized_server = normalize_server(server)
    query = urlencode({"filename": filename, "type": "input", "subfolder": ""})
    url = f"http://{normalized_server}/view?{query}"

    try:
        with urlopen(url, timeout=get_app_config().get("comfy.timeout_seconds")) as response:
            content_length = response.getheader("Content-Length")
            if content_length is not None:
                return int(content_length)
            return len(response.read())
    except HTTPError as error:
        if error.code == 404:
            return None
        detail = error.read().decode("utf-8", errors="replace")
        raise ComfyUIError(f"HTTP {error.code} /view(input): {detail}") from error
    except URLError as error:
        raise ComfyUIError(f"無法查詢 ComfyUI input 檔案 {url}: {error.reason}") from error


def upload_input_file(server: str, filename: str, data: bytes) -> None:
    """以 multipart 形式 POST /upload/image，把檔案送進 ComfyUI input 目錄（音訊檔亦走此端點）。

    ComfyUI 對重名檔預設會自動改名，因此上傳後驗證回傳檔名必須與要求一致，
    不一致代表發生非預期的重名衝突，直接報錯避免 LoadAudio 吃錯檔。
    """
    normalized_server = normalize_server(server)
    boundary = f"----avb-{uuid.uuid4().hex}"
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    body = (
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
        + data
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    request = Request(
        f"http://{normalized_server}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=get_app_config().get("comfy.timeout_seconds")) as response:
            response_body = response.read().decode("utf-8")
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise ComfyUIError(f"HTTP {error.code} /upload/image: {detail}") from error
    except URLError as error:
        raise ComfyUIError(f"無法上傳檔案到 ComfyUI {normalized_server}: {error.reason}") from error

    try:
        payload = json.loads(response_body) if response_body else {}
    except json.JSONDecodeError as error:
        raise ComfyUIError(f"/upload/image 回傳不是合法 JSON: {response_body[:500]}") from error

    returned_name = str(payload.get("name", ""))
    if returned_name and returned_name != filename:
        raise ComfyUIError(
            f"ComfyUI 將上傳檔改名為 {returned_name}（原要求 {filename}），"
            "疑似 input 目錄重名衝突，已中止以避免使用錯誤的 reference。"
        )


def run_workflow(server: str, workflow: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """完整執行一次 workflow，回傳 prompt_id 與 history。"""
    client_id = str(uuid.uuid4())
    ws = open_websocket(server, client_id)
    try:
        prompt_id = post_prompt(server, workflow, client_id)
        wait_for_prompt_on_websocket(ws, prompt_id)
    finally:
        ws.close()

    return prompt_id, get_history(server, prompt_id)
