
/* ===== 全站單一播放（§2.6）：播新的自動停舊的 ===== */
document.addEventListener("play", event => {
  if (!(event.target instanceof HTMLMediaElement)) return;
  document.querySelectorAll("audio").forEach(audio => {
    if (audio !== event.target && !audio.paused) audio.pause();
  });
  // 試聽選音的共用播放器不在 DOM 內，需另外停下。
  if (typeof auditionPlayer !== "undefined" && event.target !== auditionPlayer && !auditionPlayer.paused) {
    auditionPlayer.pause();
    auditionState.playingPath = "";
    updateAuditionPlaybackClasses();
  }
}, true);

/* ===== 全域任務面板 ===== */
const JOB_LABELS = {
  voice_design: "音色設計", production: "正式台詞生成",
  clone_preview: "克隆試聽", test_one_line: "單句冒煙測試", review: "重建靜態試聽頁",
};
const ACTIVE_JOB_STATES = new Set(["running", "cancelling"]);
let jobSnapshot = {
  id: "", type: "", state: "idle", progress: {}, logs: [], error: "",
};
let jobSocket = null;
let jobReconnectTimer = null;
let detectedComfyServer = "";
let configuredComfyServer = "";

function openJobDrawer() {
  $("#job-drawer").classList.add("open");
  $("#job-backdrop").classList.add("open");
  $("#job-drawer").setAttribute("aria-hidden", "false");
}

function closeJobDrawer() {
  $("#job-drawer").classList.remove("open");
  $("#job-backdrop").classList.remove("open");
  $("#job-drawer").setAttribute("aria-hidden", "true");
}

function mergeLiveJobProgress(payload) {
  if (payload.event === "run_start") {
    jobSnapshot.progress = {
      event: payload.event, index: 0, total: Number(payload.total || 0),
      generated: 0, skipped: 0, failed: 0,
    };
    jobFailedItems.length = 0;
    return;
  }
  // UX8.3：item_error 本來就帶 character_id／output_path／error，前端原本只加總數字後丟掉。
  // 這裡留下逐筆內容，讓部分失敗當下就看得出「哪一筆、為什麼」，而不是只有一個總數。
  if (payload.event === "item_error") {
    jobFailedItems.push({
      index: Number(payload.index || 0),
      character: String(payload.character_id || ""),
      output: String(payload.output_path || ""),
      error: String(payload.error || "未知錯誤"),
    });
    if (jobFailedItems.length > 200) jobFailedItems.shift();
  }
  const progress = {...(jobSnapshot.progress || {}), ...payload};
  if (payload.event === "item_done") {
    if (payload.status === "skipped_exists") progress.skipped = Number(jobSnapshot.progress?.skipped || 0) + 1;
    else progress.generated = Number(jobSnapshot.progress?.generated || 0) + 1;
  } else if (payload.event === "item_error") {
    progress.failed = Number(jobSnapshot.progress?.failed || 0) + 1;
  } else if (payload.event === "run_summary") {
    progress.index = Number(progress.total || progress.index || 0);
  }
  jobSnapshot.progress = progress;
}

// UX8.3：本輪逐筆失敗（純前端累積；重整頁面後清空，屆時仍可由紀錄與台詞列的 ⚠ 回查）。
const jobFailedItems = [];

// UX3.1：需要載模型的任務——第一筆進度前顯示首載提示；review 這類純整理不列入。
const MODEL_WARMUP_JOBS = new Set(["voice_design", "production", "clone_preview", "test_one_line"]);
let jobElapsedTimer = 0;

// 用後端既有的 started_at 換算經過時間，重整頁面後仍然正確（不新增任何 API 欄位）。
function jobElapsedSeconds() {
  const started = Date.parse(jobSnapshot.started_at || "");
  if (!Number.isFinite(started)) return null;
  return Math.max(0, Math.round((Date.now() - started) / 1000));
}

