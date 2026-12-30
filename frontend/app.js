const HOLIDAYS = {
  "2027-01-01": "元旦节",
};

const state = {
  baselines: [],
  nodes: [],
  connections: [],
  settings: null,
  dayWidth: 34,
  rowHeight: 96,
  weekCount: 14,
  viewStart: null,
  selectedNodeId: null,
  linking: null,
  detailNodeId: null,
  detailRepoFilter: "",
};

const els = {
  weekHead: document.getElementById("weekHead"),
  labelCol: document.getElementById("labelCol"),
  canvasWrap: document.getElementById("canvasWrap"),
  gridLayer: document.getElementById("gridLayer"),
  nodeLayer: document.getElementById("nodeLayer"),
  linkLayer: document.getElementById("linkLayer"),
  tooltip: document.getElementById("tooltip"),
  contextMenu: document.getElementById("contextMenu"),
  modalRoot: document.getElementById("modalRoot"),
  modalBox: document.getElementById("modalBox"),
  weekHint: document.getElementById("weekHint"),
  syncHint: document.getElementById("syncHint"),
};

function pad(n) {
  return String(n).padStart(2, "0");
}

function toISODate(d) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function parseDate(value) {
  if (!value) return null;
  const [y, m, d] = value.split("-").map(Number);
  return new Date(y, m - 1, d);
}

function addDays(date, days) {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}

function startOfISOWeek(date) {
  const d = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const day = d.getDay() || 7;
  d.setDate(d.getDate() - day + 1);
  return d;
}

function isoWeekInfo(date) {
  const d = new Date(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()));
  const dayNum = d.getUTCDay() || 7;
  d.setUTCDate(d.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(d.getUTCFullYear(), 0, 1));
  const week = Math.ceil(((d - yearStart) / 86400000 + 1) / 7);
  return { year: d.getUTCFullYear(), week };
}

function weekLabel(monday) {
  const info = isoWeekInfo(monday);
  const yy = String(info.year).slice(2);
  if (info.week === 1 || info.year !== new Date().getFullYear()) {
    return `${yy}W${pad(info.week)}`;
  }
  return `W${info.week}`;
}

function shortDate(value) {
  if (!value) return "TBD";
  const d = parseDate(value);
  return `${d.getMonth() + 1}.${d.getDate()}`;
}

function daysBetween(a, b) {
  return Math.round((b - a) / 86400000);
}

function defaultViewStart() {
  return addDays(startOfISOWeek(new Date()), -21);
}

async function api(path, options = {}) {
  const resp = await fetch(path, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!resp.ok) {
    let detail = `请求失败 ${resp.status}`;
    try {
      const data = await resp.json();
      detail = data.detail || detail;
    } catch (_err) {
      /* ignore */
    }
    throw new Error(detail);
  }
  if (resp.status === 204) return null;
  return resp.json();
}

function nodesOnBaseline(baselineId) {
  return state.nodes
    .filter((n) => n.baseline_id === baselineId)
    .sort((a, b) => {
      if (!a.release_date && !b.release_date) return a.id - b.id;
      if (!a.release_date) return 1;
      if (!b.release_date) return -1;
      return a.release_date.localeCompare(b.release_date) || a.id - b.id;
    });
}

function nodeById(id) {
  return state.nodes.find((n) => n.id === id);
}

function baselineById(id) {
  return state.baselines.find((b) => b.id === id);
}

function timelineWidth() {
  return state.weekCount * 7 * state.dayWidth;
}

function timelineHeight() {
  return Math.max(state.baselines.length, 1) * state.rowHeight;
}

function xForDate(date) {
  return daysBetween(state.viewStart, date) * state.dayWidth + state.dayWidth / 2;
}

function yForBaseline(index) {
  return index * state.rowHeight + state.rowHeight / 2;
}

function nodePosition(node) {
  const index = state.baselines.findIndex((b) => b.id === node.baseline_id);
  const y = yForBaseline(index);
  if (node.release_date) {
    return { x: xForDate(parseDate(node.release_date)), y };
  }
  const dated = nodesOnBaseline(node.baseline_id).filter((n) => n.release_date);
  const last = dated[dated.length - 1];
  const baseX = last ? xForDate(parseDate(last.release_date)) + state.dayWidth * 2 : state.dayWidth * 2;
  const tbdIndex = nodesOnBaseline(node.baseline_id).filter((n) => !n.release_date).findIndex((n) => n.id === node.id);
  return { x: baseX + tbdIndex * state.dayWidth * 1.6, y };
}

function showTooltip(html, event) {
  els.tooltip.innerHTML = html;
  els.tooltip.classList.remove("hidden");
  const x = Math.min(event.clientX + 14, window.innerWidth - 300);
  const y = Math.min(event.clientY + 14, window.innerHeight - 80);
  els.tooltip.style.left = `${x}px`;
  els.tooltip.style.top = `${y}px`;
}

function hideTooltip() {
  els.tooltip.classList.add("hidden");
}

function hideMenu() {
  els.contextMenu.classList.add("hidden");
}

function showMenu(event, items) {
  els.contextMenu.innerHTML = items
    .map((item) => `<button data-act="${item.act}" class="${item.danger ? "danger" : ""}">${item.label}</button>`)
    .join("");
  els.contextMenu.classList.remove("hidden");
  els.contextMenu.style.left = `${Math.min(event.clientX, window.innerWidth - 180)}px`;
  els.contextMenu.style.top = `${Math.min(event.clientY, window.innerHeight - 220)}px`;
  els.contextMenu.onclick = (ev) => {
    const btn = ev.target.closest("button");
    if (!btn) return;
    hideMenu();
    const found = items.find((item) => item.act === btn.dataset.act);
    if (found) found.run();
  };
}

function closeModal() {
  els.modalRoot.classList.add("hidden");
  els.modalBox.innerHTML = "";
}

function openModal(html) {
  els.modalBox.innerHTML = html;
  els.modalRoot.classList.remove("hidden");
}

function field(name, label, value = "", type = "text", extra = "") {
  if (type === "textarea") {
    return `<label class="field full">${label}<textarea name="${name}" ${extra}>${value || ""}</textarea></label>`;
  }
  return `<label class="field">${label}<input name="${name}" type="${type}" value="${value || ""}" ${extra} /></label>`;
}

function readForm(form) {
  const data = Object.fromEntries(new FormData(form).entries());
  form.querySelectorAll("input[type=checkbox]").forEach((box) => {
    data[box.name] = box.checked;
  });
  return data;
}

