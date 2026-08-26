'''以角色 profile 或尚未定案的參考音檔產生單句克隆試聽。'''

from __future__ import annotations

import argparse
import csv
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app_config import get_app_config
from audio_validation import readable_audio_metadata
from comfy_client import DEFAULT_SERVER
from engines import SynthesizeRequest, TTSEngine, get_active_engine
from generation_runner import create_progress, finish_run, start_run
from manifest_writer import append_csv_row
from pipeline_common import (
    build_clone_preview_seed,
    finalize_engine_wav,
    safe_filename_part,
)
from progress_events import (
    PROGRESS_PREFIX,
    emit_progress as emit_progress_event,
)
from speech_budget import resolve_max_duration_seconds, resolve_max_new_tokens
from webui.security import PathSecurity


ROOT_DIR = Path(__file__).resolve().parents[1]
PROFILES_CSV = ROOT_DIR / 'data' / 'voice_profiles.csv'
OUT_DIR = ROOT_DIR / 'out' / 'clone_preview'
PREVIEW_LOG_CSV = OUT_DIR / 'preview_log.csv'
ERRORS_CSV = ROOT_DIR / 'logs' / 'errors.csv'
# v1.5 L2 起兩個上限預設為 "auto"，實際值在 generate_preview() 內依試聽句推算；
# 填明確數字時 resolve_* 會原樣沿用，行為與 v1.4 完全相同。
MAX_NEW_TOKENS_SETTING = get_app_config().get('generation.max_new_tokens')
MAX_DURATION_SETTING = get_app_config().get('generation.max_duration_stage2')
# auto 模式的時長底線＝v1.4 的固定上限，確保短試聽句的雜音偵測嚴格度不變。
AUTO_DURATION_FLOOR_SECONDS = 30.0


def emit_progress(enabled: bool, event: str, **payload: Any) -> None:
    '''旗標開啟時輸出 Web UI 可逐行解析的進度。'''
    emit_progress_event(enabled, event, **payload)


def load_profile(character_id: str, path: Path | None = None) -> dict[str, str]:
    '''從 voice_profiles.csv 讀取指定角色的第一筆正式 profile。'''
    path = path or PROFILES_CSV
    if not path.is_file():
        raise FileNotFoundError(f'找不到 voice_profiles.csv：{path}')
    with path.open('r', encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        required = {'character_id', 'profile_id', 'ref_audio_path', 'ref_text', 'language'}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f'voice_profiles.csv 缺少欄位：{", ".join(sorted(missing))}')
        for row in reader:
            if str(row.get('character_id') or '').strip() == character_id:
                return {key: str(value or '') for key, value in row.items()}
    raise KeyError(f'找不到角色 {character_id} 的 voice profile')


def build_preview_profile(
    character_id: str,
    *,
    ref_path: str = '',
    ref_text: str = '',
    language: str = '',
    profile_id: str = '',
) -> dict[str, str]:
    '''有 ref_path 時建立未落檔 profile，否則讀取既有正式 profile。'''
    if ref_path:
        if not ref_text.strip():
            raise ValueError('使用暫存參考音檔試聽時，ref_text 不可為空')
        return {
            'character_id': character_id,
            'profile_id': profile_id.strip() or f'{character_id}_PROFILE_001',
            'ref_audio_path': ref_path.strip(),
            'ref_text': ref_text.strip(),
            'language': language.strip() or 'Chinese',
        }
    return load_profile(character_id)


def resolve_ref_audio(profile: dict[str, Any], root_dir: Path | None = None) -> Path:
    '''以 Web UI 相同白名單驗證 ref，只接受 out 或 data/ref_audio。'''
    return PathSecurity(root_dir or ROOT_DIR).resolve_profile_ref_audio(
        str(profile.get('ref_audio_path') or '')
    )


def output_metadata(path: Path, root_dir: Path | None = None) -> dict[str, Any]:
    '''回傳共用試聽卡需要的音訊中繼資料與 sha256。'''
    metadata = readable_audio_metadata(path)
    effective_root = root_dir or ROOT_DIR
    try:
        relative = path.relative_to(effective_root).as_posix()
    except ValueError:
        relative = path.as_posix()
    return {'output_path': relative, **metadata}


def write_preview_log(
    profile: dict[str, Any],
    text: str,
    output_path: Path,
    source_output: str,
    seed: int,
    engine_name: str,
) -> None:
    '''只寫 preview_log，不污染 production manifest。'''
    append_csv_row(
        PREVIEW_LOG_CSV,
        [
            'created_at', 'character_id', 'profile_id', 'text', 'ref_audio_path',
            'ref_text', 'language', 'output_path', 'source_output', 'seed', 'status', 'engine',
        ],
        {
            'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'character_id': profile.get('character_id', ''),
            'profile_id': profile.get('profile_id', ''),
            'text': text,
            'ref_audio_path': profile.get('ref_audio_path', ''),
            'ref_text': profile.get('ref_text', ''),
            'language': profile.get('language', ''),
            'output_path': output_path.relative_to(ROOT_DIR).as_posix(),
            'source_output': source_output,
            'seed': seed,
            'status': 'generated',
            'engine': engine_name,
        },
    )


def write_error(character_id: str, profile_id: str, output_path: str, error: Exception) -> None:
    '''克隆試聽失敗時追加到共用 errors.csv。'''
    append_csv_row(
        ERRORS_CSV,
        [
            'created_at', 'stage', 'line_id', 'character_id', 'profile_id',
            'emotion', 'take', 'output_path', 'error', 'traceback',
        ],
        {
            'created_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'stage': 'clone_preview',
            'character_id': character_id,
            'profile_id': profile_id,
            'output_path': output_path,
            'error': str(error),
            'traceback': traceback.format_exc(),
        },
    )


