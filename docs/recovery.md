# 出事了怎麼回去 — `AI_Voice_Batch`

> 給不寫程式的人看的。**你不需要記住任何指令**——把需要的那一句唸給 AI 聽就好。
> 詞的意思、整套流程與 Release 政策在 `omega` repo：`docs/GITHUB_FOR_ZANDER.md`、
> `docs/github-workflow.md`、`docs/release-policy.md`。
>
> `現況日期` 2026-09-03。

---

## 這個 repo 最該先知道的一件事

**生成的音訊不在版控裡；生成的「紀錄」在。**

`out/` 整個被 `.gitignore` 排除，所以每一個實際的 `.wav` 都不在 git 裡。
但這四個檔在版控裡，而且每次生成都會寫：

```
logs/voice_design_manifest.csv   階段① 生成紀錄
logs/production_manifest.csv     階段② 生成紀錄
logs/manifest.csv
logs/errors.csv                  失敗紀錄
```

意思是：**git 查得到「那個檔曾經生成過、參數是什麼」，但拿不回那個檔本身。**
音訊要靠**重新生成**，或靠你自己的備份。

`好消息是這個 repo 本來就不刪音訊` 紅線寫在 `AGENTS.md` 第一條：
**不覆蓋、不就地刪除任何音訊檔**。唯一的刪除路徑是回收站兩段式——
程式只能把音訊「移入」`out/trash/`，永久刪除只存在於回收站裡那個動作，
而且必須由 UI 雙重確認。所以「音訊不見了」的第一個猜測應該是
**它在回收站，不是它被刪了**。

---

## 先做這一件事：停手

發現不對的時候，**先停手，不要再跑任何指令**。

git 幾乎不會弄丟已經 commit 過的東西，但**沒 commit 過的就真的會不見**。

> 「先不要動，幫我看現在是什麼狀態。」

`這個 repo 額外要先看的一個地方` **`out/trash/`**。
音訊「不見了」的時候先去那裡找，那才是它最可能待的地方。
每個資料夾裡都有 `trash_manifest.json` 記著它原本在哪。

---

## 一頁決策表

