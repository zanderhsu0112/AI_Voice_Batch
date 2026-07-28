
/* ===== CSV 通用表格工具 ===== */
const CSV_EDITORS = new Map();

function parseClipboard(text) {
  const normalized = String(text || "").replace(/\r\n?/g, "\n");
  if (normalized.includes("\t")) {
    return normalized.split("\n").filter((line, index, lines) =>
      line.length || index < lines.length - 1
    ).map(line => line.split("\t"));
  }

  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;
  for (let index = 0; index < normalized.length; index += 1) {
    const char = normalized[index];
    if (char === '"') {
      if (quoted && normalized[index + 1] === '"') {
        field += '"';
        index += 1;
      } else {
        quoted = !quoted;
      }
    } else if (char === "," && !quoted) {
      row.push(field);
      field = "";
    } else if (char === "\n" && !quoted) {
      row.push(field);
      rows.push(row);
      row = [];
      field = "";
    } else {
      field += char;
    }
  }
  row.push(field);
  rows.push(row);
  return rows.filter(cells => cells.some(cell => cell !== ""));
}

function activeCsvEditor() {
  const activePage = document.querySelector(".page.active");
  if (!activePage) return null;
  const candidates = Array.from(CSV_EDITORS.values())
    .filter(editor => editor.host.closest(".page") === activePage);
  return candidates.find(editor => editor.dirty) || candidates[0] || null;
}

window.addEventListener("beforeunload", event => {
  if (!Array.from(CSV_EDITORS.values()).some(editor => editor.dirty)) return;
  event.preventDefault();
  event.returnValue = "";
});

document.addEventListener("keydown", event => {
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s") return;
  const editor = activeCsvEditor();
  if (!editor) return;
  event.preventDefault();
  editor.save();
});

class CsvEditor {
  constructor(options) {
    this.name = options.name;
    this.tab = options.tab;
    this.host = typeof options.host === "string" ? $(options.host) : options.host;
    this.labels = options.labels || {};
    this.multiline = new Set(options.multiline || []);
    this.mono = new Set(options.mono || []);
    this.validate = options.validate || (() => []);
    this.decorateInput = options.decorateInput || null;
    this.onChange = options.onChange || null;
    // 儲存值與畫面值可分離；例如角色欄顯示最新名稱，但 CSV 仍保留穩定技術 ID。
    this.inputDisplayValue = options.inputDisplayValue || (value => value);
    this.inputStoredValue = options.inputStoredValue || (value => value);
    this.computedColumns = options.computedColumns || [];
    this.rowClass = options.rowClass || null;
    this.rowFilter = options.rowFilter || null;
    this.emptyFilterMessage = options.emptyFilterMessage || "目前範圍沒有資料。";
    this.reorder = !!options.reorder;
    this.afterLoad = options.afterLoad || null;
    this.displayName = options.displayName || `${options.name}.csv`;
    this.newRow = options.newRow || null;
    this.canAdd = options.canAdd || (() => true);
    this.addBlockedMessage = options.addBlockedMessage || "目前範圍不能新增資料列。";
    this.beforeSave = options.beforeSave || null;
    this.afterSave = options.afterSave || null;
    // 一頁最多一顆主色按鈕（§2.6）：只有以「儲存」為主要動作的頁面才把儲存鈕設為主色。
    this.savePrimary = !!options.savePrimary;
    // 引導層／專家層欄位分層（U2.4）：visibleColumns 回傳目前要顯示的欄位子集。
    this.visibleColumns = options.visibleColumns || null;
    this.columns = [];
    this.rows = [];
    this.dirty = false;
    this.saving = false;
    CSV_EDITORS.set(this.name, this);
  }

  emptyRow() {
    return Object.fromEntries(this.columns.map(column => [column, ""]));
  }

  async load() {
    this.host.innerHTML = '<div class="empty"><b>載入中…</b>正在讀取 CSV 資料。</div>';
    try {
      const response = await fetch(`/api/csv/${this.name}`);
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
      this.columns = payload.columns;
      this.rows = payload.rows;
      this.options = payload.options || {};
      this.rowMeta = payload.row_meta || [];
      // UX7.1：重新載入後列已整批換掉，舊的還原閉包不再對應得上。
      this.undoStep = null;
      this.setDirty(false);
      this.render();
      if (this.afterLoad) await this.afterLoad(this);
    } catch (error) {
      this.host.innerHTML = `<div class="empty"><b>載入失敗</b>${escapeHtml(error.message)}。請確認 CSV 格式與後端狀態。</div>`;
      toast(`載入${this.displayName}失敗：${error.message}`, "err", 6000);
    }
  }