def generate_preview(
    engine: TTSEngine,
    profile: dict[str, Any],
    text: str,
    *,
    created_at: datetime | None = None,
    seed: int | None = None,
) -> dict[str, Any]:
    '''產生單一克隆試聽 wav；可指定 Web 重生版 seed，CLI 預設維持穩定值。'''
    clean_text = str(text or '').strip()
    if not clean_text:
        raise ValueError('克隆試聽句不可為空')
    character_id = str(profile.get('character_id') or '').strip()
    profile_id = str(profile.get('profile_id') or '').strip()
    if not character_id or not profile_id:
        raise ValueError('character_id 與 profile_id 不可為空')
    ref_text = str(profile.get('ref_text') or '').strip()
    if not ref_text:
        raise ValueError('參考音檔逐字內容不可為空')

    effective_seed = (
        build_clone_preview_seed(character_id, profile_id, clean_text)
        if seed is None
        else int(seed)
    )
    if effective_seed < 0 or effective_seed >= 2 ** 63:
        raise ValueError('seed 必須介於 0 與 2^63-1')
    timestamp = (created_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    stamp = timestamp.strftime('%Y%m%dT%H%M%S%fZ')
    filename = f'{safe_filename_part(character_id)}_{stamp}_{effective_seed}.wav'
    output_path = OUT_DIR / filename
    if output_path.exists():
        raise FileExistsError(f'克隆試聽 wav 已存在，為避免覆蓋已停止：{output_path}')
    output_path.parent.mkdir(parents=True, exist_ok=True)

    result = engine.synthesize(
        SynthesizeRequest(
            text=clean_text,
            ref_audio_path=resolve_ref_audio(profile),
            ref_text=ref_text,
            language=str(profile.get('language') or '').strip() or 'Chinese',
            instruct='',
            seed=effective_seed,
            max_new_tokens=resolve_max_new_tokens(clean_text, MAX_NEW_TOKENS_SETTING),
            filename_prefix=output_path.stem,
            output_path=output_path,
            profile_id=profile_id,
        )
    )
    finalize_engine_wav(
        result.temp_wav_path,
        output_path,
        resolve_max_duration_seconds(
            clean_text,
            MAX_DURATION_SETTING,
            minimum_seconds=AUTO_DURATION_FLOOR_SECONDS,
        ),
    )
    engine_name = getattr(engine, 'name', '') or 'qwen3_comfy'
    source_output = result.source_output or result.prompt_id
    write_preview_log(
        profile,
        clean_text,
        output_path,
        source_output,
        effective_seed,
        engine_name,
    )
    metadata = output_metadata(output_path)
    metadata.update(
        {
            'seed': effective_seed,
            'character_id': character_id,
            'profile_id': profile_id,
        }
    )
    return metadata


def parse_args() -> argparse.Namespace:
    '''解析正式 profile 或上傳流程暫存 profile 的命令列參數。'''
    parser = argparse.ArgumentParser(description='以參考音檔產生單句克隆試聽（不寫 production manifest）')
    parser.add_argument('--server', default=None, help='ComfyUI server')
    parser.add_argument('--character', required=True, help='角色名稱')
    parser.add_argument('--text', required=True, help='克隆試聽句')
    parser.add_argument('--ref-path', default='', help='未定案參考音檔；省略時讀正式 profile')
    parser.add_argument('--ref-text', default='', help='未定案參考音檔的逐字內容')
    parser.add_argument('--language', default='Chinese', help='語言')
    parser.add_argument('--profile-id', default='', help='profile_id')
    parser.add_argument(
        '--seed',
        type=int,
        default=None,
        help='指定生成 seed；Web UI 每次重生會提供新值，省略時維持相容的穩定值',
    )
    parser.add_argument('--progress-json', action='store_true', help='輸出 Web UI 機器可讀進度')
    args = parser.parse_args()
    if args.seed is not None and not 0 <= args.seed < 2 ** 63:
        parser.error('--seed 必須介於 0 與 2^63-1')
    if not args.server:
        configured = get_app_config().get('comfy.server')
        args.server = configured if configured != 'auto' else DEFAULT_SERVER
    return args


def main() -> int:
    '''初始化 active 引擎並執行一筆克隆試聽。'''
    args = parse_args()
    character = str(args.character or '').strip()
    profile: dict[str, str] = {}
    progress = create_progress(args.progress_json, 1)
    start_run(progress, emitter=emit_progress)
    try:
        profile = build_preview_profile(
            character,
            ref_path=args.ref_path,
            ref_text=args.ref_text,
            language=args.language,
            profile_id=args.profile_id,
        )
        engine = get_active_engine(args.server)
        engine.ensure_ready('production')
        metadata = generate_preview(engine, profile, args.text, seed=args.seed)
    except Exception as error:
        output_path = str(OUT_DIR / safe_filename_part(character))
        write_error(character, str(profile.get('profile_id') or args.profile_id), output_path, error)
        emit_progress(
            args.progress_json,
            'item_error',
            index=1,
            total=1,
            character_id=character,
            error=str(error),
        )
        progress['index'] = 1
        progress['failed'] = 1
        finish_run(progress, emitter=emit_progress)
        print(f'克隆試聽失敗，已寫入 logs/errors.csv：{error}')
        return 1

    emit_progress(
        args.progress_json,
        'item_done',
        index=1,
        total=1,
        status='generated',
        **metadata,
    )
    progress['index'] = 1
    progress['generated'] = 1
    finish_run(progress, emitter=emit_progress)
    print(f'完成克隆試聽：{metadata["output_path"]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
