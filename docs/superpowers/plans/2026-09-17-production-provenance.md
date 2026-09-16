# Production Provenance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 讓 production 系統能區分目前版本、舊 revision 與無法驗證的 legacy WAV，不再只靠檔名把上一版台詞誤算成目前完成。

**Architecture:** 以 `production-fingerprint/v1` 對生成相關輸入建立 canonical SHA-256 provenance；新生成結果把 fingerprint 寫入 append-only manifest，`ProductionTakeIndex` 再把可辨識 WAV 分類成 CURRENT / STALE_REVISION / LEGACY_UNVERIFIED / AMBIGUOUS / UNRESOLVABLE_CURRENT。第一版只採 observation mode，不讓 legacy 資產自動觸發全庫重生；永久 take high-water 契約維持不變。

**Tech Stack:** Python 3、stdlib `hashlib/json/pathlib/csv`、pytest、FastAPI 現有 production plan API、CSV append-only manifest。

**Spec:** `docs/superpowers/specs/2026-09-16-production-provenance-design.md`

## Global Constraints

- `line_id` 保持永久身分，不新增使用者手動 revision 欄。
- WAV 不覆寫、不就地刪除、不 rename；trash 契約不變。
- take number 永久遞增；STALE / LEGACY 仍參與 historical high-water。
- production manifest 保持 append-only；不得改寫歷史語意。
- 第一版 observation mode：LEGACY_UNVERIFIED 不因升級自動觸發全庫補生成。
- 不改 `script.csv` schema、take seed 算法、ComfyUI workflow、Phase M。
- 所有 Python 新增/修改程式依 repo 規則保留中文註解/docstring。
- 每個 task 先寫 failing test，再做最小實作；每 task 獨立 commit。

---

## File Map

- Create `src/production_provenance.py`：canonical payload、reference audio identity cache、fingerprint 計算。
- Modify `src/manifest_writer.py`：提供 append-only CSV additive schema evolution，避免既有表頭靜默丟新欄。
- Modify `src/batch_generate_from_profile.py`：在真正生成時建立 provenance，成功 manifest 寫入 fingerprint；skip-existing 不偽造 provenance。
- Modify `src/production_batches.py`：interactive reservation 保存 fingerprint/ref identity。
- Modify `src/production_takes.py`：讀取 provenance、分類 take；high-water 邏輯保持舊語意。
- Modify production plan/router/scan 的既有 additive response surface：揭露 provenance counts/status，不改既有欄語意。
- Create `tests/test_production_provenance.py`：fingerprint/ref identity/schema/分類核心測試。
- Modify `tests/test_production_takes.py`：stale/legacy/high-water/restart regression。
- Add/modify production API tests：observation-mode additive response。
- Create `tests/test_production_provenance_scale.py`：5000-line synthetic benchmark harness；先記 baseline，再設定只防結構性退化的寬鬆 threshold。

---

### Task 1: Safe additive manifest schema evolution

**Files:**
- Modify: `src/manifest_writer.py`
- Create: `tests/test_production_provenance.py`

**Interfaces:**
- Produces: `append_csv_row(path, fieldnames, row, *, additive_columns=()) -> None`（或等價、保持既有呼叫相容的 signature）。
- Contract: additive columns 缺於既有 header 時，以安全 migration 建立新表頭並保留所有既有列與欄值；不得用 `extrasaction="ignore"` 靜默遺失新 provenance 欄。

- [ ] **Step 1: 寫 failing tests**

```python
def test_append_csv_row_adds_requested_columns_without_losing_history(tmp_path):
    path = tmp_path / "production_manifest.csv"
    path.write_text("line_id,take,status\nL1,1,generated_comfy\n", encoding="utf-8-sig")

    append_csv_row(
        path,
        ["line_id", "take", "status", "production_fingerprint", "fingerprint_schema"],
        {
            "line_id": "L1",
            "take": "2",
            "status": "generated_comfy",
            "production_fingerprint": "abc",
            "fingerprint_schema": "production-fingerprint/v1",
        },
        additive_columns=("production_fingerprint", "fingerprint_schema"),
    )

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["line_id"] == "L1"
    assert rows[0]["production_fingerprint"] == ""
    assert rows[1]["production_fingerprint"] == "abc"


def test_append_csv_row_without_additive_columns_keeps_legacy_header(tmp_path):
    # 保護其他 manifest/errors 的既有契約。
    ...
```

第二個測試實際填入：建立 `a,b` 舊表，呼叫 `append_csv_row(path,["a","b","c"],{"a":"3","b":"4","c":"5"})`，assert header 仍只有 `a,b` 且新列為 `3,4`。

- [ ] **Step 2: 跑測試確認失敗**

Run: `python -m pytest tests/test_production_provenance.py -v`
Expected: 第一個測試因 signature 不接受 `additive_columns` 或新欄未寫入而 FAIL。