  validateRows() {
    const issues = this.validate(this.rows) || [];
    this.showErrors(issues);
    return issues;
  }

  async save() {
    if (this.saving) return false;
    if (this.beforeSave) this.beforeSave(this);
    const localIssues = this.validateRows();
    if (localIssues.length) {
      this.focusIssue(localIssues[0]);
      toast(`無法儲存：請先修正 ${localIssues.length} 個欄位錯誤。`, "err");
      return false;
    }

    this.saving = true;
    this.updateStatus();
    try {
      const response = await fetch(`/api/csv/${this.name}`, {
        method: "PUT",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({rows: this.rows}),
      });
      const payload = await response.json();
      if (!response.ok) {
        if (response.status === 422 && Array.isArray(payload.errors)) {
          this.showErrors(payload.errors);
          this.focusIssue(payload.errors[0]);
          throw new Error(`有 ${payload.errors.length} 個欄位未通過驗證`);
        }
        throw new Error(payload.message || `HTTP ${response.status}`);
      }
      this.rows = payload.rows;
      this.rowMeta = payload.row_meta || this.rowMeta || [];
      // UX7.1：已寫入磁碟，前端列還原不再對應得上，復原入口歸零。
      this.undoStep = null;
      this.setDirty(false);
      this.showErrors([]);
      toast(`已儲存${this.displayName}（${payload.saved} 列）`, "ok");
      if (this.afterSave) await this.afterSave(this);
      return true;
    } catch (error) {
      toast(`儲存${this.displayName}失敗：${error.message}`, "err", 6000);
      return false;
    } finally {
      this.saving = false;
      this.updateStatus();
    }
  }

  setDirty(dirty = true) {
    this.dirty = dirty;
    const navLink = document.querySelector(`nav a[data-tab="${this.tab}"]`);
    if (navLink) navLink.classList.toggle("dirty", dirty);
    this.updateStatus();
  }

  updateStatus() {
    const status = this.host.querySelector(".status");
    const save = this.host.querySelector('[data-action="save"]');
    if (status) {
      status.classList.toggle("dirty", this.dirty);
      status.textContent = this.saving ? "儲存中…" : (this.dirty ? "有未儲存變更" : "已與磁碟同步");
    }
    if (save) save.disabled = this.saving || !this.dirty;
    this.renderUndoStep();
  }

  // UX7.1：記住最近一個可復原步驟；與既有 Toast 共用同一個還原閉包，
  // 有效到「下一次變更或儲存」為止。純前端狀態，後端規則完全不變。
  rememberUndoStep(label, run) {
    this.undoStep = {label, run};
    this.renderUndoStep();
  }

  clearUndoStep() {
    if (!this.undoStep) return;
    this.undoStep = null;
    this.renderUndoStep();
  }

  renderUndoStep() {
    const button = this.host?.querySelector('[data-action="undo-step"]');
    if (!button) return;
    button.hidden = !this.undoStep;
    if (this.undoStep) {
      button.textContent = `復原上一步：${this.undoStep.label}`;
      button.title = "把上一個可復原的變更還原（Toast 消失後仍然有效）";
    }
  }

  runUndoStep() {
    const step = this.undoStep;
    if (!step) return;
    // 先清空再執行：還原本身也會觸發 setDirty／onChange，不該又把自己記成新的可復原步驟。
    this.undoStep = null;
    step.run();
    this.renderUndoStep();
    toast(`已復原：${step.label}`, "ok");
  }
}

