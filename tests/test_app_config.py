'''app_config 四層優先序與回歸測試（v1.2 P1）。'''

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from app_config import ConfigError, load_app_config  # noqa: E402


def _write_config(tmp_path: Path, payload: dict) -> Path:
    '''把設定內容寫成暫存 config 檔。'''
    path = tmp_path / 'app_config.json'
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    return path


def test_defaults_match_v11_behavior(tmp_path: Path) -> None:
    '''沒有 config 檔與環境變數時，所有值必須等於 v1.1 的散落常數（刪檔回歸）。'''
    config = load_app_config(tmp_path / 'missing.json', environ={})

    assert config.get('comfy.server') == 'auto'
    assert config.get('comfy.probe_hosts') == [
        '127.0.0.1:8000', '127.0.0.1:8188', '127.0.0.1:8189', '127.0.0.1:8190',
    ]
    assert config.get('comfy.timeout_seconds') == 30.0
    # P2 起 ref 上傳預設走 http（規格指定的新預設）；其餘鍵仍與 v1.1 常數一致。
    assert config.get('comfy.ref_upload_mode') == 'http'
    assert config.get('comfy.input_dir') == str(Path.home() / 'Documents' / 'ComfyUI' / 'input')
    # v1.5 L2：三個生成上限改為依台詞長度推算（見 speech_budget），內建預設為 "auto"。
    assert config.get('generation.max_new_tokens') == 'auto'
    assert config.get('generation.max_duration_stage1') == 'auto'
    assert config.get('generation.max_duration_stage2') == 'auto'
    assert all(entry['source'] == 'default' for entry in config.report())


def test_config_file_layer_overrides_defaults(tmp_path: Path) -> None:
    '''config 檔提供的值生效且來源標為 config。'''
    path = _write_config(tmp_path, {
        'comfy': {'server': '192.168.1.50:8188', 'probe_hosts': ['10.0.0.2:8188']},
        'generation': {'max_new_tokens': 128},
    })

    config = load_app_config(path, environ={})

    assert config.get('comfy.server') == '192.168.1.50:8188'
    assert config.source('comfy.server') == 'config'
    assert config.get('comfy.probe_hosts') == ['10.0.0.2:8188']
    assert config.get('generation.max_new_tokens') == 128
    # 未提供的鍵仍是內建預設。
    assert config.get('comfy.ref_upload_mode') == 'http'
    assert config.source('comfy.ref_upload_mode') == 'default'


def test_env_layer_overrides_config_file(tmp_path: Path) -> None:
    '''環境變數（AVB_ 前綴）優先於 config 檔；probe_hosts 用逗號分隔。'''
    path = _write_config(tmp_path, {'comfy': {'server': '1.1.1.1:8188', 'timeout_seconds': 10}})

    config = load_app_config(path, environ={
        'AVB_COMFY_SERVER': '2.2.2.2:8189',
        'AVB_COMFY_PROBE_HOSTS': '3.3.3.3:8000, 4.4.4.4:8188',
    })

    assert config.get('comfy.server') == '2.2.2.2:8189'
    assert config.source('comfy.server') == 'env'
    assert config.get('comfy.probe_hosts') == ['3.3.3.3:8000', '4.4.4.4:8188']
    assert config.source('comfy.probe_hosts') == 'env'
    # env 沒碰的鍵沿用 config 層。
    assert config.get('comfy.timeout_seconds') == 10.0
    assert config.source('comfy.timeout_seconds') == 'config'


def test_cli_layer_wins_via_resolve(tmp_path: Path) -> None:
    '''resolve() 傳入 CLI 值時最優先且來源標為 cli；未傳時回落下層。'''
    path = _write_config(tmp_path, {'comfy': {'server': '1.1.1.1:8188'}})
    config = load_app_config(path, environ={'AVB_COMFY_SERVER': '2.2.2.2:8189'})

    value, source = config.resolve('comfy.server', '5.5.5.5:9000')
    assert (value, source) == ('5.5.5.5:9000', 'cli')

    value, source = config.resolve('comfy.server', None)
    assert (value, source) == ('2.2.2.2:8189', 'env')


def test_null_and_empty_values_fall_through(tmp_path: Path) -> None:
    '''config 的 null／空字串與 env 的空字串都視同未設定（範本可整份照抄）。'''
    path = _write_config(tmp_path, {
        'comfy': {'server': None, 'probe_hosts': None, 'input_dir': ''},
    })

    config = load_app_config(path, environ={'AVB_COMFY_SERVER': ''})

    assert config.get('comfy.server') == 'auto'
    assert config.source('comfy.server') == 'default'
    assert config.source('comfy.probe_hosts') == 'default'
    assert config.source('comfy.input_dir') == 'default'


def test_comment_keys_are_ignored(tmp_path: Path) -> None:
    '''底線開頭的鍵是中文註解，讀取時必須忽略。'''
    path = _write_config(tmp_path, {
        '_說明': '這是註解',
        'comfy': {'_server': '說明文字', 'server': '9.9.9.9:8000'},
    })

    config = load_app_config(path, environ={})

    assert config.get('comfy.server') == '9.9.9.9:8000'


def test_invalid_values_raise_chinese_config_error(tmp_path: Path) -> None:
    '''不合法的值要在載入階段就報中文錯誤，而不是跑到一半炸。'''
    cases = [
        {'comfy': {'ref_upload_mode': 'ftp'}},
        {'comfy': {'timeout_seconds': -1}},
        {'generation': {'max_new_tokens': 0}},
        # "auto" 以外的字串仍必須被擋下，不能因為新增哨兵值就放行任意字串。
        {'generation': {'max_new_tokens': 'automatic'}},
        {'generation': {'max_duration_stage2': 'auto2'}},
        {'comfy': {'probe_hosts': []}},
        {'comfy': {'unknown_key': 1}},
    ]
    for payload in cases:
        path = _write_config(tmp_path, payload)
        with pytest.raises(ConfigError):
            load_app_config(path, environ={})


def test_generation_limits_accept_auto_and_explicit_numbers(tmp_path: Path) -> None:
    '''v1.5 L2：三個生成上限接受 "auto" 或明確數字，明確數字＝沿用 v1.4 固定上限。'''
    path = _write_config(tmp_path, {
        'generation': {
            'max_new_tokens': 'auto',
            'max_duration_stage1': 20,
            'max_duration_stage2': 45.5,
        },
    })

    config = load_app_config(path, environ={})

    assert config.get('generation.max_new_tokens') == 'auto'
    assert config.get('generation.max_duration_stage1') == 20.0
    assert config.get('generation.max_duration_stage2') == 45.5


def test_check_report_contains_settings_section(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    '''check 報告必須包含設定分區，逐鍵標示生效值與來源層。'''
    import app_config
    import run_pipeline

    monkeypatch.setattr(
        app_config, '_app_config',
        load_app_config(tmp_path / 'missing.json', environ={'AVB_GENERATION_MAX_NEW_TOKENS': '96'}),
    )

    section = run_pipeline.collect_settings_section()

    assert section['id'] == 'settings'
    lines = [item['cli_line'] for item in section['items']]
    assert any('generation.max_new_tokens = 96（來源：環境變數）' in line for line in lines)
    assert any('comfy.server = auto（來源：內建預設）' in line for line in lines)
