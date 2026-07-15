from __future__ import annotations

import copy
import json
import uuid
from pathlib import PurePosixPath
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


# ComfyUI API 預設位置；可由 batch 腳本的參數覆寫。
DEFAULT_SERVER = "127.0.0.1:8188"


# ComfyUI API 預設埠號，使用者可在 batch 程式用參數覆蓋。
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
    """送出 HTTP JSON 請求並回傳解析後的 JSON。"""
    normalized_server = normalize_server(server)
    url = f"http://{normalized_server}{path}"
    body = None
    headers = {"Accept": "application/json"}

    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = Request(url, data=body, headers=headers, method=method)

    try:
        with urlopen(request, timeout=30) as response:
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


def wait_for_prompt_on_websocket(ws: websocket.WebSocket, prompt_id: str) -> None:
    """透過既有 WebSocket 連線等待指定 prompt 執行完成。"""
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

        # ComfyUI 在目前 prompt 最後一個節點完成後，會送 executing 且 node 為 None。
        if message_type == "executing" and data.get("prompt_id") == prompt_id and data.get("node") is None:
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


def extract_output_paths(history: dict[str, Any]) -> list[str]:
    """從 ComfyUI history 取出輸出檔案路徑字串，供既有批次流程沿用。"""
    output_paths: list[str] = []
    for output_file in extract_output_files(history):
        subfolder = output_file["subfolder"]
        filename = output_file["filename"]
        output_paths.append(str(PurePosixPath(subfolder) / filename) if subfolder else filename)

    return output_paths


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