function formatElapsed(seconds) {
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

// 只更新會逐秒變動的部分，避免整個面板每秒重繪。
function updateJobElapsed() {
  const active = ACTIVE_JOB_STATES.has(jobSnapshot.state);
  const seconds = jobElapsedSeconds();
  const host = $("#job-elapsed");
  if (host) host.textContent = active && seconds !== null ? `已經過 ${formatElapsed(seconds)}` : "";
  // UX3.2 修正 UX3.1：run_start 在讀完 CSV 後幾秒內就送出（早於模型載入），
  // 所以不能用「有沒有收到事件」判斷；真正的沉默期是「已開跑但還沒有任何一筆結果」。
  const progress = jobSnapshot.progress || {};
  const settled = Number(progress.generated || 0) + Number(progress.skipped || 0) + Number(progress.failed || 0);
  const warmingUp = active && MODEL_WARMUP_JOBS.has(jobSnapshot.type) && settled === 0;
  const warmup = $("#job-warmup");
  if (warmup) {
    warmup.hidden = !warmingUp;
    // UX3.2：相位由後端 additive 的 phase 事件決定，不再靠「第一筆很久」推測。
    warmup.textContent = progress.phase === "executing"
      ? "ComfyUI 已開始執行；首次載入模型較久，請稍候——開始逐項產出後這裡會轉為進度。"
      : "已送出，等待 ComfyUI 接手…若遲遲沒有動靜，請確認 ComfyUI 仍在執行且佇列沒有塞住。";
  }
  const wizardProgress = $("#wizard-progress-label");
  if (wizardProgress && warmingUp) {
    const phaseLabel = progress.phase === "executing" ? "ComfyUI 執行中，首次載入模型較久" : "已送出，等待 ComfyUI 接手";
    wizardProgress.textContent = `${phaseLabel}…（已經過 ${formatElapsed(seconds || 0)}）`;
  }
  // 膠囊在「還沒有任何進度可顯示」的那段沉默期改秀經過時間，讓人看得出系統仍在動。
  const pillText = $("#pill-job-text");
  if (pillText && warmingUp) {
    pillText.textContent = `${JOB_LABELS[jobSnapshot.type] || jobSnapshot.type} ${formatElapsed(seconds || 0)}`;
  }
  return warmingUp;
}

function syncJobElapsedTimer() {
  const active = ACTIVE_JOB_STATES.has(jobSnapshot.state);
  if (active && !jobElapsedTimer) jobElapsedTimer = setInterval(updateJobElapsed, 1000);
  else if (!active && jobElapsedTimer) {
    clearInterval(jobElapsedTimer);
    jobElapsedTimer = 0;
  }
  updateJobElapsed();
}

// UX8.3：逐筆失敗清單；有失敗才出現，且第一次出現時自動展開。
function renderJobFailures() {
  const host = $("#job-failures");
  if (!host) return;
  const hadFailures = !host.hidden;
  host.hidden = jobFailedItems.length === 0;
  if (host.hidden) return;
  if (!hadFailures) host.open = true;
  $("#job-failures-summary").textContent = `失敗項目（${jobFailedItems.length}）`;
  $("#job-failures-list").innerHTML = jobFailedItems.map(item => `
    <div class="job-failure-item">
      ${item.index ? `#${item.index} ` : ""}${escapeHtml(item.character ? characterDisplayName(item.character) : "（未知角色）")}
      ${item.output ? `／${escapeHtml(item.output)}` : ""}
      <span class="why">${escapeHtml(item.error)}</span>
    </div>`).join("");
}

function currentJobBusyMessage() {
  if (!ACTIVE_JOB_STATES.has(jobSnapshot.state)) return "";
  const label = JOB_LABELS[jobSnapshot.type] || jobSnapshot.type || "其他任務";
  return `目前「${label}」執行中；完成後可再啟動下一個生成任務。`;
}

function syncJobActionButtons() {
  // 全站維持單一生成任務；同時保留原 title，讓灰色按鈕明確說明被鎖原因。
  const busyMessage = currentJobBusyMessage();
  document.querySelectorAll("[data-job-type]").forEach(button => {
    if (button.dataset.idleTitle === undefined) button.dataset.idleTitle = button.title || "";
    button.disabled = !!busyMessage;
    button.setAttribute("aria-disabled", busyMessage ? "true" : "false");
    if (busyMessage) button.title = busyMessage;
    else if (button.dataset.idleTitle) button.title = button.dataset.idleTitle;
    else button.removeAttribute("title");
  });
}

function renderJobPanel() {
  const progress = jobSnapshot.progress || {};
  const total = Number(progress.total || 0);
  const index = Math.min(total || Number(progress.index || 0), Number(progress.index || 0));
  const percent = total > 0 ? Math.min(100, Math.round(index * 100 / total)) : 0;
  const active = ACTIVE_JOB_STATES.has(jobSnapshot.state);
  const stateLabel = jobSnapshot.state || "idle";

  $("#job-type-label").textContent = JOB_LABELS[jobSnapshot.type] || (jobSnapshot.type || "尚無任務");
  $("#job-state-label").textContent = stateLabel;
  $("#job-state-led").className = `job-state-led ${stateLabel}`;
  $("#job-progress-count").textContent = `${index} / ${total}`;
  $("#job-progress-percent").textContent = total ? `${percent}%` : (active ? "執行中" : "0%");
  $("#job-stat-generated").textContent = Number(progress.generated || 0);
  $("#job-stat-skipped").textContent = Number(progress.skipped || 0);
  $("#job-stat-failed").textContent = Number(progress.failed || 0);
  renderJobFailures();
  $("#job-meter").innerHTML = Array.from({length: 20}, (_, indexValue) =>
    `<span class="${indexValue < Math.round(percent / 5) ? "on" : ""}"></span>`
  ).join("");

  const log = $("#job-log");
  const lines = jobSnapshot.logs || [];
  log.textContent = lines.length ? lines.join("\n") : (jobSnapshot.error || "尚無任務日誌。");
  if (!$("#job-pause-scroll").checked) log.scrollTop = log.scrollHeight;
  $("#btn-cancel-job").disabled = !active || jobSnapshot.state === "cancelling";
  syncJobActionButtons();

  if (typeof updateCharacterWallProgress === "function") updateCharacterWallProgress();
  const wizardProgress = $("#wizard-progress-label");
  if (wizardProgress && active) {
    wizardProgress.textContent = total ? `生成中 ${percent}%（${index} / ${total}）` : "生成中…";
  }

  const pill = $("#pill-job");
  pill.classList.toggle("busy", active);
  pill.classList.toggle("on", jobSnapshot.state === "done");
  $("#pill-job-text").textContent = active
    ? `${JOB_LABELS[jobSnapshot.type] || jobSnapshot.type} ${total ? percent + "%" : "執行中"}`
    : ({done: "完成", failed: "失敗", cancelled: "已取消"}[jobSnapshot.state] || "閒置");

  // UX3.1：最後才跑，讓經過時間與首載提示能覆蓋上面的預設文案。
  syncJobElapsedTimer();
}

function acceptJobState(job) {
  const previousState = jobSnapshot.state;
  const previousId = jobSnapshot.id;
  const wasActive = ACTIVE_JOB_STATES.has(previousState);
  jobSnapshot = {...job, progress: job.progress || {}, logs: job.logs || []};
  renderJobPanel();
  const isActive = ACTIVE_JOB_STATES.has(jobSnapshot.state);
  // 換版按鈕也受單一任務鎖定；只在 active 邊界重繪，避免進度事件打斷文字輸入。
  if (wasActive !== isActive && typeof renderDesignZone === "function") renderDesignZone();
  if (previousId === job.id && wasActive && !isActive) {
    if (typeof clearAudioSelection === "function") clearAudioSelection();
    if (job.type === "voice_design" && $("#wizard-dialog").open && wizardState.step === 2) {
      // 精靈的內嵌候選區：生成結束（成功與否）都刷新，失敗時顯示空狀態可重試。
      wizardShowCandidates();
    }
    if (job.state === "done") {
      if (job.type === "clone_preview") renderCompletedClonePreview(job);
      const nextStep = {
        voice_design: {label: "前往選音", run: () => {
          closeJobDrawer();
          location.hash = "voices";
          setTimeout(() => $("#voices-audition-zone")?.scrollIntoView({block: "start"}), 80);
        }},
        production: {label: "前往成品試聽", run: () => {
          closeJobDrawer();
          location.hash = "lines";
          setTimeout(() => $("#lines-gallery-zone")?.scrollIntoView({block: "start"}), 80);
        }},
      }[job.type] || null;
      const replacementJob = job.type === "production"
        && ["replace_batch", "complete_replacement"].includes(job.generation_mode);
      if (!replacementJob) {
        toast(`${JOB_LABELS[job.type] || job.type}已完成。`, "ok", 4000, nextStep);
      }
    }
    else if (job.state === "cancelled") toast("任務已取消。", "warn");
    else if (job.state === "failed") toast(`任務失敗：${job.error || "請查看日誌"}`, "err", 6500);
    if (job.type === "clone_preview" && job.state !== "done") {
      if (clonePreviewContext === "wizard") {
        wizardState.generating = false;
        wizardState.cloneInFlight = null;
        const retained = !!wizardState.cloneOutput;
        wizardState.cloneError = job.state === "cancelled"
          ? `克隆試聽已取消${retained ? "；上一版仍可使用。" : "。"}`
          : `克隆試聽失敗；${retained ? "上一版仍可使用，" : ""}請查看任務日誌後重試。`;
        if ($("#wizard-dialog").open) renderWizard();
      } else {
        clonePreviewState.generating = false;
        clonePreviewState.inFlightProfile = null;
        const retained = !!clonePreviewState.outputPath;
        $("#btn-from-audio-create").disabled = !clonePreviewState.completedProfile;
        $("#from-audio-state").textContent = job.state === "cancelled"
          ? `克隆試聽已取消${retained ? "；上一版仍可試聽與建立。" : "。"}`
          : `克隆試聽失敗；${retained ? "上一版仍可試聽與建立，" : ""}請查看任務日誌後重試。`;
      }
    }
    refreshCheck();
    if (job.type === "voice_design") auditionState.loaded = false;
    if (job.type === "production") {
      loadProductionPlan();
      productionAuditionState.loaded = false;
      if (currentTab === "lines") loadProductionAudition(true);
      if (typeof handleProductionBatchJobSettled === "function") {
        handleProductionBatchJobSettled(job);
      }
    }
    if (job.type === "test_one_line" && job.state === "done") refreshSmokePlayer(true);
  }
}

function acceptJobMessage(message) {
  if (message.type === "state") {
    acceptJobState(message.job);
  } else if (message.type === "log") {
    jobSnapshot.logs = [...(jobSnapshot.logs || []), message.line].slice(-2000);
    renderJobPanel();
  } else if (message.type === "progress") {
    mergeLiveJobProgress(message.progress || {});
    renderJobPanel();
  }
}

async function syncCurrentJob() {
  try {
    const response = await fetch("/api/jobs/current");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    acceptJobState(await response.json());
  } catch (error) {
    $("#pill-job-text").textContent = "任務狀態離線";
  }
}

function connectJobWebSocket() {
  clearTimeout(jobReconnectTimer);
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  jobSocket = new WebSocket(`${protocol}//${location.host}/ws/jobs`);
  jobSocket.addEventListener("message", event => {
    try {
      acceptJobMessage(JSON.parse(event.data));
    } catch (error) {
      toast(`任務訊息解析失敗：${error.message}`, "err");
    }
  });
  jobSocket.addEventListener("close", () => {
    jobReconnectTimer = setTimeout(() => {
      syncCurrentJob();
      connectJobWebSocket();
    }, 1500);
  });
}

async function startWebJob(type, extra = {}, showDrawer = true) {
  if (showDrawer) openJobDrawer();
  try {
    const response = await fetch("/api/jobs", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({...extra, type, server: configuredComfyServer || detectedComfyServer}),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
    acceptJobState(payload);
    return payload;
  } catch (error) {
    toast(`無法啟動任務：${error.message}`, "err", 6000);
    await syncCurrentJob();
    return null;
  }
}

$("#btn-close-job-drawer").addEventListener("click", closeJobDrawer);
$("#job-backdrop").addEventListener("click", closeJobDrawer);
$("#pill-job").addEventListener("click", openJobDrawer);
$("#btn-cancel-job").addEventListener("click", async () => {
  $("#btn-cancel-job").disabled = true;
  toast("正在取消任務：會先中斷 ComfyUI，再停止子行程。", "warn");
  try {
    const response = await fetch("/api/jobs/current/cancel", {method: "POST"});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    acceptJobState(await response.json());
    toast("已取消目前任務。", "ok");
  } catch (error) {
    toast(`取消任務失敗：${error.message}`, "err", 6000);
  }
});
$("#btn-review-job").addEventListener("click", () => startWebJob("review"));
