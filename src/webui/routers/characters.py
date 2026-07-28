"""WebUI 領域路由；端點契約由路由凍結測試保護。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app_config import get_app_config
from webui.character_rename import CharacterRenameError, CharacterRenamer
from webui.csv_store import CsvValidationError, csv_store
from webui.dependencies import ROOT_DIR, WebUIDependencies
from webui.projects import ProjectsError
from webui.scan import AudioScanner, audio_scanner
from webui.security import UnsafePathError
from webui.trash import TrashError, TrashManager, trash_manager
from webui.services.character_lifecycle import collect_character_delete_files
from webui.services.workspace_scope import (
    character_ids_from_store,
    read_character_labels,
)


CHARACTER_DELETE_SCOPES = (
    'candidates',
    'production',
    'ref_and_profile',
    'script_rows',
    'design_rows',
)


def register_character_identity_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    scanner = dependencies.scanner_override
    active_job_manager = dependencies.active_job_manager
    active_project_store = dependencies.active_project_store
    @router.get('/api/character-labels')
    def api_character_labels() -> JSONResponse:
        '''回傳角色技術 ID 與顯示名稱對照；未命名角色由前端退回顯示技術 ID。'''
        target_store = store or csv_store
        try:
            rows = read_character_labels(target_store)
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        return JSONResponse(
            {
                'rows': rows,
                'labels': {
                    row['character_id']: row['display_name']
                    for row in rows
                },
            }
        )

    @router.put('/api/character/{name}/display-name')
    def api_character_display_name(name: str, payload: dict[str, Any]) -> JSONResponse:
        '''完整重新命名角色，同步核心資料、索引與受控音訊路徑。'''
        target_manager = active_job_manager()
        target_store = store or csv_store
        character_id = str(name or '').strip()
        display_name = str(payload.get('display_name') or '').strip()
        dry_run = payload.get('dry_run', False)
        if not isinstance(dry_run, bool):
            return JSONResponse(
                status_code=422,
                content={'message': 'dry_run 必須是布林值'},
            )
        if (
            target_manager.involves_character(character_id)
            or target_manager.involves_character(display_name)
        ):
            return JSONResponse(
                status_code=409,
                content={'message': '此角色有進行中或排隊的生成任務，請先等待或取消任務'},
            )
        try:
            result = CharacterRenamer(
                target_store.root_dir,
                target_store,
                active_project_store(),
            ).rename(
                character_id,
                display_name,
                dry_run=dry_run,
            )
        except CharacterRenameError as error:
            if error.status_code >= 500:
                target_manager.write_webui_error(str(error))
            return JSONResponse(
                status_code=error.status_code,
                content={'message': str(error), 'code': error.code},
            )
        except CsvValidationError as error:
            return JSONResponse(
                status_code=422,
                content={'errors': [issue.as_dict() for issue in error.issues]},
            )
        except Exception as error:
            message = f'角色重新命名失敗：{error}'
            target_manager.write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})

        cache_invalidated = True
        if not dry_run:
            target_scanner = scanner
            if target_scanner is None:
                target_scanner = (
                    audio_scanner
                    if target_store.root_dir == ROOT_DIR
                    else AudioScanner(target_store.root_dir)
                )
            try:
                target_scanner.invalidate_cache()
            except OSError as error:
                cache_invalidated = False
                result['warnings'].append(f'掃描快取清除失敗：{error}')
                target_manager.write_webui_error(
                    f'角色重新命名後清除掃描快取失敗：{error}'
                )
        result['cache_invalidated'] = cache_invalidated
        return JSONResponse(result)


def register_character_lifecycle_routes(
    router: APIRouter,
    dependencies: WebUIDependencies,
) -> None:
    """將此領域端點依原始順序註冊到共用 router。"""
    store = dependencies.store_override
    scanner = dependencies.scanner_override
    comfy_input_dir = dependencies.comfy_input_dir
    trash_store = dependencies.trash_store_override
    active_job_manager = dependencies.active_job_manager
    active_project_store = dependencies.active_project_store
    def projects_error_response(error: ProjectsError) -> JSONResponse:
        '''把專案資料錯誤轉為可理解且不會靜默清空的 API 回應。'''
        if error.code == 'projects_data_invalid' or error.status_code >= 500:
            active_job_manager().write_webui_error(f'專案工作樹操作失敗：{error}')
        return JSONResponse(
            status_code=error.status_code,
            content={
                'message': str(error),
                'code': error.code,
                'issues': error.issues,
                'backups': error.backups,
                'blocking': error.code == 'projects_data_invalid',
            },
        )
    @router.get('/api/character/{name}/impact')
    def api_character_impact(name: str) -> JSONResponse:
        '''回傳角色刪除前影響預覽；相關生成任務活動中時拒絕。'''
        target_manager = active_job_manager()
        if target_manager.involves_character(name):
            return JSONResponse(
                status_code=409,
                content={'message': '此角色有進行中或排隊的生成任務，請先等待或取消任務'},
            )
        target_store = store or csv_store
        target_scanner = scanner
        if target_scanner is None:
            target_scanner = (
                audio_scanner
                if target_store.root_dir == ROOT_DIR
                else AudioScanner(target_store.root_dir)
            )
        configured_input = comfy_input_dir
        if configured_input is None:
            configured_input = Path(str(get_app_config().get('comfy.input_dir'))).expanduser()
        return JSONResponse(
            target_scanner.character_impact(name, comfy_input_dir=configured_input)
        )

    @router.post('/api/character/{name}/delete')
    def api_character_delete(name: str, payload: dict[str, Any] | None = None) -> JSONResponse:
        '''依勾選範圍把角色音檔移入回收站、刪除核心 CSV 列並回傳 batch id。'''
        target_manager = active_job_manager()
        if target_manager.involves_character(name):
            return JSONResponse(
                status_code=409,
                content={'message': '此角色有進行中或排隊的生成任務，請先等待或取消任務'},
            )
        raw_scopes = payload or {}
        invalid = [
            key for key in CHARACTER_DELETE_SCOPES
            if key in raw_scopes and not isinstance(raw_scopes[key], bool)
        ]
        if invalid:
            return JSONResponse(
                status_code=422,
                content={'message': f'刪除範圍必須是布林值：{", ".join(invalid)}'},
            )
        scopes = {key: bool(raw_scopes.get(key, True)) for key in CHARACTER_DELETE_SCOPES}
        if not any(scopes.values()):
            return JSONResponse(status_code=422, content={'message': '至少勾選一個刪除範圍'})

        target_store = store or csv_store
        target_projects = active_project_store()
        try:
            projects_snapshot = target_projects.snapshot()
            original_project_id = target_projects.membership(projects_snapshot, name)
        except ProjectsError as error:
            return projects_error_response(error)
        target_scanner = scanner
        if target_scanner is None:
            target_scanner = (
                audio_scanner
                if target_store.root_dir == ROOT_DIR
                else AudioScanner(target_store.root_dir)
            )
        impact = target_scanner.character_impact(name, comfy_input_dir=comfy_input_dir)
        current_count = (
            impact['candidates']['count']
            + impact['production']['count']
            + sum(impact['csv_rows'].values())
            + int(bool(impact['ref_audio']['path']))
        )
        if current_count == 0:
            return JSONResponse(status_code=404, content={'message': f'找不到角色：{name}'})

        files = collect_character_delete_files(target_store.root_dir, name, scopes, impact)
        snapshots: list[dict[str, Any]] = []
        membership_removed = False
        membership_attempted = False
        try:
            if scopes['design_rows']:
                snapshots.extend(
                    target_store.delete_rows_by_key(
                        'voice_design', 'character_id', name, inherit_blank=True
                    )
                )
                snapshots.extend(
                    target_store.delete_rows_by_key('voice_selection', 'character_id', name)
                )
            if scopes['ref_and_profile']:
                snapshots.extend(
                    target_store.delete_rows_by_key('voice_profiles', 'character_id', name)
                )
            if scopes['script_rows']:
                snapshots.extend(target_store.delete_rows_by_key('script', 'character_id', name))
            if all(
                scopes[key]
                for key in ('design_rows', 'ref_and_profile', 'script_rows')
            ):
                try:
                    snapshots.extend(
                        target_store.delete_rows_by_key(
                            'character_labels',
                            'character_id',
                            name,
                        )
                    )
                except FileNotFoundError:
                    pass

            character_still_exists = any(
                character_id.casefold() == name.casefold()
                for character_id in character_ids_from_store(target_store)
            )
            if not character_still_exists:
                membership_attempted = True
                target_projects.remove_character(name)
                membership_removed = original_project_id is not None

            target_trash = trash_store or (
                trash_manager
                if target_store.root_dir == ROOT_DIR
                else TrashManager(target_store.root_dir)
            )
            manifest = target_trash.move_to_trash(
                files,
                action_type='character',
                safe_name=name,
                csv_rows=snapshots,
                metadata={
                    'character_id': name,
                    'scopes': scopes,
                    'project_id': original_project_id,
                },
            )
        except Exception as error:
            rollback_errors: list[str] = []
            if membership_attempted:
                try:
                    target_projects.restore_snapshot(projects_snapshot)
                except Exception as rollback_error:
                    rollback_errors.append(f'projects.json: {rollback_error}')
            for table in reversed(list(dict.fromkeys(item['table'] for item in snapshots))):
                try:
                    target_store.restore_rows(
                        table,
                        [item for item in snapshots if item['table'] == table],
                    )
                except Exception as rollback_error:
                    rollback_errors.append(f'{table}: {rollback_error}')
            message = f'角色刪除失敗，已嘗試回復：{error}'
            if rollback_errors:
                message += f'；CSV 回復異常：{"；".join(rollback_errors)}'
            target_manager.write_webui_error(message)
            return JSONResponse(status_code=500, content={'message': message})

        cache_invalidated = True
        try:
            target_scanner.invalidate_cache()
        except OSError as error:
            cache_invalidated = False
            target_manager.write_webui_error(f'角色刪除後清除掃描快取失敗：{error}')

        return JSONResponse(
            {
                'batch_id': manifest['batch_id'],
                'character_id': name,
                'scopes': scopes,
                'moved_files': len(manifest['files']),
                'removed_csv_rows': len(snapshots),
                'project_id': original_project_id,
                'membership_removed': membership_removed,
                'cache_invalidated': cache_invalidated,
            }
        )

    @router.post('/api/trash/{batch_id}/restore')
    def api_trash_restore(
        batch_id: str,
        payload: dict[str, Any] | None = None,
    ) -> JSONResponse:
        '''不覆寫地還原指定 batch，逐項回報檔案與 CSV 衝突。'''
        target_store = store or csv_store
        target_manager = active_job_manager()
        target_trash = trash_store or (
            trash_manager
            if target_store.root_dir == ROOT_DIR
            else TrashManager(target_store.root_dir)
        )
        try:
            source_paths: list[str] | None = None
            if payload is not None and 'paths' in payload:
                raw_paths = payload.get('paths')
                if not isinstance(raw_paths, list) or not all(
                    isinstance(path, str) and path.strip() for path in raw_paths
                ):
                    return JSONResponse(
                        status_code=422,
                        content={'message': 'paths 必須是非空路徑字串陣列'},
                    )
                source_paths = raw_paths
            report = target_trash.restore_batch(
                batch_id,
                target_store,
                source_paths=source_paths,
            )
            membership_restored = False
            if (
                report.get('action_type') == 'character'
                and report.get('character_id')
                and any(
                    character_id.casefold() == str(report['character_id']).casefold()
                    for character_id in character_ids_from_store(target_store)
                )
            ):
                membership = active_project_store().restore_character_membership(
                    str(report['character_id']),
                    report.get('project_id'),
                )
                membership_restored = not membership.get('no_op', False)
                report['target_project_id'] = membership.get('target_project_id')
            report['membership_restored'] = membership_restored
            target_scanner = scanner or (
                audio_scanner
                if target_store.root_dir == ROOT_DIR
                else AudioScanner(target_store.root_dir)
            )
            try:
                target_scanner.invalidate_cache()
                report['cache_invalidated'] = True
            except OSError as error:
                report['cache_invalidated'] = False
                target_manager.write_webui_error(f'回收站還原後清除掃描快取失敗：{error}')
            return JSONResponse(report)
        except (TrashError, UnsafePathError, ProjectsError, ValueError, OSError) as error:
            message = f'還原回收站項目失敗：{error}'
            target_manager.write_webui_error(message)
            return JSONResponse(status_code=400, content={'message': message})
