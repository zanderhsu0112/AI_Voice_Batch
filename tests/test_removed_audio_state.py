'''D5 紀錄與畫廊的已移除音檔狀態測試。'''

from __future__ import annotations

import csv
from pathlib import Path

from fastapi.testclient import TestClient

from webui.app import create_app
from webui.csv_store import CsvStore
from webui.scan import AudioScanner
from webui.security import PathSecurity
from webui.trash import TrashManager


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    '''以正式 manifest 相同的 UTF-8 BOM 寫入測試列。'''
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _prepare(tmp_path: Path) -> tuple[TrashManager, str, str]:
    '''建立一筆生成紀錄並把對應成品移入回收站。'''
    for relative in ('out/production/A', 'data', 'logs'):
        (tmp_path / relative).mkdir(parents=True, exist_ok=True)
    relative = 'out/production/A/S01_A_calm_take01.wav'
    source = tmp_path / relative
    source.write_bytes(b'RIFF-history')
    row = {
        'created_at': '2026-07-17T00:00:00+00:00',
        'line_id': 'S01',
        'character_id': 'A',
        'emotion': 'calm',
        'take': '01',
        'text': '歷史台詞',
        'output_path': relative,
        'status': 'generated',
    }
    _write_csv(
        tmp_path / 'data' / 'script.csv',
        [
            {
                'line_id': 'S01',
                'character_id': 'A',
                'text': '歷史台詞',
                'emotion': 'calm',
                'take_count': '1',
            }
        ],
    )
    _write_csv(tmp_path / 'logs' / 'production_manifest.csv', [row])
    guard = PathSecurity(tmp_path)
    trash = TrashManager(tmp_path, path_guard=guard)
    manifest = trash.move_to_trash([source], action_type='files', safe_name='history')
    return trash, manifest['batch_id'], relative


def test_log_rows_distinguish_trash_and_cleared_without_exposing_trash_path(tmp_path: Path) -> None:
    '''紀錄列只回狀態標籤，不回傳 trash 內可播放路徑。'''
    trash, batch_id, relative = _prepare(tmp_path)
    client = TestClient(create_app(store=CsvStore(tmp_path)))

    trashed = client.get('/api/logs/production_manifest').json()['rows'][0]

    assert trashed['_file_state'] == 'trash'
    assert trashed['_file_status'] == '已移除（回收站）'
    assert 'trash_relative_path' not in trashed
    assert client.get('/api/audio', params={'path': relative}).status_code == 400

    trash.purge_batch(batch_id)
    cleared = client.get('/api/logs/production_manifest').json()['rows'][0]
    assert cleared['_file_state'] == 'cleared'
    assert cleared['_file_status'] == '已移除（已清空）'


def test_production_gallery_keeps_non_playable_history_placeholder(tmp_path: Path) -> None:
    '''畫廊保留 manifest 歷史卡，但 count 只計算仍存在的實體成品。'''
    trash, batch_id, _relative = _prepare(tmp_path)
    scanner = AudioScanner(tmp_path)

    in_trash = scanner.scan_production(with_hash=False)

    assert in_trash['count'] == 0
    assert in_trash['removed_count'] == 1
    take = in_trash['groups'][0]['lines'][0]['takes'][0]
    assert take['removed_state'] == 'trash'
    assert take['removed_label'] == '已移除（回收站）'

    trash.purge_batch(batch_id)
    after_clear = AudioScanner(tmp_path).scan_production(with_hash=False)
    cleared_take = after_clear['groups'][0]['lines'][0]['takes'][0]
    assert cleared_take['removed_state'] == 'cleared'
    assert cleared_take['removed_label'] == '已移除（已清空）'


def test_character_batch_pending_file_is_not_reintroduced_as_history_card(tmp_path: Path) -> None:
    '''角色刪除 batch 尚未完整還原時，不得用 manifest 把缺檔補回目前畫廊。'''
    for relative in ('out/production/A', 'data', 'logs'):
        (tmp_path / relative).mkdir(parents=True, exist_ok=True)
    relative = 'out/production/A/S01_A_calm_take01.wav'
    source = tmp_path / relative
    source.write_bytes(b'RIFF-character')
    _write_csv(
        tmp_path / 'data' / 'script.csv',
        [{'line_id': 'S01', 'character_id': 'A', 'text': '台詞', 'emotion': 'calm', 'take_count': '1'}],
    )
    _write_csv(
        tmp_path / 'logs' / 'production_manifest.csv',
        [{
            'created_at': '2026-07-21T00:00:00+00:00', 'line_id': 'S01',
            'character_id': 'A', 'emotion': 'calm', 'take': '01', 'text': '台詞',
            'output_path': relative, 'status': 'generated',
        }],
    )
    TrashManager(tmp_path).move_to_trash(
        [source],
        action_type='character',
        safe_name='A',
        metadata={'character_id': 'A'},
    )

    result = AudioScanner(tmp_path).scan_production()

    assert result['count'] == 0
    assert result['removed_count'] == 0
    assert result['groups'] == []
