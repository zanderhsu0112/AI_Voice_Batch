"""依 config/models.json 下載或檢查本機所需的模型權重。

用法：
  python scripts/download_models.py --check                 只檢查現況，不下載
  python scripts/download_models.py                         下載必要模型（缺的才下載）
  python scripts/download_models.py --include-optional      連選用模型一起下載
  python scripts/download_models.py --comfy-root "D:\\ComfyUI-Qwen3TTS"

檢查方式：向 Hugging Face 取得每個 repo 的檔案清單與大小，逐一比對本機檔案是否存在且大小相同。
"""

import argparse
import json
import os
import sys
from pathlib import Path

# 專案根目錄（本檔位於 scripts/ 底下）
ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "config" / "models.json"

# 各基底目錄對應的實際位置
INDEX_ROOT_DEFAULT = ROOT / "index-tts"
COMFY_ROOT_DEFAULT = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "ComfyUI-Qwen3TTS"


def 解析目標目錄(entry, index_root, comfy_root):
    """把清單中的 base + subdir 換成本機的實際絕對路徑。"""
    base = {"index-tts": index_root, "comfy": comfy_root}[entry["base"]]
    return base / entry["subdir"]


def 比對遠端檔案(api, repo, target):
    """回傳 (缺少的檔案清單, 大小不符的檔案清單, 遠端檔案總數)。"""
    info = api.model_info(repo, files_metadata=True)
    缺少, 大小不符 = [], []
    遠端 = [s for s in info.siblings if s.rfilename]
    for s in 遠端:
        # .gitattributes 只是 git 的設定，推論用不到，不列入完整性判斷
        if s.rfilename == ".gitattributes":
            continue
        local = target / s.rfilename
        if not local.is_file():
            缺少.append(s.rfilename)
        elif s.size is not None and local.stat().st_size != s.size:
            大小不符.append(s.rfilename)
    return 缺少, 大小不符, len([s for s in 遠端 if s.rfilename != ".gitattributes"])


def 主程式():
    # 讓中文輸出在 Windows 主控台不會亂碼
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="下載或檢查 AI Voice 專案所需模型")
    parser.add_argument("--check", action="store_true", help="只檢查，不下載")
    parser.add_argument("--include-optional", action="store_true", help="連選用模型一起處理")
    parser.add_argument("--index-root", type=Path, default=INDEX_ROOT_DEFAULT, help="IndexTTS 程式目錄")
    parser.add_argument("--comfy-root", type=Path, default=COMFY_ROOT_DEFAULT, help="ComfyUI-Qwen3TTS 目錄")
    args = parser.parse_args()

    try:
        from huggingface_hub import HfApi, snapshot_download
    except ImportError:
        print("缺少 huggingface-hub 套件，請先執行：pip install huggingface-hub")
        return 2

    清單 = json.loads(MANIFEST.read_text(encoding="utf-8"))["models"]
    if not args.include_optional:
        清單 = [m for m in 清單 if m.get("required", True)]

    api = HfApi()
    失敗 = 0
    for m in 清單:
        target = 解析目標目錄(m, args.index_root, args.comfy_root)
        print(f"\n[{m['name']}]  {m['repo']}  -> {target}")
        try:
            缺少, 大小不符, 總數 = 比對遠端檔案(api, m["repo"], target)
        except Exception as e:  # 網路或權限問題：回報但不中斷其他模型
            print(f"  無法取得遠端清單：{e}")
            失敗 += 1
            continue

        if not 缺少 and not 大小不符:
            print(f"  完整（{總數} 個檔案）")
            continue

        print(f"  不完整：缺少 {len(缺少)} 個、大小不符 {len(大小不符)} 個（共 {總數} 個檔案）")
        if args.check:
            for f in (缺少 + 大小不符)[:5]:
                print(f"    - {f}")
            失敗 += 1
            continue

        # 下載：snapshot_download 會跳過已完整的檔案，只補缺少或損毀者
        print("  開始下載（已完成的檔案會略過）…")
        try:
            snapshot_download(repo_id=m["repo"], local_dir=str(target))
            print("  下載完成")
        except Exception as e:
            print(f"  下載失敗：{e}")
            失敗 += 1

    print("\n結果：全部完整" if 失敗 == 0 else f"\n結果：有 {失敗} 項未完成，請看上方訊息")
    return 0 if 失敗 == 0 else 1


if __name__ == "__main__":
    sys.exit(主程式())
