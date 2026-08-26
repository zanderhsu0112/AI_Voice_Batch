'''儲存空間盤點與安全回收：量測各消耗點大小、判定可回收量，並執行回收。

設計原則（STORAGE_TASKS.md §3–§4）：
- 盤點（report）路徑保證唯讀：只用 stat／os.walk 取大小，絕不刪除或移動。
- 音訊回收（B2／B3／B4）一律呼叫 trash.py 移入 out/trash/，本模組不自寫音訊移動或刪除；
  除 trash.py 清空外，全專案不得對音訊 unlink／覆寫（AGENTS.md 紅線）。
- 唯一的直接刪除路徑是 clear_caches（B0），且只刪非音訊、可再生的快取，並以副檔名防呆
  絕不碰音訊。
- 「使用中 vs 未選用」以 CSV 交叉比對判定，重用 AudioScanner 的 CSV 讀取與路徑正規化。
'''

from __future__ import annotations

import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from webui.scan import AudioScanner

# 掃描時當作「快取根目錄」略過的目錄名稱，避免深入巨量外部依賴。
# `.tmp` 是 pytest 測試工作區，單獨由 _test_workspace_breakdown() 量測；不剪枝的話
# _cache_targets() 會走進數萬個測試檔，並把測試刻意植入的音訊防呆素材誤報成錯誤。
_PRUNE_DIR_NAMES = {'.venv', '.git', 'node_modules', '.pytest_cache', '.tmp'}

# 測試工作區目錄名與預設保留份數（保留最近幾次快照供比對，其餘輪替回收）。
_TEST_WORKSPACE_DIR_NAME = '.tmp'
_TEST_WORKSPACE_DEFAULT_KEEP = 3

# 音訊副檔名（與 security.AUDIO_SUFFIXES 對齊，用於孤兒 ref 與候選判定）。
_AUDIO_SUFFIXES = {'.wav', '.flac', '.mp3', '.ogg', '.m4a', '.aac'}


