
/* ===== 新增角色精靈（U2.5）：四步 stepper，全程重用既有 API 與資料格式 ===== */
const WIZARD_STEP_LABELS = ["① 命名角色", "② 選擇建立方式", "③ 試聽驗貨", "④ 建立完成"];
const WIZARD_TEMPLATE_SENTENCES = [
  "你好，我是這個故事的新角色，很高興認識你。",
  "事情已經到了這一步，我們沒有回頭路了。",
];
const wizardState = {
  step: 0, name: "", prompt: "", count: 3, sentences: [""],
  chosen: null, generating: false, written: false,
  lastWrittenContent: "", currentVoiceId: "",
  route: "design", cloneFile: null, cloneRefPath: "", cloneRefText: "",
  clonePreviewText: "你好，這是一段音色克隆試聽，請確認聲音是否符合期待。",
  cloneProfileId: "", cloneLanguage: "Chinese", clonePending: null,
  cloneDraft: null, cloneInFlight: null,
  cloneOutput: "", cloneMetadata: null, cloneError: "",
  targetProjectId: null, projectAssigned: false,
};

function openWizard(targetProjectId = null) {
  if (typeof clearAudioSelection === "function") clearAudioSelection();
  Object.assign(wizardState, {
    step: 0, name: "", prompt: "", count: uiDefaults.audition_count,
    sentences: [""], chosen: null, generating: false, written: false,
    lastWrittenContent: "", currentVoiceId: "",
    route: "design", cloneFile: null, cloneRefPath: "", cloneRefText: "",
    clonePreviewText: "你好，這是一段音色克隆試聽，請確認聲音是否符合期待。",
    cloneProfileId: "", cloneLanguage: "Chinese", clonePending: null,
    cloneDraft: null, cloneInFlight: null,
    cloneOutput: "", cloneMetadata: null, cloneError: "",
    targetProjectId: typeof targetProjectId === "string" && targetProjectId
      ? targetProjectId
      : null,
    projectAssigned: false,
  });
  renderWizard();
  const dialog = $("#wizard-dialog");
  if (!dialog.open) dialog.showModal();
}

function renderWizardSteps() {
  $("#wizard-steps").innerHTML = WIZARD_STEP_LABELS.map((label, index) =>
    `<span class="wstep${index === wizardState.step ? " current" : (index < wizardState.step ? " done" : "")}">${label}</span>`
  ).join('<span class="arrow dim">›</span>');
}

function syncWizardInputs() {
  // 換頁前把目前輸入收回狀態，避免重繪時遺失。
  const nameInput = $("#wizard-name");
  if (nameInput) wizardState.name = nameInput.value.trim();
  const promptInput = $("#wizard-prompt");
  if (promptInput) wizardState.prompt = promptInput.value;
  const countInput = $("#wizard-count");
  if (countInput) {
    const value = Number.parseInt(countInput.value, 10);
    if (Number.isInteger(value) && value > 0) wizardState.count = value;
  }
  document.querySelectorAll("[data-wizard-sentence]").forEach(area => {
    wizardState.sentences[Number(area.dataset.wizardSentence)] = area.value;
  });
  const clonePath = $("#wizard-clone-path");
  if (clonePath) wizardState.cloneRefPath = clonePath.value.trim();
  const cloneRefText = $("#wizard-clone-ref-text");
  if (cloneRefText) wizardState.cloneRefText = cloneRefText.value;
  const clonePreviewText = $("#wizard-clone-preview-text");
  if (clonePreviewText) wizardState.clonePreviewText = clonePreviewText.value;
  const cloneProfileId = $("#wizard-clone-profile-id");
  if (cloneProfileId) wizardState.cloneProfileId = cloneProfileId.value.trim();
  const cloneLanguage = $("#wizard-clone-language");
  if (cloneLanguage) wizardState.cloneLanguage = cloneLanguage.value.trim();
}

