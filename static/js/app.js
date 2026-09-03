// DocuSense AI - shared frontend logic (vanilla JS, no build step, no
// external CDN dependency other than what a specific page opts into).
"use strict";

/* ---------------- Theme ---------------- */
(function initTheme() {
  const saved = localStorage.getItem("docusense-theme");
  if (saved) document.documentElement.setAttribute("data-theme", saved);
  else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {
    document.documentElement.setAttribute("data-theme", "dark");
  }
})();

function toggleTheme() {
  const current = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
  const next = current === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  localStorage.setItem("docusense-theme", next);
  const btn = document.getElementById("theme-toggle-btn");
  if (btn) btn.textContent = next === "dark" ? "☀️" : "🌙";
}

/* ---------------- Sidebar (mobile) ---------------- */
function toggleSidebar() {
  document.querySelector(".sidebar")?.classList.toggle("open");
}

/* ---------------- Toasts ---------------- */
function toast(message, kind = "info") {
  let region = document.getElementById("toast-region");
  if (!region) {
    region = document.createElement("div");
    region.id = "toast-region";
    document.body.appendChild(region);
  }
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  const icon = kind === "success" ? "✅" : kind === "error" ? "⚠️" : "ℹ️";
  el.innerHTML = `<span>${icon}</span><span>${escapeHtml(message)}</span>`;
  region.appendChild(el);
  setTimeout(() => el.remove(), 5500);
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = String(str ?? "");
  return div.innerHTML;
}

/* ---------------- API helper ---------------- */
async function api(path, options = {}) {
  const opts = Object.assign({ headers: {} }, options);
  if (opts.body && !(opts.body instanceof FormData)) {
    opts.headers["Content-Type"] = "application/json";
    if (typeof opts.body !== "string") opts.body = JSON.stringify(opts.body);
  }
  let resp;
  try {
    resp = await fetch(path, opts);
  } catch (err) {
    throw new Error("Network error - could not reach the server.");
  }
  let data = null;
  const text = await resp.text();
  try { data = text ? JSON.parse(text) : null; } catch { data = { raw: text }; }
  if (!resp.ok) {
    const message = (data && (data.detail || data.error || data.message)) || `Request failed (${resp.status})`;
    throw new Error(message);
  }
  return data;
}

/* ---------------- Tabs ---------------- */
function initTabs(root) {
  const scope = root || document;
  scope.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const group = btn.closest(".tabs");
      const panelId = btn.dataset.tab;
      group.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const container = group.parentElement;
      container.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      const panel = container.querySelector(`#${panelId}`);
      if (panel) panel.classList.add("active");
    });
  });
}

/* ---------------- Formatting helpers ---------------- */
function formatBytes(bytes) {
  if (!bytes && bytes !== 0) return "-";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0, val = bytes;
  while (val >= 1024 && i < units.length - 1) { val /= 1024; i++; }
  return `${val.toFixed(val < 10 && i > 0 ? 1 : 0)} ${units[i]}`;
}

function statusBadgeClass(status) {
  return {
    completed: "badge-success", uploaded: "badge-info", extracting: "badge-info",
    ocr: "badge-info", analyzing: "badge-info", failed: "badge-danger",
  }[status] || "badge-neutral";
}

function confidenceClass(level) {
  if (!level) return "confidence-unavailable";
  const l = String(level).toLowerCase();
  if (l === "high" || parseFloat(l) >= 0.75) return "confidence-high";
  if (l === "medium" || parseFloat(l) >= 0.4) return "confidence-medium";
  return "confidence-low";
}

document.addEventListener("DOMContentLoaded", () => {
  const btn = document.getElementById("theme-toggle-btn");
  if (btn) btn.textContent = document.documentElement.getAttribute("data-theme") === "dark" ? "☀️" : "🌙";
  initTabs(document);
});