async function loadAll() {
  const [timeline, settings] = await Promise.all([api("/api/timeline"), api("/api/settings")]);
  state.baselines = timeline.baselines;
  state.nodes = timeline.nodes;
  state.connections = timeline.connections;
  state.settings = settings;
  render();
  updateStatus();
}

function updateStatus() {
  const start = state.viewStart;
  const end = addDays(start, state.weekCount * 7 - 1);
  els.weekHint.textContent = `${toISODate(start)} ~ ${toISODate(end)}  ·  共 ${state.baselines.length} 条基线`;
  if (!state.settings) return;
  if (state.settings.gitlab_token_set) {
    els.syncHint.textContent = `GitLab 已配置${state.settings.last_sync_at ? " · 上次同步 " + state.settings.last_sync_at : ""} ${state.settings.last_sync_message || ""}`;
  } else {
    els.syncHint.textContent = "可在系统设置中配置 GitLab Token 与 Jira 账号";
  }
}

function render() {
  if (!state.viewStart) state.viewStart = defaultViewStart();
  renderWeekHead();
  renderLabels();
  renderGrid();
  renderNodes();
  renderLinks();
}

function renderWeekHead() {
  const width = timelineWidth();
  els.weekHead.innerHTML = `<div class="week-track" style="width:${width}px;height:64px"></div>`;
  const track = els.weekHead.firstElementChild;
  const today = new Date();
  const currentMonday = toISODate(startOfISOWeek(today));
  for (let i = 0; i < state.weekCount; i += 1) {
    const monday = addDays(state.viewStart, i * 7);
    const sunday = addDays(monday, 6);
    const cell = document.createElement("div");
    cell.className = `week-cell${toISODate(monday) === currentMonday ? " current" : ""}`;
    cell.style.left = `${i * 7 * state.dayWidth}px`;
    cell.style.width = `${7 * state.dayWidth}px`;
    const holiday = [];
    for (let d = 0; d < 7; d += 1) {
      const key = toISODate(addDays(monday, d));
      if (HOLIDAYS[key]) holiday.push(HOLIDAYS[key]);
    }
    cell.innerHTML = `<div class="wk">${weekLabel(monday)}</div>
      <div class="range">${monday.getMonth() + 1}/${monday.getDate()} - ${sunday.getMonth() + 1}/${sunday.getDate()}</div>
      ${holiday.length ? `<div class="holiday">${holiday.join(" / ")}</div>` : ""}`;
    track.appendChild(cell);
  }
  els.weekHead.scrollLeft = els.canvasWrap.scrollLeft;
}

function splitProjects(value) {
  return String(value || "")
    .split(/[、,，;；\n]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function formatProjects(value) {
  const items = splitProjects(value);
  return items.length ? items.join("、") : "未关联项目";
}

function renderLabels() {
  if (!state.baselines.length) {
    els.labelCol.innerHTML = `<div class="empty-baselines">还没有基线。<br>点击右上角「添加基线」开始维护。</div>`;
    return;
  }
  els.labelCol.innerHTML = state.baselines
    .map((b) => {
      return `<div class="label-row" data-baseline-id="${b.id}">
        <div class="label-main">
          <div class="label-name">${escapeHtml(b.name)}</div>
          <div class="label-projects">${escapeHtml(formatProjects(b.project_name))}</div>
          <div class="label-branch">branch:${escapeHtml(b.branch_name || "未填写")}</div>
        </div>
      </div>`;
    })
    .join("");
}

function openRenameModal(baseline) {
  openModal(`
    <h2>重命名基线</h2>
    <form id="renameForm" class="form-grid">
      ${field("name", "基线名称", baseline.name, "text", "required")}
      <div class="modal-actions full">
        <button type="button" class="btn" data-close="1">取消</button>
        <button type="submit" class="btn primary">保存</button>
      </div>
    </form>
  `);
  document.getElementById("renameForm").onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(event.target);
    try {
      await api(`/api/baselines/${baseline.id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: data.name }),
      });
      closeModal();
      await loadAll();
    } catch (err) {
      alert(err.message);
    }
  };
}

function openProjectModal(baseline) {
  openModal(`
    <h2>关联项目 · ${escapeHtml(baseline.name)}</h2>
    <p class="hint">多个项目用顿号、逗号或换行分隔。保存后会显示在基线名称下方。</p>
    <form id="projectForm" class="form-grid">
      ${field("project_name", "关联项目，例如 asd/perception、asd/planning", formatProjects(baseline.project_name) === "未关联项目" ? "" : formatProjects(baseline.project_name), "textarea")}
      ${field("branch_name", "维护分支名称", baseline.branch_name || "")}
      <div class="modal-actions full">
        <button type="button" class="btn" data-close="1">取消</button>
        <button type="submit" class="btn primary">保存</button>
      </div>
    </form>
  `);
  document.getElementById("projectForm").onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(event.target);
    try {
      await api(`/api/baselines/${baseline.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          project_name: splitProjects(data.project_name).join("、"),
          branch_name: data.branch_name,
        }),
      });
      closeModal();
      await loadAll();
    } catch (err) {
      alert(err.message);
    }
  };
}

async function deleteBaseline(baseline) {
  if (!confirm(`删除基线「${baseline.name}」及其全部节点？`)) return;
  await api(`/api/baselines/${baseline.id}`, { method: "DELETE" });
  await loadAll();
}

function baselineMenuItems(baselineId) {
  const baseline = baselineById(baselineId);
  return [
    { act: "rename", label: "重命名", run: () => openRenameModal(baseline) },
    { act: "project", label: "关联项目", run: () => openProjectModal(baseline) },
    { act: "add", label: "新增版本节点", run: () => openNodeModal(baselineId) },
    { act: "delete", label: "删除基线", danger: true, run: () => deleteBaseline(baseline) },
  ];
}