function renderWizard() {
  renderWizardSteps();
  const body = $("#wizard-body");
  const back = $("#btn-wizard-back");
  const next = $("#btn-wizard-next");
  back.hidden = wizardState.step === 0 || wizardState.step === 3;
  next.hidden = false;
  if (wizardState.step === 0) {
    next.textContent = "下一步";
    body.innerHTML = `<div class="final-fields">
      <label>角色名稱（會成為輸出資料夾名，可為中文）
        <input id="wizard-name" value="${escapeAttr(wizardState.name)}" placeholder="例：獅鷲獸">
      </label>
    </div>`;
    $("#wizard-name").focus();
  } else if (wizardState.step === 1) {
    next.textContent = wizardState.route === "clone" ? "克隆試聽" : "生成候選";
    const routeChoices = `<div class="wizard-route-choices">
      <button type="button" class="wizard-route-choice${wizardState.route === "design" ? " active" : ""}" data-wizard-route="design">
        <b>A　文字描述設計</b><span>描述想要的音色，生成多個候選後再選一個定音。</span>
      </button>
      <button type="button" class="wizard-route-choice${wizardState.route === "clone" ? " active" : ""}" data-wizard-route="clone">
        <b>B　上傳音檔克隆</b><span>手上已有錄音時，填逐字內容並先克隆試聽。</span>
      </button>
    </div>`;
    body.innerHTML = routeChoices + (wizardState.route === "design" ? `<div class="final-fields">
      <label>音色描述（英文較穩）
        <textarea id="wizard-prompt" placeholder="例：Deep, husky male voice with a slow pace…">${escapeHtml(wizardState.prompt)}</textarea>
        ${voiceDescriptionCounterHtml(wizardState.prompt, "voice-description-counter-wizard")}
      </label>
      <label>每句候選數
        <input id="wizard-count" class="mono" type="number" min="1" value="${escapeAttr(String(wizardState.count))}" style="width:110px">
      </label>
    </div>
    <div style="margin:10px 0 6px;display:flex;align-items:center;gap:8px">
      <b style="font-size:12px">試音句</b>
      <button type="button" id="btn-wizard-template" style="font-size:11px;padding:3px 9px">一鍵套用模板句</button>
    </div>
    <div id="wizard-sentences">
      ${wizardState.sentences.map((text, index) => `<div class="wizard-sentence">
        <textarea data-wizard-sentence="${index}" placeholder="這個角色會怎麼說話？寫一句台詞當試音句。">${escapeHtml(text)}</textarea>
        <button type="button" class="danger" data-wizard-remove="${index}" ${wizardState.sentences.length <= 1 ? "disabled" : ""}>刪</button>
      </div>`).join("")}
    </div>
    <button type="button" id="btn-wizard-add-sentence" style="font-size:11px;padding:3px 9px">＋ 再加一句</button>` : `<div class="final-fields">
      <label>上傳參考音檔 <span class="upload-formats" data-upload-formats>可用格式偵測中…</span>
        <input id="wizard-clone-file" type="file" accept=".wav,.flac,.ogg,.mp3,.m4a,audio/*">
        ${wizardState.cloneFile ? `<span class="dim">已選：${escapeHtml(wizardState.cloneFile.name)}</span>` : ""}
      </label>
      <label>或選擇既有音檔
        <input class="mono" id="wizard-clone-path" list="from-audio-files" value="${escapeAttr(wizardState.cloneRefPath)}" placeholder="out/… 或 data/ref_audio/…">
      </label>
      <label>參考音檔逐字內容
        <textarea id="wizard-clone-ref-text" placeholder="請逐字填入音檔實際說的內容">${escapeHtml(wizardState.cloneRefText)}</textarea>
      </label>
      <label>克隆試聽句
        <textarea id="wizard-clone-preview-text">${escapeHtml(wizardState.clonePreviewText)}</textarea>
      </label>
    </div>
    <p class="dim">請確認你擁有此音檔的使用授權。</p>
    <details><summary class="dim">進階（正式音色編號／語言）</summary><div class="setting-field">
      <label>profile_id<input class="mono" id="wizard-clone-profile-id" value="${escapeAttr(wizardState.cloneProfileId)}" placeholder="留空＝〈角色〉_PROFILE_001"></label>
      <label>language<input class="mono" id="wizard-clone-language" value="${escapeAttr(wizardState.cloneLanguage || "Chinese")}"></label>
    </div></details>`);
  } else if (wizardState.step === 2) {
    next.textContent = wizardState.route === "clone" ? "完成建立" : "定音";
    next.hidden = wizardState.route === "clone"
      ? !wizardState.cloneOutput
      : !wizardState.chosen;
    if (wizardState.route === "clone") {
      body.innerHTML = `
        <div class="dim">${wizardState.generating
          ? (wizardState.cloneOutput ? "正在生成新版；上一版仍保留在下方。" : "正在產生克隆試聽；完成後會顯示播放卡。")
          : "先試聽確認音色；不滿意可直接再生成一版，或回上一步修改來源內容。"}</div>
        ${wizardState.generating
          ? `<div class="wizard-progress"><span class="job-state-led running"></span><span id="wizard-progress-label">生成中…</span></div>`
          : ""}
        ${wizardState.cloneError ? `<div class="csv-error-summary show">${escapeHtml(wizardState.cloneError)}</div>` : ""}
        <div class="wizard-candidates" id="wizard-clone-result"></div>
        ${!wizardState.generating && wizardState.cloneDraft
          ? `<button type="button" data-wizard-clone-retry data-job-type="clone_preview" style="margin-top:10px">${wizardState.cloneOutput ? "再生成一版" : "重新生成"}</button>`
          : ""}`;
      wizardRenderClonePreview();
    } else body.innerHTML = wizardState.generating
      ? `<div class="dim">正在生成候選音色，完成後會直接列在這裡試聽。</div>
         <div class="wizard-progress"><span class="job-state-led running"></span><span id="wizard-progress-label">生成中…</span></div>`
      : `<div class="dim">試聽下列候選，選一個當正式音色：</div>
         <div class="wizard-candidates" id="wizard-candidates"></div>
         <div id="wizard-confirm" ${wizardState.chosen ? "" : "hidden"} style="margin-top:12px">
           <div class="final-fields">
             <label>這段音檔說的文字（需與所選候選一致，可修改）
               <textarea id="wizard-ref-text">${escapeHtml(wizardState.chosen?.text || "")}</textarea>
             </label>
           </div>
         </div>`;
    if (wizardState.route === "design" && !wizardState.generating) wizardRenderCandidates();
  } else {
    next.textContent = "去寫台詞";
    body.innerHTML = `<div class="empty" style="border-style:solid;border-color:rgba(70,179,126,.4)">
      <b>✓ 「${escapeHtml(wizardState.name)}」已${wizardState.route === "clone" ? "完成克隆" : "完成定音"}</b>
      正式音色已寫入角色檔案，現在可直接到台詞工作區生成任意台詞。
    </div>`;
  }
  // UX4.1：精靈每次重繪都會重建上傳欄位，重新填入依 ffmpeg 偵測結果而定的可用格式。
  renderUploadFormatHints();
  syncJobActionButtons();
}

