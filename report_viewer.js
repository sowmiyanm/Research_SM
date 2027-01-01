"use strict";

const PAGE_SIZE = 100;
let requestId = 0;
const state = {
  version: null,
  sections: [], activeSection: null, metricHelp: {}, actions: {},
  sheets: [],
  currentSheet: null,
  rows: [],
  columnFormats: [],
  headerRow: 1,
  headerCandidates: [],
  filteredRows: [],
  page: 0,
  sortColumn: null,
  sortDirection: 1,
};

const elements = {
  reportMeta: document.getElementById("report-meta"),
  tabs: document.getElementById("sheet-tabs"),
  status: document.getElementById("status"),
  tableScroll: document.getElementById("table-scroll"),
  table: document.getElementById("data-table"),
  search: document.getElementById("search-input"),
  filterColumn: document.getElementById("filter-column"),
  filterValue: document.getElementById("filter-value"),
  headerRow: document.getElementById("header-row"),
  rowCount: document.getElementById("row-count"),
  pagination: document.getElementById("pagination"),
  previous: document.getElementById("previous-page"),
  next: document.getElementById("next-page"),
  pageLabel: document.getElementById("page-label"),
  reload: document.getElementById("reload-button"),
  clear: document.getElementById("clear-button"),
};

function safeFilingUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password && !url.port &&
      ["www.nseindia.com", "www.nseindia.in", "nseindia.com", "nseindia.in", "nsearchives.nseindia.com", "nsearchives.nseindia.in", "archives.nseindia.com", "www.bseindia.com", "bseindia.com"].includes(url.hostname);
  } catch { return false; }
}

function excelColumnName(index) {
  let number = index + 1;
  let name = "";
  while (number > 0) {
    const remainder = (number - 1) % 26;
    name = String.fromCharCode(65 + remainder) + name;
    number = Math.floor((number - 1) / 26);
  }
  return name;
}

function columnLabels() {
  const header = state.rows.find((row) => row.excelRow === state.headerRow);
  const used = new Map();
  const length = state.activeSection && !state.activeSection.header ? 1 : state.activeSection && header ? header.values.reduce((n,v,i)=>v != null && v !== "" ? i+1 : n, 0) : state.columnFormats.length;
  return state.columnFormats.slice(0,length).map((_format, index) => {
    const value = header ? header.values[index] : null;
    const base = value === null || value === undefined || String(value).trim() === ""
      ? excelColumnName(index)
      : String(value).trim();
    const count = (used.get(base) || 0) + 1;
    used.set(base, count);
    return count > 1 ? `${base} (${excelColumnName(index)})` : base;
  });
}

function formatNumber(value, format) {
  if (typeof value !== "number" || !Number.isFinite(value)) return String(value ?? "");
  const pattern = String(format || "General").split(";")[0];
  if (pattern === "General") return String(value);
  const decimalPattern = pattern.match(/\.([0#]+)/);
  const decimals = decimalPattern ? decimalPattern[1].length : 0;
  const options = { minimumFractionDigits: decimals, maximumFractionDigits: decimals };
  if (pattern.includes("%")) {
    const scaled = value * 100;
    const rendered = Math.abs(scaled).toLocaleString("en-IN", options);
    const sign = scaled < 0 ? "-" : (pattern.trim().startsWith("+") && scaled > 0 ? "+" : "");
    return `${sign}${rendered}%`;
  }
  const rendered = Math.abs(value).toLocaleString("en-IN", options);
  const sign = value < 0 ? "-" : (pattern.trim().startsWith("+") && value > 0 ? "+" : "");
  const currency = pattern.includes("₹") ? "₹" : pattern.includes("$") ? "$" : "";
  return `${sign}${currency}${rendered}`;
}

function displayValue(value, format) {
  if (value === null || value === undefined) return "";
  if (typeof value === "number") return formatNumber(value, format);
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}T/.test(value)) {
    const date = new Date(value);
    if (!Number.isNaN(date.getTime())) {
      return new Intl.DateTimeFormat(undefined, {
        dateStyle: "medium",
        ...(value.includes("T") && !value.endsWith("T00:00:00")
          ? { timeStyle: "short" }
          : {}),
      }).format(date);
    }
  }
  return String(value);
}

function showStatus(message, isError = false) {
  elements.status.hidden = false;
  elements.status.textContent = message;
  elements.status.classList.toggle("error", isError);
  elements.tableScroll.hidden = true;
  elements.pagination.hidden = true;
  elements.rowCount.textContent = "";
}

async function requestJson(url) {
  const response = await fetch(url, { cache: "no-store" });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `Request failed (${response.status}).`);
  return payload;
}

