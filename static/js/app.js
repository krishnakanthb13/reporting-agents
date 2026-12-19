// ==========================================================================
// ReportAgent frontend controller
// ==========================================================================
'use strict';

// --------------------------------------------------------------------------
// THEMES: 2 Dark & 2 Light
// --------------------------------------------------------------------------
const THEMES = [
    { id: 'theme-obsidian', name: 'Dark Obsidian', dotColor: '#3b82f6', isDark: true },
    { id: 'theme-midnight', name: 'Midnight Cyber', dotColor: '#06b6d4', isDark: true },
    { id: 'theme-clean-light', name: 'Clean Light', dotColor: '#2563eb', isDark: false },
    { id: 'theme-warm-paper', name: 'Warm Paper', dotColor: '#d97706', isDark: false }
];

let currentThemeIndex = 0;

function initTheme() {
    let savedTheme = null;
    try {
        savedTheme = localStorage.getItem('reportagent_theme');
    } catch (err) {
        savedTheme = null;
    }
    const foundIdx = THEMES.findIndex(t => t.id === savedTheme);
    if (foundIdx !== -1) currentThemeIndex = foundIdx;
    applyTheme(THEMES[currentThemeIndex]);
}

function cycleTheme() {
    currentThemeIndex = (currentThemeIndex + 1) % THEMES.length;
    const newTheme = THEMES[currentThemeIndex];
    applyTheme(newTheme);
    try {
        localStorage.setItem('reportagent_theme', newTheme.id);
    } catch (err) {
        // localStorage may be unavailable in private contexts
    }
    showToast(`Theme switched to: ${newTheme.name}`);
}

function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme.id);
    const label = document.getElementById('themeLabel');
    if (label) label.textContent = theme.name;
    const dot = document.getElementById('themeDot');
    if (dot) dot.style.background = theme.dotColor;
    updateChartTheme(theme.isDark);
}

function updateChartTheme(isDark) {
    const tickColor = isDark ? '#94a3b8' : '#475569';
    const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
    const legendColor = isDark ? '#cbd5e1' : '#1e293b';

    [currentChartInstance, dashCategoryChart, dashSegmentChart].forEach(chart => {
        if (chart && chart.options) {
            if (chart.options.scales && chart.options.scales.x) {
                if (chart.options.scales.x.ticks) chart.options.scales.x.ticks.color = tickColor;
                if (chart.options.scales.x.grid) chart.options.scales.x.grid.color = gridColor;
            }
            if (chart.options.scales && chart.options.scales.y) {
                if (chart.options.scales.y.ticks) chart.options.scales.y.ticks.color = tickColor;
                if (chart.options.scales.y.grid) chart.options.scales.y.grid.color = gridColor;
            }
            if (chart.options.plugins && chart.options.plugins.legend && chart.options.plugins.legend.labels) {
                chart.options.plugins.legend.labels.color = legendColor;
            }
            chart.update();
        }
    });
}

// --------------------------------------------------------------------------
// STATE & GENERAL HELPERS
// --------------------------------------------------------------------------
let currentChartInstance = null;
let dashCategoryChart = null;
let dashSegmentChart = null;
let lastQueryResultData = null;
let activeVizData = null;
let currentTableData = { table: 'customers', columns: [], rows: [], column_metadata: [], table_counts: {}, foreign_keys: [] };
let currentDisplayedRows = [];
let currentFilterActive = false;
let activeDatasetTable = 'customers';
let currentAbortController = null;
let activeQuerySeq = 0;
let clearHideTimer = null;
let lastFormattedSql = '';
let currentLiveTrace = null;
let activeModalTraceData = null;
let activeObservabilityViewMode = 'tabs';
let activeObservabilityStageIndex = 0;
let currentHistoryRecords = [];
let modalReturnFocus = null;

const PALETTE = ['#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6', '#0ea5e9', '#ec4899', '#22c55e'];

function escapeHtml(value) {
    return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, ch => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    }[ch]));
}

function escapeAttr(value) {
    return escapeHtml(value);
}

function safeNumber(value, fallback = 0) {
    const num = Number(value);
    return Number.isFinite(num) ? num : fallback;
}

function copyTextToClipboard(text, onSuccess) {
    if (!navigator.clipboard || typeof navigator.clipboard.writeText !== 'function') {
        showToast('Clipboard is not available in this browser context', 'error');
        return;
    }
    navigator.clipboard.writeText(String(text)).then(() => {
        if (typeof onSuccess === 'function') onSuccess();
    }).catch(() => {
        showToast('Failed to copy to clipboard', 'error');
    });
}