Object.assign(CsvEditor.prototype, {
  viewColumns() {
    return this.visibleColumns ? this.visibleColumns(this) : this.columns;
  },

  viewComputedColumns() {
    return this.computedColumns.filter(column => !column.expertOnly || expertModeEnabled);
  },

  visibleRowEntries() {
    return this.rows
      .map((row, rowIndex) => ({row, rowIndex}))
      .filter(entry => !this.rowFilter || this.rowFilter(entry.row, entry.rowIndex, this));
  },

  render() {
    const headings = this.viewColumns().map(column =>
      `<th>${escapeHtml(this.labels[column] || column)}</th>`
    ).join("");
    const computedHeadings = this.viewComputedColumns().map(column =>
      `<th>${escapeHtml(column.label)}</th>`
    ).join("");
    this.host.innerHTML = `
      <div class="editor-shell">
        <div class="editor-toolbar">
          <button type="button" data-action="add">新增一列</button>
          <span class="status">已與磁碟同步</span>
          <!-- UX7.1：Toast 消失後仍能救回上一步；有可復原步驟時才出現，不新增任何確認對話框。 -->
          <button type="button" class="undo-step" data-action="undo-step" hidden></button>
          <span class="spacer"></span>
          <button type="button" data-action="reload">重新載入</button>
          <button type="button" class="${this.savePrimary ? "primary" : ""}" data-action="save">儲存變更</button>
        </div>
        <p class="paste-hint">可直接從 Excel／試算表複製多格，點選起始儲存格後貼上；支援 TSV 與 CSV。</p>
        <div class="csv-error-summary" role="alert"></div>
        <div class="csv-table-wrap">
          <table class="csv-table">
            <thead><tr><th>#</th>${headings}${computedHeadings}<th>列操作</th></tr></thead>
            <tbody></tbody>
          </table>
        </div>
      </div>`;
    this.renderRows();
    this.bindEvents();
    this.updateStatus();
  },

  renderRows() {
    const body = this.host.querySelector("tbody");
    const viewColumns = this.viewColumns();
    const viewComputed = this.viewComputedColumns();
    const visibleEntries = this.visibleRowEntries();
    if (!visibleEntries.length) {
      const message = this.rows.length ? this.emptyFilterMessage : "尚無資料。按「新增一列」開始。";
      body.innerHTML = `<tr><td class="csv-empty-row" colspan="${viewColumns.length + viewComputed.length + 2}">${escapeHtml(message)}</td></tr>`;
      return;
    }
    body.innerHTML = visibleEntries.map(({row, rowIndex}, visibleIndex) => {
      const cells = viewColumns.map(column => {
        const classes = this.mono.has(column) ? "mono" : "";
        const displayValue = this.inputDisplayValue(row[column], rowIndex, column, row, this);
        if (this.multiline.has(column)) {
          return `<td><textarea class="${classes}" data-row="${rowIndex}" data-column="${escapeAttr(column)}">${escapeHtml(displayValue)}</textarea></td>`;
        }
        return `<td><input class="${classes}" data-row="${rowIndex}" data-column="${escapeAttr(column)}" value="${escapeAttr(displayValue)}"></td>`;
      }).join("");
      const computed = viewComputed.map(column =>
        `<td class="computed-cell" data-computed="${escapeAttr(column.key)}">${column.render(row, rowIndex, this)}</td>`
      ).join("");
      const rowClass = this.rowClass ? this.rowClass(row, rowIndex, this) : "";
      return `<tr class="${escapeAttr(rowClass)}" data-row-index="${rowIndex}">
        <td class="row-number" draggable="${this.reorder}" title="原始列 ${rowIndex + 1}">${visibleIndex + 1}</td>
        ${cells}
        ${computed}
        <td><div class="row-actions">
          <button type="button" data-action="duplicate" data-row="${rowIndex}" title="複製此列">複製</button>
          <button type="button" class="danger" data-action="delete" data-row="${rowIndex}" title="刪除此列">刪除</button>
        </div></td>
      </tr>`;
    }).join("");
    if (this.decorateInput) {
      body.querySelectorAll("[data-column]").forEach(input => {
        this.decorateInput(input, Number(input.dataset.row), input.dataset.column, this);
      });
    }
  },

  showErrors(issues) {
    this.host.querySelectorAll(".invalid").forEach(input => {
      input.classList.remove("invalid");
      input.removeAttribute("title");
    });
    for (const issue of issues) {
      const rowIndex = Number(issue.row) - 1;
      const input = this.host.querySelector(`[data-row="${rowIndex}"][data-column="${CSS.escape(issue.column)}"]`);
      if (input) {
        input.classList.add("invalid");
        input.title = issue.message;
      }
    }
    if (this.name === "voice_design") {
      const guided = $("#design-prompt-input");
      if (guided) {
        const sourceRow = (designEntriesForCharacter(voicesState.selected)[0]?.index ?? -1) + 1;
        const promptIssue = issues.find(issue =>
          issue.column === "voice_design_prompt" && Number(issue.row) === sourceRow
        );
        guided.classList.toggle("invalid", !!promptIssue);
        if (promptIssue) guided.title = promptIssue.message;
        else guided.removeAttribute("title");
        const counter = guided.nextElementSibling;
        if (counter?.classList.contains("voice-description-meta") && promptIssue) {
          counter.classList.add("invalid");
          counter.textContent = promptIssue.message;
        }
      }
    }
    const summary = this.host.querySelector(".csv-error-summary");
    if (!summary) return;
    summary.classList.toggle("show", issues.length > 0);
    summary.textContent = issues.length
      ? `發現 ${issues.length} 個錯誤：${issues[0].message}`
      : "";
  },

  focusIssue(issue) {
    if (!issue) return;
    const rowIndex = Number(issue.row) - 1;
    if (
      this.name === "voice_design"
      && issue.column === "voice_design_prompt"
      && !expertModeEnabled
      && voiceDesignMetadata(this.rows)[rowIndex]?.character_id === voicesState.selected
    ) {
      const guided = $("#design-prompt-input");
      guided?.focus();
      guided?.scrollIntoView({block: "center", inline: "nearest"});
      return;
    }
    const input = this.host.querySelector(`[data-row="${rowIndex}"][data-column="${CSS.escape(issue.column)}"]`);
    if (input) {
      input.focus();
      input.scrollIntoView({block: "center", inline: "nearest"});
    }
  },

  refreshDerived() {
    this.host.querySelectorAll("tbody tr[data-row-index]").forEach(rowElement => {
      const rowIndex = Number(rowElement.dataset.rowIndex);
      const row = this.rows[rowIndex];
      if (this.rowClass) rowElement.className = this.rowClass(row, rowIndex, this);
      for (const column of this.viewComputedColumns()) {
        const cell = rowElement.querySelector(`[data-computed="${CSS.escape(column.key)}"]`);
        if (cell) cell.innerHTML = column.render(row, rowIndex, this);
      }
    });
    if (this.decorateInput) {
      this.host.querySelectorAll("[data-column]").forEach(input => {
        this.decorateInput(input, Number(input.dataset.row), input.dataset.column, this);
      });
    }
  },
});

