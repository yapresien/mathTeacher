(function () {
  'use strict';

  const openBtn     = document.getElementById('historyBtn');
  const edgeTab     = document.getElementById('lhpEdgeTab');
  const closeBtn    = document.getElementById('lhpCloseBtn');
  const expandBtn   = document.getElementById('lhpExpandBtn');
  const statsEl     = document.getElementById('lhpStats');
  const listEl      = document.getElementById('historyList');
  const detailEl    = document.getElementById('historyDetail');
  const modeSelect  = document.getElementById('lhpModeSelect');
  const patternsBtn = document.getElementById('lhpPatternsBtn');
  const filterBtns  = document.querySelectorAll('.lp-chip[data-status]');

  if (!openBtn || !listEl) return;

  let currentStatus = 'all';
  let currentMode = 'all';
  let selectedId = null;

  const ERROR_LABELS = {
    NONE: '',
    CHAIN_INNER_DERIV: 'Missing Inner Derivative',
    PRODUCT_RULE_FORM: 'Product Rule Structure',
    QUOTIENT_RULE_FORM: 'Quotient Rule Sign / Denom',
    IMPLICIT_DYDX_OMITTED: 'Missing dy/dx on y-term',
    ALGEBRA_SIGN_SLIP: 'Algebra / Sign Slip',
    INDEX_OR_SURD_SLIP: 'Index / Surd Rewrite',
    EXACT_VALUE_OR_LOG: 'Exact Value / log_e Form',
    PREMATURE_STOP: 'Stopped Before Final Step',
    SHOW_THAT_STEP_GAP: 'Missing Proof Step',
    INCOMPLETE_WORK: 'Incomplete Working',
  };

  function formatLabel(code) {
    return ERROR_LABELS[code] || (code || '').replace(/_/g, ' ');
  }

  function renderMath(el) {
    if (window.renderMathInElement && el) {
      window.renderMathInElement(el, {
        delimiters: [
          { left: '$$', right: '$$', display: true },
          { left: '\\[', right: '\\]', display: true },
          { left: '\\(', right: '\\)', display: false },
          { left: '$', right: '$', display: false },
        ],
        throwOnError: false,
      });
    }
  }

  function setPaneOpen(open) {
    document.body.classList.toggle('left-pane-open', open);
    if (!open) {
      document.body.classList.remove('left-pane-expanded');
    }
    if (open) {
      loadHistory(currentStatus, currentMode);
    }
  }

  function setPaneExpanded(expanded) {
    document.body.classList.add('left-pane-open');
    document.body.classList.toggle('left-pane-expanded', expanded);
    if (expandBtn) {
      expandBtn.textContent = expanded ? '⤡' : '⤢';
      expandBtn.title = expanded ? 'Collapse to Compact List' : 'Expand to Full Handwork View';
    }
  }

  async function loadHistory(status = 'all', mode = 'all') {
    currentStatus = status;
    currentMode = mode;

    const qs = new URLSearchParams({ status, session_mode: mode, limit: '100' });
    const [listRes, statsRes] = await Promise.all([
      fetch(`/history?${qs.toString()}`),
      fetch('/history/analytics'),
    ]);
    const listData = await listRes.json();
    const report = await statsRes.json();
    const items = listData.items || [];
    const totals = report.totals || {};

    if (statsEl) {
      statsEl.textContent = totals.attempts
        ? `${totals.correct}/${totals.attempts} · ${totals.mastery_pct}%`
        : '0 saved';
    }

    if (!items.length) {
      listEl.innerHTML = '<div class="hist-empty">No submissions match this filter.</div>';
      detailEl.innerHTML = '<div class="hist-empty">Submit work on the whiteboard to inspect your handwork here.</div>';
      return;
    }

    listEl.innerHTML = '';
    items.forEach((item, idx) => {
      const card = document.createElement('button');
      card.type = 'button';
      const isSelected = selectedId ? item.id === selectedId : idx === 0;
      card.className = 'hist-item' + (isSelected ? ' active' : '');
      const earned = item.marks_earned ?? (item.final_answer_correct ? item.marks : 0);
      const badge = item.final_answer_correct
        ? `<span class="hist-badge ok">✓ ${earned}/${item.marks}m</span>`
        : `<span class="hist-badge bad">✕ ${earned}/${item.marks}m</span>`;
      const errTag = (!item.final_answer_correct && item.error_code && item.error_code !== 'NONE')
        ? `<div class="hist-err-pill">${formatLabel(item.error_code)}</div>`
        : '';
      const probPreview = item.question_latex
        ? `\\( ${item.question_latex} \\)`
        : (item.question_text || 'Practice Problem');

      card.innerHTML = `
        <div class="hist-item-top">
          <span class="hist-meta">${item.session_mode || 'practice'} · ${item.track}</span>
          ${badge}
        </div>
        <div class="hist-item-prob">${probPreview}</div>
        ${errTag}
        <div class="hist-item-time">${item.study_date || ''} · ${item.sub_skill || item.topic} · ${item.time_spent_sec || 0}s</div>
      `;
      card.addEventListener('click', () => {
        selectedId = item.id;
        listEl.querySelectorAll('.hist-item').forEach(el => el.classList.remove('active'));
        card.classList.add('active');
        setPaneExpanded(true);
        loadDetail(item.id);
      });
      listEl.appendChild(card);
    });

    renderMath(listEl);
    const initialId = selectedId && items.some(i => i.id === selectedId) ? selectedId : items[0].id;
    selectedId = initialId;
    loadDetail(initialId);
  }

  async function loadDetail(id) {
    detailEl.innerHTML = '<div class="hist-empty">Loading handwork &amp; steps...</div>';
    const res = await fetch(`/history/${encodeURIComponent(id)}`);
    if (!res.ok) {
      detailEl.innerHTML = '<div class="hist-empty">Could not load attempt.</div>';
      return;
    }
    const item = await res.json();
    const earned = item.marks_earned ?? (item.final_answer_correct ? item.marks : 0);
    const errPill = (!item.final_answer_correct && item.error_code && item.error_code !== 'NONE')
      ? `<span class="hist-badge bad">${formatLabel(item.error_code)}</span>`
      : '';

    const stepsHtml = (item.step_by_step || []).map(s => `
      <div class="hist-step ${s.valid ? 'ok' : 'bad'}">
        <strong>${s.valid ? '✓' : '✕'} Step ${s.step_number}:</strong>
        <span>\\( ${s.latex || ''} \\)</span>
        <div class="hist-step-msg">${s.message || ''}</div>
      </div>
    `).join('') || '<div class="hist-empty">No steps transcribed.</div>';

    const isTest = ['sac', 'mock_exam'].includes((item.session_mode || '').toLowerCase());
    detailEl.innerHTML = `
      <div class="hist-detail-header">
        <div>
          <span class="hist-meta">
            ${item.study_date || ''} · ${(item.session_mode || 'practice').toUpperCase()} · ${item.track} · ${item.sub_skill || item.topic} · ${earned}/${item.marks}m · ${item.time_spent_sec || 0}s
          </span>
          <h3>${item.question_text || ''}</h3>
          ${item.question_latex ? `<div>$$ ${item.question_latex} $$</div>` : ''}
        </div>
        <div style="display:flex;gap:6px;flex-shrink:0;"><button type="button" class="hist-retry-btn" id="histRetryBtn" style="padding:4px 10px;border:1px solid #93c5fd;background:#eff6ff;color:#1d4ed8;border-radius:6px;cursor:pointer;font-size:0.72rem;font-weight:700;">↻ Retry Problem</button><button type="button" class="hist-del-btn" id="histDeleteBtn">Delete</button></div>
      </div>

      <div class="hist-section">
        <h4>Your Handwritten Work (${item.input_device || 'canvas'} · ${item.stroke_count || 0} strokes · ${item.undo_count || 0} undos)</h4>
        <div class="hist-img-wrap">
          <img src="${item.image_url}" alt="Handwritten working" />
        </div>
      </div>

      <div class="hist-section">
        <h4>Transcribed Steps &amp; SymPy Check</h4>
        ${stepsHtml}
      </div>

      <div class="hist-section hist-verdict-box ${item.final_answer_correct ? 'ok' : 'bad'}">
        <div>
          <strong>Verdict:</strong> ${item.final_answer_correct ? `✓ Correct (${earned}/${item.marks} marks)` : `✕ Needs Review (${earned}/${item.marks} marks)`}
          ${errPill}
        </div>
        <div><strong>Your Final Line:</strong> \\( ${item.final_answer_latex || '—'} \\)</div>
        ${isTest ? '<div><strong>Test mode:</strong> Evaluation only — hints and worked solutions are not shown for SAC / Mock Exam attempts.</div>' : `
        <div><strong>Reference Solution:</strong> \\( ${item.reference_solution_latex || '—'} \\)</div>
        <div><strong>Tutor Feedback:</strong> ${item.tutor_hint || ''}</div>`}
      </div>
    `;

    renderMath(detailEl);

    const retryBtn = document.getElementById('histRetryBtn');
    if (retryBtn) {
      retryBtn.addEventListener('click', () => {
        if (typeof window.loadProblemOntoWhiteboard === 'function') {
          window.loadProblemOntoWhiteboard(item);
        }
      });
    }

    const delBtn = document.getElementById('histDeleteBtn');
    if (delBtn) {
      delBtn.addEventListener('click', async () => {
        await fetch(`/history/${encodeURIComponent(id)}`, { method: 'DELETE' });
        selectedId = null;
        loadHistory(currentStatus, currentMode);
      });
    }
  }

  async function loadPatternsView() {
    setPaneExpanded(true);
    detailEl.innerHTML = '<div class="hist-empty">Computing recurring mistake patterns...</div>';
    const res = await fetch('/history/analytics');
    const report = await res.json();
    const totals = report.totals || {};

    const repeatsHtml = (report.repeated_mistakes || []).map(m => `
      <div class="hist-step ${m.status === 'resolved' ? 'ok' : 'bad'}">
        <strong>${m.status.toUpperCase()} (${m.repeat_count}×):</strong>
        <span>${m.sub_skill} — ${formatLabel(m.error_code)}</span>
        <div class="hist-step-msg">Last seen: ${m.last_seen || 'recent'}</div>
      </div>
    `).join('') || '<div class="hist-empty">No repeated mistakes recorded yet.</div>';

    const skillsHtml = (report.by_sub_skill || []).map(s => {
      const pct = s.marks ? Math.round((s.marks_earned / s.marks) * 100) : 0;
      const avgSec = s.attempts ? Math.round(s.total_sec / s.attempts) : 0;
      return `
        <div class="hist-step">
          <strong>${s.sub_skill} (${s.track}):</strong>
          <span>${s.marks_earned}/${s.marks} marks (${pct}%) · ${s.correct}/${s.attempts} solved · avg ${avgSec}s</span>
        </div>
      `;
    }).join('') || '<div class="hist-empty">No sub-skill attempts yet.</div>';

    detailEl.innerHTML = `
      <div class="hist-detail-header">
        <div>
          <span class="hist-meta">Live Recomputed Assessment Breakdown</span>
          <h3>Mastery: ${totals.mastery_pct ?? 0}% (${totals.marks_earned ?? 0}/${totals.marks ?? 0} marks) · Accuracy: ${totals.accuracy_pct ?? 0}%</h3>
        </div>
      </div>
      <div class="hist-section">
        <h4>Recurring &amp; Resolved Mistake Patterns</h4>
        ${repeatsHtml}
      </div>
      <div class="hist-section">
Performance by Sub-Skill
${skillsHtml}

`;
}
openBtn.addEventListener('click', () => {
const isOpen = document.body.classList.contains('left-pane-open');
setPaneOpen(!isOpen);
});
if (closeBtn) closeBtn.addEventListener('click', () => setPaneOpen(false));
if (expandBtn) {
expandBtn.addEventListener('click', () => {
const isExpanded = document.body.classList.contains('left-pane-expanded');
setPaneExpanded(!isExpanded);
});
}
if (modeSelect) {
modeSelect.addEventListener('change', () => loadHistory(currentStatus, modeSelect.value));
}
if (patternsBtn) {
patternsBtn.addEventListener('click', loadPatternsView);
}
filterBtns.forEach(btn => {
btn.addEventListener('click', () => {
filterBtns.forEach(b => b.classList.remove('active'));
btn.classList.add('active');
loadHistory(btn.dataset.status || 'all', currentMode);
});
});
// Auto-refresh left pane if open when /validate-stream completes
const origFetch = window.fetch;
window.fetch = async function (...args) {
const res = await origFetch.apply(this, args);
const url = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
if (url.includes('/validate-stream') && document.body.classList.contains('left-pane-open')) {
setTimeout(() => loadHistory(currentStatus, currentMode), 1200);
}
return res;
};

  const _tab = document.getElementById('lhpEdgeTab');
  if (_tab && !_tab.dataset.bound) {
    _tab.dataset.bound = '1';
    _tab.addEventListener('click', (e) => {
      e.stopPropagation();
      const willOpen = !document.body.classList.contains('left-pane-open');
      setPaneOpen(willOpen);
      _tab.textContent = willOpen ? '«' : '◧';
    });
  }

})();