function renderGrid() {
  const width = timelineWidth();
  const height = timelineHeight();
  els.gridLayer.style.width = `${width}px`;
  els.gridLayer.style.height = `${height}px`;
  els.nodeLayer.style.width = `${width}px`;
  els.nodeLayer.style.height = `${height}px`;
  els.linkLayer.setAttribute("width", width);
  els.linkLayer.setAttribute("height", height);
  els.linkLayer.style.width = `${width}px`;
  els.linkLayer.style.height = `${height}px`;

  const today = new Date();
  const currentMonday = startOfISOWeek(today);
  let html = "";
  for (let i = 0; i < state.weekCount; i += 1) {
    const monday = addDays(state.viewStart, i * 7);
    if (toISODate(monday) === toISODate(currentMonday)) {
      html += `<div class="week-band" style="left:${i * 7 * state.dayWidth}px;width:${7 * state.dayWidth}px;height:${height}px"></div>`;
    }
    for (let d = 0; d < 7; d += 1) {
      const left = (i * 7 + d) * state.dayWidth;
      html += `<div class="day-col${d === 0 ? " week-start" : ""}" style="left:${left}px;width:${state.dayWidth}px;height:${height}px"></div>`;
      const key = toISODate(addDays(monday, d));
      if (HOLIDAYS[key]) {
        html += `<div class="holiday-flag" style="left:${left + 4}px">${HOLIDAYS[key]}</div>`;
      }
    }
  }
  const todayX = daysBetween(state.viewStart, new Date(today.getFullYear(), today.getMonth(), today.getDate())) * state.dayWidth;
  if (todayX >= 0 && todayX <= width) {
    html += `<div class="today-line" style="left:${todayX}px;height:${height}px"></div>`;
  }
  state.baselines.forEach((b, index) => {
    const top = index * state.rowHeight;
    html += `<div class="row-line" data-baseline-id="${b.id}" style="top:${top}px;width:${width}px"></div>`;
    html += `<div class="baseline-stroke" style="top:${top + state.rowHeight / 2 - 1}px;left:0;width:${width}px;background:${b.color}"></div>`;
    html += `<div class="start-dot" data-baseline-id="${b.id}" style="top:${top + state.rowHeight / 2 - 6}px;left:8px;background:${b.color}"></div>`;
  });
  els.gridLayer.innerHTML = html;
}

function renderNodes() {
  const html = state.nodes
    .map((node) => {
      const pos = nodePosition(node);
      const siblings = nodesOnBaseline(node.baseline_id);
      const index = siblings.findIndex((item) => item.id === node.id);
      const prev = siblings[index - 1];
      const prevPos = prev ? nodePosition(prev) : null;
      const crowded = prevPos && Math.abs(pos.x - prevPos.x) < 78;
      const lift = crowded && index % 2 === 1 ? " lift" : "";
      return `<div class="node${node.is_tbd || !node.release_date ? " tbd" : ""}${state.selectedNodeId === node.id ? " selected" : ""}${lift}"
        data-node-id="${node.id}" style="left:${pos.x}px;top:${pos.y}px">
        <div class="node-label top">${escapeHtml(node.software_version)}</div>
        <div class="node-diamond"></div>
        <div class="node-label bottom">${shortDate(node.release_date)}</div>
      </div>`;
    })
    .join("");
  els.nodeLayer.innerHTML = html;
}

function renderLinks() {
  const markers = `
    <defs>
      <marker id="arrow-red" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
        <path d="M0,0 L6,3 L0,6 Z" fill="#d64545"></path>
      </marker>
      <marker id="arrow-green" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
        <path d="M0,0 L6,3 L0,6 Z" fill="#2f9e44"></path>
      </marker>
    </defs>`;
  const paths = state.connections
    .map((conn) => {
      const from = nodeById(conn.from_node_id);
      const to = nodeById(conn.to_node_id);
      if (!from || !to) return "";
      const a = nodePosition(from);
      const b = nodePosition(to);
      const dx = Math.max(40, Math.abs(b.x - a.x) / 2);
      const c1x = a.x + (b.x >= a.x ? dx : -dx);
      const c2x = b.x - (b.x >= a.x ? dx : -dx);
      const marker = conn.kind === "branch_out" ? "arrow-red" : "arrow-green";
      return `<path class="${conn.kind}" data-conn-id="${conn.id}" marker-end="url(#${marker})"
        d="M ${a.x} ${a.y} C ${c1x} ${a.y}, ${c2x} ${b.y}, ${b.x} ${b.y}"></path>`;
    })
    .join("");
  els.linkLayer.innerHTML = markers + paths;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function openBaselineModal(baseline = null) {
  openModal(`
    <h2>${baseline ? "重命名 / 编辑基线" : "添加基线"}</h2>
    <p class="hint">基线名称可随时修改。起始点悬浮可查看维护分支名称。</p>
    <form id="baselineForm" class="form-grid">
      ${field("name", "基线名称", baseline?.name || "", "text", 'required')}
      ${field("project_name", "关联项目，多个用、分隔", baseline?.project_name || "")}
      ${field("branch_name", "维护分支名称", baseline?.branch_name || "")}
      ${field("group_name", "分组", baseline?.group_name || "")}
      ${field("color", "线条颜色", baseline?.color || "#4a6274", "color")}
      <div class="modal-actions full">
        ${baseline ? `<button type="button" class="btn danger" id="deleteBaselineBtn">删除基线</button>` : ""}
        <button type="button" class="btn" data-close="1">取消</button>
        <button type="submit" class="btn primary">保存</button>
      </div>
    </form>
  `);
  const form = document.getElementById("baselineForm");
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(form);
    data.project_name = splitProjects(data.project_name).join("、");
    try {
      if (baseline) {
        await api(`/api/baselines/${baseline.id}`, { method: "PATCH", body: JSON.stringify(data) });
      } else {
        await api("/api/baselines", { method: "POST", body: JSON.stringify(data) });
      }
      closeModal();
      await loadAll();
    } catch (err) {
      alert(err.message);
    }
  };
  const del = document.getElementById("deleteBaselineBtn");
  if (del) {
    del.onclick = async () => {
      if (!confirm("删除该基线及其全部节点？")) return;
      await api(`/api/baselines/${baseline.id}`, { method: "DELETE" });
      closeModal();
      await loadAll();
    };
  }
}

function nextNodeOnBaseline(node) {
  const siblings = nodesOnBaseline(node.baseline_id);
  const index = siblings.findIndex((item) => item.id === node.id);
  if (index < 0 || index + 1 >= siblings.length) return null;
  return siblings[index + 1];
}