Object.assign(CsvEditor.prototype, {
  bindEvents() {
    if (this.bound) return;
    this.bound = true;
    this.host.addEventListener("input", event => {
      const input = event.target.closest("[data-column]");
      if (!input) return;
      const rowIndex = Number(input.dataset.row);
      const column = input.dataset.column;
      const previousValue = this.rows[rowIndex][column];
      // UX7.1：編輯儲存格＝下一次變更，舊的整列還原會把這次輸入一併蓋掉，故先讓入口失效。
      this.clearUndoStep();
      this.rows[rowIndex][column] = this.inputStoredValue(
        input.value, rowIndex, column, previousValue, this
      );
      this.setDirty(true);
      // 驗證時機（§2.6）：輸入過程不跳紅，只清掉這一格既有的錯誤標記；儲存／生成時才阻擋。
      input.classList.remove("invalid");
      input.removeAttribute("title");
      this.refreshDerived();
      if (this.onChange) this.onChange(this.rows, rowIndex, column, this);
    });

    this.host.addEventListener("click", async event => {
      const button = event.target.closest("[data-action]");
      if (!button) return;
      const action = button.dataset.action;
      if (action === "undo-step") {
        // UX7.1：Toast 之外的持久入口；還原邏輯與 Toast 完全相同。
        this.runUndoStep();
        return;
      }
      if (action === "save") {
        await this.save();
      } else if (action === "add") {
        if (!this.canAdd(this)) {
          toast(this.addBlockedMessage, "warn", 6000);
          return;
        }
        // 新列可由編輯器提供預設值（例如沿用上一列角色與情緒、記憶的候選／take 數）。
        this.clearUndoStep();
        this.rows.push(this.newRow ? this.newRow(this) : this.emptyRow());
        this.renderRows();
        this.setDirty(true);
        if (this.onChange) this.onChange(this.rows, this.rows.length - 1, "__rows__", this);
        this.host.querySelector(`[data-row="${this.rows.length - 1}"][data-column]`)?.focus();
      } else if (action === "duplicate") {
        this.clearUndoStep();
        const rowIndex = Number(button.dataset.row);
        this.rows.splice(rowIndex + 1, 0, {...this.rows[rowIndex]});
        this.renderRows();
        this.setDirty(true);
      } else if (action === "delete") {
        // 刪列不彈確認框，改用可復原的 Toast（§2.6）；只改記憶體，儲存前不動磁碟。
        const rowIndex = Number(button.dataset.row);
        const originalRows = this.rows.map(row => ({...row}));
        const [removed] = this.rows.slice(rowIndex, rowIndex + 1);
        if (this.name === "voice_design") this.rows = removeVoiceDesignRow(this.rows, rowIndex);
        else this.rows.splice(rowIndex, 1);
        this.renderRows();
        this.setDirty(true);
        if (this.onChange) this.onChange(this.rows, rowIndex + 1, "__rows__", this);
        // UX7.1：Toast 與工具列「復原上一步」共用同一個還原閉包。
        const undoDelete = () => {
          if (this.name === "voice_design") this.rows = originalRows;
          else this.rows.splice(Math.min(rowIndex, this.rows.length), 0, removed);
          this.renderRows();
          this.setDirty(true);
          if (this.onChange) this.onChange(this.rows, rowIndex, "__rows__", this);
        };
        toast(`已刪除第 ${rowIndex + 1} 列（儲存前不影響磁碟）。`, "warn", 8000, {
          label: "復原",
          run: () => { this.clearUndoStep(); undoDelete(); },
        });
        this.rememberUndoStep(`刪除第 ${rowIndex + 1} 列`, undoDelete);
        if (this.onChange) this.onChange(this.rows, rowIndex, "__rows__", this);
      } else if (action === "reload") {
        const discardedRows = this.dirty ? this.rows.map(row => ({...row})) : null;
        await this.load();
        if (discardedRows) {
          toast("已重新載入磁碟內容；剛才未儲存的變更可復原。", "warn", 8000, {
            label: "復原",
            run: () => {
              this.rows = discardedRows;
              this.renderRows();
              this.setDirty(true);
            },
          });
        }
      }
    });

    this.host.addEventListener("paste", event => this.handlePaste(event));
    this.host.addEventListener("focusin", event => {
      const input = event.target.closest("[data-column]");
      if (input) this.activeCell = {row: Number(input.dataset.row), column: input.dataset.column};
    });
    this.host.addEventListener("focusout", event => {
      const input = event.target.closest("[data-column]");
      if (!input) return;
      const rowIndex = Number(input.dataset.row);
      const column = input.dataset.column;
      const row = this.rows[rowIndex];
      if (!row) return;
      // 編輯結束後重新套用畫面值，避免技術 ID 或輸入中的半成品殘留在欄位上。
      input.value = this.inputDisplayValue(row[column], rowIndex, column, row, this);
    });
    this.host.addEventListener("dragstart", event => {
      if (!this.reorder || !event.target.classList.contains("row-number")) {
        event.preventDefault();
        return;
      }
      const row = event.target.closest("tr[data-row-index]");
      this.dragRow = Number(row.dataset.rowIndex);
      row.classList.add("dragging");
      event.dataTransfer.effectAllowed = "move";
    });
    this.host.addEventListener("dragover", event => {
      if (!this.reorder || this.dragRow === undefined) return;
      const row = event.target.closest("tr[data-row-index]");
      if (!row || Number(row.dataset.rowIndex) === this.dragRow) return;
      event.preventDefault();
      this.host.querySelectorAll(".drag-over").forEach(item => item.classList.remove("drag-over"));
      row.classList.add("drag-over");
    });
    this.host.addEventListener("drop", event => {
      const row = event.target.closest("tr[data-row-index]");
      if (!row || this.dragRow === undefined) return;
      event.preventDefault();
      const from = this.dragRow;
      const to = Number(row.dataset.rowIndex);
      this.dragRow = undefined;
      this.host.querySelectorAll(".dragging, .drag-over").forEach(item =>
        item.classList.remove("dragging", "drag-over")
      );
      if (from === to) return;
      const originalRows = this.rows.map(row => ({...row}));
      const moved = this.rows[from];
      if (this.name === "voice_design") {
        this.rows = reorderVoiceDesignRows(this.rows, from, to);
      } else {
        this.rows.splice(from, 1);
        this.rows.splice(to, 0, moved);
      }
      this.renderRows();
      this.setDirty(true);
      // UX7.1：Toast 與工具列「復原上一步」共用同一個還原閉包。
      const undoReorder = () => {
        if (this.name === "voice_design") {
          this.rows = originalRows;
        } else {
          const current = this.rows.indexOf(moved);
          if (current >= 0) this.rows.splice(current, 1);
          this.rows.splice(Math.min(from, this.rows.length), 0, moved);
        }
        this.renderRows();
        this.setDirty(true);
        if (this.onChange) this.onChange(this.rows, from, "__rows__", this);
      };
      toast("已重排；重排會改變 sample 編號；已生成的 wav 不會重新命名。", "warn", 8000, {
        label: "復原",
        run: () => { this.clearUndoStep(); undoReorder(); },
      });
      this.rememberUndoStep(`重排第 ${from + 1} 列到第 ${to + 1} 列`, undoReorder);
      if (this.onChange) this.onChange(this.rows, to, "__rows__", this);
    });
    this.host.addEventListener("dragend", () => {
      this.dragRow = undefined;
      this.host.querySelectorAll(".dragging, .drag-over").forEach(item =>
        item.classList.remove("dragging", "drag-over")
      );
    });
  },

  handlePaste(event) {
    const target = event.target.closest("[data-column]");
    if (!target) return;
    const matrix = parseClipboard(event.clipboardData?.getData("text/plain"));
    if (!matrix.length || (matrix.length === 1 && matrix[0].length === 1)) return;
    event.preventDefault();

    const viewColumns = this.viewColumns();
    const startRow = Number(target.dataset.row);
    const startColumn = viewColumns.indexOf(target.dataset.column);
    const visibleEntries = this.visibleRowEntries();
    const startPosition = visibleEntries.findIndex(entry => entry.rowIndex === startRow);
    const targetRows = visibleEntries.slice(Math.max(0, startPosition))
      .map(entry => entry.rowIndex);
    // 貼上產生的新列沿用 newRow 預設（上一列角色與情緒、記憶的 take 數）。
    while (targetRows.length < matrix.length) {
      if (!this.canAdd(this)) {
        toast(this.addBlockedMessage, "warn", 6000);
        return;
      }
      const rowIndex = this.rows.length;
      const row = this.newRow ? this.newRow(this) : this.emptyRow();
      this.rows.push(row);
      if (!this.rowFilter || this.rowFilter(row, rowIndex, this)) targetRows.push(rowIndex);
      else {
        this.rows.pop();
        toast("貼上的新列不符合目前專案／角色範圍。", "warn", 6000);
        return;
      }
    }
    matrix.forEach((cells, rowOffset) => {
      cells.forEach((value, columnOffset) => {
        const column = viewColumns[startColumn + columnOffset];
        if (column) {
          const rowIndex = targetRows[rowOffset];
          const previousValue = this.rows[rowIndex][column];
          this.rows[rowIndex][column] = this.inputStoredValue(
            value, rowIndex, column, previousValue, this
          );
        }
      });
    });
    this.renderRows();
    this.setDirty(true);
    if (this.onChange) this.onChange(this.rows, startRow, target.dataset.column, this);
    const endRow = targetRows[matrix.length - 1];
    const endColumn = viewColumns[Math.min(viewColumns.length - 1, startColumn + matrix[0].length - 1)];
    this.host.querySelector(`[data-row="${endRow}"][data-column="${CSS.escape(endColumn)}"]`)?.focus();
    toast(`已貼上 ${matrix.length} 列資料。`, "ok");
  },
});
