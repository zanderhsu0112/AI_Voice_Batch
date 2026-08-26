'''依台詞長度推算生成上限（v1.5 L2）的規則測試。

重點在兩個上限的**作用域差異**：token 逐段生效（依最長一段），時長驗整個合併檔
（依全部段落加總＋顯式停頓）。這是最容易做錯的地方，因此獨立測。
'''

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from speech_budget import (  # noqa: E402
    AUTO,
    MAX_MAX_NEW_TOKENS,
    MAX_NEW_TOKENS_STEP,
    MIN_MAX_NEW_TOKENS,
    auto_max_duration_seconds,
    auto_max_new_tokens,
    estimate_longest_segment_seconds,
    estimate_total_seconds,
    is_auto,
    resolve_max_duration_seconds,
    resolve_max_new_tokens,
    split_speech_segments,
    sum_pause_seconds,
)


def test_segments_follow_node_split_rules() -> None:
    '''切段規則必須與節點的 _parse_text_with_pauses 一致：換行＋[pause:] 標記。'''
    text = '第一句。[pause:0.8]第二句。\n\n第三句。[p:1.5]  \n第四句。'

    assert split_speech_segments(text) == ['第一句。', '第二句。', '第三句。', '第四句。']


def test_pause_markers_are_summed_not_spoken() -> None:
    '''[pause:N] 只計入停頓秒數，不計入語音長度。'''
    assert sum_pause_seconds('甲。[pause:0.8]乙。[p:1.5]丙。') == pytest.approx(2.3)
    # 停頓標記本身不該被當成要唸出來的字。
    assert estimate_longest_segment_seconds('[pause:5.0]') == 0.0


def test_token_budget_uses_longest_segment_not_total() -> None:
    '''token 逐段生效：五行的預算應等於一行，不隨行數累加。'''
    single = '這是一句大約二十個字的測試台詞內容。'
    five_lines = '\n'.join([single] * 5)

    assert estimate_longest_segment_seconds(five_lines) == pytest.approx(
        estimate_longest_segment_seconds(single)
    )
    assert auto_max_new_tokens(five_lines) == auto_max_new_tokens(single)


def test_duration_budget_uses_total_not_longest_segment() -> None:
    '''時長驗整個合併檔：五行的總長必須接近一行的五倍，並含顯式停頓。'''
    single = '這是一句大約二十個字的測試台詞內容。'
    five_lines = '\n'.join([single] * 5)

    assert estimate_total_seconds(five_lines) == pytest.approx(
        estimate_total_seconds(single) * 5
    )
    assert estimate_total_seconds(f'{single}[pause:2.0]') == pytest.approx(
        estimate_total_seconds(single) + 2.0
    )


def test_longer_text_raises_both_limits() -> None:
    '''台詞越長，兩個上限都要跟著變大——這就是本機制的目的。'''
    short = '好。'
    long_line = '我' * 300 + '。'

    assert auto_max_new_tokens(long_line) > auto_max_new_tokens(short)
    assert auto_max_duration_seconds(long_line, 30.0) > auto_max_duration_seconds(short, 30.0)


def test_short_text_keeps_the_stage_floor() -> None:
    '''短文本的時長上限維持階段底線＝v1.4 的固定上限，既有內容零行為變化。'''
    assert auto_max_duration_seconds('好。', 30.0) == 30.0
    assert auto_max_duration_seconds('好。', 20.0) == 20.0
    # 怪物叫聲這類非詞彙文本估不準，底線正是為了不讓它產生新的誤判。
    assert auto_max_duration_seconds('HRRRGH—KRAAAAW! SKRREEEAAAH—rrrgh...', 20.0) == 20.0


def test_token_budget_stays_within_node_bounds() -> None:
    '''token 值域必須落在節點宣告的範圍內，且為 step 64 的倍數。'''
    for text in ['', '短。', '我' * 5000]:
        tokens = auto_max_new_tokens(text)
        assert MIN_MAX_NEW_TOKENS <= tokens <= MAX_MAX_NEW_TOKENS
        assert tokens % MAX_NEW_TOKENS_STEP == 0


def test_token_floor_exceeds_duration_floor() -> None:
    '''token 底線必須高於時長底線換算的 token 數，確保先被時長檢查擋下而非靜默截斷。'''
    assert MIN_MAX_NEW_TOKENS > 30.0 * 12


def test_explicit_numbers_bypass_estimation() -> None:
    '''填明確數字＝手動覆寫，完全不推算（v1.4 固定上限行為的回歸保護）。'''
    long_line = '我' * 300 + '。'

    assert resolve_max_new_tokens(long_line, 64) == 64
    assert resolve_max_duration_seconds(long_line, 30.0, minimum_seconds=30.0) == 30.0
    assert resolve_max_duration_seconds('好。', 5.0, minimum_seconds=30.0) == 5.0


def test_auto_sentinel_is_recognised_case_insensitively() -> None:
    '''設定值大小寫與前後空白不該影響 auto 判定。'''
    assert is_auto(AUTO)
    assert is_auto(' Auto ')
    assert not is_auto(64)
    assert not is_auto('automatic')


def test_multilingual_text_is_estimated() -> None:
    '''中日韓以字計、拉丁語系以詞計，兩者都要有非零估算。'''
    assert estimate_longest_segment_seconds('あの日のことを覺えている') > 0
    assert estimate_longest_segment_seconds('This is an English line') > 0
    assert estimate_longest_segment_seconds('안녕하세요 반갑습니다') > 0