function renderTabs() {
  elements.tabs.replaceChildren();
  for (const sheet of state.sheets) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "sheet-tab";
    button.textContent = sheet.name;
    button.classList.toggle("active", sheet.name === state.currentSheet);
    button.setAttribute("aria-current", sheet.name === state.currentSheet ? "page" : "false");
    button.addEventListener("click", () => loadSheet(sheet.name));
    elements.tabs.append(button);
  }
}

async function loadSheet(name, canReload = true) {
  const id = ++requestId;
  const planOnly = document.getElementById("plan-only");
  planOnly.checked = false;
  document.getElementById("plan-control").hidden = true;
  state.currentSheet = name;
  state.activeSection = null;
  state.sections = [];
  document.getElementById("section-control").hidden = true;
  document.getElementById("section-notes").textContent = "";
  document.getElementById("sheet-help").textContent = "";
  state.page = 0;
  state.sortColumn = null;
  state.sortDirection = 1;
  elements.search.value = "";
  elements.filterValue.value = "";
  elements.filterColumn.value = "";
  renderTabs();
  showStatus(`Loading ${name}…`);
  try {
    const payload = await requestJson(`/api/sheet?name=${encodeURIComponent(name)}`);
    if (id !== requestId) return;
    if (payload.version !== state.version) {
      if (canReload) return loadReport(name, false);
      throw new Error("The report changed again. Please reload.");
    }
    state.rows = payload.data;
    state.columnFormats = payload.columnFormats;
    state.headerRow = payload.headerRow;
    state.headerCandidates = payload.headerCandidates;
    state.metricHelp = payload.metricHelp || {};
    state.actions = payload.actions || {};
    state.sections = payload.sections || [];
    document.getElementById("sheet-title").textContent = name;
    document.getElementById("sheet-help").textContent = payload.help || "";
    fillDictionary("signal-dictionary", state.actions);
    const sectionSelect = document.getElementById("section-select");
    sectionSelect.replaceChildren();
    for (const section of state.sections) {
      const option = document.createElement("option");
      option.value = String(section.start);
      option.textContent = section.title;
      sectionSelect.append(option);
    }
    if (state.sections.length) {
      const preferred = state.sections.find(s => s.title.startsWith("1. YOUR HOLDINGS")) || state.sections[0];
      sectionSelect.value = String(preferred.start);
      document.getElementById("section-control").hidden = false;
      selectSection(preferred);
    }
    document.getElementById("plan-control").hidden = name !== "Signal Research";
    renderHeaderOptions();
    renderFilterOptions();
    updateRows();
  } catch (error) {
    if (id === requestId) showStatus(error.message, true);
  }
}

function fillDictionary(id, entries) {
  const list = document.getElementById(id);
  list.replaceChildren();
  for (const [key, meaning] of Object.entries(entries)) {
    const term = document.createElement("dt"), definition = document.createElement("dd");
    term.textContent = key; definition.textContent = meaning;
    list.append(term, definition);
  }
}

function selectSection(section) {
  state.activeSection = section;
  state.headerRow = section.header || section.start;
  state.headerCandidates = [state.headerRow];
  state.page = 0; state.sortColumn = null;
  const notes = state.rows.filter(r => ((state.currentSheet === "Action Plan" ? r.excelRow <= 5 : r.excelRow < state.sections[0].header) || (r.excelRow >= section.start && r.excelRow <= section.end))
    && r.values.filter(v => v != null && v !== "").length === 1);
  document.getElementById("section-notes").textContent = notes.map(r => r.values.find(v=>v != null && v !== "")).join(" • ");
}

document.getElementById("section-select").addEventListener("change", () => {
  const section = state.sections.find(s => s.start === Number(document.getElementById("section-select").value));
  if (!section) return;
  selectSection(section);
  elements.filterColumn.value = ""; elements.search.value = ""; elements.filterValue.value = "";
  renderHeaderOptions(); renderFilterOptions(); updateRows();
});

function renderHeaderOptions() {
  elements.headerRow.disabled = !!state.activeSection;
  elements.headerRow.replaceChildren();
  for (const rowNumber of state.headerCandidates) {
    const option = document.createElement("option");
    option.value = String(rowNumber);
    option.textContent = `Row ${rowNumber}`;
    elements.headerRow.append(option);
  }
  elements.headerRow.value = String(state.headerRow);
}