function openNodeModal(baselineId, node = null, presetDate = "", options = {}) {
  const baseline = baselineById(baselineId);
  openModal(`
    <h2>${node ? "编辑节点" : "添加节点"} · ${escapeHtml(baseline?.name || "")}</h2>
    <p class="hint">${options.hint || "保存后会按发版时间自动排序。插在已有节点中间时，后续节点会按时间重新排列。"}</p>
    <form id="nodeForm" class="form-grid">
      ${field("software_version", "软件版本号，例如 48.g2", node?.software_version || "")}
      ${field("hardware_version", "硬件版本号", node?.hardware_version || "")}
      ${field("freeze_date", "冻结时间", node?.freeze_date || "", "date")}
      ${field("release_date", "发版时间", node?.release_date || presetDate, "date")}
      <label class="field full"><span><input type="checkbox" name="is_tbd" ${node?.is_tbd ? "checked" : ""} /> 日期待定 TBD</span></label>
      ${field("planned_merge_content", "计划合入内容", node?.planned_merge_content || "", "textarea")}
      ${field("notes", "备注", node?.notes || "", "textarea")}
      <div class="modal-actions full">
        <button type="button" class="btn" data-close="1">取消</button>
        <button type="submit" class="btn primary">保存</button>
      </div>
    </form>
  `);
  const form = document.getElementById("nodeForm");
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(form);
    const payload = {
      baseline_id: baselineId,
      software_version: data.software_version,
      hardware_version: data.hardware_version,
      freeze_date: data.freeze_date || null,
      release_date: data.release_date || null,
      is_tbd: Boolean(data.is_tbd),
      planned_merge_content: data.planned_merge_content || "",
      notes: data.notes || "",
    };
    try {
      let saved = node;
      if (node) {
        saved = await api(`/api/nodes/${node.id}`, { method: "PATCH", body: JSON.stringify(payload) });
      } else {
        saved = await api("/api/nodes", { method: "POST", body: JSON.stringify(payload) });
      }
      closeModal();
      await loadAll();
      if (typeof options.onSaved === "function") {
        await options.onSaved(saved);
      }
    } catch (err) {
      alert(err.message);
    }
  };
}

function isZzKey(key) {
  return String(key || "").trim().toUpperCase().startsWith("ZZ");
}

function mapDisplayName(name) {
  const raw = String(name || "").trim();
  if (!raw) return "";
  const mapping = (state.settings && state.settings.name_map) || {};
  if (mapping[raw]) return mapping[raw];
  const found = Object.entries(mapping).find(([key]) => key.toLowerCase() === raw.toLowerCase());
  return found ? found[1] : raw;
}

function mapNamesInText(text) {
  let result = String(text || "");
  if (!result) return "";
  const entries = Object.entries((state.settings && state.settings.name_map) || {}).sort(
    (a, b) => b[0].length - a[0].length
  );
  for (const [english, chinese] of entries) {
    if (!english) continue;
    result = result.split(english).join(chinese);
  }
  return result;
}

function pipelineLabel(status) {
  const labels = {
    success: "成功",
    failed: "失败",
    running: "运行中",
    pending: "等待中",
    canceled: "已取消",
    cancelled: "已取消",
    skipped: "已跳过",
    manual: "待手动",
    created: "已创建",
  };
  return labels[status] || status || "未同步";
}

function statusLabel(status) {
  return { pending_review: "待 Review", review_done: "Review 完成", merged: "合入完成" }[status] || status;
}

function parseJiraIssues(raw) {
  if (!raw) return [];
  try {
    const data = JSON.parse(raw);
    if (Array.isArray(data)) return data.filter((item) => isZzKey(item.key));
  } catch (_err) {
    return [];
  }
  return [];
}

function jiraIssueText(mr) {
  const items = parseJiraIssues(mr.jira_issues);
  if (items.length) {
    return items
      .map((item) => {
        const label = [item.key, item.summary].filter(Boolean).join(" ");
        return item.status ? `${label}（${item.status}）` : label;
      })
      .filter(Boolean)
      .join("；");
  }
  return mr.jira_issues || "未查询";
}

function changeTable(list) {
  if (!list.length) return `<div class="empty">暂无变更记录</div>`;
  const rows = list
    .map((mr) => {
      const issues = parseJiraIssues(mr.jira_issues);
      const jiraHtml = issues.length
        ? issues
            .map((item) => {
              const text = escapeHtml([item.key, item.summary].filter(Boolean).join(" ") + (item.status ? `（${item.status}）` : ""));
              return item.url ? `<a href="${escapeHtml(item.url)}" target="_blank" rel="noreferrer">${text}</a>` : text;
            })
            .join("<br>")
        : escapeHtml(jiraIssueText(mr) === "未查询" ? "无" : jiraIssueText(mr));
      const zzKeys = String(mr.jira_keys || "")
        .split(/[,，]/)
        .map((item) => item.trim())
        .filter(isZzKey)
        .join(", ");
      return `<tr>
        <td>${escapeHtml(mr.title || mr.content || "未命名 MR")}</td>
        <td>${escapeHtml(mr.repo_name || "未分仓")}</td>
        <td>${escapeHtml(mr.target_branch || "未填")}</td>
        <td>${escapeHtml(mapDisplayName(mr.owner) || mapNamesInText(mr.people) || "未填")}</td>
        <td>${mr.url ? `<a href="${escapeHtml(mr.url)}" target="_blank" rel="noreferrer">${escapeHtml(mr.url)}</a>` : "未填写"}</td>
        <td>${escapeHtml(mr.related_issues || zzKeys || "无")}</td>
        <td>${jiraHtml}</td>
        <td>${escapeHtml(pipelineLabel(mr.pipeline_status))}</td>
        <td>${mr.liked ? `已点赞${mr.liked_by ? " · " + escapeHtml(mapNamesInText(mr.liked_by)) : ""}` : "未点赞"}</td>
        <td>${escapeHtml(statusLabel(mr.status))}</td>
      </tr>`;
    })
    .join("");
  return `<div class="change-table-wrap">
    <table class="change-table">
      <thead>
        <tr>
          <th>MR标题</th>
          <th>关联仓库</th>
          <th>目标分支</th>
          <th>负责人</th>
          <th>MR连接</th>
          <th>关联的问题单号</th>
          <th>Jira问题</th>
          <th>CI</th>
          <th>点赞</th>
          <th>状态</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
  </div>`;
}

function mrCards(list) {
  if (!list.length) return `<div class="empty">暂无</div>`;
  return list
    .map(
      (mr) => `<div class="mr-card" data-mr-id="${mr.id}">
        <strong>${escapeHtml(mr.content || mr.title || "未命名 MR")}</strong>
        <div class="mr-meta">仓库：${escapeHtml(mr.repo_name || "未分仓")}</div>
        <div class="mr-meta">人员：${escapeHtml(mapNamesInText(mr.people) || mapDisplayName(mr.owner) || "未填写")}</div>
        <div class="mr-meta">关联问题：${escapeHtml(mr.related_issues || "无")}</div>
        <div class="mr-meta">CI：${escapeHtml(pipelineLabel(mr.pipeline_status))} ／ 点赞：${mr.liked ? "已点赞" : "未点赞"}</div>
        <div class="mr-meta">MR：${mr.url ? `<a href="${escapeHtml(mr.url)}" target="_blank" rel="noreferrer">${escapeHtml(mr.url)}</a>` : "未填写链接"}</div>
        ${mr.sync_error ? `<div class="mr-meta">同步：${escapeHtml(mr.sync_error)}</div>` : ""}
        <div class="mr-meta">
          <button class="btn" data-mr-status="pending_review">待 Review</button>
          <button class="btn" data-mr-status="review_done">Review 完成</button>
          <button class="btn" data-mr-status="merged">合入完成</button>
          <button class="btn" data-mr-move-next="1">转到下一节点</button>
          <button class="btn danger" data-mr-del="1">删除</button>
        </div>
      </div>`
    )
    .join("");
}

