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

  function filtersKey() {
    return [
      currentMode(),
      val("topicSelect"),
      val("trackSelect"),
      val("examTypeSelect"),
    ].join("|");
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
      toast("Time is up — click Finish Test to evaluate your saved answers.");
    }
    render();
  }

  function lockScope(lock) {
    ["topicSelect", "trackSelect", "sessionModeSelect", "examTypeSelect"].forEach(function (id) {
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

    slot.status = "generating";
    slot.error = null;
    render();

    const p = (async function () {
      let lastErr = null;
      for (let attempt = 0; attempt < 3; attempt++) {
        if (series !== s) throw new Error("series replaced");
        try {
          const q = await fetchGeneratedQuestion(s, slot);
          if (series !== s) throw new Error("series replaced");
          const sig = questionSignature(q);
          if (s.signatures.has(sig) && attempt < 2) {
            lastErr = new Error("duplicate question generated");
            continue;
          }
          s.signatures.add(sig);
          slot.data = q;
          slot.status = "ready";
          slot.error = null;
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
      slot.status = "error";
      slot.error = (lastErr && lastErr.message) || "Question generation failed";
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
      while (series === s) {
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
    if (!s.startedAt && cfg.minutes > 0) {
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
    render();
    return slot.data;
  }

  function startSeries(reason) {
    stopTimer();
    const mode = currentMode();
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
      targetSkill: mode === "drill" ? urlSkill : "",
      questions: questions,
      signatures: new Set(),
      currentIndex: 0,
      displayedIndex: null,
      startedAt: 0,
      deadline: 0,
      expired: false,
      finished: false,
      evaluating: false,
      total: SERIES_LENGTH,
      id: "sess_" + Math.random().toString(36).slice(2, 10),
    };
    s.title =
      cfg.label + " · " + selectedLabel("topicSelect", s.topic) + " · " + s.track;

    series = s;
    window.__wbSessionId = s.id;
    window.__wbSessionTitle = s.title;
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
    s.generationPromise = pregenerateSeries(s);
    return s;
  }

  function ensureSeries() {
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

  function render() {
    const wrap = el("sessionStatus");
    if (!wrap) return;
    if (!series) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;

    const cfg = configFor(series.mode);
    const modeEl = el("sessionModeLabel");
    const progressEl = el("sessionProgress");
    const timerEl = el("sessionTimer");
    const selectEl = el("sessionQuestionSelect");
    const reattemptBtn = el("sessionReattemptBtn");
    const finishBtn = el("sessionFinishBtn");

    if (modeEl) modeEl.textContent = cfg.label;

    const readyCount = series.questions.filter(function (slot) {
      return !!slot.data;
    }).length;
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
    if (progressEl) progressEl.textContent = progress;

    if (selectEl) {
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
      const show = isTestMode(series.mode) && !series.finished && series.displayedIndex !== null;
      reattemptBtn.hidden = !show;
      reattemptBtn.disabled = series.evaluating;
      reattemptBtn.textContent = "↻ Reattempt Q" + (series.currentIndex + 1);
    }

    if (finishBtn) {
      const show = isTestMode(series.mode);
      finishBtn.hidden = !show;
      finishBtn.disabled = series.evaluating;
      finishBtn.textContent = series.finished
        ? "Results"
        : (series.evaluating ? "Evaluating…" : "Finish Test");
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
    if (!series) return;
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
    render();
  };

  window.__wbSessionRecordResult = function (index, payload) {
    if (!series) return;
    const slot = series.questions[index];
    if (!slot) return;
    slot.outcome = payload || {};
    slot.status = payload && payload.final_answer_correct ? "correct" : "incorrect";
    slot.reattempting = false;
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
      "Each problem is evaluated individually. Reattempts replaced the saved answer before finishing; results are final after Finish Test.";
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

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "session-finish-close";
    closeBtn.textContent = "Close Results";
    closeBtn.addEventListener("click", function () {
      overlay.hidden = true;
    });
    card.appendChild(closeBtn);

    overlay.appendChild(card);
    overlay.hidden = false;
  }

  async function finishTest() {
    const s = series;
    if (!s || !isTestMode(s.mode)) return;
    if (s.finished) {
      showFinishResults(s);
      return;
    }
    if (s.evaluating) return;

    s.evaluating = true;
    render();
    try {
      if (typeof window.__wbAutoSubmitIfInk === "function") {
        const saved = await window.__wbAutoSubmitIfInk();
        if (!saved) {
          s.evaluating = false;
          render();
          toast("Could not save your current answer — check the error on the sheet and try Finish Test again.");
          return;
        }
      }

      const fd = new FormData();
      fd.append("session_id", s.id);
      const res = await nativeFetch("/finish-test", { method: "POST", body: fd });
      let data = await res.json().catch(function () { return {}; });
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

      applyModeLocks();
      render();
      showFinishResults(s);
      toast("Test evaluated — each problem was assessed individually.");
    } catch (err) {
      s.evaluating = false;
      render();
      toast("Could not finish test: " + err.message);
    }
  }

  function applyUrlParams() {
    const topic = bootParams.get("topic");
    const track = bootParams.get("track");
    const mode = bootParams.get("mode");
    const examType = bootParams.get("exam_type");
    if (topic && el("topicSelect")) el("topicSelect").value = topic;
    if (track && el("trackSelect")) el("trackSelect").value = track;
    if (mode && el("sessionModeSelect")) el("sessionModeSelect").value = mode;
    if (examType && el("examTypeSelect")) el("examTypeSelect").value = examType;
  }

  function wire() {
    ["sessionModeSelect", "topicSelect", "trackSelect", "examTypeSelect"].forEach(function (id) {
      const node = el(id);
      if (!node) return;
      node.addEventListener("change", function () {
        if (series) {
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
    // Plain /whiteboard still preserves the draft-recovery screen: a new
    // series begins when the student clicks Next Question. Dashboard entries
    // (auto=1 / test=1) start pre-generating all 10 questions immediately.
    if (bootParams.get("auto") === "1" || bootParams.get("test") === "1") {
      const mode = currentMode();
      startSeries(true);
    } else {
      applyModeLocks();
      render();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wire);
  } else {
    wire();
  }
})();
