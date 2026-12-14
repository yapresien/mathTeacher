(function () {
  'use strict';

  const openBtn    = document.getElementById('historyBtn');
  const modal      = document.getElementById('historyModal');
  const closeBtn   = document.getElementById('closeHistoryBtn');
  const listEl     = document.getElementById('historyList');
  const detailEl   = document.getElementById('historyDetail');
  const filterBtns = document.querySelectorAll('.hist-filter-btn');

  if (!openBtn || !modal) return;

  let currentStatus = 'all';
  let currentMode = 'all';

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
    if (window.renderMathInElement) {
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

  function ensureModeBar() {
    const topbar = modal.querySelector('.hist-topbar');
    if (!topbar || document.getElementById('histModeSelect')) return;
    const sel = document.createElement('select');
    sel.id = 'histModeSelect';
    sel.className = 'hist-filter-btn';
    sel.innerHTML = [
      '<option value="all">All Modes</option>',
      '<option value="practice">Practice</option>',
      '<option value="drill">Drill Test</option>',
      '<option value="sac">SAC Test</option>',
      '<option value="mock_exam">Mock Exam</option>',
    ].join('');
    sel.addEventListener('change', () => {
      currentMode = sel.value;
      loadList(currentStatus, currentMode);
    });
    const filters = topbar.querySelector('.hist-filters');
    if (filters) filters.appendChild(sel);

    const summaryBtn = document.createElement('button');
    summaryBtn.type = 'button';
    summaryBtn.className = 'hist-filter-btn';
    summaryBtn.textContent = 'Mistake Patterns';
    summaryBtn.addEventListener('click', loadAnalyticsView);
    if (filters) filters.appendChild(summaryBtn);
  }

  async function loadList(status = 'all', mode = 'all') {
    currentStatus = status;
    currentMode = mode;
    listEl.innerHTML = '<div class="hist-empty">Loading history...</div>';
    const qs = new URLSearchParams({
      status,
      session_mode: mode,
      limit: '100',
    });
    const res = await fetch(`/history?${qs.toString()}`);
    const data = await res.json();
    const items = data.items || [];

    if (!items.length) {
      listEl.innerHTML = '<div class="hist-empty">No matching submissions found.</div>';
      detailEl.innerHTML = '<div class="hist-empty">Submit work on the whiteboard to build your assessment history.</div>';
      return;
    }

    listEl.innerHTML = '';
    items.forEach((item, idx) => {
      const card = document.createElement('button');
      card.type = 'button';
      card.className = 'hist-item' + (idx === 0 ? ' active' : '');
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
          <span class="hist-meta">${item.session_mode || 'practice'} · ${item.track} · ${item.sub_skill || item.topic}</span>
          ${badge}
        </div>
        <div class="hist-item-prob">${probPreview}</div>
        ${errTag}
        <div class="hist-item-time">${item.study_date || item.created_at} · ${item.time_spent_sec || 0}s</div>
      `;
      card.addEventListener('click', () => {
        listEl.querySelectorAll('.hist-item').forEach(el => el.classList.remove('active'));
        card.classList.add('active');
        loadDetail(item.id);
      });
      listEl.appendChild(card);
    });

    renderMath(listEl);
    loadDetail(items[0].id);
  }

  async function loadDetail(id) {
    detailEl.innerHTML = '<div class="hist-empty">Loading attempt details...</div>';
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

    detailEl.innerHTML = `
      <div class="hist-detail-header">
        <div>
          <span class="hist-meta">
            ${item.study_date || ''} · ${(item.session_mode || 'practice').toUpperCase()} · ${item.track} · ${item.sub_skill || item.topic} · ${earned}/${item.marks} marks · ${item.time_spent_sec || 0}s
          </span>
          <h3>${item.question_text || ''}</h3>
          ${item.question_latex ? `<div class="hist-prob-math">$$ ${item.question_latex} $$</div>` : ''}
        </div>
        <button type="button" class="hist-del-btn" id="histDeleteBtn" title="Delete Attempt">Delete</button>
      </div>

      <div class="hist-section">
        <h4>Your Handwritten Work (${item.input_device || 'canvas'} · ${item.stroke_count || 0} strokes · ${item.undo_count || 0} undos)</h4>
        <div class="hist-img-wrap">
          <img src="${item.image_url}" alt="Handwritten working" />
        </div>
      </div>

      <div class="hist-section">
        <h4>Transcribed Steps &amp; SymPy Verification</h4>
        ${stepsHtml}
      </div>

      <div class="hist-section hist-verdict-box ${item.final_answer_correct ? 'ok' : 'bad'}">
        <div>
          <strong>Verdict:</strong> ${item.final_answer_correct ? `✓ Correct (${earned}/${item.marks} marks)` : `✕ Needs Review (${earned}/${item.marks} marks)`}
          ${errPill}
        </div>
        <div><strong>Your Final Line:</strong> \\( ${item.final_answer_latex || '—'} \\)</div>
        <div><strong>Reference Solution:</strong> \\( ${item.reference_solution_latex || '—'} \\)</div>
        <div class="hist-hint"><strong>Tutor Feedback:</strong> ${item.tutor_hint || ''}</div>
      </div>
    `;

    renderMath(detailEl);

    const delBtn = document.getElementById('histDeleteBtn');
    if (delBtn) {
      delBtn.addEventListener('click', async () => {
        await fetch(`/history/${encodeURIComponent(id)}`, { method: 'DELETE' });
        loadList(currentStatus, currentMode);
      });
    }
  }

  async function loadAnalyticsView() {
    detailEl.innerHTML = '<div class="hist-empty">Computing assessment breakdown from raw history...</div>';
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
          <span class="hist-meta">Live Recomputed Assessment Report</span>
          <h3>Mastery: ${totals.mastery_pct ?? 0}% (${totals.marks_earned ?? 0}/${totals.marks ?? 0} marks) · Accuracy: ${totals.accuracy_pct ?? 0}%</h3>
        </div>
      </div>
      <div class="hist-section">
        <h4>Recurring &amp; Resolved Mistake Patterns</h4>
        ${repeatsHtml}
      </div>
      <div class="hist-section">
        <h4>Performance by Sub-Skill</h4>
        ${skillsHtml}
      </div>
    `;
  }

  openBtn.addEventListener('click', () => {
    ensureModeBar();
    modal.classList.remove('hidden');
    loadList(currentStatus, currentMode);
  });
  if (closeBtn) {
    closeBtn.addEventListener('click', () => modal.classList.add('hidden'));
  }
  modal.addEventListener('click', (e) => {
    if (e.target === modal) modal.classList.add('hidden');
  });

  filterBtns.forEach(btn => {
    btn.addEventListener('click', () => {
      filterBtns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      loadList(btn.dataset.status || 'all', currentMode);
    });
  });
})();

// Main-page Recent History Strip renderer & auto-refresh hook
(function () {
  const chipsEl  = document.getElementById('mainHistoryChips');
  const statsEl  = document.getElementById('mainHistoryStats');
  const alertEl  = document.getElementById('mainHistoryAlert');
  const openAll  = document.getElementById('openFullHistoryBtn');
  const modal    = document.getElementById('historyModal');
  const histBtn  = document.getElementById('historyBtn');

  if (!chipsEl) return;

  async function refreshMainHistoryStrip() {
    try {
      const [listRes, statsRes] = await Promise.all([
        fetch('/history?limit=8'),
        fetch('/history/analytics'),
      ]);
      const listData = await listRes.json();
      const report = await statsRes.json();
      const items = listData.items || [];
      const totals = report.totals || {};

      if (statsEl) {
        statsEl.textContent = totals.attempts
          ? `${totals.correct}/${totals.attempts} solved · ${totals.marks_earned}/${totals.marks} marks (${totals.mastery_pct}%)`
          : 'No submissions yet';
      }

      const recurring = (report.repeated_mistakes || []).find(m => m.status === 'recurring');
      if (alertEl) {
        if (recurring) {
          alertEl.textContent = `Recurring (${recurring.repeat_count}×): ${recurring.sub_skill} — ${recurring.error_code.replace(/_/g, ' ')}`;
          alertEl.classList.remove('hidden');
        } else {
          alertEl.classList.add('hidden');
        }
      }

      if (!items.length) {
        chipsEl.innerHTML = '<span style="font-size:12px;color:#64748b;">Submit a solution on the whiteboard to see your recent handwork here.</span>';
        return;
      }

      chipsEl.innerHTML = '';
      items.forEach((item) => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'main-hist-chip ' + (item.final_answer_correct ? 'ok' : 'bad');
        const earned = item.marks_earned ?? (item.final_answer_correct ? item.marks : 0);
        const icon = item.final_answer_correct ? '✓' : '✕';
        const mathSpan = item.question_latex ? `\\( ${item.question_latex} \\)` : (item.sub_skill || item.topic);
        chip.innerHTML = `
          <strong>${icon} ${earned}/${item.marks}m</strong>
          <span class="main-hist-chip-tag">${item.session_mode || 'practice'}</span>
          <span>${mathSpan}</span>
        `;
        chip.addEventListener('click', () => {
          if (histBtn) histBtn.click();
        });
        chipsEl.appendChild(chip);
      });

      if (window.renderMathInElement) {
        window.renderMathInElement(chipsEl, {
          delimiters: [{ left: '\\(', right: '\\)', display: false }],
          throwOnError: false,
        });
      }
    } catch (err) {
      console.warn('refreshMainHistoryStrip failed:', err);
    }
  }

  if (openAll && histBtn) {
    openAll.addEventListener('click', () => histBtn.click());
  }

  // Refresh strip when modal closes (in case user deleted an item) or after /validate-stream completes
  if (modal) {
    const obs = new MutationObserver(() => {
      if (modal.classList.contains('hidden')) refreshMainHistoryStrip();
    });
    obs.observe(modal, { attributes: true, attributeFilter: ['class'] });
  }

  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const res = await origFetch.apply(this, args);
    const url = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
    if (url.includes('/validate-stream')) {
      setTimeout(refreshMainHistoryStrip, 1200);
    }
    return res;
  };

  window.refreshMainHistoryStrip = refreshMainHistoryStrip;
  refreshMainHistoryStrip();
})();