function repoOptions(repos, selected) {
  const options = [`<option value="">未分仓</option>`];
  for (const repo of repos || []) {
    const mark = repo.name === selected ? "selected" : "";
    options.push(`<option value="${escapeHtml(repo.name)}" ${mark}>${escapeHtml(repo.name)}</option>`);
  }
  return options.join("");
}

function repoPanel(node, selected) {
  const repos = node.repos || [];
  const chips = [
    `<button type="button" class="repo-chip ${selected ? "" : "active"}" data-repo-filter="">全部仓库</button>`,
    ...repos.map(
      (repo) => `<div class="repo-chip-wrap">
        <button type="button" class="repo-chip ${selected === repo.name ? "active" : ""}" data-repo-filter="${escapeHtml(repo.name)}">${escapeHtml(repo.name)}</button>
        <button type="button" class="repo-del" data-repo-del="${repo.id}" title="删除仓库">×</button>
      </div>`
    ),
  ].join("");
  return `<div class="repo-list">${chips || `<div class="empty">尚未关联仓库</div>`}</div>
    <form id="repoForm" class="repo-form">
      <input name="name" placeholder="例如 safety、safety shadow、vehicle confirm" />
      <button class="btn primary" type="submit">添加仓库</button>
    </form>`;
}

async function openNodeDetail(nodeId) {
  const node = await api(`/api/nodes/${nodeId}`);
  const baseline = baselineById(node.baseline_id);
  if (state.detailNodeId !== node.id) {
    state.detailNodeId = node.id;
    state.detailRepoFilter = "";
  }
  const selectedRepo = state.detailRepoFilter;
  const visibleMrs = selectedRepo
    ? node.merge_requests.filter((m) => m.repo_name === selectedRepo)
    : node.merge_requests;
  const pending = visibleMrs.filter((m) => m.status === "pending_review");
  const reviewed = visibleMrs.filter((m) => m.status === "review_done");
  const merged = visibleMrs.filter((m) => m.status === "merged");
  openModal(`
    <h2>${escapeHtml(baseline?.name || "")} · ${escapeHtml(node.software_version)}</h2>
    <p class="hint">冻结 ${node.freeze_date || "未填"} ／ 发版 ${node.release_date || "TBD"} ／ 硬件 ${escapeHtml(node.hardware_version || "未填")}</p>
    <div class="node-page">
      <section class="mr-section plan">
        <h3>计划合入内容</h3>
        <form id="planForm">
          <label class="field full"><textarea name="planned_merge_content">${escapeHtml(node.planned_merge_content || "")}</textarea></label>
          <div class="modal-actions"><button class="btn primary" type="submit">保存计划</button></div>
        </form>
      </section>
      <section class="repo-panel">
        <h3>关联仓库</h3>
        <p class="hint">按仓库拆分本节点变更，例如 safety、safety shadow、vehicle confirm、traffic land。点击仓库可筛选下方表格。</p>
        ${repoPanel(node, selectedRepo)}
      </section>
    </div>
    <div class="page-split">变更记录</div>
    <div class="table-page">
      <div class="mr-board">
        <section class="mr-section pending">
          <h3>MR 待 Review</h3>
          ${mrCards(pending)}
        </section>
        <section class="mr-section reviewed">
          <h3>MR Review 完成</h3>
          ${mrCards(reviewed)}
        </section>
        <section class="mr-section merged">
          <h3>合入完成</h3>
          ${mrCards(merged)}
        </section>
        <section class="mr-section plan">
          <h3>登记 MR</h3>
          <p class="hint">新添加的 MR 默认是待 Review。同步后会读取 CI、点赞和合入状态；点赞视为 Review 完成，merged 视为合入。</p>
          <form id="mrForm" class="inline-form">
            <label class="field full">MR 链接<input name="url" placeholder="https://gitlab.example.com/group/project/-/merge_requests/12" /></label>
            <label class="field">MR 标题<input name="title" /></label>
            <label class="field">关联仓库
              <select name="repo_name">${repoOptions(node.repos, selectedRepo)}</select>
            </label>
            <label class="field">目标分支<input name="target_branch" placeholder="release/asd-5.0" /></label>
            <label class="field">负责人<input name="owner" placeholder="负责人" /></label>
            <label class="field">关联问题单号<input name="related_issues" placeholder="#123" /></label>
            <label class="field">Jira 问题单号<input name="jira_keys" placeholder="ZZ-128, ZZ-141" /></label>
            <div class="modal-actions full"><button class="btn primary" type="submit">添加并尝试同步 GitLab / Jira</button></div>
          </form>
        </section>
        <section class="mr-section table-section" id="changeTableSection">
          <h3>变更记录表${selectedRepo ? " · " + escapeHtml(selectedRepo) : ""}</h3>
          <p class="hint">本表与上方关联仓库分开显示。仅保留 ZZ 开头的 Jira 问题，其余问题单会被忽略。</p>
          <div class="change-actions">
            <button class="btn" id="exportNodeBtn" type="button">导出本节点</button>
            <button class="btn" id="importNodeBtn" type="button">导入到本节点</button>
            <button class="btn" id="refreshJiraBtn" type="button">刷新 Jira 问题</button>
          </div>
          ${changeTable(visibleMrs)}
        </section>
      </div>
    </div>
    <div class="modal-actions">
      <button class="btn" id="editNodeBtn">编辑节点</button>
      <button class="btn" data-close="1">关闭</button>
    </div>
  `);

  document.getElementById("planForm").onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(event.target);
    await api(`/api/nodes/${node.id}`, {
      method: "PATCH",
      body: JSON.stringify({ planned_merge_content: data.planned_merge_content }),
    });
    await loadAll();
    await openNodeDetail(node.id);
  };
  document.getElementById("repoForm").onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(event.target);
    try {
      await api(`/api/nodes/${node.id}/repos`, { method: "POST", body: JSON.stringify({ name: data.name }) });
      await openNodeDetail(node.id);
    } catch (err) {
      alert(err.message);
    }
  };
  els.modalBox.querySelectorAll("[data-repo-filter]").forEach((btn) => {
    btn.onclick = async () => {
      state.detailRepoFilter = btn.dataset.repoFilter || "";
      await openNodeDetail(node.id);
    };
  });
  els.modalBox.querySelectorAll("[data-repo-del]").forEach((btn) => {
    btn.onclick = async () => {
      try {
        await api(`/api/repos/${btn.dataset.repoDel}`, { method: "DELETE" });
        if (state.detailRepoFilter && !(node.repos || []).some((repo) => String(repo.id) !== String(btn.dataset.repoDel) && repo.name === state.detailRepoFilter)) {
          state.detailRepoFilter = "";
        }
        await openNodeDetail(node.id);
      } catch (err) {
        alert(err.message);
      }
    };
  });
  document.getElementById("mrForm").onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(event.target);
    try {
      await api(`/api/nodes/${node.id}/mrs`, { method: "POST", body: JSON.stringify(data) });
      await loadAll();
      await openNodeDetail(node.id);
    } catch (err) {
      alert(err.message);
    }
  };
  document.getElementById("editNodeBtn").onclick = () => openNodeModal(node.baseline_id, node);
  document.getElementById("exportNodeBtn").onclick = () => {
    window.location.href = `/api/changes/export?node_id=${node.id}`;
  };
  document.getElementById("importNodeBtn").onclick = () => pickImportFile(node.id);
  document.getElementById("refreshJiraBtn").onclick = async () => {
    try {
      for (const mr of node.merge_requests) {
        await api(`/api/mrs/${mr.id}/refresh-jira`, { method: "POST" });
      }
      await openNodeDetail(node.id);
    } catch (err) {
      alert(err.message);
    }
  };
  els.modalBox.querySelectorAll("[data-mr-status]").forEach((btn) => {
    btn.onclick = async () => {
      const card = btn.closest("[data-mr-id]");
      await api(`/api/mrs/${card.dataset.mrId}`, {
        method: "PATCH",
        body: JSON.stringify({ status: btn.dataset.mrStatus }),
      });
      await loadAll();
      await openNodeDetail(node.id);
    };
  });
  els.modalBox.querySelectorAll("[data-mr-del]").forEach((btn) => {
    btn.onclick = async () => {
      const card = btn.closest("[data-mr-id]");
      await api(`/api/mrs/${card.dataset.mrId}`, { method: "DELETE" });
      await loadAll();
      await openNodeDetail(node.id);
    };
  });
  els.modalBox.querySelectorAll("[data-mr-move-next]").forEach((btn) => {
    btn.onclick = async () => {
      const card = btn.closest("[data-mr-id]");
      await moveMrToNextNode(Number(card.dataset.mrId), node);
    };
  });
}