function wizardCandidateEntries() {
  const group = auditionState.groups.find(item => item.character_id === wizardState.name);
  if (!group) return [];
  // 只顯示本輪版號的候選；重新生成後不混入舊版號的檔案。
  const voices = wizardState.currentVoiceId
    ? group.voices.filter(voice => voice.voice_id === wizardState.currentVoiceId)
    : group.voices;
  return voices.flatMap(voice => voice.samples.flatMap(sample =>
    sample.candidates.map(candidate => ({
      path: candidate.path,
      label: `sample${String(sample.sample_number).padStart(2, "0")}／candidate${String(candidate.candidate_number).padStart(2, "0")}`,
      text: sample.audition_text || "",
      candidate,
    }))
  ));
}

function wizardRenderCandidates() {
  // G5：精靈第三步同樣改接共用 take 卡（播放核心、波形 seek、中繼資料一致），僅多一顆「選這個」。
  const host = $("#wizard-candidates");
  if (!host) return;
  const entries = wizardCandidateEntries();
  registerAudioItems(entries.map(entry => entry.candidate));
  host.innerHTML = entries.length ? entries.map(entry => buildTakeCardHtml(entry.candidate, {
    label: entry.label,
    extraClass: wizardState.chosen?.path === entry.path ? "selected" : "",
    audioKind: "candidate",
    characterId: wizardState.name,
    selectionScope: `wizard:candidates:${wizardState.name}`,
    trailingHtml: `<button type="button" class="pick" data-wizard-pick="${escapeAttr(entry.path)}">
        ${wizardState.chosen?.path === entry.path ? "✓ 已選這個" : "選這個"}
      </button>`,
  })).join("") : '<div class="dim">還掃不到這個角色的候選；可按「重新整理」或稍後再試。</div>';
  observeAuditionWaveforms();
  audioSelectionSyncVisible(`wizard:candidates:${wizardState.name}`);
}

