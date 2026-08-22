const state = {
  // Empty string = same origin as the page itself. This is correct when
  // the FastAPI backend serves this frontend directly (api/main.py mounts
  // frontend/ as static files) — which is how it runs once deployed.
  // For local dev with two separate servers (uvicorn + http.server on
  // different ports), the API base input field lets you override this.
  apiBase: '',
  sessionId: null,
  companyName: null,
  periods: [],
  fiveYear: false,
  copilotMode: 'analyst',
};

function $(sel, root=document) { return root.querySelector(sel); }
function $all(sel, root=document) { return [...root.querySelectorAll(sel)]; }

async function api(path, opts={}) {
  const res = await fetch(state.apiBase + path, {
    headers: {'Content-Type': 'application/json'},
    ...opts,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { const err = await res.json(); detail = err.detail || detail; } catch (e) {}
    throw new Error(detail);
  }
  return res.json();
}

function fmtMoney(n) { if (n===null || n===undefined) return '—'; return new Intl.NumberFormat('en-US',{maximumFractionDigits:0}).format(n); }
function fmtPct(n, digits=1) { if (n===null || n===undefined) return '—'; return (n*100).toFixed(digits)+'%'; }
function fmtNum(n, digits=2) { if (n===null || n===undefined) return '—'; return Number(n).toFixed(digits); }

async function loadSample(fiveYear) {
  setStatus('Loading sample data…');
  try {
    const body = await api(`/api/sample?five_year=${fiveYear}`, {method:'POST'});
    state.sessionId = body.session_id;
    state.companyName = body.company_name;
    state.periods = body.periods;
    state.fiveYear = fiveYear;
    setStatus(`Loaded ${body.company_name}`);
    onSessionReady();
  } catch (e) { setStatus('Error: ' + e.message, true); }
}

async function uploadFile(file) {
  setStatus('Uploading…');
  const form = new FormData();
  form.append('file', file);
  form.append('company_name', file.name.replace(/\.[^/.]+$/, ''));
  try {
    const res = await fetch(state.apiBase + '/api/upload', {method:'POST', body: form});
    if (!res.ok) { const e = await res.json(); throw new Error(e.detail||'Upload failed'); }
    const body = await res.json();
    state.sessionId = body.session_id;
    state.companyName = body.company_name;
    state.periods = body.periods;
    state.fiveYear = body.periods.length >= 5;
    let msg = `Loaded ${body.company_name}`;
    if (body.load_report.unmapped_count > 0) {
      msg += ` — ${body.load_report.unmapped_count} row(s) not recognized: ${body.load_report.unmapped.map(u=>u.raw_label).join(', ')}`;
    }
    setStatus(msg);
    onSessionReady();
  } catch (e) { setStatus('Error: ' + e.message, true); }
}

function setStatus(text, isError=false) {
  const el = $('#session-status');
  el.textContent = text;
  el.classList.toggle('status-error', isError);
}

function onSessionReady() {
  $('#session-company').textContent = state.companyName;
  $('#session-periods').textContent = state.periods.join(' → ');
  $('#session-meta').classList.add('is-visible');
  $all('.tab-panel').forEach(p => p.classList.remove('is-empty'));
  $('#empty-state').classList.add('is-hidden');
  renderActiveTab();
}

function switchTab(name) {
  $all('.tab-btn').forEach(b => b.classList.toggle('is-active', b.dataset.tab===name));
  $all('.tab-panel').forEach(p => p.classList.toggle('is-active', p.id === 'tab-'+name));
  renderActiveTab();
}

function renderActiveTab() {
  if (!state.sessionId) return;
  const active = $('.tab-panel.is-active');
  if (!active) return;
  const name = active.id.replace('tab-','');
  if (name==='overview') renderOverview();
  if (name==='analysis') renderAnalysis();
  if (name==='scenarios') renderScenarios();
  if (name==='copilot') renderCopilotInit();
}

async function renderOverview() {
  const root = $('#tab-overview .tab-body');
  root.innerHTML = loadingHTML();
  try {
    const ov = await api(`/api/overview?session_id=${state.sessionId}`);
    const hs = ov.health_score;
    const kpis = ov.top_kpis;
    root.innerHTML = `
      <div class="overview-grid">
        <div class="seal-wrap">
          <div class="seal" style="--seal-pct:${hs.composite_score}">
            <div class="seal-inner">
              <div class="seal-score">${hs.composite_score}</div>
              <div class="seal-grade">GRADE ${hs.grade}</div>
            </div>
          </div>
          <div class="seal-label">Financial Health — ${ov.period}</div>
          <div class="seal-components">
            ${Object.entries(hs.components).map(([k,v])=>componentBar(k,v)).join('')}
          </div>
        </div>
        <div class="kpi-ledger">
          ${kpiRow('Revenue', fmtMoney(kpis.revenue))}
          ${kpiRow('Net Margin', fmtPct(kpis.net_margin))}
          ${kpiRow('Current Ratio', fmtNum(kpis.current_ratio)+'x')}
          ${kpiRow('Debt / Equity', fmtNum(kpis.debt_to_equity)+'x')}
          ${kpiRow('Free Cash Flow', fmtMoney(kpis.free_cash_flow))}
        </div>
      </div>
      <div class="ledger-divider" data-label="Alerts"></div>
      <div class="alerts-panel">
        ${ov.total_red_flags===0 ? '<div class="alert-clear">No red flags detected this period.</div>' :
          ov.top_red_flags.map(f=>alertRow(f)).join('')}
      </div>
    `;
  } catch (e) { root.innerHTML = errorHTML(e); }
}

function componentBar(key, val) {
  const label = key.replace(/_/g,' ');
  const pct = Math.round(val.score);
  return `<div class="comp-row">
    <span class="comp-label">${label}</span>
    <div class="comp-track"><div class="comp-fill" style="width:${pct}%"></div></div>
    <span class="comp-val">${pct}</span>
  </div>`;
}

function kpiRow(label, val) {
  return `<div class="kpi-row"><span class="kpi-label">${label}</span><span class="kpi-val">${val}</span></div>`;
}

function alertRow(f) {
  const cls = f.severity==='high' ? 'sev-high' : f.severity==='medium' ? 'sev-med' : 'sev-low';
  return `<div class="alert-row ${cls}"><span class="alert-sev">${f.severity.toUpperCase()}</span><span class="alert-msg">${escapeHTML(f.message)}</span></div>`;
}

async function renderAnalysis() {
  const root = $('#tab-analysis .tab-body');
  root.innerHTML = loadingHTML();
  try {
    const [ratios, drivers, forecast] = await Promise.all([
      api(`/api/ratios?session_id=${state.sessionId}`),
      api(`/api/drivers?session_id=${state.sessionId}`),
      state.fiveYear ? api(`/api/forecast?session_id=${state.sessionId}&periods_ahead=1`) : Promise.resolve(null),
    ]);
    const categories = ['profitability','liquidity','leverage','working_capital','cash_flow'];
    let html = '<div class="ratio-grid">';
    for (const cat of categories) {
      html += `<div class="ratio-card"><h4>${cat.replace(/_/g,' ')}</h4>`;
      for (const [metric, arr] of Object.entries(ratios[cat])) {
        const val = arr[arr.length-1];
        html += `<div class="kpi-row small"><span class="kpi-label">${metric.replace(/_/g,' ')}</span><span class="kpi-val">${formatMetric(metric, val)}</span></div>`;
      }
      html += '</div>';
    }
    html += '</div>';

    html += '<div class="ledger-divider" data-label="Revenue Drivers"></div>';
    if (drivers.has_driver_data && drivers.decomposition.length) {
      html += '<table class="ledger-table"><thead><tr><th>Period</th><th>Customers</th><th>Cust. Growth</th><th>ARPU</th><th>ARPU Growth</th><th>Revenue Growth</th><th>Primary Driver</th></tr></thead><tbody>';
      for (const d of drivers.decomposition) {
        html += `<tr><td>${d.period}</td><td>${fmtMoney(d.customers)}</td><td>${fmtPct(d.customer_growth)}</td><td>${fmtMoney(d.arpu)}</td><td>${fmtPct(d.arpu_growth)}</td><td>${fmtPct(d.revenue_growth)}</td><td>${(d.primary_driver||'—').replace(/_/g,' ')}</td></tr>`;
      }
      html += '</tbody></table>';
    } else {
      html += '<div class="empty-note">No customer/ARPU data in this dataset.</div>';
    }

    html += '<div class="ledger-divider" data-label="Revenue Forecast"></div>';
    if (forecast && forecast.methods) {
      const rec = forecast.recommended_method;
      html += '<div class="forecast-panel">';
      for (const [name, m] of Object.entries(forecast.methods)) {
        const isRec = name === rec;
        html += `<div class="forecast-card ${isRec?'is-recommended':''}">
          <div class="forecast-method">${name.replace(/_/g,' ')} ${isRec?'<span class="rec-tag">recommended</span>':''}</div>
          <div class="forecast-value">${fmtMoney(m.forecast[0])}</div>
          <div class="forecast-meta">${m.backtest ? 'backtest error ' + fmtPct(m.backtest.mape) : 'insufficient history to backtest'}</div>
        </div>`;
      }
      html += '</div>';
    } else {
      html += '<div class="empty-note">Load the 5-year sample (or upload 5+ periods) to enable forecasting.</div>';
    }

    root.innerHTML = html;
  } catch (e) { root.innerHTML = errorHTML(e); }
}

function formatMetric(name, val) {
  if (val === null || val === undefined) return '—';
  if (name.includes('margin') || name.includes('return') || name.includes('_to_revenue') || name.includes('_pct')) return fmtPct(val);
  if (name.includes('days') || name === 'cash_conversion_cycle') return fmtNum(val,0)+'d';
  if (name.includes('ratio') || name.includes('coverage') || name.includes('debt_to')) return fmtNum(val)+'x';
  return fmtMoney(val);
}

async function renderScenarios() {
  const root = $('#tab-scenarios .tab-body');
  root.innerHTML = loadingHTML();
  try {
    const def = await api(`/api/scenarios/default?session_id=${state.sessionId}`);
    let html = '<table class="ledger-table"><thead><tr><th></th><th>Bear</th><th>Base</th><th>Bull</th></tr></thead><tbody>';
    const rows = [
      ['Projected Revenue', s=>fmtMoney(s.projected_revenue)],
      ['Projected Net Income', s=>fmtMoney(s.projected_net_income)],
      ['Health Score', s=>s.health_score.composite_score + ' (' + s.health_score.grade + ')'],
      ['Net Margin', s=>fmtPct(s.key_ratios.net_margin)],
      ['Free Cash Flow', s=>fmtMoney(s.key_ratios.free_cash_flow)],
    ];
    for (const [label, fn] of rows) {
      html += `<tr><td>${label}</td><td>${fn(def.bear)}</td><td>${fn(def.base)}</td><td>${fn(def.bull)}</td></tr>`;
    }
    html += '</tbody></table>';

    html += `<div class="ledger-divider" data-label="Custom What-If"></div>
      <div class="slider-grid">
        <div class="slider-row"><label>Revenue Growth <span id="sv-rev">5%</span></label><input type="range" id="s-rev" min="-30" max="30" value="5" step="1"></div>
        <div class="slider-row"><label>Opex Growth <span id="sv-opex">4%</span></label><input type="range" id="s-opex" min="-20" max="30" value="4" step="1"></div>
        <div class="slider-row"><label>Interest Rate Δ <span id="sv-int">0%</span></label><input type="range" id="s-int" min="-3" max="5" value="0" step="0.25"></div>
        <div class="slider-row"><label>DSO Days Δ <span id="sv-dso">0</span></label><input type="range" id="s-dso" min="-30" max="30" value="0" step="1"></div>
      </div>
      <button class="btn-primary" id="run-scenario">Run Scenario</button>
      <div id="custom-scenario-result"></div>`;

    root.innerHTML = html;

    $all('.slider-row input').forEach(inp => {
      inp.addEventListener('input', () => {
        const map = {'s-rev':['sv-rev','%'], 's-opex':['sv-opex','%'], 's-int':['sv-int','%'], 's-dso':['sv-dso','']};
        const [outId, suffix] = map[inp.id];
        $('#'+outId).textContent = inp.value + suffix;
      });
    });
    $('#run-scenario').addEventListener('click', runCustomScenario);
  } catch (e) { root.innerHTML = errorHTML(e); }
}

async function runCustomScenario() {
  const resultEl = $('#custom-scenario-result');
  resultEl.innerHTML = loadingHTML();
  const assumptions = {
    revenue_growth: Number($('#s-rev').value)/100,
    opex_growth: Number($('#s-opex').value)/100,
    interest_rate_change: Number($('#s-int').value)/100,
    dso_days_change: Number($('#s-dso').value),
  };
  try {
    const result = await api(`/api/scenarios/custom?session_id=${state.sessionId}`, {
      method: 'POST', body: JSON.stringify(assumptions),
    });
    resultEl.innerHTML = `
      <div class="scenario-result">
        <div class="kpi-row"><span class="kpi-label">Projected Revenue</span><span class="kpi-val">${fmtMoney(result.projected_revenue)}</span></div>
        <div class="kpi-row"><span class="kpi-label">Projected Net Income</span><span class="kpi-val">${fmtMoney(result.projected_net_income)}</span></div>
        <div class="kpi-row"><span class="kpi-label">Health Score</span><span class="kpi-val">${result.health_score.composite_score} (${result.health_score.grade})</span></div>
      </div>`;
  } catch (e) { resultEl.innerHTML = errorHTML(e); }
}

function renderCopilotInit() {
  const root = $('#tab-copilot .tab-body');
  if (root.dataset.inited) return;
  root.dataset.inited = '1';
  root.innerHTML = `
    <div class="copilot-modes">
      ${['analyst','decision_maker','consultant'].map(m=>`<button class="mode-btn ${m==='analyst'?'is-active':''}" data-mode="${m}">${m.replace('_',' ')}</button>`).join('')}
    </div>
    <div class="copilot-chips">
      ${['How healthy is this company?','What are the red flags?','What happens in a bear case?','How is liquidity looking?'].map(q=>`<button class="chip" data-q="${escapeHTML(q)}">${escapeHTML(q)}</button>`).join('')}
    </div>
    <div class="copilot-log" id="copilot-log"></div>
    <div class="copilot-input-row">
      <input type="text" id="copilot-input" placeholder="Ask about this company's financials…">
      <button class="btn-primary" id="copilot-send">Ask</button>
    </div>
  `;
  $all('.mode-btn').forEach(b => b.addEventListener('click', () => {
    $all('.mode-btn').forEach(x=>x.classList.remove('is-active'));
    b.classList.add('is-active');
    state.copilotMode = b.dataset.mode;
  }));
  $all('.chip').forEach(c => c.addEventListener('click', () => askCopilot(c.dataset.q)));
  $('#copilot-send').addEventListener('click', () => {
    const inp = $('#copilot-input');
    if (inp.value.trim()) { askCopilot(inp.value.trim()); inp.value=''; }
  });
  $('#copilot-input').addEventListener('keydown', e => { if (e.key==='Enter') $('#copilot-send').click(); });
}

async function askCopilot(question) {
  const log = $('#copilot-log');
  const qId = 'q'+Date.now();
  log.insertAdjacentHTML('beforeend', `
    <div class="chat-q">${escapeHTML(question)}</div>
    <div class="chat-a" id="${qId}">${loadingHTML()}</div>
  `);
  log.scrollTop = log.scrollHeight;
  try {
    const result = await api(`/api/copilot/ask`, {
      method: 'POST',
      body: JSON.stringify({session_id: state.sessionId, question, mode: state.copilotMode}),
    });
    $('#'+qId).innerHTML = `<div class="chat-intent">${result.intent.replace(/_/g,' ')} · ${result.mode.replace(/_/g,' ')}</div><div>${escapeHTML(result.answer)}</div>`;
  } catch (e) {
    $('#'+qId).innerHTML = errorHTML(e);
  }
  log.scrollTop = log.scrollHeight;
}

async function generateBrief() {
  const root = $('#brief-output');
  root.innerHTML = loadingHTML();
  try {
    const result = await api(`/api/copilot/brief?session_id=${state.sessionId}`, {method:'POST'});
    const b = result.brief;
    root.innerHTML = `
      <div class="brief-doc">
        <div class="brief-header">Management Brief — ${escapeHTML(result.company_name)} — ${result.period}</div>
        <div class="brief-section"><div class="brief-num">1</div><div><h4>Executive Summary</h4><p>${escapeHTML(b.executive_summary)}</p></div></div>
        <div class="brief-section"><div class="brief-num">2</div><div><h4>Key Findings</h4><ul>${b.key_findings.map(f=>`<li>${escapeHTML(f)}</li>`).join('')}</ul></div></div>
        <div class="brief-section"><div class="brief-num">3</div><div><h4>Risks</h4><ul>${b.risks.map(f=>`<li>${escapeHTML(f)}</li>`).join('')}</ul></div></div>
        <div class="brief-section"><div class="brief-num">4</div><div><h4>Recommended Actions</h4><ul>${b.recommended_actions.map(f=>`<li>${escapeHTML(f)}</li>`).join('')}</ul></div></div>
        <div class="brief-section"><div class="brief-num">5</div><div><h4>Scenario Summary</h4><p>${escapeHTML(b.scenario_summary)}</p></div></div>
      </div>`;
  } catch (e) { root.innerHTML = errorHTML(e); }
}

function loadingHTML() { return '<div class="loading">Calculating…</div>'; }
function errorHTML(e) { return `<div class="error-box">${escapeHTML(e.message||String(e))}</div>`; }
function escapeHTML(s) { const d=document.createElement('div'); d.textContent=s; return d.innerHTML; }

document.addEventListener('DOMContentLoaded', () => {
  $all('.tab-btn').forEach(b => b.addEventListener('click', () => switchTab(b.dataset.tab)));
  $('#load-sample-2yr').addEventListener('click', () => loadSample(false));
  $('#load-sample-5yr').addEventListener('click', () => loadSample(true));
  $('#upload-input').addEventListener('change', e => { if (e.target.files[0]) uploadFile(e.target.files[0]); });
  $('#generate-brief').addEventListener('click', generateBrief);
  $('#api-base-input').addEventListener('change', e => { state.apiBase = e.target.value.replace(/\/$/,''); });
  $('#api-base-input').value = state.apiBase;
});
