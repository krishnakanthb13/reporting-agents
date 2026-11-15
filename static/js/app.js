// ==========================================================================
        // CYCLIC THEMES SYSTEM: 2 Dark & 2 Light
        // ==========================================================================
        const THEMES = [
            { id: 'theme-obsidian', name: 'Dark Obsidian', dotColor: '#3b82f6', isDark: true },
            { id: 'theme-midnight', name: 'Midnight Cyber', dotColor: '#06b6d4', isDark: true },
            { id: 'theme-clean-light', name: 'Clean Light', dotColor: '#2563eb', isDark: false },
            { id: 'theme-warm-paper', name: 'Warm Paper', dotColor: '#d97706', isDark: false }
        ];

        let currentThemeIndex = 0;

        function initTheme() {
            const savedTheme = localStorage.getItem('reportagent_theme');
            const foundIdx = THEMES.findIndex(t => t.id === savedTheme);
            if (foundIdx !== -1) currentThemeIndex = foundIdx;
            applyTheme(THEMES[currentThemeIndex]);
        }

        function cycleTheme() {
            currentThemeIndex = (currentThemeIndex + 1) % THEMES.length;
            const newTheme = THEMES[currentThemeIndex];
            applyTheme(newTheme);
            localStorage.setItem('reportagent_theme', newTheme.id);
            showToast(`Theme switched to: ${newTheme.name}`);
        }

        function applyTheme(theme) {
            document.documentElement.setAttribute('data-theme', theme.id);
            document.getElementById('themeLabel').innerText = theme.name;
            document.getElementById('themeDot').style.background = theme.dotColor;

            // Re-render open charts to adapt tick and grid lines to the new theme
            updateChartTheme(theme.isDark);
        }

        function updateChartTheme(isDark) {
            const tickColor = isDark ? '#94a3b8' : '#475569';
            const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
            const legendColor = isDark ? '#cbd5e1' : '#1e293b';

            [currentChartInstance, dashCategoryChart, dashSegmentChart].forEach(chart => {
                if (chart && chart.options) {
                    if (chart.options.scales && chart.options.scales.x) {
                        chart.options.scales.x.ticks.color = tickColor;
                        chart.options.scales.x.grid.color = gridColor;
                    }
                    if (chart.options.scales && chart.options.scales.y) {
                        chart.options.scales.y.ticks.color = tickColor;
                        chart.options.scales.y.grid.color = gridColor;
                    }
                    if (chart.options.plugins && chart.options.plugins.legend) {
                        chart.options.plugins.legend.labels.color = legendColor;
                    }
                    chart.update();
                }
            });
        }

        // ==========================================================================
        // APPLICATION STATE & CONTROLS
        // ==========================================================================
        let currentChartInstance = null;
        let dashCategoryChart = null;
        let dashSegmentChart = null;
        let lastQueryResultData = null;
        let currentTableData = { table: 'customers', columns: [], rows: [], column_metadata: [], table_counts: {} };
        let activeDatasetTable = 'customers';

        // Toast notification system
        function showToast(message, type = 'info') {
            const container = document.getElementById('toastContainer');
            const toast = document.createElement('div');
            toast.className = 'toast';
            const iconColor = type === 'success' ? 'var(--emerald)' : (type === 'error' ? 'var(--rose)' : 'var(--accent)');
            toast.innerHTML = `
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="${iconColor}" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>
                <span>${message}</span>
            `;
            container.appendChild(toast);
            setTimeout(() => {
                toast.style.opacity = '0';
                toast.style.transform = 'translateY(8px)';
                toast.style.transition = 'all 0.25s ease';
                setTimeout(() => toast.remove(), 250);
            }, 3000);
        }

        function switchTab(tabId) {
            document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            
            const activeBtn = Array.from(document.querySelectorAll('.tab-btn')).find(b => 
                b.getAttribute('data-tab') === tabId ||
                b.getAttribute('onclick')?.includes(tabId) ||
                b.textContent.toLowerCase().includes(tabId)
            );
            if (activeBtn) activeBtn.classList.add('active');
            
            const target = document.getElementById('tab-' + tabId);
            if (target) target.classList.add('active');

            if (tabId === 'datasets') loadDataset(activeDatasetTable);
            if (tabId === 'schema') loadSchema();
            if (tabId === 'dashboard') loadDashboard();
            if (tabId === 'history') loadHistory();
            if (tabId === 'diagnostics') loadDiagnostics();
        }

        let currentAbortController = null;
        let lastFormattedSql = '';

        function formatAndHighlightSql(sql) {
            if (!sql || sql.trim() === '' || sql === '-- SQL') {
                lastFormattedSql = '-- SQL';
                return '<span style="color:var(--text-muted);">-- SQL</span>';
            }
            let formatted = sql.trim();
            // If single-line, perform multi-line clause formatting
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

            lastFormattedSql = formatted;

            // HTML escape before applying syntax highlighting spans
            let safe = escapeHtml(formatted);

            // Comments
            safe = safe.replace(/(--.*$)/gm, '<span class="sql-cmt">$1</span>');
            // Strings
            safe = safe.replace(/('([^'\\]|\\.)*')/g, '<span class="sql-str">$1</span>');
            // Functions
            safe = safe.replace(/\b(COUNT|SUM|AVG|MIN|MAX|ROUND|STRFTIME|DATETIME|DATE|COALESCE|DISTINCT|IFNULL)\b(?=\s*\()/gi, '<span class="sql-fn">$1</span>');
            // Keywords
            const kws = [
                'SELECT', 'FROM', 'LEFT JOIN', 'RIGHT JOIN', 'INNER JOIN', 'CROSS JOIN',
                'JOIN', 'ON', 'WHERE', 'GROUP BY', 'HAVING', 'ORDER BY', 'LIMIT', 'OFFSET',
                'UNION', 'WITH', 'AS', 'AND', 'OR', 'NOT', 'IN', 'LIKE', 'IS', 'NULL',
                'DESC', 'ASC', 'BETWEEN', 'CASE', 'WHEN', 'THEN', 'ELSE', 'END', 'ALL'
            ];
            kws.forEach(kw => {
                const re = new RegExp(`\\b(${kw})\\b`, 'gi');
                safe = safe.replace(re, '<span class="sql-kw">$1</span>');
            });

            return safe;
        }

        // Dynamic visual state for clear buttons
        function updateClearButtonState() {
            const query = (document.getElementById('queryInput').value || '').trim();
            const hasResults = document.getElementById('queryResultArea').style.display !== 'none';
            const inlineBtn = document.getElementById('inlineClearBtn');
            const headerClearBtn = document.getElementById('btnHeaderClear');
            const searchClearBtn = document.getElementById('btnSearchClear');

            if (inlineBtn) {
                inlineBtn.style.display = query.length > 0 ? 'flex' : 'none';
            }

            const hasActiveContent = query.length > 0 || hasResults;
            [headerClearBtn, searchClearBtn].forEach(btn => {
                if (btn) {
                    if (hasActiveContent) {
                        btn.classList.add('has-data');
                    } else {
                        btn.classList.remove('has-data');
                    }
                }
            });
        }

        function handleQueryInputChange(val) {
            updateClearButtonState();
        }

        // Fast in-field text clear
        function clearInputField() {
            const input = document.getElementById('queryInput');
            input.value = '';
            updateClearButtonState();
            input.focus();
        }

        // --- ENHANCED COMPREHENSIVE CLEAR DATA & WORKSPACE RESET ---
        function clearQuery() {
            // 1. Abort any running agent request if in-flight
            if (currentAbortController) {
                currentAbortController.abort();
                currentAbortController = null;
            }

            // 2. Clear query input
            const queryInput = document.getElementById('queryInput');
            queryInput.value = '';

            // 3. Smoothly animate out and hide results container
            const resultsArea = document.getElementById('queryResultArea');
            if (resultsArea && resultsArea.style.display !== 'none') {
                resultsArea.style.opacity = '0';
                resultsArea.style.transform = 'translateY(6px)';
                resultsArea.style.transition = 'opacity 0.2s ease, transform 0.2s ease';
                setTimeout(() => {
                    resultsArea.style.display = 'none';
                    resultsArea.style.opacity = '1';
                    resultsArea.style.transform = 'translateY(0)';
                }, 200);
            }

            // 4. Reset pipeline stage pills back to neutral idle
            const pills = [document.getElementById('step1'), document.getElementById('step2'), document.getElementById('step3'), document.getElementById('step4')];
            pills.forEach(p => { 
                p.className = 'stage-pill';
                p.classList.remove('working', 'completed');
            });

            // 5. Hide spinner
            document.getElementById('submitSpinner').style.display = 'none';

            // 6. Destroy chart instance
            if (currentChartInstance) {
                currentChartInstance.destroy();
                currentChartInstance = null;
            }
            activeVizData = null;
            const chartSwitcher = document.getElementById('chartTypeSwitcher');
            if (chartSwitcher) chartSwitcher.style.display = 'none';
            const chartSub = document.getElementById('chartCardSubtitle');
            if (chartSub) chartSub.textContent = 'Generated interactive representation';

            // 7. Clear previews, metrics, and SQL code
            lastFormattedSql = '';
            document.getElementById('sqlOutput').innerHTML = '<span style="color:var(--text-muted);">-- SQL</span>';
            document.getElementById('previewTableHead').innerHTML = '';
            document.getElementById('previewTableBody').innerHTML = '';
            document.getElementById('rowCountPreview').innerText = '0';
            document.getElementById('execTimeBadge').innerText = '0 ms';
            document.getElementById('retryBadge').innerText = '0 Retries';
            lastQueryResultData = null;
            currentLiveTrace = null;
            const btnLiveTrace = document.getElementById('btnLiveTrace');
            if (btnLiveTrace) btnLiveTrace.style.display = 'none';

            // 8. Update button states
            updateClearButtonState();

            // 9. Feedback toast and refocus
            showToast('Workspace cleared. Ready for a new question.', 'info');
            queryInput.focus();
        }

        function setQuery(text) {
            document.getElementById('queryInput').value = text;
            updateClearButtonState();
            submitQuery();
        }

        async function submitQuery() {
            const query = document.getElementById('queryInput').value.trim();
            if (!query) return;

            // Abort prior in-flight request if any
            if (currentAbortController) {
                currentAbortController.abort();
            }
            currentAbortController = new AbortController();

            const pills = [document.getElementById('step1'), document.getElementById('step2'), document.getElementById('step3'), document.getElementById('step4')];
            pills.forEach(p => { p.className = 'stage-pill working'; });
            document.getElementById('submitSpinner').style.display = 'inline-block';
            updateClearButtonState();

            try {
                const res = await fetch('/api/ask', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ query: query }),
                    signal: currentAbortController.signal
                });
                const data = await res.json();
                
                pills.forEach(p => { p.className = 'stage-pill completed'; });
                lastQueryResultData = data;
                renderQueryResult(data);
                showToast('Agent pipeline completed successfully', 'success');
                updateClearButtonState();
            } catch (err) {
                if (err.name === 'AbortError') {
                    console.log('Query execution aborted by user');
                    return;
                }
                showToast('Query error: ' + err.message, 'error');
                pills.forEach(p => { p.className = 'stage-pill'; });
            } finally {
                document.getElementById('submitSpinner').style.display = 'none';
            }
        }

        function renderQueryResult(data) {
            document.getElementById('queryResultArea').style.display = 'block';

            currentLiveTrace = data.observability_trace || null;
            const btnLiveTrace = document.getElementById('btnLiveTrace');
            if (btnLiveTrace) {
                btnLiveTrace.style.display = currentLiveTrace ? 'inline-flex' : 'none';
            }

            // Insights
            document.getElementById('insightHeadline').innerText = data.insights.headline || "Executive Summary";
            const ul = document.getElementById('insightList');
            ul.innerHTML = '';
            (data.insights.takeaways || []).forEach(t => {
                const li = document.createElement('li');
                li.innerHTML = t.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
                ul.appendChild(li);
            });
            document.getElementById('insightRec').innerHTML = '<strong>Action Recommendation:</strong> ' + (data.insights.recommendation || 'No specific action required.');

            // SQL & Performance
            document.getElementById('sqlOutput').innerHTML = formatAndHighlightSql(data.sql);
            document.getElementById('execTimeBadge').innerText = data.execution_time_ms + ' ms';
            document.getElementById('retryBadge').innerText = (data.retries || 0) + ' Retries';
            document.getElementById('rowCountPreview').innerText = data.row_count;

            // Render Preview Table
            const thead = document.getElementById('previewTableHead');
            thead.innerHTML = '';
            data.columns.forEach(col => {
                const th = document.createElement('th');
                th.innerText = col;
                thead.appendChild(th);
            });

            const tbody = document.getElementById('previewTableBody');
            tbody.innerHTML = '';
            (data.rows || []).slice(0, 15).forEach(r => {
                const tr = document.createElement('tr');
                data.columns.forEach(col => {
                    const td = document.createElement('td');
                    td.innerText = r[col] !== null ? r[col] : '—';
                    tr.appendChild(td);
                });
                tbody.appendChild(tr);
            });

            // Render Chart
            renderChart(data.viz);
        }

        let activeVizData = null;

        function renderChart(viz) {
            const ctx = document.getElementById('agentChart').getContext('2d');
            if (currentChartInstance) currentChartInstance.destroy();

            const switcher = document.getElementById('chartTypeSwitcher');

            if (!viz || !viz.labels || viz.labels.length === 0) {
                document.getElementById('chartTypeBadge').innerText = 'NO DATA';
                if (switcher) switcher.style.display = 'none';
                return;
            }

            activeVizData = JSON.parse(JSON.stringify(viz));
            const currentChartType = viz.chart_type || 'bar';

            // Show and update Chart Type Switcher
            if (switcher) {
                switcher.style.display = 'inline-flex';
                ['bar', 'line', 'doughnut'].forEach(t => {
                    const btn = document.getElementById(`btnChart${t.charAt(0).toUpperCase() + t.slice(1)}`);
                    if (btn) btn.classList.toggle('active', currentChartType === t);
                });
            }

            document.getElementById('chartTypeBadge').innerText = currentChartType.toUpperCase();
            document.getElementById('chartCardTitle').innerText = viz.title || 'Data Visualization';

            const sub = document.getElementById('chartCardSubtitle');
            if (sub) {
                if (viz.x_axis_label && viz.y_axis_label) {
                    sub.innerHTML = `<span style="color:var(--accent); font-weight:600;">X:</span> ${escapeHtml(viz.x_axis_label)} &bull; <span style="color:var(--emerald); font-weight:600;">Y:</span> ${escapeHtml(viz.y_axis_label)}`;
                } else {
                    sub.textContent = 'Generated interactive representation';
                }
            }

            const isDark = THEMES[currentThemeIndex].isDark;
            const tickColor = isDark ? '#94a3b8' : '#475569';
            const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
            const legendColor = isDark ? '#cbd5e1' : '#1e293b';

            // Format datasets
            let datasets = JSON.parse(JSON.stringify(viz.datasets || []));
            if (currentChartType === 'doughnut') {
                const colors = [
                    '#3b82f6', '#10b981', '#f59e0b', '#ef4444', 
                    '#8b5cf6', '#0ea5e9', '#ec4899', '#22c55e'
                ];
                datasets = datasets.slice(0, 1).map(ds => ({
                    ...ds,
                    backgroundColor: colors.slice(0, viz.labels.length),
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

            const isHorizontal = !!viz.horizontal && currentChartType === 'bar';

            currentChartInstance = new Chart(ctx, {
                type: currentChartType,
                data: {
                    labels: viz.labels,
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
                                text: isHorizontal ? (viz.y_axis_label || 'Value') : (viz.x_axis_label || 'Category'),
                                color: tickColor,
                                font: { family: 'Inter', size: 11, weight: 600 }
                            },
                            ticks: { color: tickColor, font: { family: 'Inter', size: 11 } }, 
                            grid: { color: gridColor } 
                        },
                        y: { 
                            title: {
                                display: true,
                                text: isHorizontal ? (viz.x_axis_label || 'Category') : (viz.y_axis_label || 'Value'),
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
            activeVizData.chart_type = newType;
            activeVizData.horizontal = false;
            renderChart(activeVizData);
            showToast(`Switched chart representation to ${newType.toUpperCase()}`, 'info');
        }

        function copySqlCode() {
            const sql = lastFormattedSql || document.getElementById('sqlOutput').textContent;
            navigator.clipboard.writeText(sql).then(() => {
                const label = document.getElementById('copySqlText');
                label.innerText = 'Copied!';
                showToast('Formatted SQL query copied to clipboard', 'success');
                setTimeout(() => { label.innerText = 'Copy'; }, 2000);
            });
        }

        function exportPreviewToCSV() {
            if (!lastQueryResultData || !lastQueryResultData.rows || lastQueryResultData.rows.length === 0) {
                showToast('No data to export', 'error');
                return;
            }
            downloadCsv(lastQueryResultData.columns, lastQueryResultData.rows, 'report_agent_extract.csv');
            showToast('CSV export downloaded', 'success');
        }

        // --- REQUIREMENT 2: DATA SETS BUTTONS & HEADER METADATA ---
        async function loadDataset(tableName) {
            activeDatasetTable = tableName;
            const res = await fetch(`/api/datasets?table=${tableName}&limit=100`);
            const data = await res.json();
            currentTableData = data;
            
            // 1. Render Table Navigation Buttons with Row Counts
            renderTableButtons(data.available_tables, data.table_counts, tableName);

            // 2. Render Table Metadata Banner
            const pkCol = (data.column_metadata.find(c => c.pk) || {}).name || 'None';
            document.getElementById('metaTableActive').innerText = tableName;
            document.getElementById('metaRowsCount').innerText = Number(data.total_records).toLocaleString();
            document.getElementById('metaColsCount').innerText = data.columns.length;
            document.getElementById('metaPkName').innerText = pkCol;

            document.getElementById('datasetSearchFilter').value = '';
            document.getElementById('filteredCountNotice').style.display = 'none';

            // 3. Render Rich Columns & Data Rows
            renderDatasetTable(data.columns, data.rows, data.column_metadata, data.foreign_keys);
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
                btn.onclick = () => loadDataset(tbl);
                btn.innerHTML = `
                    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="flex-shrink:0;"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><line x1="3" y1="9" x2="21" y2="9"></line><line x1="3" y1="15" x2="21" y2="15"></line><line x1="9" y1="3" x2="9" y2="21"></line></svg>
                    <span>${tbl}</span>
                    <span class="table-badge-count">${Number(count).toLocaleString()} rows</span>
                `;
                container.appendChild(btn);
            });
        }

        function renderDatasetTable(columns, rows, colMetadata = [], foreignKeys = []) {
            const thead = document.getElementById('datasetTableHead');
            thead.innerHTML = '';
            
            // Map foreign keys by from_column
            const fkMap = {};
            (foreignKeys || []).forEach(fk => { fkMap[fk.from_column] = fk; });

            // Map metadata by column name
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
                    tagHtml = `<span class="th-tag th-tag-fk" title="Foreign Key -> ${fk.to_table}.${fk.to_column}">FK</span>`;
                }

                th.innerHTML = `
                    <div class="th-title-row">
                        <span class="th-name">${col}</span>
                        ${tagHtml}
                    </div>
                    <div class="th-meta-sub">
                        <span>${meta.type}</span>
                        ${meta.notnull ? '<span style="color:var(--amber);">• req</span>' : ''}
                    </div>
                `;
                thead.appendChild(th);
            });

            const tbody = document.getElementById('datasetTableBody');
            tbody.innerHTML = '';
            rows.forEach(r => {
                const tr = document.createElement('tr');
                columns.forEach(col => {
                    const td = document.createElement('td');
                    td.innerText = r[col] !== null ? r[col] : '—';
                    tr.appendChild(td);
                });
                tbody.appendChild(tr);
            });
        }

        function filterDatasetRows() {
            const q = document.getElementById('datasetSearchFilter').value.toLowerCase().trim();
            if (!currentTableData || !currentTableData.rows) return;

            if (!q) {
                renderDatasetTable(currentTableData.columns, currentTableData.rows, currentTableData.column_metadata, currentTableData.foreign_keys);
                document.getElementById('filteredCountNotice').style.display = 'none';
                return;
            }

            const filtered = currentTableData.rows.filter(row => {
                return Object.values(row).some(val => String(val).toLowerCase().includes(q));
            });

            renderDatasetTable(currentTableData.columns, filtered, currentTableData.column_metadata, currentTableData.foreign_keys);
            const notice = document.getElementById('filteredCountNotice');
            notice.style.display = 'inline';
            notice.innerText = `Filtered: ${filtered.length} of ${currentTableData.rows.length} rows`;
        }

        function exportCurrentTableToCSV() {
            if (!currentTableData || !currentTableData.rows || currentTableData.rows.length === 0) {
                showToast('No data in table to export', 'error');
                return;
            }
            downloadCsv(currentTableData.columns, currentTableData.rows, `${currentTableData.table}_dataset.csv`);
            showToast(`${currentTableData.table}.csv downloaded`, 'success');
        }

        function downloadCsv(columns, rows, filename) {
            const header = columns.join(',');
            const body = rows.map(r => columns.map(c => {
                let cell = r[c] === null || r[c] === undefined ? '' : String(r[c]);
                if (cell.includes(',') || cell.includes('"') || cell.includes('\n')) {
                    cell = `"${cell.replace(/"/g, '""')}"`;
                }
                return cell;
            }).join(',')).join('\n');

            const blob = new Blob([header + '\n' + body], { type: 'text/csv;charset=utf-8;' });
            const link = document.createElement('a');
            link.href = URL.createObjectURL(blob);
            link.setAttribute('download', filename);
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
        }

        // --- REQUIREMENT 3: METADATA & SCHEMA (PARENT & CHILD LINKED COLUMNS) ---
        async function loadSchema() {
            const res = await fetch('/api/schema');
            const schema = await res.json();
            const container = document.getElementById('schemaContainer');
            container.innerHTML = '';

            for (const [tbl, info] of Object.entries(schema)) {
                const box = document.createElement('div');
                box.className = 'schema-table-card';

                const pkCols = info.columns.filter(c => c.pk).map(c => c.name);
                const pkLabel = pkCols.length ? pkCols.join(', ') : 'None';

                // 1. Outgoing Relations: This table is Child -> Points to Parent
                let outgoingFksHtml = '';
                if (info.foreign_keys && info.foreign_keys.length > 0) {
                    outgoingFksHtml = info.foreign_keys.map(f => `
                        <div class="relation-chip child-to-parent">
                            <span>Child: <strong>${f.from_column}</strong></span>
                            <span>──►</span>
                            <span>Parent: <strong>${f.to_table}</strong>(${f.to_column})</span>
                        </div>
                    `).join('');
                } else {
                    outgoingFksHtml = '<span style="font-size:12px; color:var(--text-muted);">No outgoing foreign key dependencies (Root Parent Entity)</span>';
                }

                // 2. Incoming Relations: This table is Parent -> Referenced by Children
                let incomingFksHtml = '';
                if (info.referenced_by && info.referenced_by.length > 0) {
                    incomingFksHtml = info.referenced_by.map(r => `
                        <div class="relation-chip parent-to-children">
                            <span>Parent: <strong>${r.parent_column}</strong></span>
                            <span>◄──</span>
                            <span>Linked Child: <strong>${r.child_table}</strong>(${r.child_column})</span>
                        </div>
                    `).join('');
                } else {
                    incomingFksHtml = '<span style="font-size:12px; color:var(--text-muted);">No external tables reference this entity as parent</span>';
                }

                // 3. Columns List as a structured schema table
                const fkFromCols = (info.foreign_keys || []).map(f => f.from_column);
                const colsTableRows = info.columns.map(c => {
                    let constraintBadge = '<span style="color:var(--text-muted); font-size:11px;">—</span>';
                    let lineageHtml = '<span style="color:var(--text-muted); font-size:11px;">None</span>';
                    let keyIcon = '';

                    if (c.pk) {
                        constraintBadge = '<span class="th-tag th-tag-pk">PRIMARY KEY</span>';
                        keyIcon = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color:var(--amber); margin-right:5px; vertical-align:middle; flex-shrink:0;"><circle cx="7.5" cy="15.5" r="5.5"></circle><path d="m21 2-9.6 9.6"></path><path d="m15.5 7.5 3 3"></path></svg>`;

                        // Check if referenced as parent by child tables
                        const children = (info.referenced_by || []).filter(r => r.parent_column === c.name);
                        if (children.length > 0) {
                            lineageHtml = children.map(r => `
                                <span class="relation-chip parent-to-children" style="font-size:11px; padding:2px 7px; margin:2px 4px 2px 0;">
                                    <span>◄ ${r.child_table}.${r.child_column}</span>
                                </span>
                            `).join('');
                        }
                    } else if (fkFromCols.includes(c.name)) {
                        const target = info.foreign_keys.find(f => f.from_column === c.name);
                        constraintBadge = '<span class="th-tag th-tag-fk">FOREIGN KEY</span>';
                        keyIcon = `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color:var(--cyan); margin-right:5px; vertical-align:middle; flex-shrink:0;"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path></svg>`;
                        if (target) {
                            lineageHtml = `
                                <span class="relation-chip child-to-parent" style="font-size:11px; padding:2px 7px; margin:2px 4px 2px 0;">
                                    <span>➜ ${target.to_table}.${target.to_column}</span>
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
                            <td style="color:var(--text-muted); font-family:var(--font-mono); font-size:11px; width:45px;">${c.cid + 1}</td>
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
                            <span>${tbl}</span>
                            <span class="badge-pill" style="font-size:11px; font-weight:normal;">${Number(info.total_rows).toLocaleString()} rows</span>
                        </div>
                        <div style="font-size:12.5px; color:var(--text-muted);">
                            Primary Key (Parent Identity): <strong style="color:var(--amber);">${pkLabel}</strong>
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
        }

        // --- DASHBOARD ---
        async function loadDashboard() {
            const res = await fetch('/api/dashboard');
            const data = await res.json();

            document.getElementById('kpiRev').innerText = '$' + Number(data.kpis.total_revenue).toLocaleString();
            document.getElementById('kpiCust').innerText = Number(data.kpis.total_customers).toLocaleString();
            document.getElementById('kpiActive').innerText = data.kpis.active_rate_pct + '%';
            document.getElementById('kpiCsat').innerText = data.kpis.avg_csat + ' / 5.0';

            const isDark = THEMES[currentThemeIndex].isDark;
            const tickColor = isDark ? '#94a3b8' : '#475569';
            const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
            const legendColor = isDark ? '#cbd5e1' : '#1e293b';

            // Chart 1: Revenue by Category
            const ctxCat = document.getElementById('dashChartCategory').getContext('2d');
            if (dashCategoryChart) dashCategoryChart.destroy();
            dashCategoryChart = new Chart(ctxCat, {
                type: 'bar',
                data: {
                    labels: data.charts.category_revenue.map(c => c.category),
                    datasets: [{
                        label: 'Revenue ($)',
                        data: data.charts.category_revenue.map(c => c.revenue),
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

            // Chart 2: Customer Segments
            const ctxSeg = document.getElementById('dashChartSegment').getContext('2d');
            if (dashSegmentChart) dashSegmentChart.destroy();
            dashSegmentChart = new Chart(ctxSeg, {
                type: 'doughnut',
                data: {
                    labels: data.charts.segment_counts.map(s => s.segment),
                    datasets: [{
                        data: data.charts.segment_counts.map(s => s.count),
                        backgroundColor: ['#10b981', '#3b82f6', '#f59e0b'],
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

        // --- HISTORY STATE & ACTIONS ---
        let currentHistoryRecords = [];

        async function loadHistory() {
            try {
                const res = await fetch('/api/history?limit=100');
                currentHistoryRecords = await res.json();
                const tbody = document.getElementById('historyTableBody');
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
                        <td style="color:var(--text-muted); font-family:var(--font-mono); font-size:12px;">${h.history_id}</td>
                        <td class="history-query-cell">${escapeHtml(h.user_query)}</td>
                        <td><span class="badge-pill" style="background:${isSuccess ? 'var(--emerald-bg)' : 'var(--rose-bg)'}; color:${isSuccess ? 'var(--emerald)' : 'var(--rose)'}; border-color:${isSuccess ? 'rgba(16,185,129,0.3)' : 'rgba(244,63,94,0.3)'};">${h.execution_status}</span></td>
                        <td style="font-family:var(--font-mono); font-size:12px; white-space:nowrap;">${h.execution_time_ms} ms</td>
                        <td>${h.row_count}</td>
                        <td class="history-summary-cell">${escapeHtml(h.summary_insights || '—')}</td>
                        <td style="color:var(--text-muted); font-size:11px; white-space:nowrap;">${h.created_at}</td>
                        <td class="history-actions-cell">
                            <div style="display:flex; gap:6px; align-items:center; justify-content:flex-end;">
                                <button class="btn-table-action" onclick="reRunQuery('${escapeJs(h.user_query)}')" title="Re-run this question in Ask Question">
                                    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>
                                    <span>Run</span>
                                </button>
                                <button class="btn-table-action" onclick="openObservabilityModal(${h.history_id})" title="Inspect multi-agent prompts, execution telemetry, and pipeline handoffs">
                                    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"></circle><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"></path></svg>
                                    <span>Trace</span>
                                </button>
                                <button class="btn-table-action" onclick="downloadSingleRunJSON(${h.history_id})" title="Download this query run as JSON">
                                    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="15"></line></svg>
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
                const jsonStr = JSON.stringify(data, null, 2);
                const blob = new Blob([jsonStr], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                const now = new Date();
                const dateStr = now.toISOString().replace(/[:.]/g, '-').slice(0, 19);
                a.href = url;
                a.download = `reportagent_history_${dateStr}.json`;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                URL.revokeObjectURL(url);
                showToast(`Downloaded ${data.total_records} history runs as JSON`, 'success');
            } catch (err) {
                showToast(`Export failed: ${err.message}`, 'error');
            }
        }

        async function exportHistoryCSV() {
            try {
                window.location.href = '/api/history/export?format=csv';
                showToast('Downloading query history as CSV...', 'info');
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
                    const result = await res.json();

                    if (res.ok && result.success) {
                        showToast(result.message, 'success');
                        if (typeof logToConsole === 'function') {
                            logToConsole('success', `Imported ${result.imported_count} history runs from file "${file.name}".`);
                        }
                        loadHistory();
                    } else {
                        showToast(`Import failed: ${result.detail || result.message}`, 'error');
                        if (typeof logToConsole === 'function') {
                            logToConsole('error', `Import error: ${result.detail || result.message}`);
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
                const item = currentHistoryRecords.find(r => r.history_id === historyId);
                let recordToExport = item;
                if (!recordToExport) {
                    const res = await fetch(`/api/history/${historyId}`);
                    recordToExport = await res.json();
                }
                const exportObj = {
                    "export_version": "1.0",
                    "app": "ReportAgent",
                    "exported_at": new Date().toISOString(),
                    "record": recordToExport
                };
                const jsonStr = JSON.stringify(exportObj, null, 2);
                const blob = new Blob([jsonStr], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `query_run_${historyId}.json`;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                URL.revokeObjectURL(url);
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
                const result = await res.json();
                if (res.ok && result.success) {
                    showToast('Query history cleared', 'success');
                    if (typeof logToConsole === 'function') {
                        logToConsole('warn', 'Query history database table cleared by user.');
                    }
                    loadHistory();
                } else {
                    showToast(`Clear failed: ${result.detail || result.message}`, 'error');
                }
            } catch (err) {
                showToast(`Failed to clear history: ${err.message}`, 'error');
            }
        }

        function escapeHtml(str) {
            return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
        }

        function escapeJs(str) {
            return String(str).replace(/'/g, "\\'").replace(/"/g, '\\"');
        }

        // ==========================================================================
        // SYSTEM & API STATUS (DIAGNOSTICS & VERIFICATION)
        // ==========================================================================
        function logToConsole(type, msg) {
            const consoleBox = document.getElementById('diagnosticConsole');
            if (!consoleBox) return;

            const now = new Date();
            const timeStr = now.toTimeString().split(' ')[0] + '.' + String(now.getMilliseconds()).padStart(3, '0');
            
            const badgeClass = type === 'success' ? 'console-badge-success' :
                               (type === 'error' ? 'console-badge-error' :
                               (type === 'warn' ? 'console-badge-warn' : 'console-badge-info'));
            const badgeText = type.toUpperCase();

            const line = document.createElement('div');
            line.className = 'console-line';
            line.innerHTML = `
                <span class="console-time">[${timeStr}]</span>
                <span class="console-badge ${badgeClass}">${badgeText}</span>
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
            const text = consoleBox.innerText;
            navigator.clipboard.writeText(text).then(() => {
                const btnText = document.getElementById('copyConsoleBtnText');
                if (btnText) {
                    btnText.innerText = 'Copied!';
                    setTimeout(() => btnText.innerText = 'Copy Logs', 1500);
                }
                showToast('Console logs copied to clipboard', 'success');
            }).catch(() => {
                showToast('Failed to copy logs to clipboard', 'error');
            });
        }

        async function loadDiagnostics(silent = false) {
            try {
                const res = await fetch('/api/diagnostics');
                if (!res.ok) throw new Error(`HTTP ${res.status}`);
                const data = await res.json();

                // 1. Header Status Pill
                const dot = document.getElementById('headerStatusDot');
                const text = document.getElementById('headerStatusText');
                if (dot && text) {
                    dot.className = 'status-indicator-dot';
                    if (data.llm.api_key_configured) {
                        dot.classList.add('online');
                        text.innerHTML = 'Gemini LLM Active';
                        text.title = `Model: ${data.llm.model} | Key: ${data.llm.masked_key}`;
                    } else {
                        dot.classList.add('heuristic');
                        text.innerHTML = 'Mode: Offline Heuristics';
                        text.title = 'Offline Semantic & Heuristic Engine Active (Zero-Config)';
                    }
                }

                // 2. Card 1: LLM Engine Details
                const badgeLlm = document.getElementById('diagLlmBadge');
                if (badgeLlm) {
                    if (data.llm.api_key_configured) {
                        badgeLlm.textContent = 'API Key Configured';
                        badgeLlm.style.color = 'var(--emerald)';
                        badgeLlm.style.background = 'var(--emerald-bg)';
                        badgeLlm.style.borderColor = 'rgba(16,185,129,0.3)';
                    } else {
                        badgeLlm.textContent = 'Offline Fallback Engine';
                        badgeLlm.style.color = 'var(--cyan)';
                        badgeLlm.style.background = 'var(--cyan-bg)';
                        badgeLlm.style.borderColor = 'rgba(14,116,144,0.3)';
                    }
                }

                document.getElementById('diagEngineMode').textContent = data.llm.engine_mode;
                document.getElementById('diagLlmModel').textContent = data.llm.model;
                document.getElementById('diagLlmKey').textContent = data.llm.masked_key;

                // 3. Card 2: SQLite Database Details
                document.getElementById('diagDbFile').textContent = data.database.path;
                document.getElementById('diagDbSize').textContent = data.database.size_formatted;
                
                const integrityEl = document.getElementById('diagDbIntegrity');
                integrityEl.textContent = data.database.integrity === 'ok' ? 'PRAGMA OK (Healthy)' : data.database.integrity;
                integrityEl.style.color = data.database.integrity === 'ok' ? 'var(--emerald)' : 'var(--rose)';

                document.getElementById('diagCntCust').textContent = data.database.table_counts.customers ?? 0;
                document.getElementById('diagCntProd').textContent = data.database.table_counts.products ?? 0;
                document.getElementById('diagCntOrd').textContent = data.database.table_counts.orders ?? 0;
                document.getElementById('diagCntTick').textContent = data.database.table_counts.support_tickets ?? 0;

                // 4. Card 3: Server & Environment Details
                document.getElementById('diagHostPort').textContent = `${data.server.host}:${data.server.port}`;
                document.getElementById('diagPyVersion').textContent = `Python ${data.server.python_version}`;
                document.getElementById('diagOsPlatform').textContent = data.server.os;
                document.getElementById('diagTimestamp').textContent = data.server.timestamp;

                if (!silent) {
                    logToConsole('info', `Diagnostics refreshed: Database ${data.database.size_formatted} (${data.database.integrity}), Engine: ${data.llm.engine_mode}`);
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
                const result = await res.json();

                if (result.success) {
                    if (result.mode === 'gemini') {
                        connEl.innerHTML = `<span style="color:var(--emerald);">Verified (200 OK)</span>`;
                        latencyEl.textContent = `${result.latency_ms} ms`;
                        logToConsole('success', `Google Gemini API handshake verified in ${result.latency_ms} ms (Model: ${result.model}, Response: "${result.response}")`);
                        showToast(`Gemini API connection verified (${result.latency_ms} ms)`, 'success');
                    } else {
                        connEl.innerHTML = `<span style="color:var(--cyan);">Heuristic Engine Ready</span>`;
                        latencyEl.textContent = `${result.latency_ms} ms`;
                        logToConsole('warn', result.message);
                        showToast('Offline Heuristic Engine is operational', 'info');
                    }
                } else {
                    connEl.innerHTML = `<span style="color:var(--rose);">Verification Error</span>`;
                    latencyEl.textContent = `${result.latency_ms} ms`;
                    logToConsole('error', `Gemini API handshake failed: ${result.error || result.message}`);
                    showToast('Gemini API connection probe failed', 'error');
                }
            } catch (err) {
                connEl.innerHTML = `<span style="color:var(--rose);">Network Error</span>`;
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
                const result = await res.json();

                if (result.success) {
                    logToConsole('success', `[Stage 1: Text-to-SQL] Synthesized query: "${result.generated_sql.replace(/\\s+/g, ' ')}"`);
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

        // Initialize Theme, UI states & Keyboard listeners
        document.addEventListener('DOMContentLoaded', () => {
            initTheme();
            updateClearButtonState();
            loadDiagnostics(true);
            logToConsole('info', 'ReportAgent system initialized on port 8096.');
            logToConsole('info', 'Diagnostic and API health verification probe engine online.');
        });

        const queryInputEl = document.getElementById('queryInput');
        queryInputEl.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                submitQuery();
            } else if (e.key === 'Escape') {
                if (queryInputEl.value.trim().length > 0) {
                    clearInputField();
                } else {
                    clearQuery();
                }
            }
        });

        // ==========================================================================
        // MULTI-AGENT OBSERVABILITY & PIPELINE TRACE INSPECTOR
        // ==========================================================================
        let currentLiveTrace = null;
        let activeModalTraceData = null;
        let activeObservabilityViewMode = 'tabs'; // 'tabs' or 'all'
        let activeObservabilityStageIndex = 0;   // 0 to 3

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
                const res = await fetch(`/api/history/${historyId}/trace`);
                if (!res.ok) throw new Error('Trace not found');
                const trace = await res.json();
                renderObservabilityModal(trace);
            } catch (err) {
                console.error('Failed to load trace:', err);
                showToast(`Failed to load trace: ${err.message}`, 'error');
            }
        }

        function setObservabilityViewMode(mode) {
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
            navigator.clipboard.writeText(text).then(() => {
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
            const modal = document.getElementById('observabilityModal');
            if (!modal) return;

            document.getElementById('obsModalTitle').textContent = `Pipeline Trace • ${trace.trace_id || 'ID N/A'}`;
            document.getElementById('obsModalQuery').textContent = `"${trace.user_query || 'Query'}"`;

            // 1. Meta strip
            const metaStrip = document.getElementById('obsMetaStrip');
            const stages = trace.stages || [];
            const isSuccess = trace.execution_status === 'SUCCESS';
            metaStrip.innerHTML = `
                <div class="obs-meta-item">
                    <span class="obs-meta-label">Status</span>
                    <span class="obs-meta-value" style="color:${isSuccess ? 'var(--emerald)' : 'var(--rose)'};">${trace.execution_status || 'SUCCESS'}</span>
                </div>
                <div class="obs-meta-item">
                    <span class="obs-meta-label">Total Latency</span>
                    <span class="obs-meta-value" style="color:var(--accent);">${trace.total_latency_ms || 0} ms</span>
                </div>
                <div class="obs-meta-item">
                    <span class="obs-meta-label">Target Model</span>
                    <span class="obs-meta-value">${trace.model || 'gemini-3.1-flash-lite'}</span>
                </div>
                <div class="obs-meta-item">
                    <span class="obs-meta-label">Stages Executed</span>
                    <span class="obs-meta-value">${stages.length} / 4</span>
                </div>
                <div class="obs-meta-item">
                    <span class="obs-meta-label">Timestamp</span>
                    <span class="obs-meta-value" style="color:var(--text-secondary);">${trace.timestamp || 'N/A'}</span>
                </div>
            `;

            // 2. Interactive visual stepper tabs
            const stepper = document.getElementById('obsStepper');
            stepper.innerHTML = '';
            stages.forEach((st, idx) => {
                const stepCard = document.createElement('div');
                stepCard.className = `obs-step-card ${idx === activeObservabilityStageIndex ? 'active' : ''}`;
                stepCard.setAttribute('onclick', `selectObservabilityStage(${idx})`);
                stepCard.setAttribute('title', `Click to inspect Stage ${idx+1}: ${st.stage_name}`);
                stepCard.innerHTML = `
                    <div class="obs-step-num">${st.stage_number || (idx + 1)}</div>
                    <div class="obs-step-info">
                        <div class="obs-step-name">${escapeHtml(st.stage_name || `Stage ${idx+1}`)}</div>
                        <div class="obs-step-lat">${st.latency_ms || 0} ms</div>
                    </div>
                `;
                stepper.appendChild(stepCard);
            });

            // 3. Stage details cards
            const container = document.getElementById('obsStagesContainer');
            container.innerHTML = '';

            stages.forEach((st, idx) => {
                // Flow connector between stages when in "All Stages" mode
                if (idx > 0) {
                    const connector = document.createElement('div');
                    connector.className = 'obs-flow-connector';
                    connector.style.display = (activeObservabilityViewMode === 'all') ? 'flex' : 'none';
                    connector.innerHTML = `
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="12" y1="5" x2="12" y2="19"></line><polyline points="19 12 12 19 5 12"></polyline></svg>
                        <span>Stage ${idx} Handoff ➔ Stage ${idx+1} Input</span>
                    `;
                    container.appendChild(connector);
                }

                const card = document.createElement('div');
                card.className = `obs-stage-card ${activeObservabilityViewMode === 'tabs' && idx !== activeObservabilityStageIndex ? 'hidden' : ''}`;
                card.setAttribute('data-stage-index', idx);

                // Section: Prompt Sent to AI
                let promptHtml = '';
                if (st.prompt_sent) {
                    promptHtml = `
                        <div class="obs-section">
                            <div class="obs-section-header">
                                <div class="obs-field-label">
                                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>
                                    Prompt Sent to AI / Engine
                                </div>
                                <button class="btn-code-copy-sm" onclick="copySnippetText(this)" title="Copy prompt sent to AI">
                                    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                                    <span>Copy Prompt</span>
                                </button>
                            </div>
                            <pre class="obs-code-box">${escapeHtml(st.prompt_sent)}</pre>
                        </div>
                    `;
                }

                // Section: Raw AI Response / Output Payload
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
                                <button class="btn-code-copy-sm" onclick="copySnippetText(this)" title="Copy raw response">
                                    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                                    <span>Copy Response</span>
                                </button>
                            </div>
                            <pre class="obs-code-box">${escapeHtml(rawText)}</pre>
                        </div>
                    `;
                }

                // Section: Structured Output Artifact per Stage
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
                                <button class="btn-code-copy-sm" onclick="copySnippetText(this)" title="Copy SQL code">
                                    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                                    <span>Copy SQL</span>
                                </button>
                            </div>
                            <pre class="obs-code-box">${formatAndHighlightSql(st.output.generated_sql)}</pre>
                        </div>
                        ${blueprintHtml}
                    `;
                } else if (st.stage_number === 2 && st.output) {
                    const rowCount = st.output.row_count || 0;
                    const colCount = (st.output.columns || []).length;
                    const execStatus = st.output.execution_status || 'SUCCESS';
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
                                    <span class="obs-metric-val" style="color:${isExecOk ? 'var(--emerald)' : 'var(--rose)'};">${execStatus}</span>
                                </div>
                                <div class="obs-metric-card">
                                    <span class="obs-metric-lbl">Execution Time</span>
                                    <span class="obs-metric-val">${st.latency_ms || 0} ms</span>
                                </div>
                                <div class="obs-metric-card">
                                    <span class="obs-metric-lbl">Rows Extracted</span>
                                    <span class="obs-metric-val">${rowCount} rows</span>
                                </div>
                                <div class="obs-metric-card">
                                    <span class="obs-metric-lbl">Columns Extracted</span>
                                    <span class="obs-metric-val">${colCount} columns</span>
                                </div>
                            </div>
                            <div class="obs-sub-banner" style="margin-top:4px;">
                                <strong>Safety Policies Enforced:</strong> <code>validate_readonly_sql</code> regex barrier &bull; <code>PRAGMA query_only = ON;</code> engine lock &bull; ${st.healing_triggered ? '<span style="color:var(--amber);">Self-Healing Invoked</span>' : '<span style="color:var(--emerald);">Passed on 1st Attempt (0 Retries)</span>'}
                            </div>
                        </div>
                    `;
                } else if (st.stage_number === 3 && st.output) {
                    const chartType = st.output.chart_type || 'none';
                    const chartTitle = st.output.chart_title || 'Visualization';
                    const xLabel = st.output.x_axis_label || st.output.x_axis_column || 'Category';
                    const yLabel = st.output.y_axis_label || st.output.y_axis_column || 'Value';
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
                                    <span class="obs-metric-val" style="color:var(--accent); text-transform:uppercase;">${chartType}</span>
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
                    const headline = st.output.headline || 'Summary';
                    const rec = st.output.recommendation || 'N/A';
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
                                <button class="btn-code-copy-sm" onclick="copySnippetText(this)" title="Copy artifact JSON">
                                    <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>
                                    <span>Copy JSON</span>
                                </button>
                            </div>
                            <pre class="obs-code-box">${escapeHtml(JSON.stringify(st.output, null, 2))}</pre>
                        </div>
                    `;
                }

                // Section: Downstream Handoff (How next agent in line consumes this)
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
                            <span class="obs-stage-badge">Stage ${st.stage_number}</span>
                            <span class="obs-stage-title">${escapeHtml(st.stage_name)}</span>
                            <span class="obs-stage-model-badge">${escapeHtml(st.model || st.engine_mode || 'Rule Engine')}</span>
                        </div>
                        <span style="font-family:var(--font-mono); font-size:12px; color:var(--accent); font-weight:700;">${st.latency_ms || 0} ms</span>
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
        }

        function closeObservabilityModal() {
            const modal = document.getElementById('observabilityModal');
            if (modal) modal.style.display = 'none';
            activeModalTraceData = null;
        }

        function handleModalBackdropClick(event) {
            if (event.target && event.target.id === 'observabilityModal') {
                closeObservabilityModal();
            }
        }

        function copyTraceJSON() {
            if (!activeModalTraceData) return;
            const text = JSON.stringify(activeModalTraceData, null, 2);
            navigator.clipboard.writeText(text).then(() => {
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
            const text = JSON.stringify(activeModalTraceData, null, 2);
            const blob = new Blob([text], { type: 'application/json' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `reportagent_trace_${activeModalTraceData.trace_id || 'run'}.json`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
            showToast('Observability trace downloaded', 'success');
        }

        window.addEventListener('keydown', (e) => {
            const modal = document.getElementById('observabilityModal');
            if (!modal || modal.style.display === 'none') return;

            if (e.key === 'Escape') {
                closeObservabilityModal();
            } else if (e.key === '1') {
                selectObservabilityStage(0);
            } else if (e.key === '2') {
                selectObservabilityStage(1);
            } else if (e.key === '3') {
                selectObservabilityStage(2);
            } else if (e.key === '4') {
                selectObservabilityStage(3);
            } else if (e.key === '0' || e.key.toLowerCase() === 'a') {
                setObservabilityViewMode(activeObservabilityViewMode === 'tabs' ? 'all' : 'tabs');
            }
        });