function renderFilterOptions() {
  const selected = elements.filterColumn.value;
  elements.filterColumn.replaceChildren();
  const none = document.createElement("option");
  none.value = "";
  none.textContent = "No column filter";
  elements.filterColumn.append(none);
  columnLabels().forEach((label, index) => {
    const option = document.createElement("option");
    option.value = String(index);
    option.textContent = label;
    elements.filterColumn.append(option);
  });
  if ([...elements.filterColumn.options].some((option) => option.value === selected)) {
    elements.filterColumn.value = selected;
  }
}

function updateRows() {
  const query = elements.search.value.trim().toLocaleLowerCase();
  const filterIndex = elements.filterColumn.value === "" ? -1 : Number(elements.filterColumn.value);
  const filterValue = elements.filterValue.value.trim().toLocaleLowerCase();
  const research = state.currentSheet === "Signal Research";
  const planIndex = research && document.getElementById("plan-only").checked
    ? state.rows.find(r => r.excelRow === 4)?.values.indexOf("Action Plan") : -1;
  let rows = state.rows.filter((row) => {
    if (state.activeSection) {
      const s = state.activeSection;
      if (!s.header || row.excelRow <= s.header || row.excelRow > s.end ||
          row.values.filter(v=>v != null && v !== "").length < 2) return false;
    }
    if (planIndex >= 0 && !["Listed", "In plan"].includes(row.values[planIndex])) return false;
    if (query && !row.values.some((value) => String(value ?? "").toLocaleLowerCase().includes(query))) {
      return false;
    }
    if (filterIndex >= 0 && filterValue
        && !String(row.values[filterIndex] ?? "").toLocaleLowerCase().includes(filterValue)) {
      return false;
    }
    return true;
  });

  if (state.sortColumn !== null) {
    const index = state.sortColumn;
    const direction = state.sortDirection;
    rows = rows.slice().sort((left, right) => {
      const a = left.values[index];
      const b = right.values[index];
      if (a === b) return left.excelRow - right.excelRow;
      if (a === null || a === undefined || a === "") return 1;
      if (b === null || b === undefined || b === "") return -1;
      if (typeof a === "number" && typeof b === "number") return (a - b) * direction;
      return String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" }) * direction;
    });
  }

  state.filteredRows = rows;
  const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  state.page = Math.min(state.page, pageCount - 1);
  renderTable();
}

function renderTable() {
  const labels = columnLabels();
  const start = state.page * PAGE_SIZE;
  const visibleRows = state.filteredRows.slice(start, start + PAGE_SIZE);
  const thead = document.createElement("thead");
  const header = document.createElement("tr");
  const rowLabel = document.createElement("th");
  rowLabel.textContent = "Excel row";
  header.append(rowLabel);

  labels.forEach((label, index) => {
    const th = document.createElement("th");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "sort-button";
    button.textContent = label || excelColumnName(index);
    const marker = state.sortColumn === index ? (state.sortDirection === 1 ? " ↑" : " ↓") : " ↕";
    button.append(document.createTextNode(marker));
    const explanation = state.metricHelp[String(state.headerRow)]?.[String(index)];
    button.title = explanation ? `${explanation} Click to sort.` : `Sort by ${label}`;
    button.addEventListener("click", () => {
      if (state.sortColumn === index) state.sortDirection *= -1;
      else {
        state.sortColumn = index;
        state.sortDirection = 1;
      }
      updateRows();
    });
    th.append(button);
    header.append(th);
  });
  thead.append(header);

  const tbody = document.createElement("tbody");
  for (const row of visibleRows) {
    const tr = document.createElement("tr");
    if (row.excelRow === state.headerRow) tr.className = "excel-header-row";
    const rowNumber = document.createElement("td");
    rowNumber.textContent = String(row.excelRow);
    tr.append(rowNumber);
    row.values.slice(0, labels.length).forEach((value, index) => {
      const td = document.createElement("td");
      td.textContent = displayValue(value, row.formats?.[index] ?? "General");
      if (state.currentSheet === "Intelligence") {
        if (["Research question", "Management answer / summary", "Evidence quote", "Model / detail"].includes(labels[index])) {
          td.classList.add("intelligence-text");
        }
        if (labels[index] === "Source URL" && safeFilingUrl(value)) {
          const link = document.createElement("a");
          link.href = value; link.target = "_blank"; link.rel = "noopener noreferrer";
          link.textContent = "Open source PDF";
          td.replaceChildren(link);
        }
      }
      if (typeof value === "number") td.classList.add("numeric");
      if (value !== null && value !== undefined) {
        const token = String(value).replace(/^★\s*/, "").split(" — ")[0];
        const isSignal = /action|trigger|status|do this|if wk closed|signal|growth|delivery|sector lead/i.test(labels[index]);
        td.title = isSignal && state.actions[token] ? `${token}: ${/if wk closed/i.test(labels[index]) ? "Provisional preview, not confirmed. " : ""}${state.actions[token]}` : String(value);
        if (isSignal && state.actions[token]) {
          td.classList.add("explained");
          if (["BUY", "ADD", "HOLD", "Pass"].includes(token)) td.classList.add("signal-positive");
          if (["WARN", "TIGHTEN", "HOLD-WATCH", "HOLD-WEAK", "BUY-EXT", "CHECK-DATE"].includes(token)) td.classList.add("signal-review");
          if (["SELL", "NO-BUY", "AVOID", "Fail"].includes(token)) td.classList.add("signal-block");
          if (["STALE", "Unknown", "NO DATA"].includes(token)) td.classList.add("signal-unknown");
        }
      }
      tr.append(td);
    });
    tbody.append(tr);
  }
  elements.table.replaceChildren(thead, tbody);
  const explanations = {};
  labels.forEach((label, i) => {
    const help = state.metricHelp[String(state.headerRow)]?.[String(i)];
    if (help) explanations[label] = help;
  });
  fillDictionary("metric-dictionary", explanations);
  elements.status.hidden = true;
  elements.tableScroll.hidden = false;

  const pageCount = Math.max(1, Math.ceil(state.filteredRows.length / PAGE_SIZE));
  elements.pagination.hidden = false;
  elements.previous.disabled = state.page === 0;
  elements.next.disabled = state.page + 1 >= pageCount;
  elements.pageLabel.textContent = `Page ${state.page + 1} of ${pageCount}`;
  const scope = state.activeSection ? state.rows.filter(r => state.activeSection.header &&
    r.excelRow > state.activeSection.header && r.excelRow <= state.activeSection.end &&
    r.values.filter(v=>v != null && v !== "").length >= 2).length : state.rows.length;
  elements.rowCount.textContent = `${state.filteredRows.length.toLocaleString()} of ${scope.toLocaleString()} rows`;
  if (!state.filteredRows.length) {
    elements.status.hidden = false;
    elements.status.textContent = "No matching data rows. Check the section notes or clear filters.";
  }
}