function wizardRenderClonePreview() {
  // B 路預覽同樣使用共用 take 卡；沒有輸出時顯示可回上一步的狀態。
  const host = $("#wizard-clone-result");
  if (!host) return;
  const metadata = wizardState.cloneMetadata || {};
  const path = wizardState.cloneOutput || "";
  if (!path) {
    host.innerHTML = '<div class="dim">尚未產生可播放的克隆試聽。</div>';
    return;
  }
  const take = {
    path,
    name: metadata.name || path.split("/").pop(),
    duration: Number(metadata.duration || 0),
    sample_rate: Number(metadata.sample_rate || 0),
    channels: Number(metadata.channels || 0),
    frames: Number(metadata.frames || 0),
    sha256: metadata.sha256 || "",
    hash12: metadata.hash12 || "",
    take_number: 1,
  };
  registerAudioItems([take]);
  host.innerHTML = buildTakeCardHtml(take, {
    label: "克隆試聽",
    focusPath: path,
    extraClass: "clone-preview-card",
    audioKind: "clone_preview",
    characterId: wizardState.name,
    selectionScope: `wizard:clone:${wizardState.name}`,
  });
  observeAuditionWaveforms();
  audioSelectionSyncVisible(`wizard:clone:${wizardState.name}`);
}

async function wizardUploadCloneReference() {
  // 精靈 B 路與工作區共用同一 upload API；上傳成功後保留正規化路徑。
  if (!wizardState.cloneFile) return wizardState.cloneRefPath.trim();
  const form = new FormData();
  form.append("character", wizardState.name);
  form.append("file", wizardState.cloneFile, wizardState.cloneFile.name);
  const response = await fetch("/api/ref_audio/upload", {method: "POST", body: form});
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw refAudioUploadError(payload, response);
  wizardState.cloneRefPath = payload.path;
  engineState.audioFiles = null;
  if ((payload.warnings || []).length) toast(payload.warnings.join("；"), "warn", 6500);
  return payload.path;
}

async function wizardStartClonePreview() {
  // 正式 profile 尚未建立；把暫存 ref 參數交給 clone_preview 任務先驗貨。
  if (!wizardState.cloneRefText.trim()) throw new Error("請填入參考音檔的逐字內容");
  if (!wizardState.clonePreviewText.trim()) throw new Error("克隆試聽句不可為空");
  const refPath = await wizardUploadCloneReference();
  if (!refPath || !(refPath.startsWith("out/") || refPath.startsWith("data/"))) {
    throw new Error("請上傳參考音檔，或選擇專案 out／data 內的既有音檔");
  }
  const draft = {
    character_id: wizardState.name,
    ref_path: refPath,
    ref_text: wizardState.cloneRefText.trim(),
    text: wizardState.clonePreviewText.trim(),
    profile_id: wizardState.cloneProfileId.trim() || `${wizardState.name}_PROFILE_001`,
    language: wizardState.cloneLanguage.trim() || "Chinese",
  };
  wizardState.cloneDraft = draft;
  wizardState.step = 2;
  await wizardLaunchClonePreview(draft);
}

async function wizardLaunchClonePreview(draft) {
  // 重生期間保留上一版播放器與已完成草稿，新版成功後才切換。
  wizardState.cloneInFlight = {...draft};
  wizardState.cloneError = "";
  wizardState.generating = true;
  clonePreviewContext = "wizard";
  renderWizard();
  const started = await startWebJob("clone_preview", draft, false);
  if (!started) {
    wizardState.generating = false;
    wizardState.cloneInFlight = null;
    wizardState.cloneError = wizardState.cloneOutput
      ? "新版未啟動；上一版仍可使用。"
      : "克隆試聽未啟動，請查看錯誤訊息後重試。";
    renderWizard();
  }
}

async function wizardRetryClonePreview() {
  // 精靈 B 路沿用同一來源草稿，再啟動一個不同 seed 的 Web 版本。
  const draft = wizardState.cloneDraft || wizardState.clonePending;
  if (!draft) throw new Error("找不到可重試的克隆設定，請回上一步重新填寫");
  await wizardLaunchClonePreview(draft);
}

