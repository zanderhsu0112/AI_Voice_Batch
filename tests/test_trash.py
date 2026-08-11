'''驗證回收站移動、manifest、路徑白名單與 CSV 快照回插。'''

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# 與正式 webui_app 啟動方式一致，讓 webui 內部可沿用頂層 pipeline_common 匯入。
ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / 'src'))

from webui.csv_store import CsvStore
from webui.security import PathSecurity, UnsafePathError
from webui.trash import TrashError, TrashManager, sha256_file


def _prepare_roots(tmp_path: Path) -> None:
    '''建立隔離測試所需的白名單根目錄。'''
    for relative in ('out', 'data/ref_audio', 'logs'):
        (tmp_path / relative).mkdir(parents=True, exist_ok=True)


def test_move_preserves_structure_and_manifest_hash(tmp_path: Path) -> None:
    '''移入後應保留專案相對路徑，manifest 可完整追溯來源與雜湊。'''
    _prepare_roots(tmp_path)
    source = tmp_path / 'out' / 'production' / '角色甲' / 'take01.wav'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'voice-data-01')
    expected_hash = sha256_file(source)
    manager = TrashManager(tmp_path, app_version='test-version')

    manifest = manager.move_to_trash(
        [source],
        action_type='character',
        safe_name='角色甲',
        csv_rows=[{'source_csv': 'data/script.csv', 'row': {'line_id': 'S01'}}],
    )

    entry = manifest['files'][0]
    moved = manager.trash_root / entry['trash_relative_path']
    assert not source.exists()
    assert moved.read_bytes() == b'voice-data-01'
    assert entry['source_absolute_path'] == str(source.resolve())
    assert entry['source_relative_path'] == 'out/production/角色甲/take01.wav'
    assert entry['sha256'] == expected_hash == sha256_file(moved)
    assert manifest['app_version'] == 'test-version'
    assert manifest['trigger'] == 'webui'
    saved = json.loads((manager.trash_root / manifest['batch_id'] / 'trash_manifest.json').read_text(encoding='utf-8'))
    assert saved == manifest


def test_existing_batch_conflict_adds_sequence_without_overwrite(tmp_path: Path) -> None:
    '''同一 batch 再收到同相對路徑時應加序號並保留前一檔。'''
    _prepare_roots(tmp_path)
    source = tmp_path / 'out' / 'sample.wav'
    source.write_bytes(b'first')
    manager = TrashManager(tmp_path)
    first = manager.move_to_trash([source], action_type='files', safe_name='daily')
    source.write_bytes(b'second')

    second = manager.move_to_trash(
        [source],
        action_type='files',
        safe_name='daily',
        batch_id=first['batch_id'],
    )

    paths = [manager.trash_root / item['trash_relative_path'] for item in second['files']]
    assert [path.name for path in paths] == ['sample.wav', 'sample_02.wav']
    assert [path.read_bytes() for path in paths] == [b'first', b'second']


def test_daily_batches_are_separated_by_bucket(tmp_path: Path) -> None:
    '''手動單檔刪除與管線暫存音訊應各自彙整，不混入同一個每日 batch。'''
    _prepare_roots(tmp_path)
    manual = tmp_path / 'out' / 'manual.wav'
    temporary = tmp_path / 'out' / 'preview.__comfy_tmp.wav'
    manual.write_bytes(b'manual')
    temporary.write_bytes(b'temporary')
    manager = TrashManager(tmp_path)

    manual_manifest = manager.move_file_to_daily_batch(manual)
    temporary_manifest = manager.move_file_to_daily_batch(
        temporary,
        trigger='pipeline_test',
        bucket='temporary_audio',
    )

    assert manual_manifest['batch_id'] != temporary_manifest['batch_id']
    assert manual_manifest['metadata']['aggregation_bucket'] == 'files'
    assert temporary_manifest['metadata']['aggregation_bucket'] == 'temporary_audio'


