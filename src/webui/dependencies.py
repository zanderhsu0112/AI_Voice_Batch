'''集中管理 WebUI app factory 的可注入服務與正式預設實例。'''

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from webui.csv_store import CsvStore, csv_store
from webui.jobs import JobManager, job_manager
from webui.projects import ProjectStore, project_store
from webui.ref_audio import RefAudioService, ref_audio_service
from webui.scan import AudioScanner, audio_scanner
from webui.security import PathSecurity, path_security
from webui.settings import SettingsStore, settings_store
from webui.storage import StorageReporter, storage_reporter
from webui.trash import TrashManager, trash_manager


ROOT_DIR = Path(__file__).resolve().parents[2]
WEBUI_DIR = ROOT_DIR / 'webui'
WEBUI_STATIC_DIR = WEBUI_DIR / 'static'
INDEX_HTML = WEBUI_DIR / 'index.html'


@dataclass(frozen=True)
class WebUIDependencies:
    '''保存 app factory 注入值，並重現拆分前的正式／隔離實例選擇規則。'''

    store_override: CsvStore | None = None
    scanner_override: AudioScanner | None = None
    path_guard_override: PathSecurity | None = None
    manager_override: JobManager | None = None
    config_store_override: SettingsStore | None = None
    folder_opener: Callable[[Path], None] | None = None
    machine_config_path: Path | None = None
    engines_config_path: Path | None = None
    comfy_input_dir: Path | None = None
    trash_store_override: TrashManager | None = None
    ref_audio_store_override: RefAudioService | None = None
    projects_store_override: ProjectStore | None = None

    @property
    def store(self) -> CsvStore:
        '''取得本次 app 使用的 CSV store。'''
        return self.store_override or csv_store

    @property
    def settings(self) -> SettingsStore:
        '''取得本次 app 使用的 WebUI 設定 store。'''
        return self.config_store_override or settings_store

    @property
    def guard(self) -> PathSecurity:
        '''取得一般白名單路徑守門器。'''
        return self.path_guard_override or path_security

    @property
    def scan_service(self) -> AudioScanner:
        '''取得掃描 API 原本使用的掃描器。'''
        return self.scanner_override or audio_scanner

    def character_scanner(self) -> AudioScanner:
        '''取得角色生命週期原本依專案根目錄選用的掃描器。'''
        if self.scanner_override is not None:
            return self.scanner_override
        if self.store.root_dir == ROOT_DIR:
            return audio_scanner
        return AudioScanner(self.store.root_dir)

    def active_trash_manager(self) -> TrashManager:
        '''依測試注入或正式根目錄取得同一個回收站管理器。'''
        if self.trash_store_override is not None:
            return self.trash_store_override
        if self.store.root_dir == ROOT_DIR:
            return trash_manager
        return TrashManager(self.store.root_dir)

    def download_trash_manager(self) -> TrashManager:
        '''依下載守門器根目錄取得檔案狀態查詢用回收站管理器。'''
        if self.trash_store_override is not None:
            return self.trash_store_override
        guard = self.guard
        if guard.root_dir == ROOT_DIR:
            return trash_manager
        return TrashManager(guard.root_dir, path_guard=guard)

    def active_project_store(self) -> ProjectStore:
        '''依目前專案根目錄取得同一份 projects.json 管理器。'''
        if self.projects_store_override is not None:
            return self.projects_store_override
        if self.store.root_dir == ROOT_DIR:
            return project_store
        return ProjectStore(self.store.root_dir)

    def active_job_manager(self) -> JobManager:
        '''依注入的專案根目錄取得任務與 errors.csv 管理器。'''
        target_root = (
            self.path_guard_override.root_dir
            if self.path_guard_override is not None
            else self.store.root_dir
        )
        if self.manager_override is not None:
            return self.manager_override
        if target_root == ROOT_DIR:
            return job_manager
        return JobManager(target_root)

    def active_ref_audio_service(self) -> RefAudioService:
        '''依目前專案根目錄取得參考音檔上傳服務。'''
        if self.ref_audio_store_override is not None:
            return self.ref_audio_store_override
        if self.store.root_dir == ROOT_DIR and self.path_guard_override is None:
            return ref_audio_service
        guard = self.path_guard_override or PathSecurity(self.store.root_dir)
        return RefAudioService(self.store.root_dir, path_guard=guard)

    def active_storage_reporter(self) -> StorageReporter:
        '''依測試注入或正式根目錄取得盤點器並重用同一掃描器。'''
        scanner = self.scan_service
        if scanner is audio_scanner:
            return storage_reporter
        return StorageReporter(scanner.root_dir, scanner=scanner)