async function wizardFinalizeClone() {
  // 使用者試聽滿意後才呼叫 from_ref，這是 B 路第一次寫正式 profile。
  const draft = wizardState.clonePending;
  if (!draft || !wizardState.cloneOutput) throw new Error("請先完成克隆試聽");
  const response = await fetch("/api/profile/from_ref", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({
      character: draft.character_id,
      ref_path: draft.ref_path,
      ref_text: draft.ref_text,
      profile_id: draft.profile_id,
      language: draft.language,
    }),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.message || payload.errors?.[0]?.message || `HTTP ${response.status}`);
  wizardState.written = true;
  await assignWizardCharacterProject();
  await loadProfileCharacters();
  voicesState.selected = wizardState.name;
  renderVoicesWorkspace();
  refreshCheck(true);
}

async function wizardShowCandidates() {
  wizardState.generating = false;
  try {
    const response = await fetch("/api/scan/candidates?with_hash=false");
    if (response.ok) {
      const scan = await response.json();
      auditionState.groups = scan.groups || [];
      auditionState.loaded = true;
    }
  } catch (error) {
    // 掃描失敗時仍渲染空狀態，讓使用者可重試。
  }
  if ($("#wizard-dialog").open && wizardState.step === 2) renderWizard();
}

async function wizardWriteDesignRows() {
  if (!voiceDesignEditor.columns.length) await voiceDesignEditor.load();
  const sentences = wizardState.sentences.map(text => text.trim()).filter(Boolean);
  const content = JSON.stringify({prompt: wizardState.prompt, count: wizardState.count, sentences});
  // 先移除該角色既有列（精靈重試時整組重寫），再以留空沿用格式寫回。
  const metadata = voiceDesignMetadata(voiceDesignEditor.rows);
  const previousVoiceId = metadata.find(meta => meta.character_id === wizardState.name)?.voice_id || "";
  // 新號碼要在移除前計算，否則會撿回剛移除的舊號、與既有 wav 撞名。
  const freshVoiceId = nextVoiceId();
  voiceDesignEditor.rows = voiceDesignEditor.rows.filter((row, index) => metadata[index].character_id !== wizardState.name);
  // skip-exists 規則下同名檔不會重生成：內容有變且已生成過候選 → 換新 voice_id；
  // 內容沒變（或還沒有任何候選）→ 沿用原號，重跑會快速全數略過。
  const hasCandidates = auditionState.groups.some(group =>
    group.character_id === wizardState.name && group.candidate_count > 0);
  const contentChanged = content !== wizardState.lastWrittenContent;
  const voiceId = (previousVoiceId && (!hasCandidates || !contentChanged)) ? previousVoiceId : freshVoiceId;
  wizardState.currentVoiceId = voiceId;
  wizardState.lastWrittenContent = content;
  sentences.forEach((text, index) => {
    voiceDesignEditor.rows.push({
      voice_id: index === 0 ? voiceId : "",
      character_id: index === 0 ? wizardState.name : "",
      voice_design_prompt: index === 0 ? wizardState.prompt : "",
      audition_text: text,
      audition_count: String(wizardState.count),
    });
  });
  voiceDesignEditor.setDirty(true);
  if (voiceDesignEditor.columns.length) voiceDesignEditor.renderRows();
  const saved = await voiceDesignEditor.save();
  if (saved) {
    wizardState.written = true;
    await assignWizardCharacterProject();
    saveUiDefaults({audition_count: wizardState.count});
    renderVoicesWorkspace();
  }
  return saved;
}

async function assignWizardCharacterProject() {
  // 從專案樹啟動精靈時，角色一寫入核心 CSV 就加入來源專案；失敗則保留為未分類並明確告知。
  if (wizardState.projectAssigned || !wizardState.name) return;
  try {
    if (wizardState.targetProjectId) {
      await projectApiRequest("/api/projects/move-character", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          character_id: wizardState.name,
          target_project_id: wizardState.targetProjectId,
        }),
      });
      workspaceContext.expandedProjectIds.add(wizardState.targetProjectId);
    }
    wizardState.projectAssigned = true;
    await loadProjects(true);
    selectWorkspaceCharacter(wizardState.name, {
      apply: false,
      persist: true,
      closeDrawer: false,
    });
  } catch (error) {
    toast(`角色已建立，但加入專案失敗：${error.message}`, "err", 7000);
  }
}

