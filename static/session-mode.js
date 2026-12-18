/* =========================================================================
   Session modes — 10-question series for the selected topic / unit.
   - Practice: topic-wide series, hints & worked solutions available.
   - Drill: focused on the selected sub-skill (URL ?skill=).
   - SAC / Mock Exam: timed, evaluation-only test workflow entered from the
     Dashboard. All 10 questions are generated up front, answers are saved
     per question (reattempts replace the saved answer), and evaluation of
     every problem happens individually only when Finish Test is clicked.
   ========================================================================= */
(function () {
  "use strict";

  const SERIES_LENGTH = 10;
  const GENERATION_CONCURRENCY = 3;
  const WARN_SECONDS = 20 * 60;   // amber / crimson-yellow warning
  const DANGER_SECONDS = 5 * 60;  // red danger warning

  const MODE_CONFIG = {
    practice: { label: "Practice", minutes: 0, exam: false },
    drill: { label: "Drill", minutes: 0, exam: false },
    sac: { label: "SAC", minutes: 45, exam: true },
    mock_exam: { label: "Mock Exam", minutes: 60, exam: true },
  };

  const ERROR_LABELS = {
    NONE: "",
    CHAIN_INNER_DERIV: "Missing Inner Derivative",
    PRODUCT_RULE_FORM: "Product Rule Structure",
    QUOTIENT_RULE_FORM: "Quotient Rule Sign / Denom",
    IMPLICIT_DYDX_OMITTED: "Missing dy/dx on y-term",
    ALGEBRA_SIGN_SLIP: "Algebra / Sign Slip",
    INDEX_OR_SURD_SLIP: "Index / Surd Rewrite",
    EXACT_VALUE_OR_LOG: "Exact Value / log_e Form",
    PREMATURE_STOP: "Stopped Before Final Step",
    SHOW_THAT_STEP_GAP: "Missing Proof Step",
    INCOMPLETE_WORK: "Incomplete Working",
  };

  const nativeFetch = window.fetch.bind(window);
  const bootParams = new URLSearchParams(window.location.search);
  const urlSkill = (bootParams.get("skill") || "").trim();
  const bootTestId = (bootParams.get("test_id") || "").trim();

  let series = null;
  let timerId = null;
  let toastTimer = null;

  // The session manager handles the initial question display itself.
  window.__wbSessionAutoHandlesBoot = true;

  function el(id) {
    return document.getElementById(id);
  }

  function val(id) {
    const node = el(id);
    return node ? node.value : "";
  }

  function selectedLabel(id, fallback) {
    const node = el(id);
    if (!node || node.selectedIndex < 0) return fallback;
    return (node.options[node.selectedIndex] || {}).textContent || fallback;
  }

  function toast(msg) {
    const node = el("actionToast");
    if (!node) return;
    node.textContent = msg;
    node.classList.remove("hidden");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      node.classList.add("hidden");
    }, 3800);
  }
  window.__wbSessionToast = toast;

  function configFor(mode) {
    return MODE_CONFIG[(mode || "practice").toLowerCase()] || MODE_CONFIG.practice;
  }

  function currentMode() {
    return (val("sessionModeSelect") || "practice").toLowerCase();
  }

  function config() {
    return configFor(series ? series.mode : currentMode());
  }

  function isTestMode(mode) {
    return !!configFor(mode || (series ? series.mode : currentMode())).exam;
  }

  function usesSeries(mode) {
    const m = (mode || (series ? series.mode : currentMode()) || "practice").toLowerCase();
    // SAC / Mock Exam use the cached test series; Drill keeps its focused
    // 10-question series. Practice is the original single-question flow.
    return m === "drill" || isTestMode(m);
  }
  window.__wbSessionUsesSeries = function (mode) {
    return usesSeries(mode);
  };

  function filtersKey() {
    return [
      currentMode(),
      val("topicSelect"),
      val("subtopicSelect"),
      val("trackSelect"),
      val("examTypeSelect"),
    ].join("|");
  }

  function syncSubtopicSelect(selected) {
    const subEl = el("subtopicSelect");
    if (!subEl) return;
    const topicEl = el("topicSelect");
    const trackEl = el("trackSelect");
    if (typeof window.MM_populateSubtopicSelect === "function") {
      window.MM_populateSubtopicSelect(
        subEl,
        topicEl ? topicEl.value : "differentiation",
        trackEl ? trackEl.value : "METHODS",
        selected == null ? "" : selected
      );
    }
  }

  function formatClock(ms) {
    const total = Math.max(0, Math.ceil(ms / 1000));
    const mins = Math.floor(total / 60);
    const secs = total % 60;
    return mins + ":" + (secs < 10 ? "0" : "") + secs;
  }

  function stopTimer() {
    if (timerId) {
      clearInterval(timerId);
      timerId = null;
    }
  }

  function startTimer() {
    stopTimer();
    timerId = setInterval(tick, 1000);
    tick();
  }

  function tick() {
    if (!series || !series.deadline) return;
    const left = series.deadline - Date.now();
    if (left <= 0 && !series.expired) {
      series.expired = true;
      stopTimer();
      // The test has timed out: release the cached question set so a later
      // test session is allowed to generate a fresh set.
      clearActiveTestCache();
      toast("Time is up — click Finish Test to evaluate your saved answers.");
    }
    render();
  }

  function lockScope(lock) {
    ["topicSelect", "subtopicSelect", "trackSelect", "sessionModeSelect", "examTypeSelect"].forEach(function (id) {
      const node = el(id);
      if (!node) return;
      node.disabled = !!lock;
      node.title = lock
        ? "Locked during an active SAC / Mock Exam — finish the test to change settings."
        : "";
    });
  }

  function applyModeLocks() {
    const mode = series ? series.mode : currentMode();
    const cfg = configFor(mode);
    const activeExam = !!cfg.exam && !!(series && !series.finished);
    document.body.classList.toggle("mm-session-exam", !!cfg.exam);
    document.body.classList.toggle("mm-session-sac", mode === "sac");
    document.body.classList.toggle("mm-session-mock", mode === "mock_exam");
    document.body.classList.toggle("mm-session-timed", cfg.minutes > 0);
    lockScope(activeExam);
  }

  function questionSignature(q) {
    const latex = (q && q.question_latex) || "";
    const text = (q && q.question_text) || "";
    return (latex + "|" + text).replace(/\s+/g, "").toLowerCase();
  }

  async function fetchGeneratedQuestion(s, slot) {
    const fd = new FormData();
    fd.append("topic", s.topic);
    fd.append("track", s.track);
    fd.append("exam_type", s.examType);
    if (s.targetSkill) fd.append("target_sub_skill", s.targetSkill);
    if (s.testId) {
      // Server-side test papers are immutable: the first candidate to reach
      // an index stores the question, and every later candidate receives it.
      fd.append("test_id", s.testId);
      fd.append("session_id", s.id);
      fd.append("question_index", String(slot.index));
    }

    const res = await nativeFetch("/generate-question", { method: "POST", body: fd });
    if (!res.ok) {
      let msg = "Failed to generate question (" + res.status + ")";
      try {
        const data = await res.json();
        if (data && data.detail) {
          msg = typeof data.detail === "string" ? data.detail : msg;
        }
      } catch (_) {}
      throw new Error(msg);
    }
    return res.json();
  }

  function loadSlot(s, slot) {
    if (!slot) return Promise.reject(new Error("Question slot missing"));
    if (slot.data) return Promise.resolve(slot.data);
    if (slot.promise) return slot.promise;
    if (s.cachingStopped) {
      return Promise.reject(new Error("Question caching stopped."));
    }
    if (s.cachedOnly) {
      // Restored test sessions are frozen: never call /generate-question for
      // a slot that is missing; the cached bank is the source of truth.
      return Promise.reject(new Error("This question is not cached for the active test."));
    }

    slot.status = "generating";
    slot.error = null;
    render();

    const p = (async function () {
      let lastErr = null;
      for (let attempt = 0; attempt < 3; attempt++) {
        if (series !== s || s.cachingStopped) throw new Error("series replaced");
        try {
          const q = await fetchGeneratedQuestion(s, slot);
          if (series !== s || s.cachingStopped) throw new Error("series replaced");
          const sig = questionSignature(q);
          if (s.signatures.has(sig) && attempt < 2) {
            lastErr = new Error("duplicate question generated");
            continue;
          }
          s.signatures.add(sig);
          slot.data = q;
          slot.status = "ready";
          slot.error = null;
          if (series === s) {
            saveActiveSeriesSnapshot();
            maybeMarkPrepared(s);
          }
          if (series === s && s.displayedIndex === null) {
            const currentSlot = s.questions[s.currentIndex];
            if (
              slot.index === s.currentIndex ||
              (currentSlot && currentSlot.status === "error")
            ) {
              displayQuestion(s, slot.index);
            }
          }
          render();
          return q;
        } catch (err) {
          lastErr = err;
          if (err && err.message === "series replaced") throw err;
        }
      }
      if (s.cachingStopped) {
        throw lastErr || new Error("Question caching stopped.");
      }
      slot.status = "error";
      slot.error = (lastErr && lastErr.message) || "Question generation failed";
      if (series === s) {
        saveActiveSeriesSnapshot();
        maybeMarkPrepared(s);
      }
      if (series === s && s.displayedIndex === null) {
        const currentSlot = s.questions[s.currentIndex];
        if (currentSlot && currentSlot.status === "error") {
          // The first slot never produced a question — fall back to the first
          // ready slot so the series is still usable (Q1 stays marked ⚠).
          const ready = s.questions.find(function (q) { return !!q.data; });
          if (ready) displayQuestion(s, ready.index);
        }
      }
      render();
      throw lastErr || new Error(slot.error);
    })();

    slot.promise = p;
    p.finally(function () {
      if (slot.promise === p) slot.promise = null;
    }).catch(function () {});
    return p;
  }

  function pregenerateSeries(s) {
    let nextIndex = 0;
    async function worker() {
      while (series === s && !s.cachingStopped) {
        const i = nextIndex++;
        if (i >= s.questions.length) return;
        try {
          await loadSlot(s, s.questions[i]);
        } catch (_) {}
      }
    }
    const workers = [];
    for (let i = 0; i < Math.min(GENERATION_CONCURRENCY, s.questions.length); i++) {
      workers.push(worker());
    }
    return Promise.all(workers).then(function () {
      if (series === s && s.displayedIndex === null) {
        const ready = s.questions.find(function (q) { return !!q.data; });
        if (ready) displayQuestion(s, ready.index);
      }
    });
  }

  function displayQuestion(s, index) {
    if (!s || series !== s) return null;
    const slot = s.questions[index];
    if (!slot || !slot.data) return null;

    const cfg = configFor(s.mode);
    if (!s.startedAt && cfg.minutes > 0 && s.prepared) {
      s.startedAt = Date.now();
      s.deadline = s.startedAt + cfg.minutes * 60000;
      startTimer();
    }

    s.currentIndex = index;
    s.displayedIndex = index;
    if (typeof window.__wbDisplayQuestion === "function") {
      window.__wbDisplayQuestion(slot.data);
    }
    if (typeof window.__wbSetSheetSubmitted === "function") {
      window.__wbSetSheetSubmitted(false);
    }
    saveActiveSeriesSnapshot();
    render();
    return slot.data;
  }

  function startSeries(reason) {
    stopTimer();
    const mode = currentMode();
    if (!usesSeries(mode)) {
      // Practice is the original single-question workflow handled directly
      // by whiteboard-app.js — never start a cached 10-question series.
      series = null;
      applyModeLocks();
      render();
      return null;
    }
    const cfg = configFor(mode);
    const questions = [];
    for (let i = 0; i < SERIES_LENGTH; i++) {
      questions.push({
        index: i,
        data: null,
        status: "generating",
        error: null,
        promise: null,
        submission: null,
        outcome: null,
        attempts: 0,
        reattempting: false,
      });
    }

    const s = {
      runId: (series && series.runId ? series.runId : 0) + 1,
      key: filtersKey(),
      mode: mode,
      topic: val("topicSelect"),
      track: val("trackSelect"),
      examType: val("examTypeSelect"),
      targetSkill: (mode === "drill" || isTestMode(mode))
        ? (val("subtopicSelect") || urlSkill)
        : "",
      questions: questions,
      signatures: new Set(),
      currentIndex: 0,
      displayedIndex: null,
      startedAt: 0,
      deadline: 0,
      expired: false,
      finished: false,
      cancelled: false,
      prepared: false,
      cachedOnly: false,
      cachingStopped: false,
      evaluating: false,
      total: SERIES_LENGTH,
      testId: bootTestId || "",
      id: "sess_" + Math.random().toString(36).slice(2, 10),
    };
    s.title =
      cfg.label + " · " + selectedLabel("topicSelect", s.topic) + " · " + s.track;

    series = s;
    window.__wbSessionId = s.id;
    window.__wbSessionTitle = s.title;
    window.__wbTestId = s.testId || "";
    const existingOverlay = el("sessionFinishOverlay");
    if (existingOverlay) existingOverlay.hidden = true;
    if (cfg.exam) {
      document.body.classList.remove("solution-pane-open");
      const solPaneBody = el("solutionPaneBody");
      if (solPaneBody) solPaneBody.innerHTML = "";
    }

    applyModeLocks();
    render();
    if (reason) {
      toast(
        cfg.label + " session started — generating all " + SERIES_LENGTH +
        " questions for " + selectedLabel("topicSelect", s.topic) + " (" + s.track + ")."
      );
    }
    saveActiveSeriesSnapshot();
    s.generationPromise = pregenerateSeries(s);
    return s;
  }

  function ensureSeries() {
    if (!usesSeries(series ? series.mode : currentMode())) return null;
    if (!series || series.key !== filtersKey()) startSeries(false);
    return series;
  }

  function questionOptionLabel(slot, s) {
    let label = "Q" + (slot.index + 1);
    if (slot.reattempting) label += " ↻";
    else if (slot.status === "pending") label += " ●";
    else if (slot.status === "error") label += " ⚠";
    else if (slot.status === "correct") label += " ✓";
    else if (slot.status === "incorrect") label += " ✕";
    else if (slot.status === "evaluated") {
      label += slot.outcome && slot.outcome.final_answer_correct ? " ✓" : " ✕";
    }
    if (s.finished) {
      const o = slot.outcome;
      if (o && o.marks != null) {
        label += " " + Number(o.marks_earned || 0) + "/" + Number(o.marks);
      }
    }
    return label;
  }


  function slotGradeState(slot) {
    const o = slot && slot.outcome;
    if (!o) {
      if (slot && slot.status === "correct") return "full";
      if (slot && slot.status === "incorrect") return "wrong";
      return "pending";
    }
    const maxM = o.marks != null ? Number(o.marks) : null;
    const earnedM = o.marks_earned != null ? Number(o.marks_earned) : null;
    if (maxM !== null && maxM > 0 && earnedM !== null) {
      if (earnedM >= maxM) return "full";
      if (earnedM > 0) return "partial";
      return "wrong";
    }
    return o.final_answer_correct ? "full" : "wrong";
  }

  function renderPrepAndProblemBadges(s, readyCount) {
    let banner = el("sessionPrepBanner");
    if (!banner) {
      banner = document.createElement("div");
      banner.id = "sessionPrepBanner";
      banner.setAttribute("role", "status");
      banner.setAttribute("aria-live", "polite");
      document.body.appendChild(banner);
    }
    const stillGenerating = !!(
      s &&
      !s.finished &&
      !s.prepared &&
      s.questions.some(function (slot) {
        return slot.status === "generating";
      })
    );
    banner.hidden = !stillGenerating;
    if (stillGenerating) {
      banner.textContent =
        "Test preparation is in progress… (" + readyCount + " / " + s.total + ")";
    }

    const qBox = el("generatedQuestionBox");
    if (!qBox) return;
    let bar = el("sessionQuestionBadges");
    if (!bar) {
      bar = document.createElement("nav");
      bar.id = "sessionQuestionBadges";
      bar.setAttribute("aria-label", "Worksheet questions");
      qBox.insertBefore(bar, qBox.firstChild);
    }
    if (!s) {
      bar.hidden = true;
      bar.innerHTML = "";
      bar.dataset.renderSig = "";
      return;
    }
    bar.hidden = false;

    // The timer re-renders every second; only rebuild the question cards when
    // something visible in the list actually changes (and never lose scroll).
    const sig = JSON.stringify([
      s.id,
      s.finished,
      s.currentIndex,
      s.displayedIndex,
      s.questions.map(function (slot) {
        return [
          slot.index,
          slot.status,
          slot.error || "",
          slot.data ? questionSignature(slot.data) : "",
          slot.data && slot.data.marks,
          slotGradeState(slot),
          slot.outcome && slot.outcome.marks_earned,
        ];
      }),
    ]);
    if (bar.dataset.renderSig === sig) return;
    bar.dataset.renderSig = sig;
    bar.innerHTML = "";

    s.questions.forEach(function (slot) {
      const gradeState = slotGradeState(slot);
      const isActive = slot.index === s.currentIndex;

      const card = document.createElement("a");
      card.href = "#q-" + (slot.index + 1);
      card.className =
        "step-row session-q-card" +
        (isActive ? " active" : "") +
        (gradeState !== "pending" ? " state-" + gradeState : "");
      card.setAttribute("aria-current", isActive ? "true" : "false");

      const top = document.createElement("div");
      top.className = "step-top";

      const numLabel = document.createElement("span");
      numLabel.className = "step-num";
      numLabel.textContent = "Question " + (slot.index + 1);

      const pill = document.createElement("span");
      pill.className = "badge session-q-pill";
      const o = slot.outcome;
      if (gradeState === "full") {
        pill.textContent =
          o && o.marks != null
            ? "✓ " + Number(o.marks_earned || 0) + "/" + Number(o.marks)
            : "✓ Full";
      } else if (gradeState === "partial") {
        pill.textContent =
          o && o.marks != null
            ? Number(o.marks_earned || 0) + "/" + Number(o.marks)
            : "Partial";
      } else if (gradeState === "wrong") {
        pill.textContent =
          o && o.marks != null
            ? "✕ " + Number(o.marks_earned || 0) + "/" + Number(o.marks)
            : "✕ Wrong";
      } else if (slot.status === "pending") {
        pill.textContent = "Saved";
      } else if (slot.status === "generating") {
        pill.textContent = "Preparing…";
      } else if (slot.status === "error") {
        pill.textContent = "⚠ Retry";
      } else {
        pill.textContent = slot.data && slot.data.marks ? slot.data.marks + "m" : "Ready";
      }

      top.appendChild(numLabel);
      top.appendChild(pill);
      card.appendChild(top);

      const preview = document.createElement("div");
      preview.className = "session-q-preview";
      if (slot.data && slot.data.question_text) {
        if (window.renderMixedText) {
          window.renderMixedText(preview, slot.data.question_text);
        } else {
          preview.textContent = slot.data.question_text;
        }
      } else if (slot.status === "generating") {
        preview.textContent = "Generating question…";
      } else if (slot.status === "error") {
        preview.textContent = slot.error || "Could not generate question.";
      }
      card.appendChild(preview);

      // Test question cards double as drag sources: dropping one on the
      // sheet copies that question's content without changing the current
      // question or submitting anything.
      card.setAttribute("draggable", "true");
      card.title = "Drag onto the sheet to copy this question";
      card.addEventListener("dragstart", function (ev) {
        let text = "";
        if (slot.data && typeof window.__wbQuestionCopyText === "function") {
          text = window.__wbQuestionCopyText(slot.data);
        }
        if (!text) {
          text = (preview.innerText || preview.textContent || "").trim();
        }
        if (!text) {
          ev.preventDefault();
          return;
        }
        try {
          ev.dataTransfer.effectAllowed = "copy";
          ev.dataTransfer.setData(
            "application/x-mm-question",
            JSON.stringify({ text: text })
          );
          ev.dataTransfer.setData("text/plain", text);
        } catch (_) {}
        document.body.classList.add("mm-question-dragging");
        card.classList.add("mm-question-dragging");
        if (window.__wbSessionToast) {
          window.__wbSessionToast("Drop the question on the sheet to copy it.");
        }
      });
      card.addEventListener("dragend", function () {
        document.body.classList.remove("mm-question-dragging");
        card.classList.remove("mm-question-dragging");
      });

      card.addEventListener("click", function (ev) {
        ev.preventDefault();
        if (typeof window.__wbSessionGoToQuestion === "function") {
          window.__wbSessionGoToQuestion(slot.index);
        }
      });

      bar.appendChild(card);
    });
  }

  window.__wbSessionCurrentSlot = function () {
    return series ? series.questions[series.currentIndex] || null : null;
  };


  const SERIES_SNAPSHOT_KEY = "mm_active_test_series_v1";

  function clearActiveTestCache() {
    try {
      localStorage.removeItem(SERIES_SNAPSHOT_KEY);
    } catch (_) {}
  }

  function saveActiveSeriesSnapshot() {
    if (!series || !isTestMode(series.mode)) return;
    // A finished, timed-out, or admin-cancelled test releases its cached
    // question bank. Never write it back on pagehide/visibilitychange.
    if (series.finished || series.expired || series.cancelled) return;
    try {
      const payload = {
        v: 3,
        id: series.id,
        testId: series.testId || "",
        title: series.title,
        key: series.key,
        mode: series.mode,
        topic: series.topic,
        track: series.track,
        examType: series.examType,
        targetSkill: series.targetSkill || "",
        currentIndex: series.currentIndex,
        displayedIndex: series.displayedIndex,
        startedAt: series.startedAt,
        deadline: series.deadline,
        expired: false,
        finished: false,
        prepared: !!series.prepared,
        total: series.total,
        questions: series.questions.map(function (slot) {
          return {
            index: slot.index,
            data: slot.data || null,
            status: slot.data
              ? (slot.status === "generating" ? "ready" : slot.status)
              : (slot.status === "error" ? "error" : "generating"),
            error: slot.error || null,
            submission: slot.submission || null,
            outcome: slot.outcome || null,
            attempts: slot.attempts || 0,
            reattempting: !!slot.reattempting,
          };
        }),
      };
      localStorage.setItem(SERIES_SNAPSHOT_KEY, JSON.stringify(payload));
    } catch (_) {}
  }

  function readActiveSnapshot() {
    try {
      const raw = localStorage.getItem(SERIES_SNAPSHOT_KEY);
      if (!raw) return null;
      const snap = JSON.parse(raw);
      if (!snap || typeof snap !== "object") return null;
      if (
        !snap.id ||
        !isTestMode(snap.mode) ||
        snap.finished ||
        snap.expired ||
        snap.cancelled ||
        !Array.isArray(snap.questions) ||
        snap.questions.length === 0
      ) {
        // Released tests (finished / timed out / cancelled) must not keep
        // serving a stale cached bank.
        if (snap && (snap.finished || snap.expired || snap.cancelled)) {
          clearActiveTestCache();
        }
        return null;
      }
      return snap;
    } catch (_) {
      return null;
    }
  }

  function snapshotMatchesFilters(snap) {
    if (!snap) return false;
    // A Dashboard launch of a specific server-side test paper must never be
    // hijacked by an older cached test for the same topic/mode.
    if (bootTestId && (snap.testId || "") !== bootTestId) return false;
    return !snap.key || snap.key === filtersKey();
  }

  function savedTestSeriesMatches() {
    return snapshotMatchesFilters(readActiveSnapshot());
  }

  function questionPreparationSettled(s) {
    return !!s && s.questions.every(function (slot) {
      return !!slot.data || slot.status === "error";
    });
  }

  function maybeMarkPrepared(s) {
    if (!s || series !== s || s.prepared) return;
    if (!questionPreparationSettled(s)) return;
    s.prepared = true;
    const cfg = configFor(s.mode);
    if (!s.startedAt && cfg.minutes > 0) {
      s.startedAt = Date.now();
      s.deadline = s.startedAt + cfg.minutes * 60000;
    }
    if (s.deadline > 0 && !s.expired && !s.finished && !s.cancelled) {
      startTimer();
    }
    saveActiveSeriesSnapshot();
    render();
  }

  function applySnapshotToSelects(snap) {
    if (!snap) return;
    // Reloads of a test started from the in-page selector may not carry the
    // mode/topic/track in the URL; use the cached series values when absent.
    if (!bootParams.get("mode") && snap.mode && el("sessionModeSelect")) {
      el("sessionModeSelect").value = snap.mode;
    }
    if (!bootParams.get("topic") && snap.topic && el("topicSelect")) {
      el("topicSelect").value = snap.topic;
    }
    if (!bootParams.get("track") && snap.track && el("trackSelect")) {
      el("trackSelect").value = snap.track;
    }
    if (!bootParams.get("exam_type") && snap.examType && el("examTypeSelect")) {
      el("examTypeSelect").value = snap.examType;
    }
    const bootSkill = (bootParams.get("skill") || "").trim();
    syncSubtopicSelect(bootSkill || snap.targetSkill || "");
  }

  function restoreActiveSeriesSnapshot() {
    try {
      const snap = readActiveSnapshot();
      if (!snap) return false;
      applySnapshotToSelects(snap);
      if (!snapshotMatchesFilters(snap)) return false;

      const allDataAlreadyCached = snap.questions.every(function (q) {
        return !!(q && q.data);
      });
      const wasStarted = !!(
        snap.prepared ||
        Number(snap.startedAt) > 0 ||
        allDataAlreadyCached
      );

      const restored = {
        runId: 1,
        key: snap.key || filtersKey(),
        mode: snap.mode,
        topic: snap.topic,
        track: snap.track,
        examType: snap.examType,
        targetSkill: snap.targetSkill || "",
        questions: snap.questions.map(function (q, idx) {
          const hasData = !!(q && q.data);
          let status = hasData ? (q.status || "ready") : "generating";
          if (!hasData && q && q.status === "error") status = "error";
          if (!hasData && wasStarted) status = "error";
          return {
            index: idx,
            data: hasData ? q.data : null,
            status: status,
            error: q.error || null,
            promise: null,
            submission: q.submission || null,
            outcome: q.outcome || null,
            attempts: q.attempts || 0,
            reattempting: !!q.reattempting,
          };
        }),
        signatures: new Set(),
        currentIndex: Math.max(0, Math.min(snap.questions.length - 1, Number(snap.currentIndex) || 0)),
        displayedIndex: null,
        startedAt: Number(snap.startedAt) || 0,
        deadline: Number(snap.deadline) || 0,
        expired: false,
        finished: false,
        cancelled: false,
        prepared: wasStarted,
        cachedOnly: wasStarted,
        cachingStopped: false,
        evaluating: false,
        total: Number(snap.total) || snap.questions.length,
        testId: snap.testId || "",
        id: snap.id,
        title: snap.title || "",
      };
      restored.questions.forEach(function (slot) {
        if (slot.data) restored.signatures.add(questionSignature(slot.data));
      });

      series = restored;
      window.__wbSessionId = restored.id;
      window.__wbSessionTitle = restored.title;
      window.__wbTestId = restored.testId || "";
      applyModeLocks();

      let targetSlot = restored.questions[restored.currentIndex];
      if (!targetSlot || !targetSlot.data) {
        targetSlot = restored.questions.find(function (slot) { return !!slot.data; });
      }
      if (targetSlot && targetSlot.data) {
        displayQuestion(restored, targetSlot.index);
      }

      if (wasStarted) {
        // Active test: questions are frozen/cached. NEVER call
        // /generate-question again, including after a reload or crash.
        if (!restored.deadline) {
          const cfg = configFor(restored.mode);
          restored.startedAt = Date.now();
          restored.deadline = restored.startedAt + cfg.minutes * 60000;
          saveActiveSeriesSnapshot();
        }
        startTimer();
      } else if (restored.questions.some(function (slot) { return !slot.data; })) {
        // Test preparation was interrupted before the test clock started;
        // reuse already-cached questions and only fetch missing slots.
        restored.generationPromise = pregenerateSeries(restored);
      }
      render();
      if (wasStarted) {
        if (restored.expired) {
          toast("Time is up — click Finish Test to evaluate your saved answers.");
        } else {
          toast("Resumed active " + configFor(restored.mode).label + " at Q" + (restored.currentIndex + 1) + ".");
        }
      } else {
        toast("Resumed test preparation — cached questions were kept.");
      }
      return true;
    } catch (_) {
      return false;
    }
  }

  function cancelActiveTestSeries(reason) {
    if (!series || !isTestMode(series.mode)) return false;
    if (series.finished || series.expired || series.cancelled) return false;
    series.cancelled = true;
    stopTimer();
    clearActiveTestCache();
    render();
    toast(reason || "Test cancelled by administrator.");
    return true;
  }

  window.__wbRestoreActiveTestSeries = restoreActiveSeriesSnapshot;
  window.__wbCancelActiveTestSeries = function (reason) {
    return cancelActiveTestSeries(reason || "Test cancelled by administrator.");
  };
  window.addEventListener("storage", function (ev) {
    if (ev.key !== SERIES_SNAPSHOT_KEY) return;
    if (!ev.newValue) {
      // Cache removed in another tab (timeout / finish / admin cancellation).
      cancelActiveTestSeries("Test cancelled — the cached test was released.");
      return;
    }
    try {
      const snap = JSON.parse(ev.newValue);
      if (snap && snap.cancelled) {
        cancelActiveTestSeries("Test cancelled by administrator.");
      }
    } catch (_) {}
  });
  window.addEventListener("mm:test-cancelled", function (ev) {
    const detail = (ev && ev.detail) || {};
    if (!detail.sessionId || !series || detail.sessionId === series.id) {
      cancelActiveTestSeries(detail.reason || "Test cancelled by administrator.");
    }
  });

  function render() {
    const wrap = el("sessionStatus");
    if (!wrap) return;
    if (!series) {
      wrap.hidden = true;
      renderPrepAndProblemBadges(null, 0);
      return;
    }
    wrap.hidden = false;

    const cfg = configFor(series.mode);
    const modeEl = el("sessionModeLabel");
    const progressEl = el("sessionProgress");
    const timerEl = el("sessionTimer");
    const selectEl = el("sessionQuestionSelect");
    const reattemptBtn = el("sessionReattemptBtn");
    const giveUpBtn = el("sessionGiveUpBtn");
    const finishBtn = el("sessionFinishBtn");
    const testIdEl = el("sessionTestId");
    const dashboardBtn = el("sessionDashboardBtn");

    const exam = isTestMode(series.mode);
    if (modeEl) {
      modeEl.textContent = cfg.label;
      modeEl.hidden = exam;
    }

    const readyCount = series.questions.filter(function (slot) {
      return !!slot.data;
    }).length;
    renderPrepAndProblemBadges(series, readyCount);
    const savedCount = series.questions.filter(function (slot) {
      return slot.status === "pending" ||
        slot.status === "evaluated" ||
        slot.status === "correct" ||
        slot.status === "incorrect";
    }).length;
    let progress;
    if (series.finished) {
      progress = "Complete · " + readyCount + " / " + series.total;
    } else if (series.displayedIndex === null) {
      progress = "Preparing… " + readyCount + " / " + series.total;
    } else if (cfg.exam) {
      progress = "Question " + (series.currentIndex + 1) + " / " + series.total +
        " · " + savedCount + " saved";
    } else {
      progress = "Question " + (series.currentIndex + 1) + " / " + series.total;
    }
    if (progressEl) {
      progressEl.textContent = progress;
      progressEl.hidden = exam;
    }

    if (selectEl) {
      if (exam) {
        selectEl.hidden = true;
        selectEl.innerHTML = "";
      } else {
        selectEl.hidden = false;
        selectEl.innerHTML = "";
        series.questions.forEach(function (slot) {
          const opt = document.createElement("option");
          opt.value = String(slot.index);
          opt.textContent = questionOptionLabel(slot, series);
          if (slot.index === series.currentIndex) opt.selected = true;
          selectEl.appendChild(opt);
        });
        selectEl.value = String(series.currentIndex);
        selectEl.disabled = series.evaluating || series.finished;
      }
    }

    if (timerEl) {
      timerEl.classList.remove("session-timer-warn", "session-timer-danger");
      if (cfg.minutes > 0) {
        timerEl.hidden = false;
        const left = series.deadline
          ? series.deadline - Date.now()
          : cfg.minutes * 60000;
        if (series.finished) timerEl.textContent = "Done";
        else if (series.expired) timerEl.textContent = "Time up";
        else if (series.deadline) timerEl.textContent = formatClock(left);
        else timerEl.textContent = formatClock(cfg.minutes * 60000);

        if (!series.finished) {
          if (series.expired || left <= DANGER_SECONDS * 1000) {
            timerEl.classList.add("session-timer-danger");
          } else if (left <= WARN_SECONDS * 1000) {
            timerEl.classList.add("session-timer-warn");
          }
        }
      } else {
        timerEl.hidden = true;
      }
    }

    if (reattemptBtn) {
      // Test-mode answers stay editable in their own workspace; there is no
      // need for a separate per-question reattempt action.
      reattemptBtn.hidden = true;
      reattemptBtn.disabled = true;
    }

    if (testIdEl) {
      const showTestId = isTestMode(series.mode) && !!series.testId;
      testIdEl.hidden = !showTestId;
      testIdEl.textContent = showTestId ? "Test " + series.testId : "";
      testIdEl.title = showTestId
        ? "Share this Test ID with another candidate before it is attempted."
        : "";
    }

    if (dashboardBtn) {
      const canLeave = isTestMode(series.mode) &&
        (series.finished || series.cancelled || series.expired);
      dashboardBtn.hidden = !canLeave;
    }

    if (giveUpBtn) {
      const showGiveUp = isTestMode(series.mode);
      giveUpBtn.hidden = !showGiveUp || series.finished || series.evaluating;
      giveUpBtn.disabled = series.evaluating || series.cancelled;
    }

    if (finishBtn) {
      const show = isTestMode(series.mode);
      finishBtn.hidden = !show;
      finishBtn.disabled = series.evaluating || (!series.prepared && !series.finished);
      finishBtn.textContent = series.finished
        ? "Results"
        : (series.evaluating
            ? "Evaluating…"
            : (!series.prepared ? "Caching questions…" : "Finish Test"));
    }
  }

  window.__wbSessionCurrentIndex = function () {
    return series ? series.currentIndex : 0;
  };

  window.__wbSessionCanAdvance = function () {
    if (!series) return true;
    if (series.finished) return false;
    if (series.evaluating) return false;
    if (
      isTestMode(series.mode) &&
      series.displayedIndex !== null &&
      series.currentIndex >= series.total - 1
    ) {
      return false;
    }
    return true;
  };

  window.__wbSessionBlockedReason = function () {
    if (!series) return "";
    if (series.finished) {
      return "Test finished — open Results to review, or return to the Dashboard to start a new test.";
    }
    if (series.evaluating) return "Test is being evaluated — please wait.";
    if (
      isTestMode(series.mode) &&
      series.displayedIndex !== null &&
      series.currentIndex >= series.total - 1
    ) {
      return "You are on the last question — click Finish Test to evaluate your saved answers.";
    }
    return "";
  };

  window.__wbSessionTakeNextQuestion = async function () {
    // Only SAC / Mock Exam and Drill use the cached question series.
    if (!usesSeries(series ? series.mode : currentMode())) return null;
    let s = series;
    if (!s || s.key !== filtersKey()) {
      s = startSeries(false);
    }
    if (s.finished) {
      toast("Test finished — open Results to review, or return to the Dashboard for a new test.");
      return null;
    }

    let target = s.currentIndex;
    if (s.displayedIndex !== null) {
      if (s.currentIndex >= s.total - 1) {
        if (isTestMode(s.mode)) {
          toast("Last question — click Finish Test to evaluate all answers.");
          return null;
        }
        s = startSeries(false);
        target = 0;
      } else {
        target = s.currentIndex + 1;
      }
    }

    try {
      const q = await loadSlot(s, s.questions[target]);
      if (series !== s || !q) return null;
      if (s.displayedIndex === target && s.questions[target].data) {
        render();
        return s.questions[target].data;
      }
      return displayQuestion(s, target);
    } catch (err) {
      if (series === s) {
        toast("Could not load question " + (target + 1) + ": " + err.message);
      }
      return null;
    }
  };

  window.__wbSessionGoToQuestion = async function (index) {
    const s = ensureSeries();
    if (!s) return null;
    if (s.finished) {
      toast("Test finished — review the results table.");
      render();
      return null;
    }
    if (s.evaluating) {
      toast("Test is being evaluated — please wait.");
      render();
      return null;
    }
    const target = Math.max(0, Math.min(s.total - 1, Number(index) || 0));
    if (s.displayedIndex === target && s.questions[target].data) {
      render();
      return s.questions[target].data;
    }
    // Leaving a question with unsubmitted ink autosaves it first, matching
    // the Next Question flow and protecting test answers from being lost.
    if (
      !isTestMode(s.mode) &&
      !document.body.classList.contains("mm-session-exam") &&
      s.displayedIndex !== null &&
      typeof window.__wbAutoSubmitIfInk === "function"
    ) {
      const saved = await window.__wbAutoSubmitIfInk();
      if (!saved) {
        toast("Could not save your current answer — staying on this question.");
        render();
        return null;
      }
    }
    if (series !== s || s.finished || s.evaluating) {
      render();
      return null;
    }
    s.jumpToken = (s.jumpToken || 0) + 1;
    const token = s.jumpToken;
    try {
      const q = await loadSlot(s, s.questions[target]);
      if (series !== s || s.jumpToken !== token || !q) return null;
      return displayQuestion(s, target);
    } catch (err) {
      if (series === s) {
        toast("Could not load Question " + (target + 1) + ": " + err.message);
        render();
      }
      return null;
    }
  };

  window.__wbSessionMarkPending = function (index, data) {
    if (!series || !usesSeries(series.mode)) return;
    const slot = series.questions[index];
    if (!slot) return;
    slot.submission = {
      submission_id: data && data.submission_id,
      image_url: data && data.image_url,
      status: "pending",
    };
    slot.status = "pending";
    slot.reattempting = false;
    slot.attempts = (slot.attempts || 0) + 1;
    saveActiveSeriesSnapshot();
    render();
  };

  window.__wbSessionRecordResult = function (index, payload) {
    if (!series || !usesSeries(series.mode)) return;
    const slot = series.questions[index];
    if (!slot) return;
    slot.outcome = payload || {};
    slot.status = payload && payload.final_answer_correct ? "correct" : "incorrect";
    slot.reattempting = false;
    saveActiveSeriesSnapshot();
    render();
  };

  function errorLabel(code) {
    return ERROR_LABELS[code] || (code || "").replace(/_/g, " ");
  }

  function ensureFinishOverlay() {
    let overlay = el("sessionFinishOverlay");
    if (overlay) return overlay;
    overlay = document.createElement("div");
    overlay.id = "sessionFinishOverlay";
    overlay.className = "session-finish-overlay";
    overlay.hidden = true;
    overlay.addEventListener("click", function (ev) {
      if (ev.target === overlay) overlay.hidden = true;
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") overlay.hidden = true;
    });
    document.body.appendChild(overlay);
    return overlay;
  }

  function showFinishResults(s) {
    if (!s) return;
    const overlay = ensureFinishOverlay();
    overlay.innerHTML = "";

    const card = document.createElement("div");
    card.className = "session-finish-card session-results-card";

    const title = document.createElement("h2");
    title.textContent = s.title + " — Results";
    card.appendChild(title);

    const rows = [];
    let totalMarks = 0;
    let earnedMarks = 0;
    let attempted = 0;
    let correct = 0;

    s.questions.forEach(function (slot) {
      const q = slot.data || {};
      const item = slot.outcome || null;
      const qMarks = Number((item && item.marks) || q.marks || 3);
      totalMarks += qMarks;
      if (item) {
        attempted += 1;
        earnedMarks += Number(item.marks_earned || 0);
        if (item.final_answer_correct) correct += 1;
      }
      rows.push({ slot: slot, q: q, item: item, qMarks: qMarks });
    });

    const summary = document.createElement("div");
    summary.className = "session-finish-score";
    summary.textContent =
      "Final Score: " + earnedMarks + " / " + totalMarks + " marks · " +
      correct + " correct · " + attempted + " / " + s.total + " submitted";
    card.appendChild(summary);

    const note = document.createElement("div");
    note.className = "session-finish-note";
    note.textContent =
      "Each attempted problem is evaluated individually. Unattempted problems are recorded as not submitted (0 marks); results are final after finishing the test.";
    card.appendChild(note);

    const tableWrap = document.createElement("div");
    tableWrap.className = "session-finish-table-wrap";
    const table = document.createElement("table");
    table.className = "session-finish-table";
    const thead = document.createElement("thead");
    thead.innerHTML =
      "<tr><th>Problem</th><th>Submission</th><th>Evaluation</th><th>Score</th></tr>";
    table.appendChild(thead);

    const tbody = document.createElement("tbody");
    rows.forEach(function (row) {
      const tr = document.createElement("tr");
      tr.dataset.questionIndex = String(row.slot.index);

      const tdProb = document.createElement("td");
      tdProb.className = "session-col-problem";
      const qLabel = document.createElement("strong");
      qLabel.className = "session-q-label";
      qLabel.textContent = "Problem " + (row.slot.index + 1);
      tdProb.appendChild(qLabel);
      const qText = document.createElement("div");
      qText.className = "session-q-text";
      if (row.q.question_text) {
        if (window.renderMixedText) window.renderMixedText(qText, row.q.question_text);
        else qText.textContent = row.q.question_text;
      } else if (row.q.question_latex) {
        if (window.renderDualMath) window.renderDualMath(qText, row.q.question_latex);
        else qText.textContent = row.q.question_latex;
      } else {
        qText.textContent = "Question not available";
      }
      tdProb.appendChild(qText);
      tr.appendChild(tdProb);

      const tdSub = document.createElement("td");
      tdSub.className = "session-col-submission";
      const imageUrl =
        (row.item && row.item.image_url) ||
        (row.slot.submission && row.slot.submission.image_url);
      if (imageUrl) {
        const link = document.createElement("a");
        link.href = imageUrl;
        link.target = "_blank";
        link.rel = "noopener";
        const img = document.createElement("img");
        img.src = imageUrl;
        img.alt = "Submission for Problem " + (row.slot.index + 1);
        img.className = "session-result-thumb";
        img.loading = "lazy";
        link.appendChild(img);
        tdSub.appendChild(link);
        const caption = document.createElement("div");
        caption.className = "session-result-caption";
        caption.textContent = row.item ? "Saved submission" : "Pending";
        tdSub.appendChild(caption);
      } else {
        const missing = document.createElement("span");
        missing.className = "session-result-missing";
        missing.textContent = "No submission";
        tdSub.appendChild(missing);
      }
      tr.appendChild(tdSub);

      const tdEval = document.createElement("td");
      tdEval.className = "session-col-eval";
      if (!row.item) {
        const missing = document.createElement("span");
        missing.className = "session-result-missing";
        missing.textContent = "Not submitted — no evaluation";
        tdEval.appendChild(missing);
      } else if (row.item.evaluated === false || row.item.error) {
        const failed = document.createElement("div");
        failed.className = "session-result-eval bad";
        failed.textContent =
          "⚠ " + (row.item.error || row.item.overall_feedback || "Evaluation failed");
        tdEval.appendChild(failed);
      } else {
        const verdict = document.createElement("div");
        verdict.className =
          "session-result-eval " + (row.item.final_answer_correct ? "ok" : "bad");
        verdict.textContent = row.item.final_answer_correct ? "✓ Correct" : "✕ Needs review";
        tdEval.appendChild(verdict);

        if (row.item.overall_feedback) {
          const feedback = document.createElement("div");
          feedback.className = "session-result-feedback";
          feedback.textContent = row.item.overall_feedback;
          tdEval.appendChild(feedback);
        }
        if (
          !row.item.final_answer_correct &&
          row.item.error_code &&
          row.item.error_code !== "NONE"
        ) {
          const err = document.createElement("div");
          err.className = "session-result-error";
          err.textContent = errorLabel(row.item.error_code);
          tdEval.appendChild(err);
        }
        if (row.item.final_answer_latex) {
          const answer = document.createElement("div");
          answer.className = "session-result-answer";
          answer.textContent = "Final line: " + row.item.final_answer_latex;
          tdEval.appendChild(answer);
        }
        if (Array.isArray(row.item.step_by_step) && row.item.step_by_step.length) {
          const validSteps = row.item.step_by_step.filter(function (st) {
            return st && st.valid;
          }).length;
          const stepLine = document.createElement("div");
          stepLine.className = "session-result-answer";
          stepLine.textContent =
            "Step check: " + validSteps + " / " + row.item.step_by_step.length + " valid";
          tdEval.appendChild(stepLine);
        }
      }
      tr.appendChild(tdEval);

      const tdScore = document.createElement("td");
      tdScore.className = "session-col-score";
      if (row.item) {
        const strong = document.createElement("strong");
        strong.textContent = Number(row.item.marks_earned || 0) + " / " + row.qMarks;
        const unit = document.createElement("div");
        unit.className = "session-score-unit";
        unit.textContent = "marks";
        tdScore.appendChild(strong);
        tdScore.appendChild(unit);
      } else {
        const strong = document.createElement("strong");
        strong.className = "muted";
        strong.textContent = "0 / " + row.qMarks;
        tdScore.appendChild(strong);
      }
      tr.appendChild(tdScore);

      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    tableWrap.appendChild(table);
    card.appendChild(tableWrap);

    const actions = document.createElement("div");
    actions.className = "session-finish-actions";

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "session-finish-close";
    closeBtn.textContent = "Close Results";
    closeBtn.addEventListener("click", function () {
      overlay.hidden = true;
    });
    actions.appendChild(closeBtn);

    const dashLink = document.createElement("a");
    dashLink.className = "session-finish-close session-dashboard-link";
    dashLink.href = "/";
    dashLink.textContent = "Back to Dashboard";
    actions.appendChild(dashLink);

    card.appendChild(actions);

    overlay.appendChild(card);
    overlay.hidden = false;
  }

  async function submitAllTestWorkspaces(s) {
    if (typeof window.__wbFlushWorkspace === "function") {
      window.__wbFlushWorkspace();
    }
    let submitted = 0;
    for (let i = 0; i < s.questions.length; i++) {
      const slot = s.questions[i];
      if (!slot.data) continue;
      let blob = null;
      try {
        blob = typeof window.__wbCaptureQuestionMain === "function"
          ? await window.__wbCaptureQuestionMain(slot.data, 0.8)
          : null;
      } catch (_) {
        blob = null;
      }
      if (!blob) continue;

      const q = slot.data;
      const fd = new FormData();
      fd.append("image", blob, "q" + (i + 1) + ".jpg");
      fd.append("curriculum", "VCE");
      fd.append("topic", q.topic || s.topic || "differentiation");
      fd.append("track", q.track || s.track || "METHODS");
      fd.append("marks", String(q.marks || 3));
      fd.append("question_text", q.question_text || "");
      fd.append("ground_truth_problem", q.question_latex || "");
      fd.append("ground_truth_latex", q.exact_answer_latex || "");
      fd.append("session_mode", s.mode);
      fd.append("session_id", s.id);
      if (s.testId) fd.append("test_id", s.testId);
      fd.append("session_title", s.title || "");
      fd.append("exam_type", q.exam_type || s.examType || "Exam 1 (Tech-Free)");
      if (q.difficulty) fd.append("difficulty", q.difficulty);
      fd.append("session_question_index", String(i));

      const res = await nativeFetch("/test-submit", { method: "POST", body: fd });
      if (!res.ok) {
        let msg = "Could not save answer (" + res.status + ")";
        try {
          const errData = await res.json();
          if (errData && errData.detail && typeof errData.detail === "string") {
            msg = errData.detail;
          }
        } catch (_) {}
        throw new Error("Question " + (i + 1) + ": " + msg);
      }
      const data = await res.json().catch(function () { return {}; });
      slot.submission = {
        submission_id: data.submission_id,
        image_url: data.image_url,
        status: "pending",
      };
      submitted += 1;
    }
    return submitted;
  }

  function confirmGiveUp() {
    const s = series;
    if (!s || !isTestMode(s.mode)) return;
    if (s.finished) {
      showFinishResults(s);
      return;
    }
    if (s.evaluating) return;
    if (s.cancelled) {
      toast("This test was cancelled.");
      return;
    }
    const overlay = ensureFinishOverlay();
    overlay.innerHTML = "";

    const card = document.createElement("div");
    card.className = "session-finish-card session-giveup-card";

    const title = document.createElement("h2");
    title.textContent = "Give up this test?";
    card.appendChild(title);

    const note = document.createElement("div");
    note.className = "session-finish-note";
    note.textContent =
      "You can submit without attempting any question. Any answers currently on " +
      "the Main sheets will be evaluated; unattempted questions are recorded as " +
      "not submitted (0 marks). The test will end and cannot be resumed.";
    card.appendChild(note);

    const actions = document.createElement("div");
    actions.className = "session-finish-actions";

    const keepBtn = document.createElement("button");
    keepBtn.type = "button";
    keepBtn.className = "session-finish-close";
    keepBtn.textContent = "Keep Going";
    keepBtn.addEventListener("click", function () {
      overlay.hidden = true;
    });
    actions.appendChild(keepBtn);

    const giveBtn = document.createElement("button");
    giveBtn.type = "button";
    giveBtn.id = "confirmGiveUpBtn";
    giveBtn.className = "session-finish-close giveup-confirm";
    giveBtn.textContent = "Give Up & Submit";
    giveBtn.addEventListener("click", function () {
      overlay.hidden = true;
      finishTest({ giveUp: true });
    });
    actions.appendChild(giveBtn);

    card.appendChild(actions);
    overlay.appendChild(card);
    overlay.hidden = false;
  }

  async function finishTest(options) {
    const s = series;
    const giveUp = !!(options && options.giveUp);
    if (!s || !isTestMode(s.mode)) return;
    if (s.cancelled) {
      toast("This test was cancelled.");
      return;
    }
    if (s.finished) {
      showFinishResults(s);
      return;
    }
    if (s.evaluating) return;
    if (!s.prepared && !giveUp) {
      toast("Still caching all questions — please wait a moment, or click Give Up.");
      return;
    }
    if (giveUp) {
      // Stop any remaining background caching immediately; in-flight
      // responses are ignored by loadSlot once cachingStopped is set.
      s.cachingStopped = true;
    }

    s.evaluating = true;
    render();
    try {
      // No per-question submission happens while navigating. At Finish Test
      // every question's saved Main-sheet workspace is uploaded once, then
      // the server evaluates the whole test.
      await submitAllTestWorkspaces(s);
      if (series !== s) return;

      const fd = new FormData();
      fd.append("session_id", s.id);
      if (s.testId) fd.append("test_id", s.testId);
      const res = await nativeFetch("/finish-test", { method: "POST", body: fd });
      let data = await res.json().catch(function () { return {}; });
      if (res.status === 409) {
        // Another candidate already completed this paper, or the server
        // rejected a duplicate submission. The paper cannot be reused.
        s.evaluating = false;
        s.cancelled = true;
        stopTimer();
        clearActiveTestCache();
        applyModeLocks();
        render();
        toast("This test has already been attempted and can no longer be submitted.");
        return;
      }
      if (res.status === 404) {
        // No saved attempts: still produce the per-problem results sheet with
        // every question marked unattempted.
        data = { items: [], total: 0, correct: 0, marks: 0, marks_earned: 0 };
      } else if (!res.ok) {
        throw new Error(data.detail || ("Finish failed (" + res.status + ")"));
      }
      if (series !== s) return;

      s.finished = true;
      s.evaluating = false;
      stopTimer();
      s.finishSummary = data;

      const byIndex = {};
      (data.items || []).forEach(function (item) {
        byIndex[Number(item.session_question_index || 0)] = item;
      });
      s.questions.forEach(function (slot) {
        const item = byIndex[slot.index];
        slot.reattempting = false;
        if (item) {
          slot.outcome = item;
          slot.status = "evaluated";
          if (!slot.submission) {
            slot.submission = {
              submission_id: item.submission_id,
              image_url: item.image_url,
            };
          }
        } else {
          slot.outcome = null;
        }
      });

      // Test submitted/finished: release the cached question set.
      clearActiveTestCache();
      applyModeLocks();
      render();
      showFinishResults(s);
      toast("Test evaluated — each problem was assessed individually.");
    } catch (err) {
      s.evaluating = false;
      saveActiveSeriesSnapshot();
      render();
      toast("Could not finish test: " + err.message);
    }
  }

  window.__wbFinishTest = finishTest;
  window.__wbGiveUpTest = confirmGiveUp;

  function applyUrlParams() {
    const topic = bootParams.get("topic");
    const track = bootParams.get("track");
    const mode = bootParams.get("mode");
    const examType = bootParams.get("exam_type");
    const skill = (bootParams.get("skill") || "").trim();
    if (topic && el("topicSelect")) el("topicSelect").value = topic;
    if (track && el("trackSelect")) el("trackSelect").value = track;
    if (mode && el("sessionModeSelect")) el("sessionModeSelect").value = mode;
    if (examType && el("examTypeSelect")) el("examTypeSelect").value = examType;
    syncSubtopicSelect(skill);
  }

  function wire() {
    ["sessionModeSelect", "topicSelect", "subtopicSelect", "trackSelect", "examTypeSelect"].forEach(function (id) {
      const node = el(id);
      if (!node) return;
      node.addEventListener("change", function () {
        if (id === "topicSelect" || id === "trackSelect") {
          syncSubtopicSelect("");
        }
        if (!usesSeries(currentMode())) {
          // Switching to Practice restores the original single-question flow
          // (one generation per Next Question).
          if (series) {
            stopTimer();
            clearActiveTestCache();
            series = null;
            window.__wbSessionId = "";
            window.__wbSessionTitle = "";
            window.__wbTestId = "";
            const overlay = el("sessionFinishOverlay");
            if (overlay) overlay.hidden = true;
          }
          applyModeLocks();
          render();
          return;
        }
        if (series) {
          startSeries(true);
        } else if (id === "sessionModeSelect" && usesSeries(currentMode())) {
          startSeries(true);
        } else {
          applyModeLocks();
          render();
        }
      });
    });

    const qSelect = el("sessionQuestionSelect");
    if (qSelect) {
      qSelect.addEventListener("change", function () {
        window.__wbSessionGoToQuestion(parseInt(qSelect.value, 10) || 0);
      });
    }

    const reattemptBtn = el("sessionReattemptBtn");
    if (reattemptBtn) {
      reattemptBtn.addEventListener("click", function () {
        const s = series;
        if (!s || !isTestMode(s.mode) || s.finished) return;
        const slot = s.questions[s.currentIndex];
        if (!slot) return;
        slot.reattempting = true;
        if (window.__wbBeginReattempt) window.__wbBeginReattempt();
        else if (window.Whiteboard && typeof window.Whiteboard.clear === "function") {
          window.Whiteboard.clear();
        }
        render();
      });
    }

    const giveUpBtn = el("sessionGiveUpBtn");
    if (giveUpBtn) {
      giveUpBtn.addEventListener("click", function () {
        confirmGiveUp();
      });
    }

    const dashboardBtn = el("sessionDashboardBtn");
    if (dashboardBtn) {
      dashboardBtn.addEventListener("click", function () {
        window.location.href = "/";
      });
    }

    const finishBtn = el("sessionFinishBtn");
    if (finishBtn) {
      finishBtn.addEventListener("click", function () {
        finishTest();
      });
    }

    document.addEventListener("click", function (ev) {
      if (!isTestMode() || !series) return;
      const target = ev.target && ev.target.closest && ev.target.closest(
        '#getNextHintBtn, #showWorkedSolutionBtn, #mmVerticalRail [data-view="hints"], #mmVerticalRail [data-view="solution"]'
      );
      if (!target) return;
      ev.preventDefault();
      ev.stopImmediatePropagation();
      toast("Hints and worked solutions are locked during " + configFor(series.mode).label + ".");
    }, true);

    if (bootParams.get("retry")) {
      render();
      applyModeLocks();
      return;
    }

    applyUrlParams();
    // Practice keeps the original single-question flow: one
    // /generate-question call per Next Question click, with hints and worked
    // solutions. SAC / Mock Exam (and Drill) use the cached 10-question series.
    if (
      bootParams.get("auto") === "1" ||
      bootParams.get("test") === "1" ||
      !!bootTestId
    ) {
      if (!usesSeries(currentMode())) {
        window.__wbSessionAutoHandlesBoot = false;
        applyModeLocks();
        render();
        return;
      }
      const snap = readActiveSnapshot();
      if (snap) applySnapshotToSelects(snap);
      const resumed = savedTestSeriesMatches() && restoreActiveSeriesSnapshot();
      if (!resumed) startSeries(true);
    } else {
      // Plain /whiteboard reload: if an active test snapshot exists (e.g. the
      // test was started from the in-page mode selector), keep showing it.
      if (savedTestSeriesMatches() && restoreActiveSeriesSnapshot()) {
        return;
      }
      applyModeLocks();
      render();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wire);
  } else {
    wire();
  }

  window.addEventListener("pagehide", saveActiveSeriesSnapshot);
  window.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "hidden") saveActiveSeriesSnapshot();
  });
  function restoreTestOnLoad() {
    if (series) return;
    const snap = readActiveSnapshot();
    if (!snap) return;
    // Only auto-resume on general page loads (not when boot params explicitly
    // target a different mode/topic/track).
    const explicitMismatch =
      (bootParams.get("mode") && bootParams.get("mode").toLowerCase() !== snap.mode) ||
      (bootParams.get("topic") && bootParams.get("topic") !== snap.topic) ||
      (bootParams.get("skill") && bootParams.get("skill") !== (snap.targetSkill || "")) ||
      (bootParams.get("track") && bootParams.get("track") !== snap.track);
    if (explicitMismatch) return;
    applySnapshotToSelects(snap);
    if (savedTestSeriesMatches()) restoreActiveSeriesSnapshot();
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", restoreTestOnLoad);
  } else {
    restoreTestOnLoad();
  }
})();