async function moveMrToNextNode(mrId, node, targetNodeId = null) {
  try {
    const result = await api(`/api/mrs/${mrId}/move-next`, {
      method: "POST",
      body: JSON.stringify(targetNodeId ? { node_id: targetNodeId } : {}),
    });
    if (!result.moved) {
      alert("没有下一个节点，请先配置新节点。");
      openNodeModal(node.baseline_id, null, node.release_date || "", {
        hint: "当前节点没有下一个节点。保存后会把这条 MR 转到新节点。",
        onSaved: async (created) => {
          await moveMrToNextNode(mrId, node, created.id);
        },
      });
      return;
    }
    await loadAll();
    await openNodeDetail(node.id);
  } catch (err) {
    alert(err.message);
  }
}

function openBranchOutModal(fromNode) {
  const source = baselineById(fromNode.baseline_id);
  const suggestedName = `${source?.name || ""}_${fromNode.software_version} 切出`;
  openModal(`
    <h2>切出分支</h2>
    <p class="hint">会在「${escapeHtml(source?.name || "")}」下一行新建一条基线，并在该行创建节点。切出用红色连线标注。</p>
    <form id="branchOutForm" class="form-grid">
      ${field("baseline_name", "新基线名称", suggestedName, "text", "required")}
      ${field("branch_name", "新分支名称", "", "text", 'required placeholder="例如 release/asd-5.0-v48.g3"')}
      ${field("project_name", "关联项目，多个用、分隔", source?.project_name || "")}
      ${field("software_version", "软件版本号", fromNode.software_version, "text", "required")}
      ${field("hardware_version", "硬件版本号", fromNode.hardware_version || "")}
      ${field("freeze_date", "冻结时间", fromNode.freeze_date || "", "date")}
      ${field("release_date", "发版时间", fromNode.release_date || "", "date")}
      <label class="field full"><span><input type="checkbox" name="is_tbd" ${fromNode.is_tbd ? "checked" : ""} /> 日期待定 TBD</span></label>
      ${field("planned_merge_content", "计划合入内容", "", "textarea")}
      <div class="modal-actions full">
        <button type="button" class="btn" data-close="1">取消</button>
        <button type="submit" class="btn primary">切出</button>
      </div>
    </form>
  `);
  document.getElementById("branchOutForm").onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(event.target);
    try {
      await api(`/api/nodes/${fromNode.id}/branch-out`, {
        method: "POST",
        body: JSON.stringify({
          baseline_name: data.baseline_name,
          branch_name: data.branch_name,
          project_name: splitProjects(data.project_name).join("、"),
          software_version: data.software_version,
          hardware_version: data.hardware_version,
          freeze_date: data.freeze_date || null,
          release_date: data.release_date || null,
          is_tbd: Boolean(data.is_tbd),
          planned_merge_content: data.planned_merge_content || "",
        }),
      });
      closeModal();
      await loadAll();
    } catch (err) {
      alert(err.message);
    }
  };
}

function openLinkModal(fromNode, kind) {
  const options = state.nodes
    .filter((n) => n.id !== fromNode.id)
    .map((n) => {
      const b = baselineById(n.baseline_id);
      return `<option value="${n.id}">${escapeHtml(b?.name || "")} · ${escapeHtml(n.software_version)} · ${n.release_date || "TBD"}</option>`;
    })
    .join("");
  const title = kind === "branch_out" ? "切出分支" : "汇入分支";
  const hint = kind === "branch_out" ? "切出后使用红色连线标注。" : "汇入后使用绿色连线标注。";
  openModal(`
    <h2>${title}</h2>
    <p class="hint">${hint} 源节点：${escapeHtml(fromNode.software_version)}</p>
    <form id="linkForm" class="form-grid">
      <label class="field full">目标节点
        <select name="to_node_id">${options}</select>
      </label>
      ${field("label", "标注", title)}
      <div class="modal-actions full">
        <button type="button" class="btn" data-close="1">取消</button>
        <button type="submit" class="btn primary">确认</button>
      </div>
    </form>
  `);
  document.getElementById("linkForm").onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(event.target);
    try {
      await api("/api/connections", {
        method: "POST",
        body: JSON.stringify({
          from_node_id: fromNode.id,
          to_node_id: Number(data.to_node_id),
          kind,
          label: data.label,
        }),
      });
      closeModal();
      await loadAll();
    } catch (err) {
      alert(err.message);
    }
  };
}