async function loadReport(preferred = null, canReload = true) {
  const id = ++requestId;
  showStatus("Loading the latest generated report…");
  elements.tabs.replaceChildren();
  try {
    const payload = await requestJson("/api/sheets");
    if (id !== requestId) return;
    state.version = payload.version;
    state.sheets = payload.sheets;
    elements.reportMeta.textContent = `${payload.report} · file saved ${payload.modified} (not a live quote)`;
    const f = payload.freshness || {};
    document.getElementById("freshness").textContent = f["Latest stock close"]
      ? `Latest stock close: ${f["Latest stock close"]} · Benchmark: ${f["Benchmark close"]} · Kite export: ${f["Kite fundamentals export"]} · See Data Status for coverage; compare with expected trading session.`
      : "Source dates unavailable in this older workbook. Regenerate the report and check original data dates.";
    if (!state.sheets.length) {
      showStatus("The latest report contains no worksheets.", true);
      return;
    }
    const sheet = state.sheets.find((item) => item.name === preferred) ?? state.sheets[0];
    await loadSheet(sheet.name, canReload);
  } catch (error) {
    if (id !== requestId) return;
    elements.reportMeta.textContent = "Report unavailable";
    showStatus(error.message, true);
  }
}

document.getElementById("plan-only").addEventListener("change", () => {
  state.page = 0;
  updateRows();
});
elements.search.addEventListener("input", () => {
  state.page = 0;
  updateRows();
});
elements.filterValue.addEventListener("input", () => {
  state.page = 0;
  updateRows();
});
elements.filterColumn.addEventListener("change", () => {
  state.page = 0;
  updateRows();
});
elements.headerRow.addEventListener("change", () => {
  state.headerRow = Number(elements.headerRow.value);
  renderFilterOptions();
  updateRows();
});
elements.previous.addEventListener("click", () => {
  state.page = Math.max(0, state.page - 1);
  renderTable();
});
elements.next.addEventListener("click", () => {
  state.page += 1;
  renderTable();
});
elements.reload.addEventListener("click", () => loadReport(state.currentSheet));
elements.clear.addEventListener("click", () => {
  document.getElementById("plan-only").checked = false;
  elements.search.value = "";
  elements.filterValue.value = "";
  elements.filterColumn.value = "";
  state.sortColumn = null;
  state.sortDirection = 1;
  state.page = 0;
  updateRows();
});

loadReport();