// Toast notification system (DOM-based to avoid HTML injection)
function showToast(message, type = 'info') {
    const container = document.getElementById('toastContainer');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = 'toast';
    const iconColor = type === 'success' ? 'var(--emerald)'
        : type === 'error' ? 'var(--rose)'
        : type === 'warning' ? 'var(--amber)'
        : 'var(--accent)';
    toast.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="${iconColor}" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>`;
    const span = document.createElement('span');
    span.textContent = String(message);
    toast.appendChild(span);
    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateY(8px)';
        toast.style.transition = 'all 0.25s ease';
        setTimeout(() => toast.remove(), 250);
    }, 3000);
}

function switchTab(tabId) {
    const target = document.getElementById('tab-' + tabId);
    if (!target) return;

    document.querySelectorAll('.tab-btn').forEach(btn => {
        const isActive = btn.getAttribute('data-tab') === tabId;
        btn.classList.toggle('active', isActive);
        btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
    });
    document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
    target.classList.add('active');

    if (tabId === 'datasets') loadDataset(activeDatasetTable);
    if (tabId === 'schema') loadSchema();
    if (tabId === 'dashboard') loadDashboard();
    if (tabId === 'history') loadHistory();
    if (tabId === 'diagnostics') loadDiagnostics();
}

// --------------------------------------------------------------------------
// SQL FORMATTING / HIGHLIGHTING (pure functions — no shared state mutation)
// --------------------------------------------------------------------------
function formatSqlText(sql) {
    if (!sql || String(sql).trim() === '' || sql === '-- SQL') {
        return '-- SQL';
    }
    let formatted = String(sql).trim();
    if (!formatted.includes('\n')) {
        const clauses = [
            'SELECT', 'FROM', 'LEFT JOIN', 'RIGHT JOIN', 'INNER JOIN',
            'CROSS JOIN', 'JOIN', 'WHERE', 'GROUP BY', 'HAVING',
            'ORDER BY', 'LIMIT', 'OFFSET', 'UNION', 'WITH'
        ];
        clauses.forEach(cl => {
            const re = new RegExp(`\\b(${cl})\\b`, 'gi');
            formatted = formatted.replace(re, '\n$1');
        });
        const lines = formatted.split('\n').filter(l => l.trim().length > 0);
        formatted = lines.map((l, i) => {
            const tr = l.trim();
            const isClause = /^(SELECT|FROM|LEFT JOIN|RIGHT JOIN|INNER JOIN|CROSS JOIN|JOIN|WHERE|GROUP BY|HAVING|ORDER BY|LIMIT|OFFSET|UNION|WITH)\b/i.test(tr);
            return (i === 0 || isClause) ? tr : '  ' + tr;
        }).join('\n');
    }
    return formatted;
}

function highlightSql(sql) {
    if (!sql || String(sql).trim() === '' || sql === '-- SQL') {
        return '<span style="color:var(--text-muted);">-- SQL</span>';
    }
    const text = String(sql);
    const tokenRe = /(--[^\n]*|\/\*[\s\S]*?\*\/)|('(?:''|[^'])*'|"(?:[^"]|"")*")|\b(COUNT|SUM|AVG|MIN|MAX|ROUND|STRFTIME|DATETIME|REPLACE|COALESCE|IFNULL|DISTINCT)\b(?=\s*\()|\b(SELECT|FROM|LEFT JOIN|RIGHT JOIN|INNER JOIN|CROSS JOIN|JOIN|ON|WHERE|GROUP BY|HAVING|ORDER BY|LIMIT|OFFSET|UNION|WITH|AS|AND|OR|NOT|IN|LIKE|IS|NULL|DESC|ASC|BETWEEN|CASE|WHEN|THEN|ELSE|END|ALL)\b|(\b\d+(?:\.\d+)?\b)/gi;

    let out = '';
    let lastIndex = 0;
    let match;
    while ((match = tokenRe.exec(text)) !== null) {
        out += escapeHtml(text.slice(lastIndex, match.index));
        if (match[1]) out += `<span class="sql-cmt">${escapeHtml(match[1])}</span>`;
        else if (match[2]) out += `<span class="sql-str">${escapeHtml(match[2])}</span>`;
        else if (match[3]) out += `<span class="sql-fn">${escapeHtml(match[3])}</span>`;
        else if (match[4]) out += `<span class="sql-kw">${escapeHtml(match[4])}</span>`;
        else if (match[5]) out += `<span class="sql-num">${escapeHtml(match[5])}</span>`;
        lastIndex = tokenRe.lastIndex;
    }
    out += escapeHtml(text.slice(lastIndex));
    return out;
}

function formatAndHighlightSql(sql) {
    return highlightSql(formatSqlText(sql));
}

// --------------------------------------------------------------------------
// CLEAR / SUBMIT CONTROLS
// --------------------------------------------------------------------------
function updateClearButtonState() {
    const inputEl = document.getElementById('queryInput');
    const query = (inputEl ? inputEl.value : '').trim();
    const resultsArea = document.getElementById('queryResultArea');
    const hasResults = resultsArea ? resultsArea.style.display !== 'none' : false;
    const inlineBtn = document.getElementById('inlineClearBtn');
    const headerClearBtn = document.getElementById('btnHeaderClear');

    if (inlineBtn) {
        inlineBtn.style.display = query.length > 0 ? 'flex' : 'none';
    }

    const hasActiveContent = query.length > 0 || hasResults;
    if (headerClearBtn) {
        headerClearBtn.classList.toggle('has-data', hasActiveContent);
    }
}

function clearInputField() {
    const input = document.getElementById('queryInput');
    if (!input) return;
    input.value = '';
    updateClearButtonState();
    input.focus();
}

function clearQuery() {
    activeQuerySeq++;
    if (currentAbortController) {
        currentAbortController.abort();
        currentAbortController = null;
    }
    if (clearHideTimer) {
        clearTimeout(clearHideTimer);
        clearHideTimer = null;
    }

    const queryInput = document.getElementById('queryInput');
    if (queryInput) queryInput.value = '';

    const resultsArea = document.getElementById('queryResultArea');
    if (resultsArea && resultsArea.style.display !== 'none') {
        resultsArea.style.opacity = '0';
        resultsArea.style.transform = 'translateY(6px)';
        resultsArea.style.transition = 'opacity 0.2s ease, transform 0.2s ease';
        clearHideTimer = setTimeout(() => {
            resultsArea.style.display = 'none';
            resultsArea.style.opacity = '1';
            resultsArea.style.transform = 'translateY(0)';
            clearHideTimer = null;
        }, 200);
    }

    ['step1', 'step2', 'step3', 'step4'].forEach(id => {
        const pill = document.getElementById(id);
        if (pill) pill.className = 'stage-pill';
    });

    const spinner = document.getElementById('submitSpinner');
    if (spinner) spinner.style.display = 'none';

    if (currentChartInstance) {
        currentChartInstance.destroy();
        currentChartInstance = null;
    }
    activeVizData = null;
    const chartSwitcher = document.getElementById('chartTypeSwitcher');
    if (chartSwitcher) chartSwitcher.style.display = 'none';
    const chartSub = document.getElementById('chartCardSubtitle');
    if (chartSub) chartSub.textContent = 'Generated interactive representation';

    lastFormattedSql = '';
    const sqlOutput = document.getElementById('sqlOutput');
    if (sqlOutput) sqlOutput.innerHTML = '<span style="color:var(--text-muted);">-- SQL</span>';
    const head = document.getElementById('previewTableHead');
    if (head) head.innerHTML = '';
    const body = document.getElementById('previewTableBody');
    if (body) body.innerHTML = '';
    const rowPreview = document.getElementById('rowCountPreview');
    if (rowPreview) rowPreview.textContent = '0';
    const execBadge = document.getElementById('execTimeBadge');
    if (execBadge) execBadge.textContent = '0 ms';
    const retryBadge = document.getElementById('retryBadge');
    if (retryBadge) retryBadge.textContent = '0 Retries';
    lastQueryResultData = null;
    currentLiveTrace = null;
    const btnLiveTrace = document.getElementById('btnLiveTrace');
    if (btnLiveTrace) btnLiveTrace.style.display = 'none';

    updateClearButtonState();
    showToast('Workspace cleared. Ready for a new question.', 'info');
    if (queryInput) queryInput.focus();
}

function setQuery(text) {
    const input = document.getElementById('queryInput');
    if (!input) return;
    input.value = text;
    updateClearButtonState();
    submitQuery();
}

async function submitQuery() {
    const input = document.getElementById('queryInput');
    const query = input ? input.value.trim() : '';
    if (!query) {
        showToast('Please enter a question first.', 'error');
        return;
    }
    if (query.length > 2000) {
        showToast('Question exceeds the maximum length of 2000 characters.', 'error');
        return;
    }

    if (currentAbortController) currentAbortController.abort();
    const controller = new AbortController();
    currentAbortController = controller;
    const seq = ++activeQuerySeq;

    const pills = ['step1', 'step2', 'step3', 'step4'].map(id => document.getElementById(id)).filter(Boolean);
    pills.forEach(p => { p.className = 'stage-pill working'; });
    const spinner = document.getElementById('submitSpinner');
    if (spinner) spinner.style.display = 'inline-block';
    updateClearButtonState();

    try {
        const res = await fetch('/api/ask', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query: query }),
            signal: controller.signal
        });

        let data = null;
        try {
            data = await res.json();
        } catch (parseErr) {
            data = null;
        }
        if (seq !== activeQuerySeq) return;

        if (!res.ok) {
            const detail = data && data.detail
                ? (typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail))
                : `HTTP ${res.status}`;
            pills.forEach(p => { p.className = 'stage-pill'; });
            showToast(`Query error: ${detail}`, 'error');
            return;
        }
        if (!data) {
            pills.forEach(p => { p.className = 'stage-pill'; });
            showToast('Query error: empty response from server', 'error');
            return;
        }

        lastQueryResultData = data;
        renderQueryResult(data);
        if (data.success === false) {
            pills.forEach(p => { p.className = 'stage-pill'; });
            showToast(`Query failed: ${data.error || 'Unknown execution error'}`, 'error');
        } else {
            pills.forEach(p => { p.className = 'stage-pill completed'; });
            showToast('Agent pipeline completed successfully', 'success');
        }
        updateClearButtonState();
    } catch (err) {
        if (err.name === 'AbortError') return;
        if (seq !== activeQuerySeq) return;
        pills.forEach(p => { p.className = 'stage-pill'; });
        showToast('Query error: ' + err.message, 'error');
    } finally {
        if (seq === activeQuerySeq && spinner) {
            spinner.style.display = 'none';
        }
        if (currentAbortController === controller) {
            currentAbortController = null;
        }
    }
}

function appendBoldMarkdown(container, text) {
    const parts = String(text).split(/\*\*(.*?)\*\*/g);
    parts.forEach((part, idx) => {
        if (!part) return;
        if (idx % 2 === 1) {
            const strong = document.createElement('strong');
            strong.textContent = part;
            container.appendChild(strong);
        } else {
            container.appendChild(document.createTextNode(part));
        }
    });
}

function renderQueryResult(data) {
    const resultsArea = document.getElementById('queryResultArea');
    if (!resultsArea) return;
    if (clearHideTimer) {
        clearTimeout(clearHideTimer);
        clearHideTimer = null;
    }
    resultsArea.style.display = 'block';
    resultsArea.style.opacity = '1';
    resultsArea.style.transform = 'translateY(0)';

    const insights = (data.insights && typeof data.insights === 'object') ? data.insights : {};

    currentLiveTrace = data.observability_trace || null;
    const btnLiveTrace = document.getElementById('btnLiveTrace');
    if (btnLiveTrace) btnLiveTrace.style.display = currentLiveTrace ? 'inline-flex' : 'none';

    const headlineEl = document.getElementById('insightHeadline');
    if (headlineEl) headlineEl.textContent = insights.headline || 'Executive Summary';

    const ul = document.getElementById('insightList');
    if (ul) {
        ul.innerHTML = '';
        const takeaways = Array.isArray(insights.takeaways) ? insights.takeaways : [];
        takeaways.forEach(t => {
            const li = document.createElement('li');
            appendBoldMarkdown(li, String(t));
            ul.appendChild(li);
        });
    }

    const recEl = document.getElementById('insightRec');
    if (recEl) {
        recEl.innerHTML = '';
        const strong = document.createElement('strong');
        strong.textContent = 'Action Recommendation:';
        recEl.appendChild(strong);
        recEl.appendChild(document.createTextNode(' ' + String(insights.recommendation || 'No specific action required.')));
    }

    lastFormattedSql = formatSqlText(data.sql);
    const sqlOutput = document.getElementById('sqlOutput');
    if (sqlOutput) sqlOutput.innerHTML = highlightSql(lastFormattedSql);

    const execBadge = document.getElementById('execTimeBadge');
    if (execBadge) execBadge.textContent = `${safeNumber(data.execution_time_ms, 0)} ms`;
    const retryBadge = document.getElementById('retryBadge');
    if (retryBadge) retryBadge.textContent = `${safeNumber(data.retries, 0)} Retries`;
    const rowPreview = document.getElementById('rowCountPreview');
    if (rowPreview) {
        rowPreview.textContent = data.truncated ? `${safeNumber(data.row_count, 0)} (truncated)` : String(safeNumber(data.row_count, 0));
    }

    const columns = Array.isArray(data.columns) ? data.columns : [];
    const rows = Array.isArray(data.rows) ? data.rows : [];

    const thead = document.getElementById('previewTableHead');
    if (thead) {
        thead.innerHTML = '';
        columns.forEach(col => {
            const th = document.createElement('th');
            th.textContent = col;
            thead.appendChild(th);
        });
    }

    const tbody = document.getElementById('previewTableBody');
    if (tbody) {
        tbody.innerHTML = '';
        rows.slice(0, 15).forEach(r => {
            const tr = document.createElement('tr');
            columns.forEach(col => {
                const td = document.createElement('td');
                const val = r ? r[col] : null;
                td.textContent = val !== null && val !== undefined ? String(val) : '—';
                tr.appendChild(td);
            });
            tbody.appendChild(tr);
        });
    }

    renderChart(data.viz);
}

function renderChart(viz) {
    const canvas = document.getElementById('agentChart');
    if (!canvas) return;
    if (currentChartInstance) {
        currentChartInstance.destroy();
        currentChartInstance = null;
    }
    activeVizData = null;

    const switcher = document.getElementById('chartTypeSwitcher');
    const badge = document.getElementById('chartTypeBadge');

    if (!viz || !Array.isArray(viz.labels) || viz.labels.length === 0) {
        if (badge) badge.textContent = 'NO DATA';
        if (switcher) switcher.style.display = 'none';
        return;
    }

    if (typeof Chart === 'undefined') {
        if (badge) badge.textContent = 'CHART LIB UNAVAILABLE';
        if (switcher) switcher.style.display = 'none';
        showToast('Chart library failed to load; showing data table only.', 'error');
        return;
    }

    const cloned = JSON.parse(JSON.stringify(viz));
    cloned.originalHorizontal = viz.originalHorizontal !== undefined ? !!viz.originalHorizontal : !!viz.horizontal;
    const requestedType = String(cloned.chart_type || 'bar');
    const currentChartType = ['bar', 'line', 'doughnut'].includes(requestedType) ? requestedType : 'bar';
    cloned.chart_type = currentChartType;
    activeVizData = cloned;

    if (switcher) {
        switcher.style.display = 'inline-flex';
        ['bar', 'line', 'doughnut'].forEach(t => {
            const btn = document.getElementById(`btnChart${t.charAt(0).toUpperCase() + t.slice(1)}`);
            if (btn) btn.classList.toggle('active', currentChartType === t);
        });
    }

    if (badge) badge.textContent = currentChartType.toUpperCase();
    const titleEl = document.getElementById('chartCardTitle');
    if (titleEl) titleEl.textContent = cloned.title || 'Data Visualization';

    const sub = document.getElementById('chartCardSubtitle');
    if (sub) {
        if (cloned.x_axis_label && cloned.y_axis_label) {
            let subHtml = `<span style="color:var(--accent); font-weight:600;">X:</span> ${escapeHtml(cloned.x_axis_label)} &bull; <span style="color:var(--emerald); font-weight:600;">Y:</span> ${escapeHtml(cloned.y_axis_label)}`;
            if (cloned.truncated) {
                subHtml += ` &bull; <span style="color:var(--amber);">Showing first ${cloned.labels.length} of ${safeNumber(cloned.total_rows, cloned.labels.length)} rows</span>`;
            }
            sub.innerHTML = subHtml;
        } else {
            sub.textContent = 'Generated interactive representation';
        }
    }

    const isDark = THEMES[currentThemeIndex].isDark;
    const tickColor = isDark ? '#94a3b8' : '#475569';
    const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
    const legendColor = isDark ? '#cbd5e1' : '#1e293b';

    let datasets = JSON.parse(JSON.stringify(cloned.datasets || []));
    if (currentChartType === 'doughnut') {
        datasets = datasets.slice(0, 1).map(ds => ({
            ...ds,
            backgroundColor: cloned.labels.map((_, idx) => PALETTE[idx % PALETTE.length]),
            borderColor: isDark ? '#111827' : '#ffffff',
            borderWidth: 2
        }));
    } else if (currentChartType === 'line') {
        datasets = datasets.map(ds => ({
            ...ds,
            fill: false,
            tension: 0.3
        }));
    }

    const isHorizontal = !!cloned.originalHorizontal && currentChartType === 'bar';

    currentChartInstance = new Chart(canvas.getContext('2d'), {
        type: currentChartType,
        data: {
            labels: cloned.labels,
            datasets: datasets
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            indexAxis: isHorizontal ? 'y' : 'x',
            plugins: {
                legend: {
                    display: currentChartType === 'doughnut' || (datasets && datasets.length > 1),
                    labels: { color: legendColor, font: { family: 'Inter', size: 12 } }
                },
                tooltip: {
                    backgroundColor: isDark ? '#1e293b' : '#ffffff',
                    titleColor: isDark ? '#f8fafc' : '#0f172a',
                    bodyColor: isDark ? '#cbd5e1' : '#475569',
                    borderColor: isDark ? 'rgba(255,255,255,0.1)' : 'rgba(0,0,0,0.1)',
                    borderWidth: 1,
                    padding: 10
                }
            },
            scales: currentChartType !== 'doughnut' ? {
                x: {
                    title: {
                        display: true,
                        text: isHorizontal ? (cloned.y_axis_label || 'Value') : (cloned.x_axis_label || 'Category'),
                        color: tickColor,
                        font: { family: 'Inter', size: 11, weight: 600 }
                    },
                    ticks: { color: tickColor, font: { family: 'Inter', size: 11 } },
                    grid: { color: gridColor }
                },
                y: {
                    title: {
                        display: true,
                        text: isHorizontal ? (cloned.x_axis_label || 'Category') : (cloned.y_axis_label || 'Value'),
                        color: tickColor,
                        font: { family: 'Inter', size: 11, weight: 600 }
                    },
                    ticks: { color: tickColor, font: { family: 'Inter', size: 11 } },
                    grid: { color: gridColor }
                }
            } : {}
        }
    });
}

function switchActiveChartType(newType) {
    if (!activeVizData) return;
    if (!['bar', 'line', 'doughnut'].includes(newType)) return;
    activeVizData.chart_type = newType;
    renderChart(activeVizData);
    showToast(`Switched chart representation to ${newType.toUpperCase()}`, 'info');
}

function copySqlCode() {
    const sql = lastFormattedSql || (document.getElementById('sqlOutput') || {}).textContent || '';
    copyTextToClipboard(sql, () => {
        const label = document.getElementById('copySqlText');
        if (label) {
            label.textContent = 'Copied!';
            setTimeout(() => { label.textContent = 'Copy'; }, 2000);
        }
        showToast('Formatted SQL query copied to clipboard', 'success');
    });
}

function sanitizeCsvCell(value) {
    let cell = value === null || value === undefined ? '' : String(value);
    if (/^[=+\-@\t\r]/.test(cell)) {
        cell = "'" + cell;
    }
    if (cell.includes(',') || cell.includes('"') || cell.includes('\n') || cell.includes('\r')) {
        cell = `"${cell.replace(/"/g, '""')}"`;
    }
    return cell;
}