function pickImportFile(nodeId = null) {
  const input = document.getElementById("importFile");
  input.onchange = async () => {
    const file = input.files && input.files[0];
    input.value = "";
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    const query = nodeId ? `?node_id=${nodeId}` : "";
    try {
      const resp = await fetch(`/api/changes/import${query}`, { method: "POST", body: form });
      const result = await resp.json();
      if (!resp.ok) throw new Error(result.detail || "导入失败");
      const extra = result.errors && result.errors.length ? `\n${result.errors.join("\n")}` : "";
      alert(`导入完成：新增 ${result.created} 条，跳过 ${result.skipped} 条${extra}`);
      await loadAll();
      if (nodeId) await openNodeDetail(nodeId);
    } catch (err) {
      alert(err.message);
    }
  };
  input.click();
}

function nameMapRows(mapping) {
  const entries = Object.entries(mapping || {});
  if (!entries.length) {
    return `<div class="name-map-row">
      <input data-map-en placeholder="英文名，例如 Zhang San" />
      <input data-map-zh placeholder="中文名，例如 张三" />
      <button type="button" class="btn" data-map-del="1">删除</button>
    </div>`;
  }
  return entries
    .map(
      ([english, chinese]) => `<div class="name-map-row">
        <input data-map-en value="${escapeHtml(english)}" placeholder="英文名" />
        <input data-map-zh value="${escapeHtml(chinese)}" placeholder="中文名" />
        <button type="button" class="btn" data-map-del="1">删除</button>
      </div>`
    )
    .join("");
}

function collectNameMap() {
  const mapping = {};
  document.querySelectorAll("#nameMapList .name-map-row").forEach((row) => {
    const english = (row.querySelector("[data-map-en]")?.value || "").trim();
    const chinese = (row.querySelector("[data-map-zh]")?.value || "").trim();
    if (english && chinese) mapping[english] = chinese;
  });
  return mapping;
}

function bindNameMapEditor() {
  const list = document.getElementById("nameMapList");
  document.getElementById("addNameMapBtn").onclick = () => {
    list.insertAdjacentHTML(
      "beforeend",
      `<div class="name-map-row">
        <input data-map-en placeholder="英文名，例如 Zhang San" />
        <input data-map-zh placeholder="中文名，例如 张三" />
        <button type="button" class="btn" data-map-del="1">删除</button>
      </div>`
    );
    bindNameMapDeletes();
  };
  bindNameMapDeletes();
}

function bindNameMapDeletes() {
  document.querySelectorAll("[data-map-del]").forEach((btn) => {
    btn.onclick = () => {
      const row = btn.closest(".name-map-row");
      if (row) row.remove();
    };
  });
}

function openSettings() {
  const s = state.settings || {};
  openModal(`
    <h2>系统设置</h2>
    <p class="hint">GitLab 用于同步 MR 状态；Jira 用于按问题单号查询问题标题和状态。英文名映射会在显示时转成中文名。</p>
    <form id="settingsForm" class="form-grid">
      ${field("gitlab_url", "GitLab 地址", s.gitlab_url || "", "url", 'placeholder="https://gitlab.example.com"')}
      ${field("gitlab_token", "Personal Access Token", "", "password", 'placeholder="留空则保持原 Token"')}
      ${field("poll_interval_seconds", "同步周期（秒）", s.poll_interval_seconds || 120, "number", 'min="30"')}
      <div class="full hint">当前 Token：${s.gitlab_token_set ? escapeHtml(s.gitlab_token_masked) : "未设置"}</div>
      ${field("jira_url", "Jira 地址", s.jira_url || "", "url", 'placeholder="https://jira.example.com"')}
      ${field("jira_username", "Jira 用户名", s.jira_username || "")}
      ${field("jira_password", "Jira 密码", "", "password", 'placeholder="留空则保持原密码"')}
      <div class="full hint">当前 Jira 密码：${s.jira_password_set ? escapeHtml(s.jira_password_masked) : "未设置"}</div>
      <div class="full name-map-box">
        <h3>英文名 / 中文名映射</h3>
        <p class="hint">MR 提交人如果是英文名，显示时会按这里的配置改成中文名。</p>
        <div id="nameMapList">${nameMapRows(s.name_map)}</div>
        <button type="button" class="btn" id="addNameMapBtn">增加映射</button>
      </div>
      <div class="modal-actions full">
        <button type="button" class="btn" id="testGitlabBtn">测试 GitLab</button>
        <button type="button" class="btn" id="testJiraBtn">测试 Jira</button>
        <button type="button" class="btn" data-close="1">取消</button>
        <button type="submit" class="btn primary">保存</button>
      </div>
    </form>
  `);
  bindNameMapEditor();
  document.getElementById("settingsForm").onsubmit = async (event) => {
    event.preventDefault();
    const data = readForm(event.target);
    await api("/api/settings", {
      method: "PUT",
      body: JSON.stringify({
        gitlab_url: data.gitlab_url,
        gitlab_token: data.gitlab_token || null,
        poll_interval_seconds: Number(data.poll_interval_seconds || 120),
        jira_url: data.jira_url,
        jira_username: data.jira_username,
        jira_password: data.jira_password || null,
        name_map: collectNameMap(),
      }),
    });
    closeModal();
    await loadAll();
  };
  document.getElementById("testGitlabBtn").onclick = async () => {
    try {
      const result = await api("/api/settings/test-gitlab", { method: "POST" });
      alert(result.message);
    } catch (err) {
      alert(err.message);
    }
  };
  document.getElementById("testJiraBtn").onclick = async () => {
    try {
      const result = await api("/api/settings/test-jira", { method: "POST" });
      alert(result.message);
    } catch (err) {
      alert(err.message);
    }
  };
}

