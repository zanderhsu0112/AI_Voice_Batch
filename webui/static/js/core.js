
"use strict";

/* ===== 小工具 ===== */
const $ = (sel) => document.querySelector(sel);

function toast(message, kind = "ok", ms = 4000, action = null) {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  const text = document.createElement("span");
  text.textContent = message;
  el.appendChild(text);
  if (action) {
    // 完成 Toast 一律可附「前往下一步」動作按鈕（§2.6）。
    const button = document.createElement("button");
    button.type = "button";
    button.className = "toast-action";
    button.textContent = action.label;
    button.addEventListener("click", () => {
      el.remove();
      action.run();
    });
    el.appendChild(button);
    ms = Math.max(ms, 8000);
  }
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), ms);
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

function escapeAttr(text) {
  return String(text ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

/* ===== 角色名稱：舊版別名相容；新編輯一律完整同步技術 ID 與各頁資料 ===== */
const characterLabels = new Map();
let characterFlowSnapshot = [];
let recentErrorsSnapshot = [];
