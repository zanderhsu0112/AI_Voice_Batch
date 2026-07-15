'''驗證 Windows Web UI 啟動器不只依賴 PATH 內的 conda。'''

from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
RUN_WEBUI = ROOT_DIR / 'run_webui.bat'


def test_run_webui_finds_common_conda_locations_and_stops_on_failure() -> None:
    '''桌面雙擊環境應找到常見 Anaconda/Miniconda，失敗時不得落到系統 Python。'''
    script = RUN_WEBUI.read_text(encoding='utf-8')

    assert 'where conda' in script
    assert '%LOCALAPPDATA%\\anaconda3\\Scripts\\activate.bat' in script
    assert '%LOCALAPPDATA%\\miniconda3\\Scripts\\activate.bat' in script
    assert '%USERPROFILE%\\anaconda3\\Scripts\\activate.bat' in script
    assert '%ProgramData%\\anaconda3\\Scripts\\activate.bat' in script
    assert 'if not defined ENV_READY' in script
    assert 'exit /b 1' in script
    assert 'python -c "import fastapi, uvicorn"' in script
    assert script.index('cd /d "%~dp0"') < script.index('python src\\webui_app.py')