function bindEvents() {
  document.getElementById("btnPrev").onclick = () => {
    state.viewStart = addDays(state.viewStart, -7);
    render();
    updateStatus();
  };
  document.getElementById("btnNext").onclick = () => {
    state.viewStart = addDays(state.viewStart, 7);
    render();
    updateStatus();
  };
  document.getElementById("btnToday").onclick = () => {
    state.viewStart = defaultViewStart();
    render();
    updateStatus();
    const monday = startOfISOWeek(new Date());
    const x = daysBetween(state.viewStart, monday) * state.dayWidth;
    els.canvasWrap.scrollLeft = Math.max(0, x - 40);
  };
  document.getElementById("zoomRange").oninput = (event) => {
    state.dayWidth = Number(event.target.value);
    render();
  };
  document.getElementById("btnAddBaseline").onclick = () => openBaselineModal();
  document.getElementById("btnExport").onclick = () => {
    window.location.href = "/api/changes/export";
  };
  document.getElementById("btnImport").onclick = () => pickImportFile();
  document.getElementById("btnSettings").onclick = () => openSettings();
  document.getElementById("btnSync").onclick = async () => {
    try {
      const result = await api("/api/mrs/sync", { method: "POST" });
      alert(result.message);
      await loadAll();
    } catch (err) {
      alert(err.message);
    }
  };

  els.canvasWrap.addEventListener("scroll", () => {
    const track = els.weekHead.querySelector(".week-track");
    if (track) track.style.transform = `translateX(${-els.canvasWrap.scrollLeft}px)`;
    els.labelCol.scrollTop = els.canvasWrap.scrollTop;
  });
  els.labelCol.addEventListener("scroll", () => {
    els.canvasWrap.scrollTop = els.labelCol.scrollTop;
  });

  els.labelCol.addEventListener("contextmenu", (event) => {
    const row = event.target.closest(".label-row");
    if (!row) return;
    event.preventDefault();
    showMenu(event, baselineMenuItems(Number(row.dataset.baselineId)));
  });
  els.labelCol.addEventListener("mousemove", (event) => {
    const row = event.target.closest(".label-row");
    if (!row) return hideTooltip();
    const baseline = baselineById(Number(row.dataset.baselineId));
    showTooltip(
      `基线：${escapeHtml(baseline.name)}<br>关联项目：${escapeHtml(formatProjects(baseline.project_name))}<br>branch:${escapeHtml(baseline.branch_name || "未填写")}<br>右键可重命名、关联项目、新增版本节点或删除`,
      event
    );
  });
  els.labelCol.addEventListener("mouseleave", hideTooltip);

  els.gridLayer.addEventListener("mousemove", (event) => {
    const dot = event.target.closest(".start-dot");
    if (!dot) return;
    const baseline = baselineById(Number(dot.dataset.baselineId));
    showTooltip(`起始点<br>基线：${escapeHtml(baseline.name)}<br>关联项目：${escapeHtml(formatProjects(baseline.project_name))}<br>branch:${escapeHtml(baseline.branch_name || "未填写")}`, event);
  });
  els.gridLayer.addEventListener("mouseleave", hideTooltip);
  els.gridLayer.addEventListener("dblclick", (event) => {
    const row = event.target.closest(".row-line");
    if (!row) return;
    const rect = els.canvasWrap.getBoundingClientRect();
    const x = event.clientX - rect.left + els.canvasWrap.scrollLeft;
    const dayOffset = Math.max(0, Math.floor(x / state.dayWidth));
    const date = toISODate(addDays(state.viewStart, dayOffset));
    openNodeModal(Number(row.dataset.baselineId), null, date);
  });
  els.gridLayer.addEventListener("contextmenu", (event) => {
    const row = event.target.closest(".row-line") || event.target.closest(".start-dot");
    if (!row) return;
    event.preventDefault();
    const baselineId = Number(row.dataset.baselineId);
    showMenu(event, baselineMenuItems(baselineId));
  });

  els.nodeLayer.addEventListener("mousemove", (event) => {
    const nodeEl = event.target.closest(".node");
    if (!nodeEl) return;
    const node = nodeById(Number(nodeEl.dataset.nodeId));
    showTooltip(
      `软件版本：${escapeHtml(node.software_version)}<br>硬件版本：${escapeHtml(node.hardware_version || "未填")}<br>冻结时间：${node.freeze_date || "未填"}<br>发版时间：${node.release_date || "TBD"}`,
      event
    );
  });
  els.nodeLayer.addEventListener("mouseleave", hideTooltip);
  els.nodeLayer.addEventListener("click", (event) => {
    const nodeEl = event.target.closest(".node");
    if (!nodeEl) return;
    state.selectedNodeId = Number(nodeEl.dataset.nodeId);
    els.nodeLayer.querySelectorAll(".node.selected").forEach((el) => el.classList.remove("selected"));
    nodeEl.classList.add("selected");
  });
  els.nodeLayer.addEventListener("dblclick", (event) => {
    const nodeEl = event.target.closest(".node");
    if (!nodeEl) return;
    openNodeDetail(Number(nodeEl.dataset.nodeId));
  });
  els.nodeLayer.addEventListener("contextmenu", (event) => {
    const nodeEl = event.target.closest(".node");
    if (!nodeEl) return;
    event.preventDefault();
    const node = nodeById(Number(nodeEl.dataset.nodeId));
    showMenu(event, [
      { act: "detail", label: "查看合入 / MR", run: () => openNodeDetail(node.id) },
      { act: "edit", label: "编辑节点", run: () => openNodeModal(node.baseline_id, node) },
      { act: "add", label: "在此基线添加节点", run: () => openNodeModal(node.baseline_id) },
      { act: "branch", label: "切出分支（红线）", run: () => openBranchOutModal(node) },
      { act: "merge", label: "汇入分支（绿线）", run: () => openLinkModal(node, "merge_in") },
      {
        act: "delete",
        label: "删除节点",
        danger: true,
        run: async () => {
          if (!confirm(`删除节点 ${node.software_version}？`)) return;
          await api(`/api/nodes/${node.id}`, { method: "DELETE" });
          await loadAll();
        },
      },
    ]);
  });

  els.linkLayer.addEventListener("click", async (event) => {
    const path = event.target.closest("path[data-conn-id]");
    if (!path) return;
    if (!confirm("删除这条分支连线？")) return;
    await api(`/api/connections/${path.dataset.connId}`, { method: "DELETE" });
    await loadAll();
  });

  document.addEventListener("click", (event) => {
    if (!event.target.closest("#contextMenu")) hideMenu();
    if (event.target.dataset.close) closeModal();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      hideMenu();
      closeModal();
    }
  });
}

bindEvents();
loadAll().catch((err) => {
  alert(`加载失败：${err.message}`);
});