| 你的處境 | 嚴重度 | 去哪一節 |
|---|---|---|
| 音訊好像不見了 | 通常是假警報 | [0](#0-音訊不見了) |
| AI 在分支上改壞了，還沒交作業 | 最輕 | [1](#1-ai-改壞了還沒交作業) |
| PR 開了，看了覺得不對，還沒 merge | 輕 | [2](#2-pr-開了但還沒-merge) |
| 已經 merge 進 `master` 才發現壞掉 | 中 | [3](#3-已經-merge-了才發現壞掉) |
| 不知道哪一版還是好的 | 中 | [4](#4-怎麼找上一個可用版本) |
| 想把某一版永久釘住 | — | [5](#5-releasetag-怎麼用) |

`注意` 這個 repo 的正式版分支叫 **`master`**，不是 `main`。這不是壞掉，是歷史。

---

## 0. 音訊不見了

先去 `out/trash/` 看。程式沒有其他刪除路徑——除了回收站裡的「永久刪除／清空」，
而那個動作需要在 UI 上雙重確認。

還是找不到的話，用版控裡的 manifest 反查：

> 「從 `logs/production_manifest.csv` 找出 `<角色/批次>` 生成過哪些檔，
> 跟 `out/` 底下實際有的比對，列出少了哪些。」

比對出來的清單就是要重新生成的範圍。**參數都在 manifest 裡，不用重猜。**

---

## 1. AI 改壞了，還沒交作業

最輕。改動只在一條分支上，`master` 完全沒被碰過。

> 「這條分支丟掉，從 `master` 重新開一條。」

`不要叫它跑` `git reset --hard`、`git clean`。那兩個會連你自己還沒存的東西一起清掉。
在這個 repo 尤其危險：`out/`、`config/app_config.json`、`webui_config.json`
都不在版控裡，被清掉就是真的沒了。

---

## 2. PR 開了但還沒 merge

在 PR 頁面按 **Close pull request** 就結束了。或者：

> 「`AI_Voice_Batch#<編號>` 這個 PR 關掉。」

`關掉不等於刪掉` 做過什麼、為什麼被否決，全部留著。

`不確定的時候` 不用急著關。PR 不會自己 merge——**merge 只有你能做**。

---

## 3. 已經 merge 了才發現壞掉

救得回來，而且不必抹掉任何歷史。

> 「把 `AI_Voice_Batch#<編號>` 那次 merge 退掉。」

AI 會做的事叫 **revert**：**新增**一顆「把上次的改動反過來做一次」的 commit。
`master` 回到 merge 之前，但**歷史一個字都沒被抹掉**。

`給 AI 的技術註記` 這個 repo 的 merge 是 merge commit，
`git revert <sha>` 會失敗（`error: commit … is a merge but no -m option was given.`），
正確的是 `git revert -m 1 <merge-sha>`。

`退掉程式不等於退掉音訊` revert 只還原版控裡的檔。
已經生成出來的 `.wav` 不會跟著變回去，也不會被刪掉——它們本來就不在 git 裡。
如果那次改動讓某一批生成得不對，處理方式是**把那批移進回收站再重生**，
不是指望 revert 幫你清乾淨。

---

## 4. 怎麼找上一個可用版本

「可用」在這個 repo 有客觀定義：**在乾淨的 Windows 機器上匯入得起來、
測試全數通過，而且「不覆寫既有輸出」那條紅線還在。**

> 「找出最後一個檢查全綠的版本。」

或自己看：[Actions](https://github.com/zanderhsu0112/AI_Voice_Batch/actions)，
往下捲到第一個 ✅。

想在自己機器上確認某一版真的好用：

```bash
python -m pytest -q
```

exit 0 就是好的。2026-09-03 本機實測：**391 passed、3 skipped**。
那三個 skip 是 symlink 測試——在 Windows 上建 symlink 需要特權，
所以它們在你的機器上本來就會 skip，不是壞掉。

`一個誠實的但書` 綠勾只證明**匯入得起來、測得過**。
它**不證明聲音對**。角色語氣、唸法、情緒，永遠只有你聽了才算。
這正是 PR 上那句「Passing automated checks does not imply creative approval」的意思。

`CI 不會生成任何音訊` 它不呼叫任何付費 API、不下載模型、不把任何東西寫回 repo。

---

## 5. Release／Tag 怎麼用

**Tag** 是釘在某一顆 commit 上的名字。**Release** 是在 tag 之上再加一頁說明。

`現況 2026-09-03` 這個 repo **一個 tag 和 Release 都沒有**。

所以**第一個 tag 的名字會變成這個 repo 的慣例**——那個決定是你的，文件不替你選。
`omega` 與 `MV` 用的是 `milestone/<用連字號串起來的英文短句>`，跟它們對齊最省事，
但那是建議不是預設值。

**你需要它的時候是這一種**：某一版跑出來的聲音是對的，你想永久指得回去。

> 「把現在這一版釘一個 tag，叫 `<名字>`。」

`規則` **AI 不會自己建 Release 或 tag。** 建它等於宣告「這一版可以了」，
那是創作判斷。細節看 `omega` 的 `docs/release-policy.md`。

---

## git 救不回來的東西

| 路徑 | 是什麼 | 壞掉了怎麼辦 |
|---|---|---|
| `out/` | **所有生成的音訊** | 用 manifest 反查後**重新生成**，或靠你自己的備份 |
| `data/backups/` | 程式自己的備份 | 沒了就沒了 |
| `config/app_config.json`、`webui_config.json` | **本機設定** | 每台各自的，要重設一次 |
| `logs/.hash_cache.json`、`.scan_cache.json` | 掃描快取 | 重掃就有 |
| `.venv/`、`__pycache__/`、`.tmp/` | Python 環境與暫存 | 重建 |

`版控裡的是這些` `src/`、`tests/`、`data/` 的 JSON 與 CSV
（`projects.json`、`production_queue.json`、`character_labels.csv` 等）、
`logs/` 的四個 manifest、以及所有文件。
**角色設定、佇列、生成紀錄是安全的；音訊本身不是。**

`真正的風險不在這張表` 最危險的是**你剛做完、還沒 commit 的工作**。

---

## 這個 repo 有一條不能為了讓程式跑起來而放寬的紅線

`AGENTS.md` 是這個 repo 的行為權威（`CLAUDE.md` 只是指標，兩者衝突時 `AGENTS.md` 贏）。
第一條就是：

> 不覆蓋、不就地刪除任何音訊檔。唯一的刪除路徑＝回收站兩段式。

`唯一的例外` `.tmp/` 底下的第一層子目錄——那是 pytest 測試工作區，
裡面的音訊是測試自己造的合成素材，不進 manifest、不可能是你的資產。
這個例外**嚴格限於 `.tmp/`**，不擴及 `out/`、`data/`、`logs/` 任何路徑。

你會用到這件事的時機是：**AI 說「要讓程式能覆寫／直接刪音訊才做得到」的時候。**
那句話本身就是警訊。

---

## 這份文件不會教的

`git rebase`、`git reset --hard`、`cherry-pick`、改寫歷史、解衝突——一律交給 AI。
它們共同的特性是：**做錯了會真的弄丟東西**，而上面幾節沒有任何一節需要它們。

如果 AI 說「這件事需要 rebase / force push / 改歷史」，那是該停下來問清楚的訊號。