class StorageReporter:
    '''集中儲存盤點與回收判定；report 唯讀，音訊異動一律委派 TrashManager。'''

    def __init__(self, root_dir: Path, scanner: AudioScanner | None = None) -> None:
        self.root_dir = Path(root_dir).resolve()
        # 重用 AudioScanner 的 _read_csv／_normalized_project_path，避免重寫掃描。
        self.scanner = scanner or AudioScanner(self.root_dir)
        self.candidate_dir = self.root_dir / 'out' / 'voice_design_candidates'
        self.production_dir = self.root_dir / 'out' / 'production'
        self.clone_preview_dir = self.root_dir / 'out' / 'clone_preview'
        self.trash_dir = self.root_dir / 'out' / 'trash'
        self.final_dir = self.root_dir / 'out' / 'final'
        self.ref_audio_dir = self.root_dir / 'data' / 'ref_audio'
        self.test_workspace_dir = self.root_dir / _TEST_WORKSPACE_DIR_NAME

    # ---- 基礎量測工具（純 stat／walk）----

    @staticmethod
    def _file_size(path: Path) -> int:
        '''安全取得單檔大小，失敗回 0。'''
        try:
            return path.stat().st_size
        except OSError:
            return 0

    def _dir_stats(self, path: Path, *, suffixes: set[str] | None = None) -> tuple[int, int]:
        '''遞迴累計目錄內檔案的總位元組與檔案數；可選副檔名過濾。'''
        if not path.exists():
            return (0, 0)
        if path.is_file():
            if suffixes is None or path.suffix.casefold() in suffixes:
                return (self._file_size(path), 1)
            return (0, 0)
        total = 0
        count = 0
        for root, _dirs, files in os.walk(path):
            for name in files:
                if suffixes is not None and Path(name).suffix.casefold() not in suffixes:
                    continue
                total += self._file_size(Path(root) / name)
                count += 1
        return (total, count)

    def _cache_targets(self) -> tuple[list[Path], int, int]:
        '''收集可再生快取目標（__pycache__、指定檔），回 (清單, 總大小, 檔數)。

        以 os.walk topdown 剪枝，避免深入 .venv／.git／node_modules。
        '''
        targets: list[Path] = []
        total = 0
        count = 0
        for root, dirs, files in os.walk(self.root_dir, topdown=True):
            # 剪枝：不深入巨量或外部目錄。
            dirs[:] = [d for d in dirs if d not in _PRUNE_DIR_NAMES]
            root_path = Path(root)
            if root_path.name == '__pycache__':
                targets.append(root_path)
                for name in files:
                    total += self._file_size(root_path / name)
                    count += 1
                # __pycache__ 內容已計入，不需再往下。
                dirs[:] = []
                continue
            # 散落於各處的 *.pyc（少見，通常在 __pycache__ 內）。
            for name in files:
                if name.casefold().endswith('.pyc'):
                    file_path = root_path / name
                    targets.append(file_path)
                    total += self._file_size(file_path)
                    count += 1
        # 指定的可再生檔。
        for relative in (
            'logs/.hash_cache.json',
            'logs/.scan_cache.json',
            'webui_test.log',
        ):
            file_path = self.root_dir / relative
            if file_path.is_file():
                targets.append(file_path)
                total += self._file_size(file_path)
                count += 1
        return (targets, total, count)

    # ---- 測試工作區（.tmp）盤點 ----

    def _test_workspace_snapshots(self) -> list[dict[str, Any]]:
        '''列出 .tmp 第一層的快照目錄，依 mtime 由新到舊排序。

        每次以 `--basetemp=.tmp/<name>` 跑 pytest 就留下一份快照；不輪替會無限累積，
        拖慢所有走檔案樹的工具（ripgrep／編輯器索引／防毒掃描）。
        '''
        if not self.test_workspace_dir.is_dir():
            return []
        snapshots: list[dict[str, Any]] = []
        for child in self.test_workspace_dir.iterdir():
            if not child.is_dir():
                continue
            size, count = self._dir_stats(child)
            try:
                mtime = child.stat().st_mtime
            except OSError:
                mtime = 0.0
            snapshots.append({
                'name': child.name,
                'mtime': datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat(),
                'mtime_epoch': mtime,
                'size_bytes': size,
                'file_count': count,
            })
        snapshots.sort(key=lambda item: item['mtime_epoch'], reverse=True)
        return snapshots

    def _test_workspace_breakdown(
        self, keep: int = _TEST_WORKSPACE_DEFAULT_KEEP
    ) -> dict[str, Any]:
        '''量測 .tmp 總占用，並依保留份數切出可回收部分（唯讀）。'''
        keep = max(int(keep), 0)
        snapshots = self._test_workspace_snapshots()
        for index, snapshot in enumerate(snapshots):
            snapshot['retained'] = index < keep
        retained = [item for item in snapshots if item['retained']]
        reclaimable = [item for item in snapshots if not item['retained']]
        # 第一層散落檔案（如 webui 測試的 stdout/stderr log）只計入總量，不回收。
        loose_bytes = loose_count = 0
        if self.test_workspace_dir.is_dir():
            for child in self.test_workspace_dir.iterdir():
                if child.is_file():
                    loose_bytes += self._file_size(child)
                    loose_count += 1
        return {
            'keep': keep,
            'snapshot_count': len(snapshots),
            'snapshots': snapshots,
            'retained_count': len(retained),
            'retained_bytes': sum(item['size_bytes'] for item in retained),
            'reclaimable_count': len(reclaimable),
            'reclaimable_bytes': sum(item['size_bytes'] for item in reclaimable),
            'reclaimable_file_count': sum(item['file_count'] for item in reclaimable),
            'total_bytes': sum(item['size_bytes'] for item in snapshots) + loose_bytes,
            'total_count': sum(item['file_count'] for item in snapshots) + loose_count,
        }

    # ---- CSV 交叉比對：使用中 vs 未選用 ----

    def _used_candidate_keys(self) -> tuple[set[str], set[str], set[str]]:
        '''回 (使用中候選 key, 已定音角色, profile ref key)。

        使用中候選＝voice_selection.selected_candidate_path ∪ 位於 candidates 下的
        voice_profiles.ref_audio_path；已定音角色用來守門「未定音者候選不算死重量」。
        '''
        normalize = self.scanner._normalized_project_path
        candidate_prefix = 'out/voice_design_candidates/'

        selection_rows = self.scanner._read_csv(self.root_dir / 'data' / 'voice_selection.csv')
        profile_rows = self.scanner._read_csv(self.root_dir / 'data' / 'voice_profiles.csv')

        used_keys: set[str] = set()
        finalized_characters: set[str] = set()
        profile_ref_keys: set[str] = set()

        for row in selection_rows:
            character = row.get('character_id', '').strip()
            key = normalize(row.get('selected_candidate_path', ''))
            if key.startswith(candidate_prefix):
                used_keys.add(key)
                if character:
                    finalized_characters.add(character)

        for row in profile_rows:
            character = row.get('character_id', '').strip()
            key = normalize(row.get('ref_audio_path', ''))
            if not key:
                continue
            profile_ref_keys.add(key)
            if key.startswith(candidate_prefix):
                used_keys.add(key)
            if character:
                finalized_characters.add(character)

        return (used_keys, finalized_characters, profile_ref_keys)

    def _candidate_breakdown(self) -> dict[str, Any]:
        '''把候選音檔分為 使用中／未選用（可回收）／挑選中（未定音）三類。'''
        normalize = self.scanner._normalized_project_path
        used_keys, finalized_characters, _ = self._used_candidate_keys()

        total_bytes = protected_bytes = reclaimable_bytes = pending_bytes = 0
        total_count = protected_count = reclaimable_count = pending_count = 0
        per_character: dict[str, dict[str, int]] = {}

        if self.candidate_dir.exists():
            for path in self.candidate_dir.rglob('*.wav'):
                if not path.is_file() or '__comfy_tmp' in path.name:
                    continue
                character = path.parent.name
                size = self._file_size(path)
                key = normalize(path.relative_to(self.root_dir).as_posix())
                total_bytes += size
                total_count += 1
                bucket = per_character.setdefault(
                    character,
                    {'total_bytes': 0, 'total_count': 0, 'reclaimable_bytes': 0, 'reclaimable_count': 0},
                )
                bucket['total_bytes'] += size
                bucket['total_count'] += 1
                if key in used_keys:
                    protected_bytes += size
                    protected_count += 1
                elif character in finalized_characters:
                    reclaimable_bytes += size
                    reclaimable_count += 1
                    bucket['reclaimable_bytes'] += size
                    bucket['reclaimable_count'] += 1
                else:
                    # 角色尚未定音，其餘候選仍在挑選中，不算死重量。
                    pending_bytes += size
                    pending_count += 1

        characters = [
            {
                'character_id': character,
                **stats,
                'finalized': character in finalized_characters,
            }
            for character, stats in sorted(per_character.items(), key=lambda kv: kv[0].casefold())
        ]
        return {
            'total_bytes': total_bytes,
            'total_count': total_count,
            'protected_bytes': protected_bytes,
            'protected_count': protected_count,
            'reclaimable_bytes': reclaimable_bytes,
            'reclaimable_count': reclaimable_count,
            'pending_bytes': pending_bytes,
            'pending_count': pending_count,
            'characters': characters,
        }

    @staticmethod
    def _ref_audio_character_hint(path: Path) -> str:
        '''由正式上傳檔名尾端的八碼 hash 推定原角色安全名稱。'''
        prefix, separator, digest = path.stem.rpartition('_')
        if (
            separator
            and prefix
            and len(digest) == 8
            and all(character in '0123456789abcdefABCDEF' for character in digest)
        ):
            return prefix
        return ''

    def _orphan_ref_breakdown(self) -> dict[str, Any]:
        '''把 data/ref_audio 上傳檔分為 被引用（保護）／孤兒（可回收）。'''
        normalize = self.scanner._normalized_project_path
        _, _, profile_ref_keys = self._used_candidate_keys()

        total_bytes = referenced_bytes = orphan_bytes = 0
        total_count = referenced_count = orphan_count = 0
        orphans: list[dict[str, Any]] = []

        if self.ref_audio_dir.exists():
            for path in sorted(self.ref_audio_dir.glob('*.wav')):
                if not path.is_file():
                    continue
                size = self._file_size(path)
                key = normalize(path.relative_to(self.root_dir).as_posix())
                total_bytes += size
                total_count += 1
                if key in profile_ref_keys:
                    referenced_bytes += size
                    referenced_count += 1
                else:
                    orphan_bytes += size
                    orphan_count += 1
                    orphans.append(
                        {
                            'path': path.relative_to(self.root_dir).as_posix(),
                            'name': path.name,
                            'size_bytes': size,
                            'character_hint': self._ref_audio_character_hint(path),
                        }
                    )
        return {
            'total_bytes': total_bytes,
            'total_count': total_count,
            'referenced_bytes': referenced_bytes,
            'referenced_count': referenced_count,
            'orphan_bytes': orphan_bytes,
            'orphan_count': orphan_count,
            'orphans': orphans,
        }

    # ---- A2 外部模型快取偵測 ----

    def _external_caches(self) -> list[dict[str, Any]]:
        '''唯讀偵測 HuggingFace／ModelScope／ComfyUI models 快取，只報告不刪除。'''
        home = Path.home()
        entries: list[dict[str, Any]] = []

        # HuggingFace hub 快取：HF_HOME 或 HF_HUB_CACHE，否則預設 ~/.cache/huggingface/hub。
        hf_hub = os.environ.get('HF_HUB_CACHE')
        if hf_hub:
            hf_path = Path(hf_hub)
        elif os.environ.get('HF_HOME'):
            hf_path = Path(os.environ['HF_HOME']) / 'hub'
        else:
            hf_path = home / '.cache' / 'huggingface' / 'hub'
        entries.append(self._external_entry('huggingface', 'HuggingFace 模型快取', hf_path))

        # ModelScope 快取：MODELSCOPE_CACHE，否則預設 ~/.cache/modelscope。
        modelscope_env = os.environ.get('MODELSCOPE_CACHE')
        modelscope_path = Path(modelscope_env) if modelscope_env else home / '.cache' / 'modelscope'
        entries.append(self._external_entry('modelscope', 'ModelScope 模型快取', modelscope_path))

        # ComfyUI models 目錄：由 comfy.input_dir 的父層推得（<comfy>/input → <comfy>/models）。
        try:
            from app_config import get_app_config

            input_dir = str(get_app_config().get('comfy.input_dir') or '').strip()
        except Exception:
            input_dir = ''
        comfy_models: Path | None = None
        if input_dir:
            comfy_root = Path(input_dir).expanduser().parent
            comfy_models = comfy_root / 'models'
        if comfy_models is None or not comfy_models.exists():
            # 後備常見安裝位置。
            for guess in (
                home / 'Documents' / 'ComfyUI' / 'models',
                home / 'ComfyUI' / 'models',
            ):
                if guess.exists():
                    comfy_models = guess
                    break
        if comfy_models is not None:
            entries.append(self._external_entry('comfyui_models', 'ComfyUI models 目錄', comfy_models))

        return entries

    def _external_entry(self, key: str, label: str, path: Path) -> dict[str, Any]:
        '''組出單一外部快取項目（存在時才計算大小）。'''
        exists = path.exists()
        size_bytes, file_count = self._dir_stats(path) if exists else (0, 0)
        return {
            'key': key,
            'label': label,
            'path': str(path),
            'exists': exists,
            'size_bytes': size_bytes,
            'file_count': file_count,
        }

    # ---- 報告組裝 ----

    @staticmethod
    def _category(
        key: str,
        label: str,
        path: str,
        size_bytes: int,
        file_count: int,
        reclaimable_bytes: int,
        reclaim_method: str,
        note: str = '',
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        '''建立單一分類列的統一結構。'''
        entry = {
            'key': key,
            'label': label,
            'path': path,
            'size_bytes': size_bytes,
            'file_count': file_count,
            'reclaimable_bytes': reclaimable_bytes,
            'reclaim_method': reclaim_method,
            'note': note,
        }
        if detail is not None:
            entry['detail'] = detail
        return entry

    def report(self) -> dict[str, Any]:
        '''產出完整儲存盤點報告（唯讀）。

        reclaim_method：cache_clear｜to_trash｜empty_trash｜report_only｜external。
        兩個醒目數字：
        - immediate_release_bytes：快取＋回收站待清空（清了即釋放）。
        - reclaimable_to_trash_bytes：未選用候選＋克隆試聽＋孤兒 ref（移入回收站，尚未釋放）。
        '''
        categories: list[dict[str, Any]] = []

        # 保護：out/final
        final_bytes, final_count = self._dir_stats(self.final_dir)
        if final_count:
            categories.append(self._category(
                'final', '定稿交付物 out/final', 'out/final',
                final_bytes, final_count, 0, 'report_only', '匯出的定稿，受保護不回收',
            ))

        # 保護：核心 CSV
        data_csv_bytes = data_csv_count = 0
        for csv_path in sorted((self.root_dir / 'data').glob('*.csv')):
            data_csv_bytes += self._file_size(csv_path)
            data_csv_count += 1
        if data_csv_count:
            categories.append(self._category(
                'core_csv', '核心資料 CSV', 'data/*.csv',
                data_csv_bytes, data_csv_count, 0, 'report_only', '專案狀態，受保護',
            ))

        # 保護：active 紀錄
        log_bytes = log_count = 0
        for name in ('voice_design_manifest.csv', 'production_manifest.csv', 'errors.csv', 'manifest.csv'):
            log_path = self.root_dir / 'logs' / name
            if log_path.is_file():
                log_bytes += self._file_size(log_path)
                log_count += 1
        if log_count:
            categories.append(self._category(
                'logs', 'active 生成紀錄', 'logs/*manifest.csv, errors.csv',
                log_bytes, log_count, 0, 'report_only', 'append-only 生成史，受保護（B5 選配歸檔）',
            ))

        # 可回收：回收站待清空（清空即釋放）
        trash_bytes, trash_count = self._dir_stats(self.trash_dir)
        categories.append(self._category(
            'trash', '回收站待清空 out/trash', 'out/trash',
            trash_bytes, trash_count, trash_bytes, 'empty_trash',
            '最大即時回收槓桿；清空回收站才真正釋放磁碟',
        ))

        # 可回收：未選用候選（移入回收站）
        candidate = self._candidate_breakdown()
        categories.append(self._category(
            'candidates', '未選用候選音色', 'out/voice_design_candidates',
            candidate['total_bytes'], candidate['total_count'],
            candidate['reclaimable_bytes'], 'to_trash',
            (
                f"已定音角色的未選用候選可回收；使用中 {candidate['protected_count']} 個受保護，"
                f"未定音 {candidate['pending_count']} 個仍在挑選中不列入"
            ),
            detail=candidate,
        ))

        # 可回收：克隆試聽暫存（移入回收站）
        preview_wav_bytes, preview_wav_count = self._dir_stats(
            self.clone_preview_dir, suffixes={'.wav'}
        )
        preview_total_bytes, preview_total_count = self._dir_stats(self.clone_preview_dir)
        if preview_total_count:
            categories.append(self._category(
                'clone_preview', '克隆試聽暫存 out/clone_preview', 'out/clone_preview',
                preview_total_bytes, preview_total_count, preview_wav_bytes, 'to_trash',
                'preview_log.csv 保留、不進 manifest；僅 wav 移入回收站',
            ))

        # 可回收：孤兒參考音檔（移入回收站）
        orphan = self._orphan_ref_breakdown()
        if orphan['total_count']:
            categories.append(self._category(
                'orphan_refs', '孤兒參考音檔 data/ref_audio', 'data/ref_audio',
                orphan['total_bytes'], orphan['total_count'],
                orphan['orphan_bytes'], 'to_trash',
                f"無 profile 引用者可回收；被引用 {orphan['referenced_count']} 個受保護",
                detail=orphan,
            ))

        # 謹慎：production（僅報告，不做批次動作）
        production_bytes, production_count = self._dir_stats(self.production_dir)
        if production_count:
            categories.append(self._category(
                'production', '正式成品 out/production', 'out/production',
                production_bytes, production_count, 0, 'report_only',
                '替代 take 較可能仍需要；只顯示占用，逐檔回收走既有單檔刪除',
            ))

        # 可回收：可再生快取（直接清）
        _targets, cache_bytes, cache_count = self._cache_targets()
        categories.append(self._category(
            'caches', '可再生快取', '__pycache__, *.pyc, .hash_cache.json, .scan_cache.json, webui_test.log',
            cache_bytes, cache_count, cache_bytes, 'cache_clear',
            '非音訊、可再生；清理後下次掃描自動重建',
        ))

        # 可回收：測試工作區 .tmp（直接刪，AGENTS.md 紅線的唯一例外）
        workspace = self._test_workspace_breakdown()
        if workspace['total_count']:
            categories.append(self._category(
                'test_workspace', '測試工作區 .tmp', '.tmp',
                workspace['total_bytes'], workspace['total_count'],
                workspace['reclaimable_bytes'], 'cache_clear',
                (
                    f"pytest 快照共 {workspace['snapshot_count']} 份，保留最近 "
                    f"{workspace['retained_count']} 份；其餘 {workspace['reclaimable_count']} 份"
                    f"（{workspace['reclaimable_file_count']} 檔）可直接刪除、不經回收站"
                ),
                detail=workspace,
            ))

        # 資訊：CSV 備份（自動輪替，僅報告）
        backups_bytes, backups_count = self._dir_stats(self.root_dir / 'data' / 'backups')
        if backups_count:
            categories.append(self._category(
                'backups', 'CSV 自動備份 data/backups', 'data/backups',
                backups_bytes, backups_count, 0, 'report_only',
                '每表自動輪替 30 份，極小；不動輪替機制',
            ))

        # 可回收（選配）：node_modules
        node_modules = self.root_dir / 'omega-control-room' / 'node_modules'
        if node_modules.exists():
            nm_bytes, nm_count = self._dir_stats(node_modules)
            categories.append(self._category(
                'node_modules', 'omega-control-room/node_modules', 'omega-control-room/node_modules',
                nm_bytes, nm_count, nm_bytes, 'cache_clear',
                '外部工具依賴，刪除後 npm install 可還原',
            ))

        # out 其他（未分類子目錄，讓總數對得起來）
        classified = {'final', 'trash', 'production', 'clone_preview'}
        classified_out_bytes = sum(
            c['size_bytes'] for c in categories
            if c['key'] in classified
        )
        classified_out_bytes += candidate['total_bytes']  # candidates 在 out 下
        out_total_bytes, _out_count = self._dir_stats(self.root_dir / 'out')
        other_out_bytes = max(out_total_bytes - classified_out_bytes, 0)
        if other_out_bytes > 0:
            categories.append(self._category(
                'out_other', 'out 其他資料夾', 'out/*',
                other_out_bytes, 0, 0, 'report_only',
                '未分類的 out 內容（如 voices／ref_audio_upload），僅報告',
            ))

        external = self._external_caches()

        immediate_release_bytes = (
            trash_bytes + cache_bytes + workspace['reclaimable_bytes']
        )
        reclaimable_to_trash_bytes = (
            candidate['reclaimable_bytes'] + preview_wav_bytes + orphan['orphan_bytes']
        )
        total_bytes = sum(c['size_bytes'] for c in categories)

        return {
            'root_dir': str(self.root_dir),
            'total_bytes': total_bytes,
            'immediate_release_bytes': immediate_release_bytes,
            'reclaimable_to_trash_bytes': reclaimable_to_trash_bytes,
            'categories': categories,
            'external': external,
        }

    # ---- B0：清可再生快取（唯一直接刪除路徑，非音訊、有副檔名防呆）----

    def clear_caches(self) -> dict[str, Any]:
        '''刪除可再生快取（__pycache__／*.pyc／兩種掃描快取／webui_test.log）。

        只碰非音訊、可再生檔；以 _AUDIO_SUFFIXES 防呆，絕不刪音訊。下次掃描會自動重建。
        '''
        targets, _bytes, _count = self._cache_targets()
        removed_files = 0
        freed_bytes = 0
        errors: list[str] = []
        for target in targets:
            # 防呆：任何音訊副檔名一律跳過（快取不應含音訊，這是雙保險）。
            if target.is_file() and target.suffix.casefold() in _AUDIO_SUFFIXES:
                continue
            try:
                if target.is_dir():
                    size, count = self._dir_stats(target)
                    # __pycache__ 內只有 .pyc；仍防呆確認無音訊再整個移除。
                    if any(
                        Path(name).suffix.casefold() in _AUDIO_SUFFIXES
                        for _root, _dirs, files in os.walk(target)
                        for name in files
                    ):
                        errors.append(f'{target}: 內含非預期音訊，已跳過')
                        continue
                    shutil.rmtree(target)
                    freed_bytes += size
                    removed_files += count
                elif target.is_file():
                    size = self._file_size(target)
                    target.unlink()
                    freed_bytes += size
                    removed_files += 1
            except OSError as error:
                errors.append(f'{target}: {error}')
        return {'removed_files': removed_files, 'freed_bytes': freed_bytes, 'errors': errors}

    # ---- 測試工作區輪替（直接刪；AGENTS.md 紅線的唯一例外，嚴格限於 .tmp 第一層）----

    def prune_test_workspace(
        self, keep: int = _TEST_WORKSPACE_DEFAULT_KEEP
    ) -> dict[str, Any]:
        '''保留最近 keep 份 .tmp 快照，其餘整個目錄移除。

        刻意不複用 clear_caches()：那裡的音訊防呆（含音訊即跳過）對 out/／data/ 必須
        維持原樣，不得為了本功能放寬。此處改以「路徑必須位於 .tmp 第一層」當守門——
        範圍比副檔名判斷更硬，且與 AGENTS.md 的例外條文逐字對應。
        '''
        keep = max(int(keep), 0)
        base = self.test_workspace_dir
        if not base.is_dir():
            return {'removed_dirs': 0, 'removed_files': 0, 'freed_bytes': 0, 'errors': []}
        base_resolved = base.resolve()
        # 守門：測試工作區必須真的在專案根目錄底下，避免 root_dir 被指到別處時誤刪。
        if not base_resolved.is_relative_to(self.root_dir):
            raise ValueError(f'測試工作區不在專案根目錄下，拒絕執行：{base_resolved}')

        snapshots = self._test_workspace_snapshots()
        removed_dirs = 0
        removed_files = 0
        freed_bytes = 0
        errors: list[str] = []
        for snapshot in snapshots[keep:]:
            target = base / snapshot['name']
            try:
                target_resolved = target.resolve()
            except OSError as error:
                errors.append(f'{target}: {error}')
                continue
            # 守門：解析後仍須是 .tmp 的直接子目錄（擋掉 symlink 指向範圍外）。
            if target_resolved.parent != base_resolved:
                errors.append(f'{target}: 不是 .tmp 的直接子目錄，已跳過')
                continue
            try:
                shutil.rmtree(target_resolved)
                removed_dirs += 1
                removed_files += snapshot['file_count']
                freed_bytes += snapshot['size_bytes']
            except OSError as error:
                errors.append(f'{target}: {error}')
        return {
            'removed_dirs': removed_dirs,
            'removed_files': removed_files,
            'freed_bytes': freed_bytes,
            'kept_dirs': min(keep, len(snapshots)),
            'errors': errors,
        }

    # ---- B2：未選用候選移入回收站（呼叫 trash.py）----

    def _reclaimable_candidates_by_character(self) -> dict[str, list[Path]]:
        '''回每個已定音角色可回收（未選用）的候選 wav 清單；不移動。'''
        normalize = self.scanner._normalized_project_path
        used_keys, finalized_characters, _ = self._used_candidate_keys()
        result: dict[str, list[Path]] = {}
        if self.candidate_dir.exists():
            for path in sorted(self.candidate_dir.rglob('*.wav')):
                if not path.is_file() or '__comfy_tmp' in path.name:
                    continue
                character = path.parent.name
                if character not in finalized_characters:
                    # 未定音角色的候選仍在挑選中，不算死重量。
                    continue
                key = normalize(path.relative_to(self.root_dir).as_posix())
                if key in used_keys:
                    # 使用中候選（選用者／profile ref）一律保護。
                    continue
                result.setdefault(character, []).append(path)
        return result

    def reclaim_candidates(
        self,
        trash_manager: Any,
        *,
        character_ids: Sequence[str] | None = None,
        is_busy: Callable[[str], bool] | None = None,
    ) -> dict[str, Any]:
        '''把未選用候選逐角色移入回收站；使用中候選一律保護、未定音角色略過。'''
        _, finalized_characters, _ = self._used_candidate_keys()
        plan = self._reclaimable_candidates_by_character()
        wanted: set[str] | None = None
        if character_ids is not None:
            wanted = {str(c).strip() for c in character_ids if str(c).strip()}

        results: list[dict[str, Any]] = []
        targets = sorted(wanted) if wanted is not None else sorted(plan)
        for character in targets:
            if character not in finalized_characters:
                results.append({'character_id': character, 'skipped': 'not_finalized', 'moved': 0})
                continue
            paths = plan.get(character, [])
            if not paths:
                results.append({'character_id': character, 'skipped': 'nothing', 'moved': 0})
                continue
            if is_busy is not None and is_busy(character):
                results.append({'character_id': character, 'skipped': 'busy', 'moved': 0})
                continue
            relative = [path.relative_to(self.root_dir).as_posix() for path in paths]
            manifest = trash_manager.move_to_trash(
                relative,
                action_type='files',
                safe_name=f'{character}_未選用候選',
                metadata={
                    'character_id': character,
                    'source': 'voice_design_candidates',
                    'reason': 'unused_candidate',
                },
            )
            results.append(
                {
                    'character_id': character,
                    'batch_id': manifest['batch_id'],
                    'moved': len(manifest['files']),
                }
            )
        moved_total = sum(item.get('moved', 0) for item in results)
        return {'results': results, 'moved_total': moved_total}

    # ---- B3：克隆試聽暫存移入回收站（呼叫 trash.py）----

    def _clone_preview_wavs(self, *, older_than_days: int | None = None) -> list[Path]:
        '''列出 out/clone_preview 內的 wav；可選只取超過 N 天者。'''
        if not self.clone_preview_dir.exists():
            return []
        cutoff = None
        if older_than_days is not None:
            cutoff = datetime.now(timezone.utc).timestamp() - older_than_days * 86400
        wavs: list[Path] = []
        for path in sorted(self.clone_preview_dir.glob('*.wav')):
            if not path.is_file():
                continue
            if cutoff is not None:
                try:
                    if path.stat().st_mtime > cutoff:
                        continue
                except OSError:
                    continue
            wavs.append(path)
        return wavs

    def reclaim_clone_previews(
        self, trash_manager: Any, *, older_than_days: int | None = None
    ) -> dict[str, Any]:
        '''把克隆試聽暫存 wav 移入回收站；preview_log.csv 保留不動。'''
        wavs = self._clone_preview_wavs(older_than_days=older_than_days)
        if not wavs:
            return {'moved': 0, 'batch_id': None}
        relative = [path.relative_to(self.root_dir).as_posix() for path in wavs]
        manifest = trash_manager.move_to_trash(
            relative,
            action_type='files',
            safe_name='克隆試聽暫存',
            metadata={'source': 'clone_preview', 'reason': 'clone_preview_cleanup'},
        )
        return {'moved': len(manifest['files']), 'batch_id': manifest['batch_id']}

    # ---- B4：孤兒參考音檔移入回收站（呼叫 trash.py）----

    def reclaim_orphan_refs(
        self,
        trash_manager: Any,
        *,
        paths: Sequence[str],
    ) -> dict[str, Any]:
        '''重掃 profile，且只把使用者預覽確認過、目前仍為孤兒的 ref 移入回收站。'''
        detail = self._orphan_ref_breakdown()
        normalize = self.scanner._normalized_project_path
        requested = {normalize(str(path)) for path in paths}
        requested.discard('')
        relative = [
            str(item['path'])
            for item in detail['orphans']
            if normalize(str(item['path'])) in requested
        ]
        skipped = len(requested) - len(relative)
        if not relative:
            return {'moved': 0, 'skipped': skipped, 'batch_id': None}
        manifest = trash_manager.move_to_trash(
            relative,
            action_type='files',
            safe_name='孤兒參考音檔',
            metadata={'source': 'ref_audio', 'reason': 'orphan_ref_cleanup'},
        )
        return {
            'moved': len(manifest['files']),
            'skipped': skipped,
            'batch_id': manifest['batch_id'],
        }


# FastAPI 正式路由共用的盤點器。
ROOT_DIR = Path(__file__).resolve().parents[2]
storage_reporter = StorageReporter(ROOT_DIR)