function downloadCsv(columns, rows, filename) {
    const header = columns.map(c => sanitizeCsvCell(c)).join(',');
    const body = rows.map(r => columns.map(c => sanitizeCsvCell(r ? r[c] : '')).join(',')).join('\n');
    const blob = new Blob([header + '\n' + body], { type: 'text/csv;charset=utf-8;' });
    downloadBlob(blob, filename);
}

function downloadBlob(blob, filename) {
    const link = document.createElement('a');
    const url = URL.createObjectURL(blob);
    link.href = url;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportPreviewToCSV() {
    if (!lastQueryResultData || !Array.isArray(lastQueryResultData.rows) || lastQueryResultData.rows.length === 0) {
        showToast('No data to export', 'error');
        return;
    }
    downloadCsv(lastQueryResultData.columns || [], lastQueryResultData.rows, 'report_agent_extract.csv');
    showToast('CSV export downloaded', 'success');
}

// --------------------------------------------------------------------------
// DATA SETS VIEWER
// --------------------------------------------------------------------------
async function loadDataset(tableName) {
    activeDatasetTable = tableName;
    try {
        const res = await fetch(`/api/datasets?table=${encodeURIComponent(tableName)}&limit=500`);
        let data = null;
        try { data = await res.json(); } catch (e) { data = null; }
        if (!res.ok) {
            const detail = data && data.detail ? data.detail : `HTTP ${res.status}`;
            throw new Error(detail);
        }
        if (!data) throw new Error('Empty response');

        currentTableData = data;
        currentDisplayedRows = Array.isArray(data.rows) ? data.rows : [];
        currentFilterActive = false;

        renderTableButtons(data.available_tables || [], data.table_counts || {}, tableName);

        const pkCol = ((data.column_metadata || []).find(c => c.pk) || {}).name || 'None';
        const metaTableActive = document.getElementById('metaTableActive');
        if (metaTableActive) metaTableActive.textContent = tableName;
        const metaRowsCount = document.getElementById('metaRowsCount');
        if (metaRowsCount) metaRowsCount.textContent = Number(data.total_records || 0).toLocaleString();
        const metaColsCount = document.getElementById('metaColsCount');
        if (metaColsCount) metaColsCount.textContent = String((data.columns || []).length);
        const metaPkName = document.getElementById('metaPkName');
        if (metaPkName) metaPkName.textContent = pkCol;

        const filterInput = document.getElementById('datasetSearchFilter');
        if (filterInput) filterInput.value = '';
        const notice = document.getElementById('filteredCountNotice');
        if (notice) notice.style.display = 'none';

        renderDatasetTable(data.columns || [], currentDisplayedRows, data.column_metadata || [], data.foreign_keys || []);
    } catch (err) {
        showToast(`Failed to load dataset: ${err.message}`, 'error');
    }
}

function renderTableButtons(tables, tableCounts, activeTable) {
    const container = document.getElementById('tableNavButtonGroup');
    if (!container) return;
    container.innerHTML = '';

    tables.forEach(tbl => {
        const count = tableCounts[tbl] || 0;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `table-nav-btn ${tbl === activeTable ? 'active' : ''}`;
        btn.addEventListener('click', () => loadDataset(tbl));
        btn.innerHTML = `
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="flex-shrink:0;"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><line x1="3" y1="9" x2="21" y2="9"></line><line x1="3" y1="15" x2="21" y2="15"></line><line x1="9" y1="3" x2="9" y2="21"></line></svg>
            <span>${escapeHtml(tbl)}</span>
            <span class="table-badge-count">${Number(count).toLocaleString()} rows</span>
        `;
        container.appendChild(btn);
    });
}

function renderDatasetTable(columns, rows, colMetadata = [], foreignKeys = []) {
    const thead = document.getElementById('datasetTableHead');
    if (!thead) return;
    thead.innerHTML = '';

    const fkMap = {};
    (foreignKeys || []).forEach(fk => { fkMap[fk.from_column] = fk; });

    const metaMap = {};
    (colMetadata || []).forEach(m => { metaMap[m.name] = m; });

    columns.forEach(col => {
        const meta = metaMap[col] || { type: 'TEXT', pk: false, notnull: false };
        const fk = fkMap[col];

        const th = document.createElement('th');
        th.className = 'column-meta-th';

        let tagHtml = '';
        if (meta.pk) {
            tagHtml = '<span class="th-tag th-tag-pk" title="Primary Key">PK</span>';
        } else if (fk) {
            tagHtml = `<span class="th-tag th-tag-fk" title="Foreign Key -&gt; ${escapeAttr(fk.to_table)}.${escapeAttr(fk.to_column)}">FK</span>`;
        }

        th.innerHTML = `
            <div class="th-title-row">
                <span class="th-name">${escapeHtml(col)}</span>
                ${tagHtml}
            </div>
            <div class="th-meta-sub">
                <span>${escapeHtml(meta.type)}</span>
                ${meta.notnull ? '<span style="color:var(--amber);">• req</span>' : ''}
            </div>
        `;
        thead.appendChild(th);
    });

    const tbody = document.getElementById('datasetTableBody');
    if (!tbody) return;
    tbody.innerHTML = '';
    (rows || []).forEach(r => {
        const tr = document.createElement('tr');
        columns.forEach(col => {
            const td = document.createElement('td');
            const val = r ? r[col] : null;
            td.textContent = val !== null && val !== undefined ? String(val) : '—';
            tr.appendChild(td);
        });
        tbody.appendChild(tr);
    });
}

function filterDatasetRows() {
    const input = document.getElementById('datasetSearchFilter');
    const q = input ? input.value.toLowerCase().trim() : '';
    if (!currentTableData || !Array.isArray(currentTableData.rows)) return;

    const notice = document.getElementById('filteredCountNotice');

    if (!q) {
        currentDisplayedRows = currentTableData.rows;
        currentFilterActive = false;
        renderDatasetTable(currentTableData.columns, currentDisplayedRows, currentTableData.column_metadata, currentTableData.foreign_keys);
        if (notice) notice.style.display = 'none';
        return;
    }

    const filtered = currentTableData.rows.filter(row => {
        return Object.values(row).some(val => String(val).toLowerCase().includes(q));
    });

    currentDisplayedRows = filtered;
    currentFilterActive = true;
    renderDatasetTable(currentTableData.columns, filtered, currentTableData.column_metadata, currentTableData.foreign_keys);
    if (notice) {
        notice.style.display = 'inline';
        notice.textContent = `Filtered: ${filtered.length} of ${currentTableData.rows.length} rows`;
    }
}

function exportCurrentTableToCSV() {
    if (!currentTableData || !Array.isArray(currentDisplayedRows) || currentDisplayedRows.length === 0) {
        showToast('No loaded rows in table to export', 'error');
        return;
    }
    const suffix = currentFilterActive ? '_filtered' : '';
    downloadCsv(currentTableData.columns, currentDisplayedRows, `${currentTableData.table}${suffix}_dataset.csv`);
    showToast(`${currentTableData.table} dataset CSV downloaded`, 'success');
}

// --------------------------------------------------------------------------
// METADATA / SCHEMA VIEWER
// --------------------------------------------------------------------------
async function loadSchema() {
    try {
        const res = await fetch('/api/schema');
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const schema = await res.json();
        const container = document.getElementById('schemaContainer');
        if (!container) return;
        container.innerHTML = '';

        for (const [tbl, info] of Object.entries(schema)) {
            const box = document.createElement('div');
            box.className = 'schema-table-card';

            const pkCols = info.columns.filter(c => c.pk).map(c => c.name);
            const pkLabel = pkCols.length ? pkCols.join(', ') : 'None';

            let outgoingFksHtml = '';
            if (info.foreign_keys && info.foreign_keys.length > 0) {
                outgoingFksHtml = info.foreign_keys.map(f => `
                    <div class="relation-chip child-to-parent">
                        <span>Child: <strong>${escapeHtml(f.from_column)}</strong></span>
                        <span>──►</span>
                        <span>Parent: <strong>${escapeHtml(f.to_table)}</strong>(${escapeHtml(f.to_column)})</span>
                    </div>
                `).join('');
            } else {
                outgoingFksHtml = '<span style="font-size:12px; color:var(--text-muted);">No outgoing foreign key dependencies (Root Parent Entity)</span>';
            }

            let incomingFksHtml = '';
            if (info.referenced_by && info.referenced_by.length > 0) {
                incomingFksHtml = info.referenced_by.map(r => `
                    <div class="relation-chip parent-to-children">
                        <span>Parent: <strong>${escapeHtml(r.parent_column)}</strong></span>
                        <span>◄──</span>
                        <span>Linked Child: <strong>${escapeHtml(r.child_table)}</strong>(${escapeHtml(r.child_column)})</span>
                    </div>
                `).join('');
            } else {
                incomingFksHtml = '<span style="font-size:12px; color:var(--text-muted);">No external tables reference this entity as parent</span>';
            }

            const fkFromCols = (info.foreign_keys || []).map(f => f.from_column);
            const colsTableRows = info.columns.map(c => {
                let constraintBadge = '<span style="color:var(--text-muted); font-size:11px;">—</span>';
                let lineageHtml = '<span style="color:var(--text-muted); font-size:11px;">None</span>';
                let keyIcon = '';

                if (c.pk) {
                    constraintBadge = '<span class="th-tag th-tag-pk">PRIMARY KEY</span>';
                    keyIcon = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color:var(--amber); margin-right:5px; vertical-align:middle; flex-shrink:0;"><circle cx="7.5" cy="15.5" r="5.5"></circle><path d="m21 2-9.6 9.6"></path><path d="m15.5 7.5 3 3"></path></svg>`;

                    const children = (info.referenced_by || []).filter(r => r.parent_column === c.name);
                    if (children.length > 0) {
                        lineageHtml = children.map(r => `
                            <span class="relation-chip parent-to-children" style="font-size:11px; padding:2px 7px; margin:2px 4px 2px 0;">
                                <span>◄ ${escapeHtml(r.child_table)}.${escapeHtml(r.child_column)}</span>
                            </span>
                        `).join('');
                    }
                } else if (fkFromCols.includes(c.name)) {
                    const target = (info.foreign_keys || []).find(f => f.from_column === c.name);
                    constraintBadge = '<span class="th-tag th-tag-fk">FOREIGN KEY</span>';
                    keyIcon = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color:var(--cyan); margin-right:5px; vertical-align:middle; flex-shrink:0;"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path></svg>`;
                    if (target) {
                        lineageHtml = `
                            <span class="relation-chip child-to-parent" style="font-size:11px; padding:2px 7px; margin:2px 4px 2px 0;">
                                <span>➜ ${escapeHtml(target.to_table)}.${escapeHtml(target.to_column)}</span>
                            </span>
                        `;
                    }
                }

                const nullabilityBadge = c.notnull
                    ? '<span style="color:var(--rose); font-weight:600; font-size:11px; background:var(--rose-bg); padding:2px 6px; border-radius:3px; border:1px solid rgba(244,63,94,0.3);">NOT NULL</span>'
                    : '<span style="color:var(--text-muted); font-size:11px;">NULLABLE</span>';

                const defaultValHtml = (c.default_value !== null && c.default_value !== undefined)
                    ? `<code style="font-size:11px; background:var(--surface-hover); color:var(--text-primary); padding:2px 6px; border-radius:3px; font-family:var(--font-mono); border:1px solid var(--border);">${escapeHtml(String(c.default_value))}</code>`
                    : '<span style="color:var(--text-muted); font-size:11px;">—</span>';

                return `
                    <tr>
                        <td style="color:var(--text-muted); font-family:var(--font-mono); font-size:11px; width:45px;">${safeNumber(c.cid, 0) + 1}</td>
                        <td>
                            <div style="display:inline-flex; align-items:center;">
                                ${keyIcon}
                                <strong style="color:var(--text-primary); font-size:13px;">${escapeHtml(c.name)}</strong>
                            </div>
                        </td>
                        <td><span class="font-mono" style="color:var(--accent); font-weight:600; font-size:11.5px;">${escapeHtml(c.type || 'TEXT')}</span></td>
                        <td>${constraintBadge}</td>
                        <td>${nullabilityBadge}</td>
                        <td>${defaultValHtml}</td>
                        <td><div style="display:flex; flex-wrap:wrap; gap:4px; align-items:center;">${lineageHtml}</div></td>
                    </tr>
                `;
            }).join('');

            box.innerHTML = `
                <div class="schema-table-header">
                    <div class="schema-table-title">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><line x1="3" y1="9" x2="21" y2="9"></line><line x1="9" y1="21" x2="9" y2="9"></line></svg>
                        <span>${escapeHtml(tbl)}</span>
                        <span class="badge-pill" style="font-size:11px; font-weight:normal;">${Number(info.total_rows || 0).toLocaleString()} rows</span>
                    </div>
                    <div style="font-size:12.5px; color:var(--text-muted);">
                        Primary Key (Parent Identity): <strong style="color:var(--amber);">${escapeHtml(pkLabel)}</strong>
                    </div>
                </div>

                <!-- Relational Connectivity Panel -->
                <div class="relations-panel">
                    <div class="relation-group-title">
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="18" cy="5" r="3"></circle><circle cx="6" cy="12" r="3"></circle><circle cx="18" cy="19" r="3"></circle><line x1="8.59" y1="13.51" x2="15.42" y2="17.49"></line><line x1="15.41" y1="6.51" x2="8.59" y2="10.49"></line></svg>
                        Parent Lineage (Child ➜ Parent Foreign Keys)
                    </div>
                    <div style="margin-bottom:12px;">${outgoingFksHtml}</div>

                    <div class="relation-group-title">
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="6" cy="5" r="3"></circle><circle cx="18" cy="12" r="3"></circle><circle cx="6" cy="19" r="3"></circle><line x1="15.41" y1="13.51" x2="8.59" y2="17.49"></line><line x1="8.59" y1="6.51" x2="15.42" y2="10.49"></line></svg>
                        Child Dependents (Tables Referencing This Primary Key)
                    </div>
                    <div>${incomingFksHtml}</div>
                </div>

                <!-- Column Definition Table -->
                <div style="font-size:11.5px; font-weight:700; text-transform:uppercase; letter-spacing:0.5px; color:var(--text-muted); margin-bottom:8px; display:flex; justify-content:space-between; align-items:center;">
                    <span>Column Definitions &amp; Constraints (${info.columns.length} columns)</span>
                    <span style="font-size:11px; text-transform:none; font-weight:normal; color:var(--text-muted);">Standard Relational Schema View</span>
                </div>
                <div class="table-responsive" style="max-height:none;">
                    <table class="schema-columns-table">
                        <thead>
                            <tr>
                                <th style="width:45px;">#</th>
                                <th>Column Name</th>
                                <th>Data Type</th>
                                <th>Key / Constraint</th>
                                <th>Nullability</th>
                                <th>Default Value</th>
                                <th>Relational Lineage</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${colsTableRows}
                        </tbody>
                    </table>
                </div>
            `;
            container.appendChild(box);
        }
        showToast('Relational schema and lineage loaded');
    } catch (err) {
        showToast(`Failed to load schema: ${err.message}`, 'error');
    }
}

// --------------------------------------------------------------------------
// DASHBOARD
// --------------------------------------------------------------------------
async function loadDashboard() {
    try {
        const res = await fetch('/api/dashboard');
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const kpis = data.kpis || {};

        const kpiRev = document.getElementById('kpiRev');
        if (kpiRev) kpiRev.textContent = '$' + Number(kpis.total_revenue || 0).toLocaleString();
        const kpiCust = document.getElementById('kpiCust');
        if (kpiCust) kpiCust.textContent = Number(kpis.total_customers || 0).toLocaleString();
        const kpiActive = document.getElementById('kpiActive');
        if (kpiActive) kpiActive.textContent = `${kpis.active_rate_pct ?? 0}%`;
        const kpiCsat = document.getElementById('kpiCsat');
        if (kpiCsat) kpiCsat.textContent = `${kpis.avg_csat ?? 0} / 5.0`;

        if (typeof Chart === 'undefined') {
            showToast('Chart library failed to load; KPI cards still updated.', 'error');
            return;
        }

        const isDark = THEMES[currentThemeIndex].isDark;
        const tickColor = isDark ? '#94a3b8' : '#475569';
        const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
        const legendColor = isDark ? '#cbd5e1' : '#1e293b';
        const charts = data.charts || {};
        const categoryRev = Array.isArray(charts.category_revenue) ? charts.category_revenue : [];
        const segmentCounts = Array.isArray(charts.segment_counts) ? charts.segment_counts : [];

        const ctxCat = document.getElementById('dashChartCategory');
        if (ctxCat) {
            if (dashCategoryChart) dashCategoryChart.destroy();
            dashCategoryChart = new Chart(ctxCat.getContext('2d'), {
                type: 'bar',
                data: {
                    labels: categoryRev.map(c => c.category),
                    datasets: [{
                        label: 'Revenue ($)',
                        data: categoryRev.map(c => c.revenue),
                        backgroundColor: 'rgba(59, 130, 246, 0.85)',
                        borderRadius: 6,
                        borderColor: '#3b82f6',
                        borderWidth: 1
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            callbacks: {
                                label: (ctx) => `Revenue: $${Number(ctx.raw).toLocaleString()}`
                            }
                        }
                    },
                    scales: {
                        x: { ticks: { color: tickColor }, grid: { color: gridColor } },
                        y: {
                            ticks: {
                                color: tickColor,
                                callback: (v) => '$' + Number(v).toLocaleString()
                            },
                            grid: { color: gridColor }
                        }
                    }
                }
            });
        }

        const ctxSeg = document.getElementById('dashChartSegment');
        if (ctxSeg) {
            if (dashSegmentChart) dashSegmentChart.destroy();
            dashSegmentChart = new Chart(ctxSeg.getContext('2d'), {
                type: 'doughnut',
                data: {
                    labels: segmentCounts.map(s => s.segment),
                    datasets: [{
                        data: segmentCounts.map(s => s.count),
                        backgroundColor: segmentCounts.map((_, idx) => PALETTE[idx % PALETTE.length]),
                        borderColor: isDark ? '#111827' : '#ffffff',
                        borderWidth: 2
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: {
                            labels: { color: legendColor, font: { family: 'Inter', size: 12 } }
                        }
                    }
                }
            });
        }
    } catch (err) {
        showToast(`Failed to load dashboard: ${err.message}`, 'error');
    }
}

// --------------------------------------------------------------------------
// HISTORY & IMPORT / EXPORT
// --------------------------------------------------------------------------
async function loadHistory() {
    try {
        const res = await fetch('/api/history?limit=100');
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const records = await res.json();
        currentHistoryRecords = Array.isArray(records) ? records : [];

        const tbody = document.getElementById('historyTableBody');
        if (!tbody) return;
        const badge = document.getElementById('historyCountBadge');
        if (badge) badge.textContent = `${currentHistoryRecords.length} Runs`;
        tbody.innerHTML = '';

        if (currentHistoryRecords.length === 0) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="8" style="text-align:center; padding:36px; color:var(--text-muted); font-size:13px;">
                        No query history runs recorded yet. Ask questions in the <strong>Ask Question</strong> tab or click <strong>Import JSON</strong> to load previous runs.
                    </td>
                </tr>
            `;
            return;
        }

        currentHistoryRecords.forEach(h => {
            const tr = document.createElement('tr');
            const isSuccess = h.execution_status === 'SUCCESS';
            tr.innerHTML = `
                <td style="color:var(--text-muted); font-family:var(--font-mono); font-size:12px;">${escapeHtml(h.history_id)}</td>
                <td class="history-query-cell">${escapeHtml(h.user_query)}</td>
                <td><span class="badge-pill" style="background:${isSuccess ? 'var(--emerald-bg)' : 'var(--rose-bg)'}; color:${isSuccess ? 'var(--emerald)' : 'var(--rose)'}; border-color:${isSuccess ? 'rgba(16,185,129,0.3)' : 'rgba(244,63,94,0.3)'};">${escapeHtml(h.execution_status)}</span></td>
                <td style="font-family:var(--font-mono); font-size:12px; white-space:nowrap;">${escapeHtml(h.execution_time_ms)} ms</td>
                <td>${escapeHtml(h.row_count)}</td>
                <td class="history-summary-cell">${escapeHtml(h.summary_insights || '—')}</td>
                <td style="color:var(--text-muted); font-size:11px; white-space:nowrap;">${escapeHtml(h.created_at)}</td>
                <td class="history-actions-cell">
                    <div style="display:flex; gap:6px; align-items:center; justify-content:flex-end;">
                        <button type="button" class="btn-table-action" data-action="rerun-query" data-history-id="${escapeAttr(h.history_id)}" title="Re-run this question in Ask Question">
                            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>
                            <span>Run</span>
                        </button>
                        <button type="button" class="btn-table-action" data-action="open-trace" data-history-id="${escapeAttr(h.history_id)}" title="Inspect multi-agent prompts, execution telemetry, and pipeline handoffs">
                            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"></circle><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"></path></svg>
                            <span>Trace</span>
                        </button>
                        <button type="button" class="btn-table-action" data-action="download-run" data-history-id="${escapeAttr(h.history_id)}" title="Download this query run as JSON">
                            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>
                            <span>JSON</span>
                        </button>
                    </div>
                </td>
            `;
            tbody.appendChild(tr);
        });
    } catch (err) {
        console.error('Failed to load history:', err);
        showToast('Failed to load query history', 'error');
    }
}

function reRunQuery(query) {
    switchTab('ask');
    setQuery(query);
}

async function exportHistoryJSON() {
    try {
        const res = await fetch('/api/history/export?format=json');
        if (!res.ok) throw new Error('Failed to export history');
        const data = await res.json();
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
        const dateStr = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
        downloadBlob(blob, `reportagent_history_${dateStr}.json`);
        showToast(`Downloaded ${safeNumber(data.total_records, 0)} history runs as JSON`, 'success');
    } catch (err) {
        showToast(`Export failed: ${err.message}`, 'error');
    }
}

async function exportHistoryCSV() {
    try {
        const res = await fetch('/api/history/export?format=csv');
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const dateStr = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
        downloadBlob(blob, `reportagent_history_${dateStr}.csv`);
        showToast('History CSV downloaded', 'success');
    } catch (err) {
        showToast(`CSV export failed: ${err.message}`, 'error');
    }
}

function triggerImportHistory() {
    const input = document.getElementById('historyFileInput');
    if (input) {
        input.value = '';
        input.click();
    }
}

async function handleHistoryFileImport(event) {
    const file = event.target.files && event.target.files[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
        showToast('Import file exceeds the 5 MB limit.', 'error');
        return;
    }

    const reader = new FileReader();
    reader.onload = async (e) => {
        try {
            const content = e.target.result;
            const parsed = JSON.parse(content);

            const res = await fetch('/api/history/import', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(parsed)
            });
            let result = null;
            try { result = await res.json(); } catch (parseErr) { result = null; }

            if (res.ok && result && result.success) {
                showToast(result.message, 'success');
                if (typeof logToConsole === 'function') {
                    logToConsole('success', `Imported ${result.imported_count} history runs from file "${file.name}".`);
                }
                loadHistory();
            } else {
                const detail = (result && (result.detail || result.message)) || `HTTP ${res.status}`;
                showToast(`Import failed: ${detail}`, 'error');
                if (typeof logToConsole === 'function') {
                    logToConsole('error', `Import error: ${detail}`);
                }
            }
        } catch (err) {
            showToast(`Failed to parse JSON file: ${err.message}`, 'error');
        }
    };
    reader.readAsText(file);
}

async function downloadSingleRunJSON(historyId) {
    try {
        let recordToExport = currentHistoryRecords.find(r => String(r.history_id) === String(historyId));
        if (!recordToExport) {
            const res = await fetch(`/api/history/${encodeURIComponent(historyId)}`);
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            recordToExport = await res.json();
        }
        const exportObj = {
            "export_version": "1.2",
            "app": "ReportAgent",
            "exported_at": new Date().toISOString(),
            "record": recordToExport
        };
        const blob = new Blob([JSON.stringify(exportObj, null, 2)], { type: 'application/json' });
        downloadBlob(blob, `query_run_${historyId}.json`);
        showToast(`Downloaded run #${historyId} as JSON`, 'success');
    } catch (err) {
        showToast(`Failed to download run #${historyId}: ${err.message}`, 'error');
    }
}

async function clearAllHistory() {
    if (!confirm('Are you sure you want to clear all query execution history runs? This cannot be undone.')) {
        return;
    }
    try {
        const res = await fetch('/api/history', { method: 'DELETE' });
        let result = null;
        try { result = await res.json(); } catch (parseErr) { result = null; }
        if (res.ok && result && result.success) {
            showToast('Query history cleared', 'success');
            if (typeof logToConsole === 'function') {
                logToConsole('warn', 'Query history database table cleared by user.');
            }
            loadHistory();
        } else {
            const detail = (result && (result.detail || result.message)) || `HTTP ${res.status}`;
            showToast(`Clear failed: ${detail}`, 'error');
        }
    } catch (err) {
        showToast(`Failed to clear history: ${err.message}`, 'error');
    }
}

// --------------------------------------------------------------------------
// DIAGNOSTICS
// --------------------------------------------------------------------------
function logToConsole(type, msg) {
    const consoleBox = document.getElementById('diagnosticConsole');
    if (!consoleBox) return;

    const now = new Date();
    const timeStr = now.toTimeString().split(' ')[0] + '.' + String(now.getMilliseconds()).padStart(3, '0');

    const badgeClass = type === 'success' ? 'console-badge-success'
        : type === 'error' ? 'console-badge-error'
        : type === 'warn' ? 'console-badge-warn'
        : 'console-badge-info';
    const badgeText = String(type).toUpperCase();

    const line = document.createElement('div');
    line.className = 'console-line';
    line.innerHTML = `
        <span class="console-time">[${escapeHtml(timeStr)}]</span>
        <span class="console-badge ${badgeClass}">${escapeHtml(badgeText)}</span>
        <span class="console-msg">${escapeHtml(msg)}</span>
    `;
    consoleBox.appendChild(line);
    consoleBox.scrollTop = consoleBox.scrollHeight;
}

function clearConsoleLogs() {
    const consoleBox = document.getElementById('diagnosticConsole');
    if (consoleBox) {
        consoleBox.innerHTML = '';
        logToConsole('info', 'Verification console cleared. Ready for diagnostic probes.');
    }
}

function copyConsoleLogs() {
    const consoleBox = document.getElementById('diagnosticConsole');
    if (!consoleBox) return;
    copyTextToClipboard(consoleBox.innerText, () => {
        const btnText = document.getElementById('copyConsoleBtnText');
        if (btnText) {
            btnText.textContent = 'Copied!';
            setTimeout(() => btnText.textContent = 'Copy Logs', 1500);
        }
        showToast('Console logs copied to clipboard', 'success');
    });
}

async function loadDiagnostics(silent = false) {
    try {
        const res = await fetch('/api/diagnostics');
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const llm = data.llm || {};
        const database = data.database || {};
        const server = data.server || {};

        const dot = document.getElementById('headerStatusDot');
        const statusText = document.getElementById('headerStatusText');
        if (dot && statusText) {
            dot.className = 'status-indicator-dot';
            if (llm.api_key_configured && llm.sdk_installed) {
                dot.classList.add('online');
                statusText.textContent = 'Gemini LLM Active';
                statusText.title = `Model: ${llm.model} | Key: ${llm.masked_key}`;
            } else if (llm.api_key_configured) {
                dot.classList.add('heuristic');
                statusText.textContent = 'Gemini Key (SDK Missing)';
                statusText.title = 'Install optional SDK: pip install -r requirements-llm.txt';
            } else {
                dot.classList.add('heuristic');
                statusText.textContent = 'Mode: Offline Heuristics';
                statusText.title = 'Offline Semantic & Heuristic Engine Active (Zero-Config)';
            }
        }

        const badgeLlm = document.getElementById('diagLlmBadge');
        if (badgeLlm) {
            if (llm.api_key_configured && llm.sdk_installed) {
                badgeLlm.textContent = 'API Key Configured';
                badgeLlm.style.color = 'var(--emerald)';
                badgeLlm.style.background = 'var(--emerald-bg)';
                badgeLlm.style.borderColor = 'rgba(16,185,129,0.3)';
            } else if (llm.api_key_configured) {
                badgeLlm.textContent = 'SDK Missing';
                badgeLlm.style.color = 'var(--amber)';
                badgeLlm.style.background = 'var(--amber-bg)';
                badgeLlm.style.borderColor = 'rgba(245,158,11,0.3)';
            } else {
                badgeLlm.textContent = 'Offline Fallback Engine';
                badgeLlm.style.color = 'var(--cyan)';
                badgeLlm.style.background = 'var(--cyan-bg)';
                badgeLlm.style.borderColor = 'rgba(14,116,144,0.3)';
            }
        }

        const setText = (id, value) => {
            const el = document.getElementById(id);
            if (el) el.textContent = value === null || value === undefined ? '' : String(value);
        };
        setText('diagEngineMode', llm.engine_mode);
        setText('diagLlmModel', llm.model);
        setText('diagLlmKey', llm.masked_key);
        setText('diagDbFile', database.path);
        setText('diagDbSize', database.size_formatted);

        const integrityEl = document.getElementById('diagDbIntegrity');
        if (integrityEl) {
            const integrity = String(database.integrity || 'UNKNOWN');
            let integrityLabel = integrity;
            if (integrity.toLowerCase() === 'ok') {
                integrityLabel = 'PRAGMA OK (Healthy)';
                integrityEl.style.color = 'var(--emerald)';
            } else if (String(database.integrity || '').startsWith('Error:')) {
                integrityEl.style.color = 'var(--rose)';
            } else {
                integrityEl.style.color = 'var(--rose)';
            }
            integrityEl.textContent = integrityLabel;
        }

        const counts = database.table_counts || {};
        setText('diagCntCust', counts.customers ?? 0);
        setText('diagCntProd', counts.products ?? 0);
        setText('diagCntOrd', counts.orders ?? 0);
        setText('diagCntTick', counts.support_tickets ?? 0);

        setText('diagHostPort', `${server.host ?? ''}:${server.port ?? ''}`);
        setText('diagPyVersion', `Python ${server.python_version ?? ''}`);
        setText('diagOsPlatform', server.os);
        setText('diagTimestamp', server.timestamp);
        const serverBadge = document.getElementById('diagServerBadge');
        if (serverBadge) serverBadge.textContent = `Port ${server.port ?? ''}`;

        if (!silent) {
            logToConsole('info', `Diagnostics refreshed: Database ${database.size_formatted} (${database.integrity}), Engine: ${llm.engine_mode}`);
            showToast('Diagnostics refreshed successfully', 'success');
        }
    } catch (err) {
        console.error('Failed to load diagnostics:', err);
        if (!silent) {
            logToConsole('error', `Failed to load diagnostics: ${err.message}`);
            showToast('Failed to load diagnostics', 'error');
        }
    }
}

async function testLlmApi() {
    const btn = document.getElementById('btnTestLlm');
    const connEl = document.getElementById('diagLlmConnectivity');
    const latencyEl = document.getElementById('diagLlmLatency');

    if (btn) btn.disabled = true;
    logToConsole('info', 'Initiating API verification probe...');

    try {
        const res = await fetch('/api/diagnostics/test-llm', { method: 'POST' });
        let result = null;
        try { result = await res.json(); } catch (parseErr) { result = null; }

        if (!result) {
            throw new Error(`HTTP ${res.status}`);
        }

        if (result.success) {
            if (result.mode === 'gemini') {
                if (connEl) connEl.innerHTML = `<span style="color:var(--emerald);">Verified (200 OK)</span>`;
                if (latencyEl) latencyEl.textContent = `${result.latency_ms} ms`;
                logToConsole('success', `Google Gemini API handshake verified in ${result.latency_ms} ms (Model: ${result.model}, Response: "${result.response}")`);
                showToast(`Gemini API connection verified (${result.latency_ms} ms)`, 'success');
            } else {
                if (connEl) connEl.innerHTML = `<span style="color:var(--cyan);">Heuristic Engine Ready</span>`;
                if (latencyEl) latencyEl.textContent = `${result.latency_ms} ms`;
                logToConsole('warn', result.message);
                showToast('Offline Heuristic Engine is operational', 'info');
            }
        } else {
            if (connEl) connEl.innerHTML = `<span style="color:var(--rose);">Verification Error</span>`;
            if (latencyEl) latencyEl.textContent = `${result.latency_ms ?? 0} ms`;
            logToConsole('error', `Gemini API handshake failed: ${result.error || result.message}`);
            showToast(result.error_code === 'sdk_missing' ? 'Install google-genai to use Gemini' : 'Gemini API connection probe failed', 'error');
        }
    } catch (err) {
        if (connEl) connEl.innerHTML = `<span style="color:var(--rose);">Network Error</span>`;
        logToConsole('error', `Probe request failed: ${err.message}`);
        showToast('Diagnostic probe failed', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

async function testPipelineHealth() {
    const btn = document.getElementById('btnTestPipeline');
    if (btn) btn.disabled = true;
    logToConsole('info', 'Starting 4-Stage Reporting Agent pipeline verification probe...');

    try {
        const res = await fetch('/api/diagnostics/test-pipeline', { method: 'POST' });
        let result = null;
        try { result = await res.json(); } catch (parseErr) { result = null; }
        if (!result) throw new Error(`HTTP ${res.status}`);

        if (result.success) {
            const sqlPreview = String(result.generated_sql || '').replace(/\s+/g, ' ');
            logToConsole('success', `[Stage 1: Text-to-SQL] Synthesized query: "${sqlPreview}"`);
            logToConsole('success', `[Stage 2: Execution & Self-Healing] Executed against SQLite in ${result.execution_time_ms} ms (${result.row_count} rows returned)`);
            logToConsole('success', `[Stage 3: Visualization Generator] Generated spec for ${result.chart_type} chart`);
            logToConsole('success', `[Stage 4: Executive Insights] Headline synthesized: "${result.insights_headline}"`);
            logToConsole('success', `Complete 4-Stage Reporting Loop verified successfully in ${result.total_roundtrip_ms} ms roundtrip. All checkpoints PASSED.`);
            showToast(`Pipeline audit passed all 4 stages (${result.total_roundtrip_ms} ms)`, 'success');
        } else {
            logToConsole('error', `Pipeline verification failed: ${result.error || result.message}`);
            showToast('Pipeline audit failed', 'error');
        }
    } catch (err) {
        logToConsole('error', `Pipeline audit request failed: ${err.message}`);
        showToast('Pipeline audit failed', 'error');
    } finally {
        if (btn) btn.disabled = false;
    }
}

// --------------------------------------------------------------------------
// OBSERVABILITY TRACE MODAL
// --------------------------------------------------------------------------
function openLiveObservabilityModal() {
    if (!currentLiveTrace) {
        showToast('No active trace telemetry available.', 'warning');
        return;
    }
    renderObservabilityModal(currentLiveTrace);
}

async function openObservabilityModal(historyId) {
    try {
        showToast('Loading pipeline observability trace...', 'info');
        const res = await fetch(`/api/history/${encodeURIComponent(historyId)}/trace`);
        if (!res.ok) throw new Error(`Trace not found (HTTP ${res.status})`);
        const trace = await res.json();
        renderObservabilityModal(trace);
    } catch (err) {
        console.error('Failed to load trace:', err);
        showToast(`Failed to load trace: ${err.message}`, 'error');
    }
}

function setObservabilityViewMode(mode) {
    if (mode !== 'tabs' && mode !== 'all') return;
    activeObservabilityViewMode = mode;
    const btnTabs = document.getElementById('btnObsViewTabs');
    const btnAll = document.getElementById('btnObsViewAll');
    if (btnTabs) btnTabs.classList.toggle('active', mode === 'tabs');
    if (btnAll) btnAll.classList.toggle('active', mode === 'all');
    updateObservabilityStageVisibility();
}

function selectObservabilityStage(idx) {
    activeObservabilityStageIndex = idx;
    if (activeObservabilityViewMode !== 'tabs') {
        setObservabilityViewMode('tabs');
    } else {
        updateObservabilityStageVisibility();
    }
}

function updateObservabilityStageVisibility() {
    const stepCards = document.querySelectorAll('.obs-step-card');
    const stageCards = document.querySelectorAll('.obs-stage-card');
    const connectors = document.querySelectorAll('.obs-flow-connector');

    stepCards.forEach((sc, i) => {
        if (activeObservabilityViewMode === 'tabs') {
            sc.classList.toggle('active', i === activeObservabilityStageIndex);
        } else {
            sc.classList.add('active');
        }
    });

    stageCards.forEach((card, i) => {
        if (activeObservabilityViewMode === 'tabs') {
            card.classList.toggle('hidden', i !== activeObservabilityStageIndex);
        } else {
            card.classList.remove('hidden');
        }
    });

    connectors.forEach(conn => {
        conn.style.display = (activeObservabilityViewMode === 'all') ? 'flex' : 'none';
    });
}

function copySnippetText(btn) {
    const section = btn.closest('.obs-section');
    const codeBox = section ? section.querySelector('.obs-code-box') : null;
    if (!codeBox) return;
    const text = codeBox.innerText || codeBox.textContent;
    copyTextToClipboard(text, () => {
        const orig = btn.innerHTML;
        btn.innerHTML = `<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg> Copied!`;
        btn.classList.add('copied');
        setTimeout(() => {
            btn.innerHTML = orig;
            btn.classList.remove('copied');
        }, 2000);
    });
}

function renderObservabilityModal(trace) {
    activeModalTraceData = trace;
    activeObservabilityStageIndex = 0;
    const modal = document.getElementById('observabilityModal');
    if (!modal) return;

    const titleEl = document.getElementById('obsModalTitle');
    if (titleEl) titleEl.textContent = `Pipeline Trace • ${trace.trace_id || 'ID N/A'}`;
    const queryEl = document.getElementById('obsModalQuery');
    if (queryEl) queryEl.textContent = `"${trace.user_query || 'Query'}"`;

    const metaStrip = document.getElementById('obsMetaStrip');
    const stages = Array.isArray(trace.stages) ? trace.stages : [];
    const isSuccess = trace.execution_status === 'SUCCESS';
    if (metaStrip) {
        const modelText = trace.model || 'Not recorded';
        const engineText = trace.engine_mode || 'Not recorded';
        metaStrip.innerHTML = `
            <div class="obs-meta-item">
                <span class="obs-meta-label">Status</span>
                <span class="obs-meta-value" style="color:${isSuccess ? 'var(--emerald)' : 'var(--rose)'};">${escapeHtml(trace.execution_status || 'SUCCESS')}</span>
            </div>
            <div class="obs-meta-item">
                <span class="obs-meta-label">Total Latency</span>
                <span class="obs-meta-value" style="color:var(--accent);">${escapeHtml(safeNumber(trace.total_latency_ms, 0))} ms</span>
            </div>
            <div class="obs-meta-item">
                <span class="obs-meta-label">Target Model</span>
                <span class="obs-meta-value">${escapeHtml(modelText)}</span>
            </div>
            <div class="obs-meta-item">
                <span class="obs-meta-label">Engine Mode</span>
                <span class="obs-meta-value">${escapeHtml(engineText)}</span>
            </div>
            <div class="obs-meta-item">
                <span class="obs-meta-label">Stages Executed</span>
                <span class="obs-meta-value">${safeNumber(stages.length, 0)} / 4</span>
            </div>
            <div class="obs-meta-item">
                <span class="obs-meta-label">Timestamp</span>
                <span class="obs-meta-value" style="color:var(--text-secondary);">${escapeHtml(trace.timestamp || 'N/A')}</span>
            </div>
            ${trace.is_reconstructed ? `<div class="obs-meta-item"><span class="obs-meta-label">Notice</span><span class="obs-meta-value" style="color:var(--amber);">Reconstructed from stored history metadata</span></div>` : ''}
        `;
    }

    const stepper = document.getElementById('obsStepper');
    if (stepper) {
        stepper.innerHTML = '';
        stages.forEach((st, idx) => {
            const stepCard = document.createElement('div');
            stepCard.className = `obs-step-card ${idx === activeObservabilityStageIndex ? 'active' : ''}`;
            stepCard.setAttribute('data-action', 'select-stage');
            stepCard.setAttribute('data-stage-index', String(idx));
            stepCard.setAttribute('title', `Click to inspect Stage ${idx + 1}: ${st.stage_name || ''}`);
            stepCard.setAttribute('role', 'button');
            stepCard.setAttribute('tabindex', '0');
            stepCard.innerHTML = `
                <div class="obs-step-num">${escapeHtml(st.stage_number || (idx + 1))}</div>
                <div class="obs-step-info">
                    <div class="obs-step-name">${escapeHtml(st.stage_name || `Stage ${idx + 1}`)}</div>
                    <div class="obs-step-lat">${escapeHtml(safeNumber(st.latency_ms, 0))} ms</div>
                </div>
            `;
            stepper.appendChild(stepCard);
        });
    }

    const container = document.getElementById('obsStagesContainer');
    if (!container) return;
    container.innerHTML = '';

    if (trace.is_reconstructed && trace.reconstruction_note) {
        const note = document.createElement('div');
        note.className = 'obs-sub-banner';
        note.innerHTML = `<strong>Reconstruction Notice:</strong> ${escapeHtml(trace.reconstruction_note)}`;
        container.appendChild(note);
    }

    stages.forEach((st, idx) => {
        if (idx > 0) {
            const connector = document.createElement('div');
            connector.className = 'obs-flow-connector';
            connector.style.display = (activeObservabilityViewMode === 'all') ? 'flex' : 'none';
            connector.innerHTML = `
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="12" y1="5" x2="12" y2="19"></line><polyline points="19 12 12 19 5 12"></polyline></svg>
                <span>Stage ${idx} Handoff ➔ Stage ${idx + 1} Input</span>
            `;
            container.appendChild(connector);
        }

        const card = document.createElement('div');
        card.className = `obs-stage-card ${activeObservabilityViewMode === 'tabs' && idx !== activeObservabilityStageIndex ? 'hidden' : ''}`;
        card.setAttribute('data-stage-index', idx);

        let promptHtml = '';
        if (st.prompt_sent) {
            promptHtml = `
                <div class="obs-section">
                    <div class="obs-section-header">
                        <div class="obs-field-label">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>
                            Prompt Sent to AI / Engine
                        </div>
                        <button type="button" class="btn-code-copy-sm" data-action="copy-snippet" title="Copy prompt sent to AI">
                            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                            <span>Copy Prompt</span>
                        </button>
                    </div>
                    <pre class="obs-code-box">${escapeHtml(st.prompt_sent)}</pre>
                </div>
            `;
        }

        let responseHtml = '';
        if (st.raw_llm_response) {
            const rawText = (typeof st.raw_llm_response === 'object') ? JSON.stringify(st.raw_llm_response, null, 2) : String(st.raw_llm_response);
            responseHtml = `
                <div class="obs-section">
                    <div class="obs-section-header">
                        <div class="obs-field-label">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"></polygon></svg>
                            Raw AI Output / Direct LLM Response
                        </div>
                        <button type="button" class="btn-code-copy-sm" data-action="copy-snippet" title="Copy raw response">
                            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                            <span>Copy Response</span>
                        </button>
                    </div>
                    <pre class="obs-code-box">${escapeHtml(rawText)}</pre>
                </div>
            `;
        }

        let outputArtifactHtml = '';
        if (st.stage_number === 1 && st.output && st.output.generated_sql) {
            let blueprintHtml = '';
            if (st.output.visualization_blueprint) {
                const bp = st.output.visualization_blueprint;
                blueprintHtml = `
                    <div class="obs-section" style="margin-top: 10px;">
                        <div class="obs-field-label">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="20" x2="18" y2="10"></line><line x1="12" y1="20" x2="12" y2="4"></line><line x1="6" y1="20" x2="6" y2="14"></line></svg>
                            AI Recommended Visualization Blueprint
                        </div>
                        <div class="obs-metrics-grid">
                            <div class="obs-metric-card">
                                <span class="obs-metric-lbl">Optimal Graph Type</span>
                                <span class="obs-metric-val" style="color:var(--accent); text-transform:uppercase;">${escapeHtml(bp.recommended_chart || 'BAR')}</span>
                            </div>
                            <div class="obs-metric-card">
                                <span class="obs-metric-lbl">X-Axis (Dimension)</span>
                                <span class="obs-metric-val" style="color:var(--accent);">${escapeHtml(bp.x_axis_label || bp.x_axis_column || 'Category')}</span>
                            </div>
                            <div class="obs-metric-card">
                                <span class="obs-metric-lbl">Y-Axis (Measure)</span>
                                <span class="obs-metric-val" style="color:var(--emerald);">${escapeHtml(bp.y_axis_label || bp.y_axis_column || 'Metric')}</span>
                            </div>
                        </div>
                        ${bp.reasoning ? `<div class="obs-sub-banner" style="margin-top:6px;"><strong>Selection Reasoning:</strong> ${escapeHtml(bp.reasoning)}</div>` : ''}
                    </div>
                `;
            }

            outputArtifactHtml = `
                <div class="obs-section">
                    <div class="obs-section-header">
                        <div class="obs-field-label">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line><polyline points="10 9 9 9 8 9"></polyline></svg>
                            Audited SQLite Query
                        </div>
                        <button type="button" class="btn-code-copy-sm" data-action="copy-snippet" title="Copy SQL code">
                            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                            <span>Copy SQL</span>
                        </button>
                    </div>
                    <pre class="obs-code-box">${formatAndHighlightSql(st.output.generated_sql)}</pre>
                </div>
                ${blueprintHtml}
            `;
        } else if (st.stage_number === 2 && st.output) {
            const rowCount = safeNumber(st.output.row_count, 0);
            const colCount = (st.output.columns || []).length;
            const execStatus = String(st.output.execution_status || 'SUCCESS');
            const isExecOk = execStatus === 'SUCCESS';
            outputArtifactHtml = `
                <div class="obs-section">
                    <div class="obs-section-header">
                        <div class="obs-field-label">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 14 14"></polyline></svg>
                            Execution Metrics &amp; Safety Verification
                        </div>
                    </div>
                    <div class="obs-metrics-grid">
                        <div class="obs-metric-card">
                            <span class="obs-metric-lbl">Status</span>
                            <span class="obs-metric-val" style="color:${isExecOk ? 'var(--emerald)' : 'var(--rose)'};">${escapeHtml(execStatus)}</span>
                        </div>
                        <div class="obs-metric-card">
                            <span class="obs-metric-lbl">Execution Time</span>
                            <span class="obs-metric-val">${escapeHtml(safeNumber(st.latency_ms, 0))} ms</span>
                        </div>
                        <div class="obs-metric-card">
                            <span class="obs-metric-lbl">Rows Extracted</span>
                            <span class="obs-metric-val">${escapeHtml(rowCount)} rows</span>
                        </div>
                        <div class="obs-metric-card">
                            <span class="obs-metric-lbl">Columns Extracted</span>
                            <span class="obs-metric-val">${escapeHtml(colCount)} columns</span>
                        </div>
                    </div>
                    <div class="obs-sub-banner" style="margin-top:4px;">
                        <strong>Safety Policies Enforced:</strong> <code>validate_readonly_sql</code> token barrier &bull; <code>PRAGMA query_only = ON;</code> engine lock &bull; SQLite authorizer &bull; ${st.healing_triggered ? '<span style="color:var(--amber);">Self-Healing Invoked</span>' : '<span style="color:var(--emerald);">Passed on 1st Attempt (0 Retries)</span>'}
                    </div>
                </div>
            `;
        } else if (st.stage_number === 3 && st.output) {
            const chartType = String(st.output.chart_type || 'none');
            const chartTitle = String(st.output.chart_title || 'Visualization');
            const xLabel = String(st.output.x_axis_label || st.output.x_axis_column || 'Category');
            const yLabel = String(st.output.y_axis_label || st.output.y_axis_column || 'Value');
            outputArtifactHtml = `
                <div class="obs-section">
                    <div class="obs-section-header">
                        <div class="obs-field-label">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="20" x2="18" y2="10"></line><line x1="12" y1="20" x2="12" y2="4"></line><line x1="6" y1="20" x2="6" y2="14"></line></svg>
                            Visualization Specification &amp; Grounded Axis Mapping
                        </div>
                    </div>
                    <div class="obs-metrics-grid">
                        <div class="obs-metric-card">
                            <span class="obs-metric-lbl">Chart Representation</span>
                            <span class="obs-metric-val" style="color:var(--accent); text-transform:uppercase;">${escapeHtml(chartType)}</span>
                        </div>
                        <div class="obs-metric-card">
                            <span class="obs-metric-lbl">Horizontal (X) Axis</span>
                            <span class="obs-metric-val" style="color:var(--accent);">${escapeHtml(xLabel)}</span>
                        </div>
                        <div class="obs-metric-card">
                            <span class="obs-metric-lbl">Vertical (Y) Axis</span>
                            <span class="obs-metric-val" style="color:var(--emerald);">${escapeHtml(yLabel)}</span>
                        </div>
                        <div class="obs-metric-card">
                            <span class="obs-metric-lbl">Chart Title</span>
                            <span class="obs-metric-val">${escapeHtml(chartTitle)}</span>
                        </div>
                    </div>
                    ${st.decision_logic ? `<div class="obs-sub-banner" style="margin-top:6px;"><strong>Specialist Grounding:</strong> ${escapeHtml(st.decision_logic)}</div>` : ''}
                </div>
            `;
        } else if (st.stage_number === 4 && st.output) {
            const headline = String(st.output.headline || 'Summary');
            const rec = String(st.output.recommendation || 'N/A');
            outputArtifactHtml = `
                <div class="obs-section">
                    <div class="obs-section-header">
                        <div class="obs-field-label">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line><polyline points="10 9 9 9 8 9"></polyline></svg>
                            Executive Insights Briefing
                        </div>
                    </div>
                    <div class="obs-insight-preview">
                        <div class="obs-insight-headline">${escapeHtml(headline)}</div>
                        <div class="obs-insight-rec">
                            <strong>Strategic Recommendation:</strong> ${escapeHtml(rec)}
                        </div>
                    </div>
                </div>
            `;
        } else if (st.output) {
            outputArtifactHtml = `
                <div class="obs-section">
                    <div class="obs-section-header">
                        <div class="obs-field-label">
                            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline><line x1="16" y1="13" x2="8" y2="13"></line><line x1="16" y1="17" x2="8" y2="17"></line><polyline points="10 9 9 9 8 9"></polyline></svg>
                            Stage Output Artifact
                        </div>
                        <button type="button" class="btn-code-copy-sm" data-action="copy-snippet" title="Copy artifact JSON">
                            <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                            <span>Copy JSON</span>
                        </button>
                    </div>
                    <pre class="obs-code-box">${escapeHtml(JSON.stringify(st.output, null, 2))}</pre>
                </div>
            `;
        }

        let handoffHtml = '';
        if (st.handoff) {
            handoffHtml = `
                <div class="obs-handoff-banner">
                    <span class="obs-handoff-icon">
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="9 18 15 12 9 6"></polyline></svg>
                        Handoff:
                    </span>
                    <span>${escapeHtml(st.handoff)}</span>
                </div>
            `;
        }

        card.innerHTML = `
            <div class="obs-stage-header">
                <div class="obs-stage-title-wrap">
                    <span class="obs-stage-badge">Stage ${escapeHtml(st.stage_number || (idx + 1))}</span>
                    <span class="obs-stage-title">${escapeHtml(st.stage_name || `Stage ${idx + 1}`)}</span>
                    <span class="obs-stage-model-badge">${escapeHtml(st.model || st.engine_mode || 'Rule Engine')}</span>
                </div>
                <span style="font-family:var(--font-mono); font-size:12px; color:var(--accent); font-weight:700;">${escapeHtml(safeNumber(st.latency_ms, 0))} ms</span>
            </div>
            <div class="obs-stage-body">
                <div class="obs-role-desc">
                    <strong>Agent Role:</strong> ${escapeHtml(st.agent_role || 'Executes autonomous pipeline subtask.')}
                </div>
                ${promptHtml}
                ${responseHtml}
                ${outputArtifactHtml}
                ${handoffHtml}
            </div>
        `;
        container.appendChild(card);
    });

    modal.style.display = 'flex';
    modalReturnFocus = document.activeElement;
    const closeBtn = modal.querySelector('.btn-modal-close');
    if (closeBtn) setTimeout(() => closeBtn.focus(), 0);
}

function closeObservabilityModal() {
    const modal = document.getElementById('observabilityModal');
    if (modal) modal.style.display = 'none';
    activeModalTraceData = null;
    if (modalReturnFocus && typeof modalReturnFocus.focus === 'function') {
        modalReturnFocus.focus();
    }
    modalReturnFocus = null;
}

function handleModalBackdropClick(event) {
    if (event.target && event.target.id === 'observabilityModal') {
        closeObservabilityModal();
    }
}

function copyTraceJSON() {
    if (!activeModalTraceData) return;
    copyTextToClipboard(JSON.stringify(activeModalTraceData, null, 2), () => {
        const btnText = document.getElementById('copyTraceText');
        if (btnText) {
            btnText.textContent = 'Copied!';
            setTimeout(() => { btnText.textContent = 'Copy JSON'; }, 2000);
        }
        showToast('Trace JSON copied to clipboard', 'success');
    });
}

function downloadTraceJSON() {
    if (!activeModalTraceData) return;
    const blob = new Blob([JSON.stringify(activeModalTraceData, null, 2)], { type: 'application/json' });
    const safeId = String(activeModalTraceData.trace_id || 'run').replace(/[^a-zA-Z0-9_-]/g, '_');
    downloadBlob(blob, `reportagent_trace_${safeId}.json`);
    showToast('Observability trace downloaded', 'success');
}

// --------------------------------------------------------------------------
// EVENT WIRING
// --------------------------------------------------------------------------
function initEventListeners() {
    const queryInput = document.getElementById('queryInput');
    if (queryInput) {
        queryInput.addEventListener('input', updateClearButtonState);
        queryInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                submitQuery();
            } else if (e.key === 'Escape') {
                if (queryInput.value.trim().length > 0) {
                    clearInputField();
                } else {
                    clearQuery();
                }
            }
        });
    }

    const datasetFilter = document.getElementById('datasetSearchFilter');
    if (datasetFilter) datasetFilter.addEventListener('input', filterDatasetRows);

    const historyFileInput = document.getElementById('historyFileInput');
    if (historyFileInput) historyFileInput.addEventListener('change', handleHistoryFileImport);

    const modal = document.getElementById('observabilityModal');
    if (modal) modal.addEventListener('click', handleModalBackdropClick);

    document.addEventListener('click', (event) => {
        const trigger = event.target && event.target.closest ? event.target.closest('[data-action]') : null;
        if (!trigger) return;
        const action = trigger.getAttribute('data-action');
        const historyId = trigger.getAttribute('data-history-id');

        switch (action) {
            case 'switch-tab': switchTab(trigger.getAttribute('data-tab')); break;
            case 'cycle-theme': cycleTheme(); break;
            case 'clear-workspace': clearQuery(); break;
            case 'clear-input': clearInputField(); break;
            case 'submit-query': submitQuery(); break;
            case 'set-query': setQuery(trigger.getAttribute('data-query') || ''); break;
            case 'chart-type': switchActiveChartType(trigger.getAttribute('data-type')); break;
            case 'open-live-trace': openLiveObservabilityModal(); break;
            case 'copy-sql': copySqlCode(); break;
            case 'export-preview-csv': exportPreviewToCSV(); break;
            case 'export-table-csv': exportCurrentTableToCSV(); break;
            case 'refresh-schema': loadSchema(); break;
            case 'export-history-json': exportHistoryJSON(); break;
            case 'export-history-csv': exportHistoryCSV(); break;
            case 'import-history': triggerImportHistory(); break;
            case 'clear-history': clearAllHistory(); break;
            case 'refresh-history': loadHistory(); break;
            case 'test-llm': testLlmApi(); break;
            case 'test-pipeline': testPipelineHealth(); break;
            case 'refresh-diagnostics': loadDiagnostics(); break;
            case 'copy-console': copyConsoleLogs(); break;
            case 'clear-console': clearConsoleLogs(); break;
            case 'obs-view': setObservabilityViewMode(trigger.getAttribute('data-mode')); break;
            case 'select-stage': selectObservabilityStage(Number(trigger.getAttribute('data-stage-index') || 0)); break;
            case 'copy-snippet': copySnippetText(trigger); break;
            case 'copy-trace': copyTraceJSON(); break;
            case 'download-trace': downloadTraceJSON(); break;
            case 'close-modal': closeObservabilityModal(); break;
            case 'rerun-query': {
                const record = currentHistoryRecords.find(r => String(r.history_id) === String(historyId));
                if (record) reRunQuery(record.user_query);
                break;
            }
            case 'open-trace': openObservabilityModal(Number(historyId)); break;
            case 'download-run': downloadSingleRunJSON(Number(historyId)); break;
            default: break;
        }
    });

    document.addEventListener('keydown', (event) => {
        const stepCard = event.target && event.target.closest ? event.target.closest('.obs-step-card') : null;
        if (stepCard && (event.key === 'Enter' || event.key === ' ')) {
            event.preventDefault();
            selectObservabilityStage(Number(stepCard.getAttribute('data-stage-index') || 0));
        }
    });

    window.addEventListener('keydown', (e) => {
        const modal = document.getElementById('observabilityModal');
        if (!modal || modal.style.display === 'none') return;

        if (e.key === 'Escape') {
            closeObservabilityModal();
        } else if (e.key === 'Tab') {
            const focusable = Array.from(modal.querySelectorAll(
                'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
            )).filter(el => !el.disabled && el.offsetParent !== null);
            if (focusable.length > 0) {
                const first = focusable[0];
                const last = focusable[focusable.length - 1];
                if (e.shiftKey && document.activeElement === first) {
                    e.preventDefault();
                    last.focus();
                } else if (!e.shiftKey && document.activeElement === last) {
                    e.preventDefault();
                    first.focus();
                }
            }
        } else if (e.key === '1') {
            selectObservabilityStage(0);
        } else if (e.key === '2') {
            selectObservabilityStage(1);
        } else if (e.key === '3') {
            selectObservabilityStage(2);
        } else if (e.key === '4') {
            selectObservabilityStage(3);
        } else if (e.key === '0' || (e.key && e.key.toLowerCase() === 'a')) {
            setObservabilityViewMode(activeObservabilityViewMode === 'tabs' ? 'all' : 'tabs');
        }
    });
}

function initApp() {
    initTheme();
    initEventListeners();
    updateClearButtonState();
    loadDiagnostics(true);
    logToConsole('info', 'ReportAgent system initialized.');
    logToConsole('info', 'Diagnostic and API health verification probe engine online.');
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initApp);
} else {
    initApp();
}