async function wizardFinalize() {
  const name = wizardState.name;
  const ensureResponse = await fetch("/api/selection/ensure", {method: "POST"});
  const ensurePayload = await ensureResponse.json().catch(() => ({}));
  if (!ensureResponse.ok) throw new Error(ensurePayload.message || `HTTP ${ensureResponse.status}`);
  const rows = Array.isArray(ensurePayload.rows) ? ensurePayload.rows : [];
  let row = rows.find(item => item.character_id === name);
  if (!row) {
    row = {character_id: name, selected_candidate_path: "", ref_text: "", language: "Chinese", profile_id: `${name}_PROFILE_001`};
    rows.push(row);
  }
  row.selected_candidate_path = wizardState.chosen.path;
  row.ref_text = $("#wizard-ref-text")?.value || wizardState.chosen.text;
  row.language = row.language || "Chinese";
  row.profile_id = row.profile_id || `${name}_PROFILE_001`;
  const putResponse = await fetch("/api/csv/voice_selection", {
    method: "PUT",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({rows}),
  });
  const putPayload = await putResponse.json().catch(() => ({}));
  if (!putResponse.ok) throw new Error(putPayload.errors?.[0]?.message || `HTTP ${putResponse.status}`);
  auditionState.selectionRows = putPayload.rows || rows;
  const applyResponse = await fetch("/api/selection/apply", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({character_id: name}),
  });
  const applyPayload = await applyResponse.json().catch(() => ({}));
  if (!applyResponse.ok) throw new Error(applyPayload.message || `HTTP ${applyResponse.status}`);
  if (!applyPayload.ok || !applyPayload.applied) {
    const reason = (applyPayload.results || []).find(item => item.status !== "applied")?.message || "沒有可套用的選音";
    throw new Error(reason);
  }
  await loadProfileCharacters().catch(() => {});
  renderVoicesWorkspace();
  refreshCheck();
}

$("#btn-wizard-next").addEventListener("click", async () => {
  const next = $("#btn-wizard-next");
  syncWizardInputs();
  if (wizardState.step === 0) {
    if (!wizardState.name) {
      toast("請先填角色名稱。", "err");
      return;
    }
    if (!voiceDesignEditor.columns.length) await voiceDesignEditor.load();
    await loadProfileCharacters().catch(() => {});
    if (voicesCharacterList().some(item =>
      item.name === wizardState.name || characterDisplayName(item.name) === wizardState.name
    )) {
      toast(`角色「${wizardState.name}」已存在；請換個名稱，或到音色工作區直接編輯。`, "err", 6000);
      return;
    }
    wizardState.step = 1;
    renderWizard();
  } else if (wizardState.step === 1) {
    if (wizardState.route === "clone") {
      next.disabled = true;
      try {
        await wizardStartClonePreview();
      } catch (error) {
        // UX4.1：上傳被拒的訊息已自帶原因與下一步，不再套「無法克隆試聽」前綴混淆階段。
        const message = error.uploadRejected ? error.message : `無法克隆試聽：${error.message}`;
        wizardState.cloneError = message;
        renderWizard();
        toast(message, "err", 8000);
      } finally {
        next.disabled = false;
      }
      return;
    }
    const promptResult = validateVoiceDescription(wizardState.prompt);
    if (promptResult.message) {
      toast(promptResult.message, "err", 6000);
      return;
    }
    if (!wizardState.sentences.some(text => text.trim())) {
      toast("至少要有一句試音句。", "err");
      return;
    }
    next.disabled = true;
    try {
      if (!(await wizardWriteDesignRows())) return;
      wizardState.generating = true;
      wizardState.step = 2;
      renderWizard();
      await startWebJob("voice_design", {character_ids: [wizardState.name]});
      closeJobDrawer();
    } finally {
      next.disabled = false;
    }
  } else if (wizardState.step === 2) {
    if (wizardState.route === "clone") {
      if (!wizardState.cloneOutput) return;
      next.disabled = true;
      next.textContent = "建立中…";
      try {
        await wizardFinalizeClone();
        wizardState.step = 3;
        renderWizard();
      } catch (error) {
        toast(`建立正式音色失敗：${error.message}`, "err", 6500);
      } finally {
        next.disabled = false;
      }
      return;
    }
    if (!wizardState.chosen) return;
    next.disabled = true;
    next.textContent = "定音中…";
    try {
      await wizardFinalize();
      wizardState.step = 3;
      renderWizard();
    } catch (error) {
      toast(`定音失敗：${error.message}`, "err", 6500);
    } finally {
      next.disabled = false;
    }
  } else {
    $("#wizard-dialog").close();
    location.hash = "lines";
  }
});