def test_manifest_rewrite_failure_restores_all_previously_written_manifests(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    '''跨回收站清單改寫的第二筆失敗時，第一筆必須回到原始位元。'''
    _prepare_roots(tmp_path)
    first_source = tmp_path / 'out' / 'first.wav'
    second_source = tmp_path / 'out' / 'second.wav'
    first_source.write_bytes(b'first-audio')
    second_source.write_bytes(b'second-audio')
    manager = TrashManager(tmp_path)
    first = manager.move_to_trash(
        [first_source],
        action_type='files',
        safe_name='first',
        metadata={'character_id': 'A'},
    )
    second = manager.move_to_trash(
        [second_source],
        action_type='files',
        safe_name='second',
        metadata={'character_id': 'A'},
    )
    paths = [
        manager.trash_root / batch['batch_id'] / 'trash_manifest.json'
        for batch in (first, second)
    ]
    original = {path: path.read_bytes() for path in paths}
    rewrites = manager.plan_manifest_rewrites(
        lambda payload: {
            **payload,
            'metadata': {
                **dict(payload.get('metadata') or {}),
                'character_id': 'B',
            },
        }
    )
    real_write = manager._write_manifest
    calls = 0

    def fail_second_write(batch_dir: Path, payload: dict[str, object]) -> None:
        '''只讓第二個正式 manifest 的原子寫入失敗。'''
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError('模擬第二筆 manifest 寫入失敗')
        real_write(batch_dir, payload)

    monkeypatch.setattr(manager, '_write_manifest', fail_second_write)

    with pytest.raises(TrashError):
        manager.apply_manifest_rewrites(rewrites)

    assert calls == 2
    assert {path: path.read_bytes() for path in paths} == original
    assert all(
        (manager.trash_root / batch['files'][0]['trash_relative_path']).is_file()
        for batch in (first, second)
    )


def test_trash_path_pairs_reject_outside_and_non_ref_data(tmp_path: Path) -> None:
    '''來源、目的地與還原路徑都必須符合各自白名單。'''
    _prepare_roots(tmp_path)
    guard = PathSecurity(tmp_path)
    outside = tmp_path.parent / 'outside.wav'
    outside.write_bytes(b'x')
    ordinary_data = tmp_path / 'data' / 'ordinary.wav'
    ordinary_data.write_bytes(b'x')
    valid_out = tmp_path / 'out' / 'valid.wav'
    valid_out.write_bytes(b'x')
    trash_audio = tmp_path / 'out' / 'trash' / 'batch' / 'hidden.wav'
    trash_audio.parent.mkdir(parents=True)
    trash_audio.write_bytes(b'x')

    assert guard.resolve_trash_source(str(valid_out)) == valid_out.resolve()
    ref_destination = tmp_path / 'data' / 'ref_audio' / 'new.wav'
    assert guard.resolve_ref_audio_destination(str(ref_destination)) == ref_destination.resolve()
    ref_destination.write_bytes(b'RIFF-ref')
    assert guard.resolve_profile_ref_audio(str(ref_destination)) == ref_destination.resolve()
    with pytest.raises(UnsafePathError):
        guard.resolve_trash_source(str(outside))
    with pytest.raises(UnsafePathError):
        guard.resolve_trash_source(str(ordinary_data))
    with pytest.raises(UnsafePathError):
        guard.resolve_trash_destination(str(tmp_path / 'out' / 'not-trash' / 'x.wav'))
    with pytest.raises(UnsafePathError):
        guard.resolve_restore_destination(str(tmp_path / 'data' / 'not-ref' / 'x.wav'))
    with pytest.raises(UnsafePathError):
        guard.resolve_audio(str(trash_audio))
    with pytest.raises(UnsafePathError):
        guard.resolve_ref_audio_destination(str(tmp_path / 'data' / 'new.wav'))
    with pytest.raises(UnsafePathError):
        guard.resolve_ref_audio_destination(str(tmp_path / 'data' / 'ref_audio' / 'new.flac'))
    ordinary_audio = tmp_path / 'data' / 'ordinary.wav'
    with pytest.raises(UnsafePathError):
        guard.resolve_profile_ref_audio(str(ordinary_audio))


def test_delete_and_restore_rows_keep_snapshot_and_backups(tmp_path: Path) -> None:
    '''依角色刪列應留下完整快照，回插後恢復原序且每次寫入都有備份。'''
    store = CsvStore(tmp_path)
    original = [
        {'line_id': 'S01', 'character_id': 'A', 'text': '甲一', 'emotion': '', 'take_count': '1'},
        {'line_id': 'S02', 'character_id': 'A', 'text': '甲二', 'emotion': '', 'take_count': '2'},
        {'line_id': 'S03', 'character_id': 'B', 'text': '乙', 'emotion': '', 'take_count': '1'},
    ]
    store.write('script', original)

    snapshots = store.delete_rows_by_key('script', 'character_id', 'A')

    assert [item['row']['line_id'] for item in snapshots] == ['S01', 'S02']
    assert snapshots[0]['source_csv'] == 'data/script.csv'
    assert snapshots[0]['match_key'] == {'column': 'character_id', 'value': 'A'}
    assert snapshots[0]['identity_key'] == {'column': 'line_id', 'value': 'S01'}
    assert [row['line_id'] for row in store.read('script')] == ['S03']
    assert len(list(store.backup_dir.glob('script.*.csv'))) == 1

    result = store.restore_rows('script', snapshots)

    assert len(result['inserted']) == 2
    assert result['skipped'] == []
    assert store.read('script') == original
    assert len(list(store.backup_dir.glob('script.*.csv'))) == 2


def test_restore_skips_existing_identity_but_inserts_other_rows(tmp_path: Path) -> None:
    '''回插時只略過已存在的列鍵，不覆寫既有內容。'''
    store = CsvStore(tmp_path)
    original = [
        {'line_id': 'S01', 'character_id': 'A', 'text': '舊一', 'emotion': '', 'take_count': '1'},
        {'line_id': 'S02', 'character_id': 'A', 'text': '舊二', 'emotion': '', 'take_count': '1'},
    ]
    store.write('script', original)
    snapshots = store.delete_rows_by_key('script', 'character_id', 'A')
    store.write(
        'script',
        [{'line_id': 'S01', 'character_id': 'X', 'text': '不可覆寫', 'emotion': '', 'take_count': '1'}],
    )

    result = store.restore_rows('script', snapshots)

    assert len(result['inserted']) == 1
    assert len(result['skipped']) == 1
    rows = {row['line_id']: row for row in store.read('script')}
    assert rows['S01']['text'] == '不可覆寫'
    assert rows['S02']['text'] == '舊二'


def test_voice_design_delete_expands_inherited_character_rows(tmp_path: Path) -> None:
    '''voice_design 依角色刪除時應含首列後留空沿用的全部 sample。'''
    store = CsvStore(tmp_path)
    original = [
        {'voice_id': '1', 'character_id': 'A', 'voice_design_prompt': '甲', 'audition_text': '一', 'audition_count': '1'},
        {'voice_id': '', 'character_id': '', 'voice_design_prompt': '', 'audition_text': '二', 'audition_count': '1'},
        {'voice_id': '2', 'character_id': 'B', 'voice_design_prompt': '乙', 'audition_text': '三', 'audition_count': '1'},
    ]
    store.write('voice_design', original)

    snapshots = store.delete_rows_by_key(
        'voice_design',
        'character_id',
        'A',
        inherit_blank=True,
    )

    assert len(snapshots) == 2
    assert store.read('voice_design')[0]['character_id'] == 'B'
    result = store.restore_rows('voice_design', snapshots)
    assert len(result['inserted']) == 2
    assert store.read('voice_design') == original


def test_voice_design_delete_reanchors_shared_values_and_restore_is_exact(tmp_path: Path) -> None:
    '''刪掉提供繼承值的前一角色時，下一角色需補錨點，undo 再恢復空白格式。'''
    store = CsvStore(tmp_path)
    original = [
        {'voice_id': '5', 'character_id': '獅鷲獸', 'voice_design_prompt': '獸聲', 'audition_text': '一', 'audition_count': '1'},
        {'voice_id': '', 'character_id': '', 'voice_design_prompt': '', 'audition_text': '二', 'audition_count': '1'},
        {'voice_id': '', 'character_id': '男人', 'voice_design_prompt': '男聲', 'audition_text': '三', 'audition_count': '1'},
        {'voice_id': '7', 'character_id': '賽蓮', 'voice_design_prompt': '女聲', 'audition_text': '四', 'audition_count': '1'},
    ]
    store.write('voice_design', original)

    snapshots = store.delete_rows_by_key(
        'voice_design',
        'character_id',
        '獅鷲獸',
        inherit_blank=True,
    )

    remaining = store.read('voice_design')
    assert remaining[0]['character_id'] == '男人'
    assert remaining[0]['voice_id'] == '5'
    assert snapshots[0]['reanchored_rows'][0]['original_row']['voice_id'] == ''
    assert snapshots[0]['reanchored_rows'][0]['anchored_row']['voice_id'] == '5'

    result = store.restore_rows('voice_design', snapshots)

    assert len(result['inserted']) == 2
    assert store.read('voice_design') == original
