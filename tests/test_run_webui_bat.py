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
    # `websockets` 不是多打的：`requirements.txt` 宣告的是 `uvicorn[standard]`，
    # 而 websockets 正是那個 extra 會裝進來的東西。探測它等於在驗
    # 「裝的是 uvicorn[standard] 而不是裸 uvicorn」。
    #
    # 這條斷言原本寫成 `import fastapi, uvicorn`，2026-08-26 的 218aaa0 把啟動器的
    # 探測、pip 提示與錯誤訊息三行一起加上了 websockets，測試沒有跟著更新，
    # 從此紅到 2026-08-30。更新它是讓測試去斷言那個**更強**的真實行為，
    # 不是為了讓 CI 綠燈而放寬檢查。
    assert 'python -c "import fastapi, uvicorn, websockets"' in script
    assert script.index('cd /d "%~dp0"') < script.index('python src\\webui_app.py')