$("#btn-wizard-back").addEventListener("click", () => {
  syncWizardInputs();
  if (wizardState.route === "clone" && wizardState.step === 2) {
    wizardState.cloneOutput = "";
    wizardState.cloneMetadata = null;
    wizardState.clonePending = null;
    wizardState.cloneDraft = null;
    wizardState.cloneInFlight = null;
    wizardState.cloneError = "";
  }
  wizardState.step = Math.max(0, wizardState.step - 1);
  renderWizard();
});

$("#btn-wizard-cancel").addEventListener("click", () => $("#wizard-dialog").close());

$("#btn-wizard-workspace").addEventListener("click", async () => {
  syncWizardInputs();
  $("#wizard-dialog").close();
  location.hash = "voices";
  if (!wizardState.name) return;
  if (!voiceDesignEditor.columns.length) await voiceDesignEditor.load();
  // 把精靈裡的輸入帶進設計區（未儲存狀態），續寫不重來。
  if (!wizardState.written && !voicesCharacterList().some(item => item.name === wizardState.name)) {
    const sentences = wizardState.sentences.map(text => text.trim()).filter(Boolean);
    addCharacterRows(wizardState.name, wizardState.prompt, sentences.length ? sentences : [""]);
  }
  selectVoicesCharacter(wizardState.name);
});

$("#wizard-body").addEventListener("click", async event => {
  const routeButton = event.target.closest("[data-wizard-route]");
  if (routeButton) {
    syncWizardInputs();
    wizardState.route = routeButton.dataset.wizardRoute;
    wizardState.cloneError = "";
    renderWizard();
    return;
  }
  if (event.target.closest("#btn-wizard-template")) {
    syncWizardInputs();
    wizardState.sentences = [...WIZARD_TEMPLATE_SENTENCES];
    renderWizard();
    return;
  }
  if (event.target.closest("#btn-wizard-add-sentence")) {
    syncWizardInputs();
    wizardState.sentences.push("");
    renderWizard();
    return;
  }
  const removeButton = event.target.closest("[data-wizard-remove]");
  if (removeButton) {
    syncWizardInputs();
    wizardState.sentences.splice(Number(removeButton.dataset.wizardRemove), 1);
    if (!wizardState.sentences.length) wizardState.sentences = [""];
    renderWizard();
    return;
  }
  if (event.target.closest("[data-wizard-clone-retry]")) {
    try {
      await wizardRetryClonePreview();
    } catch (error) {
      wizardState.cloneError = `無法重新生成：${error.message}`;
      renderWizard();
      toast(wizardState.cloneError, "err", 6500);
    }
    return;
  }
  const pickButton = event.target.closest("[data-wizard-pick]");
  if (pickButton) {
    const entry = wizardCandidateEntries().find(item => item.path === pickButton.dataset.wizardPick);
    if (!entry) return;
    wizardState.chosen = entry;
    renderWizard();
  }
});

$("#wizard-body").addEventListener("input", event => {
  if (event.target.id !== "wizard-prompt") return;
  wizardState.prompt = event.target.value;
  renderVoiceDescriptionCounter(event.target, event.target.value);
});

$("#wizard-body").addEventListener("change", event => {
  if (event.target.id === "wizard-clone-file") {
    wizardState.cloneFile = event.target.files?.[0] || null;
  }
});

$("#wizard-body").addEventListener("focusin", event => {
  if (event.target.id === "wizard-clone-path") loadAudioFileOptions();
});

$("#btn-add-character").addEventListener("click", () => openWizard(null));

loadCharacterLabels()
  .catch(error => console.warn("載入角色顯示名稱失敗", error))
  .finally(() => {
    switchTab(location.hash.replace("#", ""));
    loadSettings()
      .then(() => loadProjects())
      .then(() => refreshCheck())
      .catch(error => {
        toast(`載入專案工作上下文失敗：${error.message}`, "err", 6500);
        refreshCheck();
      });
    loadAppConfig();
    loadEngines();
    refreshSmokePlayer();
    syncCurrentJob();
    connectJobWebSocket();
  });