- [ ] **Step 3: 實作最小安全 migration**

實作要求：

```python
def append_csv_row(path, fieldnames, row, *, additive_columns=()):
    # 1. 讀 existing header。
    # 2. missing_additive = requested additive columns 中不存在者。
    # 3. 若有 missing_additive：讀完整既有 rows，寫同目錄 temp，
    #    header = existing_header + missing_additive；舊列新欄補空字串；flush + os.fsync；os.replace。
    # 4. 再 append 新列。
    # 5. additive_columns 空時維持現有「沿用舊 header」行為。
```

不得改變既有非 additive 呼叫語意。

- [ ] **Step 4: 跑 focused + manifest regression**

Run: `python -m pytest tests/test_production_provenance.py tests/test_compatibility_contract.py -v`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add src/manifest_writer.py tests/test_production_provenance.py
git commit -m "feat: evolve production manifest schema safely"
```

---

### Task 2: Canonical production fingerprint and reference audio identity

**Files:**
- Create: `src/production_provenance.py`
- Modify: `tests/test_production_provenance.py`

**Interfaces:**
- Produces: `FINGERPRINT_SCHEMA = "production-fingerprint/v1"`
- Produces: `ReferenceAudioIdentity(path: str, sha256: str)` dataclass（可再含 resolved path/metadata 供 debug，但 hash payload 只吃 sha256）。
- Produces: `reference_audio_identity(path: Path) -> ReferenceAudioIdentity`
- Produces: `production_fingerprint(line: Mapping[str, Any], profile: Mapping[str, Any], *, engine: str, ref_audio_sha256: str) -> str`

- [ ] **Step 1: 寫 fingerprint failing tests**

測試固定 payload，assert：

```python
base = {"line_id":"L1","character_id":"A","text":"Hello","emotion":"calm"}
profile = {"profile_id":"P1","ref_text":"ref","language":"English"}
f1 = production_fingerprint(base, profile, engine="qwen3_comfy", ref_audio_sha256="a"*64)
assert f1 == production_fingerprint(dict(base), dict(profile), engine="qwen3_comfy", ref_audio_sha256="a"*64)
assert f1 != production_fingerprint({**base,"text":"Goodbye"}, profile, engine="qwen3_comfy", ref_audio_sha256="a"*64)
assert f1 != production_fingerprint(base, {**profile,"profile_id":"P2"}, engine="qwen3_comfy", ref_audio_sha256="a"*64)
assert f1 != production_fingerprint(base, profile, engine="other", ref_audio_sha256="a"*64)
assert f1 != production_fingerprint(base, profile, engine="qwen3_comfy", ref_audio_sha256="b"*64)
```

另測 `take_count`、seed/batch salt 不在輸入介面，改 `take_count` 不改 hash。

- [ ] **Step 2: 寫 ref same-path-bytes-change failing test**

建立 `ref.wav` bytes=`one` → identity1；覆寫同一路徑 bytes=`two-two` 並確保 metadata fingerprint 改變 → identity2；assert sha 不同。另測不存在路徑 raise `FileNotFoundError`。

- [ ] **Step 3: 跑測試確認失敗**

Run: `python -m pytest tests/test_production_provenance.py -v`
Expected: import/module FAIL。

- [ ] **Step 4: 實作 canonical helper**

Canonical JSON 明確使用：

```python
json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
```

payload 值使用 `str(value or "").strip()`；`ref_audio_sha256` 必須為 64 hex，否則 `ValueError`。reference cache key 至少含 resolved path、`st_size`、`st_mtime_ns`；cache hit 才可跳過重 hash。

- [ ] **Step 5: 跑 focused tests**

Run: `python -m pytest tests/test_production_provenance.py -v`
Expected: PASS。

- [ ] **Step 6: Commit**

```bash
git add src/production_provenance.py tests/test_production_provenance.py
git commit -m "feat: add production provenance fingerprint"
```

---

### Task 3: Write trustworthy provenance on generated takes

**Files:**
- Modify: `src/batch_generate_from_profile.py`
- Modify: `tests/test_production_provenance.py`
- Modify relevant existing production generation tests if helper signatures require fixtures.

**Interfaces:**
- Consumes: `reference_audio_identity()`, `production_fingerprint()`, `FINGERPRINT_SCHEMA`.
- Produces manifest columns: `production_fingerprint`, `fingerprint_schema` for newly generated takes.
- `skipped_exists` must never invent provenance.

- [ ] **Step 1: 寫 failing tests**

建立 fake engine/temp wav fixture，呼叫 `generate_take()` 後讀 manifest，assert generated row 有 schema/hash。

另建立已存在 output path、無舊 provenance，呼叫 `generate_take(... allow_skip_existing=True)`，assert `skipped_exists` row 的 fingerprint/schema 為空。

- [ ] **Step 2: 跑測試確認失敗**

Run: `python -m pytest tests/test_production_provenance.py -v`
Expected: manifest 缺 provenance 欄而 FAIL。

- [ ] **Step 3: 修改 `write_manifest` 與 `generate_take`**

`generate_take` 在 engine call 前 resolve ref path + identity，一次計算 fingerprint；成功 finalize 後把同一 fingerprint 寫 manifest。`write_manifest` 接受 optional provenance args，呼叫 Task 1 additive schema evolution。

`skipped_exists` 路徑第一版直接寫空 provenance；不要用 current inputs 補舊 WAV。

- [ ] **Step 4: 跑 production focused regression**

Run: `python -m pytest tests/test_production_provenance.py tests/test_production_takes.py tests/test_comfy_workflow_engine.py -v`
Expected: PASS。

- [ ] **Step 5: Commit**

```bash
git add src/batch_generate_from_profile.py tests/test_production_provenance.py
git commit -m "feat: record provenance for generated takes"
```

---

### Task 4: Persist provenance in interactive batch reservations and reject revision drift

**Files:**
- Modify: `src/production_batches.py`
- Modify: `src/batch_generate_from_profile.py`
- Modify existing production batch tests (locate the tests that create append/replace reservations; do not create a duplicate harness).

**Interfaces:**
- Reservation additive fields: `production_fingerprint`, `fingerprint_schema`, `ref_audio_identity`.
- `_matching_batch_inputs(...)` or a focused helper verifies current fingerprint equals reservation fingerprint before any new engine call.

- [ ] **Step 1: 找到既有 reservation test file 並新增 failing cases**

新增兩案：reservation 建立後只改 `text` → `ProductionBatchStateError`；reservation 建立後同 ref path 換 bytes → 同樣拒絕。既有未變輸入可正常 resume。

- [ ] **Step 2: 跑該 test file 確認 FAIL**

Run: `python -m pytest <existing-production-batch-test-file> -v`
Expected: 新 revision drift case FAIL。

- [ ] **Step 3: reservation 建立時保存 provenance**

建立 batch 前先 resolve profile ref identity；保存 fingerprint/schema/ref sha。舊 batch 沒這些欄時維持既有 snapshot 驗證，不把舊 batch 偽裝成 v1 provenance。

- [ ] **Step 4: resume 時驗證**

若 batch 有 `fingerprint_schema == FINGERPRINT_SCHEMA`，重新計算 current fingerprint；不等即 raise `ProductionBatchStateError("batch 建立後 production revision 已變更")`。ref 不存在亦 fail closed。

- [ ] **Step 5: 跑 batch + production regression**

Run: `python -m pytest tests -k "production_batch or production_takes or provenance" -v`
Expected: 新舊 tests PASS。

- [ ] **Step 6: Commit**

```bash
git add src/production_batches.py src/batch_generate_from_profile.py tests
git commit -m "feat: bind interactive batches to production revision"
```

---

### Task 5: Classify active WAV provenance without changing high-water

**Files:**
- Modify: `src/production_takes.py`
- Modify: `tests/test_production_takes.py`
- Modify: `tests/test_production_provenance.py`

**Interfaces:**
- Add enum/string constants: `CURRENT`, `STALE_REVISION`, `LEGACY_UNVERIFIED`, `AMBIGUOUS`, `UNRESOLVABLE_CURRENT`.
- Extend `ActiveProductionTake` additively with `provenance_status` and optional `production_fingerprint`.
- Extend `ProductionLineTakePlan` with status counts; observation-mode `active_count` remains backward-compatible until strict gate.

- [ ] **Step 1: 寫 classification failing tests**

Cases：
1. matching fingerprint → CURRENT。
2. text/profile/ref/engine 任一改變 → STALE_REVISION。
3. legacy manifest 無 fingerprint → LEGACY_UNVERIFIED。
4. 同 `(line_id,take,path)` 有兩個不同成功 fingerprint → AMBIGUOUS。
5. current ref 缺失 → UNRESOLVABLE_CURRENT。

- [ ] **Step 2: 寫 high-water invariant test**

STALE Take 9 + current target 1 時 `historical_max_take == 9`、下一個仍 10。Observation mode 不自動要求補齊 legacy corpus。

- [ ] **Step 3: 跑 tests 確認 FAIL**

Run: `python -m pytest tests/test_production_takes.py tests/test_production_provenance.py -v`
Expected: 新欄/分類不存在而 FAIL。

- [ ] **Step 4: 建立 manifest provenance index**

索引 key 必須能唯一連到 active file；優先使用 normalized `output_path` + line_id + take。只接受成功 generated provenance；`skipped_exists` 無 fingerprint 不提升。若同 key 有衝突成功 fingerprint → AMBIGUOUS。

- [ ] **Step 5: 分類 active takes**

每