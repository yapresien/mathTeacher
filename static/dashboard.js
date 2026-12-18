(function () {
  'use strict';

  const ERROR_LABELS = {
    NONE: 'Clean Solution',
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

  const PARENT_SKILL_NAMES = {
    chain_rule: 'Composite Functions (Chain Rule)',
    product_rule: 'Products of Functions (Product Rule)',
    quotient_rule: 'Rational Functions (Quotient Rule)',
    power_and_linearity: 'Polynomial & Power Rules',
    implicit_relation: 'Implicit Relations (Specialist)',
    inverse_circular_trig: 'Inverse Circular Functions (Specialist)',
    parametric_derivative: 'Parametric Curves (Specialist)',
  };

  function labelFor(code) {
    return ERROR_LABELS[code] || (code || '').replace(/_/g, ' ');
  }

  function friendlySkill(slug) {
    return PARENT_SKILL_NAMES[slug] || (slug || 'General Calculus').replace(/_/g, ' ');
  }

  function renderMath(el) {
    if (window.renderMathInElement && el) {
      window.renderMathInElement(el, {
        delimiters: [
          { left: '$$', right: '$$', display: true },
          { left: '\\(', right: '\\)', display: false },
        ],
        throwOnError: false,
      });
    }
  }

  function whiteboardUrl(params) {
    return '/whiteboard?' + new URLSearchParams(params).toString();
  }

  let currentRole = 'student';
  let currentFilter = 'all';
  let currentScope = '';

  async function refreshView() {
    const aQs = new URLSearchParams();
    if (currentScope) aQs.set('topic', currentScope);
    const lQs = new URLSearchParams({ status: currentFilter, limit: '50' });
    if (currentScope) lQs.set('topic', currentScope);

    const [analyticsRes, listRes] = await Promise.all([
      fetch('/history/analytics' + (aQs.toString() ? '?' + aQs.toString() : '')),
      fetch('/history?' + lQs.toString()),
    ]);
    const report = await analyticsRes.json();
    const listData = await listRes.json();
    const items = listData.items || [];

    if (currentRole === 'teacher') {
      renderTeacherView(report, items);
    } else if (currentRole === 'parent') {
      renderParentView(report, items);
    } else {
      renderStudentView(report, items);
    }
  }

  function setKpis(cards) {
    const grid = document.querySelector('.kpi-grid');
    if (!grid) return;
    grid.innerHTML = cards.map(c => `
      <div class="kpi-card">
        <span class="kpi-label">${c.label}</span>
        <strong class="${c.small ? 'kpi-value-sm' : 'kpi-value'}">${c.value}</strong>
        <span class="kpi-sub">${c.sub}</span>
        ${c.ctaHtml || ''}
      </div>
    `).join('');
  }

  function renderStudentView(report, items) {
    const totals = report.totals || {};
    const repeats = report.repeated_mistakes || [];
    const activeRepeats = repeats.filter(m => m.status === 'recurring');
    const top = activeRepeats[0];

    setKpis([
      {
        label: 'Consequential Mastery',
        value: `${totals.mastery_pct ?? 0}%`,
        sub: `${totals.marks_earned ?? 0} / ${totals.marks ?? 0} marks earned`,
      },
      {
        label: 'First-Time & Retry Accuracy',
        value: `${totals.accuracy_pct ?? 0}%`,
        sub: `${totals.correct ?? 0} / ${totals.attempts ?? 0} problems solved`,
      },
      {
        label: 'Active Recurring Mistakes',
        value: String(activeRepeats.length),
        sub: 'Patterns seen ≥ 2 times',
      },
      {
        label: 'Recommended Next Focus',
        value: top ? `${top.sub_skill.replace(/_/g, ' ')} (${top.repeat_count}×)` : 'Balanced Practice',
        sub: top ? labelFor(top.error_code) : 'All rules on track',
        small: true,
        ctaHtml: top
          ? `<a href="${whiteboardUrl({ topic: (top.topic || 'differentiation').toLowerCase(), track: 'METHODS', mode: 'drill', skill: top.sub_skill, auto: '1' })}" class="btn-chip" style="text-decoration:none;">Drill Focus Area →</a>`
          : '',
      },
    ]);

    const recEl = document.getElementById('recurringList');
    recEl.innerHTML = repeats.length
      ? repeats.map(m => {
          const href = whiteboardUrl({ topic: (m.topic || 'differentiation').toLowerCase(), track: 'METHODS', mode: 'drill', skill: m.sub_skill, auto: '1' });
          return `
            <div class="pattern-card ${m.status === 'resolved' ? 'resolved' : ''}">
              <div>
                <div class="pattern-title">${m.sub_skill.replace(/_/g, ' ')} — ${labelFor(m.error_code)}</div>
                <div class="pattern-meta">${m.status.toUpperCase()} · ${m.repeat_count}× · Last seen ${m.last_seen || 'recently'}</div>
              </div>
              <a href="${href}" class="btn-retry">Drill Skill →</a>
            </div>
          `;
        }).join('')
      : '<div class="empty-msg">No recurring mistakes detected yet.</div>';

    renderSkillBars(report.by_sub_skill || [], true, !currentScope ? (report.by_topic || []) : []);
    renderSubmissionCards(items, 'student');
  }

  function renderTeacherView(report, items) {
    const totals = report.totals || {};
    const totalSec = items.reduce((acc, i) => acc + (i.time_spent_sec || 0), 0);
    const totalMarks = items.reduce((acc, i) => acc + (i.marks || 0), 0);
    const secPerMark = totalMarks ? Math.round(totalSec / totalMarks) : 0;
    const fragileCount = items.filter(i => i.final_answer_correct && (i.undo_count || 0) >= 3).length;

    const modes = report.by_session_mode || [];
    const prac = modes.find(m => m.session_mode === 'practice');
    const exam = modes.find(m => m.session_mode === 'sac' || m.session_mode === 'mock_exam');
    const pracPct = prac && prac.marks ? Math.round((prac.marks_earned / prac.marks) * 100) : null;
    const examPct = exam && exam.marks ? Math.round((exam.marks_earned / exam.marks) * 100) : null;

    setKpis([
      {
        label: 'VCAA Exam Pacing',
        value: `${secPerMark}s / mark`,
        sub: secPerMark <= 90 ? 'Within 90s/mark Exam 1 target' : 'Above 90s/mark Exam 1 target',
      },
      {
        label: 'Fragile Mastery (High Undo)',
        value: String(fragileCount),
        sub: 'Solved correctly but ≥ 3 undos',
      },
      {
        label: 'Practice vs Exam Mode',
        value: pracPct !== null ? `${pracPct}% vs ${examPct !== null ? examPct + '%' : '—'}` : `${totals.mastery_pct ?? 0}%`,
        sub: 'Untimed Practice vs SAC / Mock',
        small: true,
      },
      {
        label: 'Total Consequential Marks',
        value: `${totals.marks_earned ?? 0} / ${totals.marks ?? 0}`,
        sub: `${totals.attempts ?? 0} graded whiteboard attempts`,
      },
    ]);

    const recEl = document.getElementById('recurringList');
    const repeats = report.repeated_mistakes || [];
    recEl.innerHTML = repeats.length
      ? repeats.map(m => `
          <div class="pattern-card ${m.status === 'resolved' ? 'resolved' : ''}">
            <div>
              <div class="pattern-title">[${m.error_code}] ${labelFor(m.error_code)}</div>
              <div class="pattern-meta">Skill: ${m.sub_skill} · ${m.repeat_count} occurrences · Status: ${m.status.toUpperCase()}</div>
            </div>
            <a href="${whiteboardUrl({ topic: (m.topic || 'differentiation').toLowerCase(), track: 'METHODS', mode: 'drill', skill: m.sub_skill, auto: '1' })}" class="btn-retry">Assign Drill →</a>
          </div>
        `).join('')
      : '<div class="empty-msg">No diagnostic error codes logged yet.</div>';

    renderSkillBars(report.by_sub_skill || [], true, !currentScope ? (report.by_topic || []) : []);
    renderSubmissionCards(items, 'teacher');
  }

  function renderParentView(report, items) {
    const totals = report.totals || {};
    const activeDays = new Set(items.map(i => i.study_date).filter(Boolean)).size;
    const totalMins = Math.max(1, Math.round(items.reduce((acc, i) => acc + (i.time_spent_sec || 0), 0) / 60));
    const retries = items.filter(i => (i.attempt_number || 1) > 1);
    const retryWins = retries.filter(i => i.final_answer_correct).length;
    const mastery = totals.mastery_pct ?? 0;
    const readiness = mastery >= 80 ? 'On Track (Exam Ready)' : (mastery >= 60 ? 'Building Consistency' : 'Needs Guided Review');

    setKpis([
      {
        label: 'Active Study Days',
        value: `${activeDays} ${activeDays === 1 ? 'day' : 'days'}`,
        sub: `${totals.attempts ?? 0} total problems attempted`,
      },
      {
        label: 'Focused Practice Time',
        value: `${totalMins} mins`,
        sub: 'Active problem-solving on whiteboard',
      },
      {
        label: 'Retry Persistence',
        value: retries.length ? `${retryWins}/${retries.length} fixed` : `${totals.correct ?? 0} solved`,
        sub: 'Missed questions retried & resolved',
      },
      {
        label: 'VCE Readiness Status',
        value: readiness,
        sub: `${mastery}% overall consequential marks`,
        small: true,
      },
    ]);

    const recEl = document.getElementById('recurringList');
    const repeats = (report.repeated_mistakes || []).filter(m => m.status === 'recurring');
    recEl.innerHTML = repeats.length
      ? repeats.map(m => `
          <div class="pattern-card">
            <div>
              <div class="pattern-title">Focus Area: ${friendlySkill(m.sub_skill)}</div>
              <div class="pattern-meta">Working through "${labelFor(m.error_code)}" (${m.repeat_count} recent attempts)</div>
            </div>
          </div>
        `).join('')
      : '<div class="empty-msg">Strong consistency — no recurring trouble spots right now.</div>';

    renderSkillBars(report.by_sub_skill || [], false, !currentScope ? (report.by_topic || []) : []);
    renderSubmissionCards(items, 'parent');
  }

  function renderSkillBars(skills, showRawSlug, topics = []) {
    const skillEl = document.getElementById('skillList');
    if (!skills.length && !topics.length) {
      skillEl.innerHTML = '<div class="empty-msg">No topic attempts recorded yet.</div>';
      return;
    }
    const topicOverviewHtml = topics.length
      ? topics.map(t => {
          const tPct = t.marks ? Math.round((t.marks_earned / t.marks) * 100) : 0;
          const tCls = tPct >= 80 ? 'high' : (tPct < 60 ? 'low' : '');
          return `
            <div class="skill-row" style="border-left:3px solid #4f6ef7;">
              <div class="skill-row-top">
                <strong>TOPIC: ${t.topic}</strong>
                <span>${t.marks_earned}/${t.marks} marks (${tPct}%) · ${t.correct}/${t.attempts} solved</span>
              </div>
              <div class="bar-track"><div class="bar-fill ${tCls}" style="width:${tPct}%"></div></div>
            </div>
          `;
        }).join('')
      : '';

    skillEl.innerHTML = topicOverviewHtml + skills.map(s => {
      const pct = s.marks ? Math.round((s.marks_earned / s.marks) * 100) : 0;
      const barCls = pct >= 80 ? 'high' : (pct < 60 ? 'low' : '');
      const title = showRawSlug ? `${s.sub_skill.replace(/_/g, ' ')} (${s.track})` : friendlySkill(s.sub_skill);
      const href = whiteboardUrl({ topic: (s.topic || 'differentiation').toLowerCase(), track: s.track || 'METHODS', mode: 'drill', skill: s.sub_skill, auto: '1' });
      const practiceLink = showRawSlug
        ? ` · <a href="${href}" style="color:#93c5fd;text-decoration:none;">Practice →</a>`
        : '';
      return `
        <div class="skill-row">
          <div class="skill-row-top">
            <strong>${title}</strong>
            <span>${s.marks_earned}/${s.marks} marks (${pct}%)${practiceLink}</span>
          </div>
          <div class="bar-track"><div class="bar-fill ${barCls}" style="width:${pct}%"></div></div>
        </div>
      `;
    }).join('');
  }

  function renderSubmissionCards(items, role) {
    const subEl = document.getElementById('recentSubmissions');
    if (!items.length) {
      subEl.innerHTML = '<div class="empty-msg">No submissions match this filter yet.</div>';
      return;
    }
    subEl.innerHTML = items.map(item => {
      const earned = item.marks_earned ?? (item.final_answer_correct ? item.marks : 0);
      const badge = item.final_answer_correct
        ? `<span class="badge-ok">✓ ${earned}/${item.marks}m</span>`
        : `<span class="badge-bad">✕ ${earned}/${item.marks}m · ${labelFor(item.error_code)}</span>`;

      let metaLine = `${item.study_date || ''} · ${item.session_mode || 'practice'} · ${item.track} · Attempt #${item.attempt_number || 1}`;
      if (role === 'teacher') {
        metaLine += ` · ${item.time_spent_sec || 0}s · Step fail: ${item.first_failed_step || 'none'} · ${item.input_device || 'canvas'}`;
      } else if (role === 'parent') {
        metaLine = `${item.study_date || ''} · ${friendlySkill(item.sub_skill)} · ${Math.max(1, Math.round((item.time_spent_sec || 0) / 60))} min`;
      }

      const prob = item.question_latex ? `\\( ${item.question_latex} \\)` : (item.question_text || 'Practice Question');
      const retryHref = `/whiteboard?retry=${encodeURIComponent(item.id)}`;
      const retryLink = role !== 'parent' ? `<a href="${retryHref}" class="btn-retry">↻ Retry</a>` : '';

      return `
        <div class="sub-card">
          <img class="sub-thumb" src="${item.image_url}" alt="Handwork" loading="lazy" />
          <div>
            <div class="sub-meta">${metaLine}</div>
            <div class="sub-prob">${prob}</div>
          </div>
          <div class="sub-actions">
            ${badge}
            ${retryLink}
          </div>
        </div>
      `;
    }).join('');
    renderMath(subEl);
  }

  function syncSubtopicSelect(subtopicSel, topicSel, trackSel, selected) {
    if (!subtopicSel) return;
    const topic = topicSel ? topicSel.value : 'differentiation';
    const track = trackSel ? trackSel.value : 'METHODS';
    if (typeof window.MM_populateSubtopicSelect === 'function') {
      window.MM_populateSubtopicSelect(subtopicSel, topic, track, selected == null ? '' : selected);
    }
  }

  function initWorkflowTopicPicker(topicSel, subtopicSel, trackSel) {
    if (topicSel && typeof window.MM_populateTopicSelect === 'function') {
      window.MM_populateTopicSelect(topicSel, topicSel.value || 'differentiation');
    }
    syncSubtopicSelect(subtopicSel, topicSel, trackSel, '');
    if (topicSel) {
      topicSel.addEventListener('change', () => {
        syncSubtopicSelect(subtopicSel, topicSel, trackSel, '');
      });
    }
    if (trackSel) {
      trackSel.addEventListener('change', () => {
        syncSubtopicSelect(subtopicSel, topicSel, trackSel, '');
      });
    }
  }

  document.querySelectorAll('.role-tab').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.role-tab').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentRole = btn.dataset.role || 'student';
      refreshView();
    });
  });

  const scopeSel = document.getElementById('dashAnalyticsScope');
  if (scopeSel) {
    currentScope = scopeSel.value;
    scopeSel.addEventListener('change', () => {
      currentScope = scopeSel.value;
      refreshView();
    });
  }

  function launchWhiteboard(mode, options) {
    options = options || {};
    const topicSlug = String(options.topic || 'differentiation').toLowerCase();
    const track = options.track || 'METHODS';
    const subtopic = String(options.subtopic || options.skill || '').trim();
    const isTest = mode === 'sac' || mode === 'mock_exam';
    const params = {
      topic: topicSlug,
      track: track,
      mode: mode,
      auto: '1',
    };
    if (subtopic) params.skill = subtopic;
    if (isTest) params.test = '1';
    if (options.testId) params.test_id = options.testId;
    if (options.examType) params.exam_type = options.examType;
    window.location.href = whiteboardUrl(params);
  }

  /* ---------- Start Practice / Drill workflow selection ---------- */
  const practiceModal = document.getElementById('practiceModal');
  const practiceModalTitle = document.getElementById('practiceModalTitle');
  const practiceModalNote = document.getElementById('practiceModalNote');
  const practiceTopicSelect = document.getElementById('practiceTopicSelect');
  const practiceSubtopicSelect = document.getElementById('practiceSubtopicSelect');
  const practiceTrackSelect = document.getElementById('practiceTrackSelect');
  const practiceModalError = document.getElementById('practiceModalError');
  const beginPracticeBtn = document.getElementById('beginPracticeBtn');
  const startPracticeBtn = document.getElementById('startPracticeBtn');
  const startDrillBtn = document.getElementById('startDrillBtn');
  let practiceModalMode = 'practice';

  initWorkflowTopicPicker(practiceTopicSelect, practiceSubtopicSelect, practiceTrackSelect);

  function showPracticeModalError(message) {
    if (!practiceModalError) return;
    practiceModalError.textContent = message || '';
    practiceModalError.hidden = !message;
  }

  function openPracticeModal(mode) {
    if (!practiceModal) return;
    practiceModalMode = mode === 'drill' ? 'drill' : 'practice';
    const drill = practiceModalMode === 'drill';
    if (practiceModalTitle) practiceModalTitle.textContent = drill ? 'Start Drill' : 'Start Practice';
    if (practiceModalNote) {
      practiceModalNote.textContent = drill
        ? 'Choose a topic and the specific subtopic to drill. Drill needs one subtopic.'
        : 'Choose a topic and subtopic. Leave Subtopic on “All” to practise across the whole topic.';
    }
    if (beginPracticeBtn) beginPracticeBtn.textContent = drill ? 'Start Drill →' : 'Start Practice →';
    showPracticeModalError('');
    practiceModal.hidden = false;
    if (practiceTopicSelect) practiceTopicSelect.focus();
  }

  function closePracticeModal() {
    if (practiceModal) practiceModal.hidden = true;
    showPracticeModalError('');
  }

  if (startPracticeBtn) {
    startPracticeBtn.addEventListener('click', () => openPracticeModal('practice'));
  }
  if (startDrillBtn) {
    startDrillBtn.addEventListener('click', () => openPracticeModal('drill'));
  }
  const cancelPracticeModalBtn = document.getElementById('cancelPracticeModalBtn');
  if (cancelPracticeModalBtn) cancelPracticeModalBtn.addEventListener('click', closePracticeModal);
  if (practiceModal) {
    practiceModal.addEventListener('click', (ev) => {
      if (ev.target === practiceModal) closePracticeModal();
    });
  }
  if (beginPracticeBtn) {
    beginPracticeBtn.addEventListener('click', () => {
      const topic = practiceTopicSelect ? practiceTopicSelect.value : 'differentiation';
      const track = practiceTrackSelect ? practiceTrackSelect.value : 'METHODS';
      const subtopic = practiceSubtopicSelect ? practiceSubtopicSelect.value : '';
      if (practiceModalMode === 'drill' && !subtopic) {
        showPracticeModalError('Choose a specific subtopic to start a focused Drill.');
        if (practiceSubtopicSelect) practiceSubtopicSelect.focus();
        return;
      }
      launchWhiteboard(practiceModalMode, { topic, track, subtopic });
    });
  }

  /* ---------- Take Test workflow selection ---------- */
  const takeTestModal = document.getElementById('takeTestModal');
  const openTestModalBtn = document.getElementById('openTestModalBtn');
  const cancelTestModalBtn = document.getElementById('cancelTestModalBtn');
  const beginTestBtn = document.getElementById('beginTestBtn');
  const testTypeSelect = document.getElementById('testTypeSelect');
  const testTopicSelect = document.getElementById('testTopicSelect');
  const testSubtopicSelect = document.getElementById('testSubtopicSelect');
  const testTrackSelect = document.getElementById('testTrackSelect');
  const testIdInput = document.getElementById('testIdInput');
  const testModalError = document.getElementById('testModalError');

  initWorkflowTopicPicker(testTopicSelect, testSubtopicSelect, testTrackSelect);

  function showTestModalError(message) {
    if (!testModalError) return;
    testModalError.textContent = message || '';
    testModalError.hidden = !message;
  }

  function openTestModal() {
    if (!takeTestModal) return;
    showTestModalError('');
    if (testIdInput) testIdInput.value = '';
    takeTestModal.hidden = false;
    if (testTypeSelect) testTypeSelect.focus();
  }
  function closeTestModal() {
    if (takeTestModal) takeTestModal.hidden = true;
    showTestModalError('');
  }
  if (openTestModalBtn) openTestModalBtn.addEventListener('click', openTestModal);
  if (cancelTestModalBtn) cancelTestModalBtn.addEventListener('click', closeTestModal);
  if (takeTestModal) {
    takeTestModal.addEventListener('click', (ev) => {
      if (ev.target === takeTestModal) closeTestModal();
    });
  }
  document.addEventListener('keydown', (ev) => {
    if (ev.key !== 'Escape') return;
    if (takeTestModal && !takeTestModal.hidden) closeTestModal();
    if (practiceModal && !practiceModal.hidden) closePracticeModal();
  });

  if (beginTestBtn) {
    beginTestBtn.addEventListener('click', async () => {
      const mode = testTypeSelect ? testTypeSelect.value : 'sac';
      const topic = testTopicSelect ? testTopicSelect.value : 'differentiation';
      const track = testTrackSelect ? testTrackSelect.value : 'METHODS';
      const subtopic = testSubtopicSelect ? testSubtopicSelect.value : '';
      const typedTestId = (testIdInput ? testIdInput.value : '').trim().toUpperCase();
      showTestModalError('');
      beginTestBtn.disabled = true;
      const originalLabel = beginTestBtn.textContent;
      beginTestBtn.textContent = typedTestId ? 'Loading Test…' : 'Creating Test…';
      try {
        let testId = typedTestId;
        let launchMode = mode;
        let launchTopic = topic;
        let launchTrack = track;
        let launchExamType = 'short-answer';
        let launchSubtopic = subtopic;
        if (typedTestId) {
          // Existing server-side test paper: every candidate receives the same
          // stored questions until one candidate attempts/completes it.
          const res = await fetch('/tests/' + encodeURIComponent(typedTestId));
          if (res.status === 404) throw new Error('Test ID not found.');
          if (!res.ok) throw new Error('Could not load that test paper.');
          const paper = await res.json();
          if (!paper.available) {
            throw new Error('This test has already been attempted and cannot be reused.');
          }
          launchMode = paper.mode || launchMode;
          launchTopic = paper.topic || launchTopic;
          launchTrack = paper.track || launchTrack;
          launchExamType = paper.exam_type || launchExamType;
          launchSubtopic = paper.target_sub_skill || '';
          testId = paper.test_id || typedTestId;
        } else {
          // New fixed test paper stored in SQLite. Questions are filled in on
          // first use and then frozen for sharing.
          const fd = new FormData();
          fd.append('mode', mode);
          fd.append('topic', topic);
          fd.append('track', track);
          fd.append('exam_type', 'short-answer');
          fd.append('total', '10');
          if (subtopic) fd.append('target_sub_skill', subtopic);
          const res = await fetch('/tests', { method: 'POST', body: fd });
          if (!res.ok) throw new Error('Could not create the test paper.');
          const paper = await res.json();
          testId = paper.test_id || '';
          launchSubtopic = paper.target_sub_skill || subtopic;
          if (!testId) throw new Error('The server did not return a Test ID.');
        }
        launchWhiteboard(launchMode, {
          topic: launchTopic,
          track: launchTrack,
          examType: launchExamType,
          testId: testId,
          subtopic: launchSubtopic,
        });
      } catch (err) {
        showTestModalError(err && err.message ? err.message : 'Could not start the test.');
        beginTestBtn.disabled = false;
        beginTestBtn.textContent = originalLabel;
      }
    });
  }

  document.getElementById('recomputeBtn').addEventListener('click', async () => {
    await fetch('/history/recompute', { method: 'POST' });
    refreshView();
  });

  document.querySelectorAll('.pill[data-filter]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.pill[data-filter]').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentFilter = btn.dataset.filter || 'all';
      refreshView();
    });
  });

  refreshView();
})();
