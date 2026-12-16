let currentAttemptNumber = 1;
let currentParentSubmissionId = '';
let questionStartedAt = Date.now();
let currentSessionId = 'sess_' + Math.random().toString(36).slice(2, 10);
/* =========================================================================
   whiteboard-app.js — Next Question + Submit Work for the whiteboard flow.
   ========================================================================= */
(function () {
  "use strict";

  let activeGroundTruthLatex = "";
      currentAttemptNumber = 1;
      currentParentSubmissionId = "";
  let currentGeneratedProblemLatex = "";
  let currentProblemLatex = "";
  let timerId = null;

  const genQuestionBtn = document.getElementById("genQuestionBtn");
  const submitBtn = document.getElementById("submitBtn");
  const resultsPanel = document.getElementById("resultsPanel");
  const closeResultsBtn = document.getElementById("closeResultsBtn");
  const resetBtn = document.getElementById("resetBtn");

  if (resetBtn) {
    resetBtn.addEventListener("click", function () {
      if (window.Whiteboard && window.Whiteboard.isEmpty()) return;
      const ok = confirm("Clear the sheet? This cannot be undone after clearing.");
      if (!ok) return;
      window.Whiteboard.clear();
      questionStartedAt = Date.now();
    });
  }

  function openResultsPanel() {
    if (resultsPanel) resultsPanel.classList.add("open");
    document.body.classList.add("pane-open");
  }

  function closeResultsPanel() {
    if (resultsPanel) resultsPanel.classList.remove("open");
    document.body.classList.remove("pane-open");
    // Results render inside the left drawer on tablet/desktop. Closing them
    // should reveal the sheet instead of leaving an empty pane open.
    document.body.classList.add("mm-left-collapsed");
    document.querySelectorAll("#mmVerticalRail .mm-rail-link").forEach(function (el) {
      el.classList.remove("active");
    });
  }

  if (closeResultsBtn) {
    closeResultsBtn.addEventListener("click", closeResultsPanel);
  }

  /* =========================================================================
     NEXT QUESTION
     ========================================================================= */
  genQuestionBtn.addEventListener("click", async function () {
    const qBox = document.getElementById("generatedQuestionBox");
    genQuestionBtn.disabled = true;
    const origLabel = genQuestionBtn.textContent;

    const startGen = Date.now();
    const genTimer = setInterval(function () {
      const s = ((Date.now() - startGen) / 1000).toFixed(1);
      genQuestionBtn.textContent = "Generating VCE Methods question... (" + s + "s)";
    }, 100);

    try {
      const fd = new FormData();
      fd.append("topic", document.getElementById("topicSelect").value);
      const trackEl = document.getElementById("trackSelect");
      if (trackEl) fd.append("track", trackEl.value);
      fd.append("exam_type", document.getElementById("examTypeSelect").value);

      const res = await fetch("/generate-question", { method: "POST", body: fd });
      if (!res.ok) throw new Error("Failed to generate question (" + res.status + ")");
      const qData = await res.json();

      document.getElementById("genExamBadge").textContent = qData.exam_type;
      document.getElementById("genMarksBadge").textContent =
        qData.marks + (qData.marks === 1 ? " mark" : " marks");
      window.__currentQuestion = qData;

      const renderWorkedSteps = function (steps) {
        const panel = document.getElementById("vcaaStepsPanel");
        if (!panel) return;
        panel.innerHTML = "";
        if (!Array.isArray(steps) || steps.length === 0) return;
        const heading = document.createElement("div");
        heading.className = "section-title";
        heading.style.marginTop = "8px";
        heading.textContent = "VCAA Worked Steps (" + steps.length + ")";
        panel.appendChild(heading);
        const list = document.createElement("ol");
        list.style.cssText = "margin:6px 0 0 18px;padding:0;";
        steps.forEach(function (stepText) {
          const li = document.createElement("li");
          li.style.marginBottom = "4px";
          li.textContent = stepText;
          list.appendChild(li);
        });
        panel.appendChild(list);
        if (typeof window.renderMathInElement === "function") {
          window.renderMathInElement(panel, {
            delimiters: [{ left: "\\(", right: "\\)", display: false }],
          });
        }
      };

      renderWorkedSteps([]);

      let showSolBtn = document.getElementById("showWorkedSolutionBtn");
      if (!showSolBtn) {
        const qBox = document.getElementById("generatedQuestionBox");
        if (qBox) {
          showSolBtn = document.createElement("button");
          showSolBtn.id = "showWorkedSolutionBtn";
          showSolBtn.type = "button";
          showSolBtn.textContent = "Show Worked Solution";
          showSolBtn.style.cssText = "margin-top:8px;padding:4px 10px;font-size:0.82rem;cursor:pointer;";
          showSolBtn.addEventListener("click", async function () {
            const cur = window.__currentQuestion;
            if (!cur) return;
            showSolBtn.disabled = true;
            showSolBtn.textContent = "Loading steps...";
            try {
              const sfd = new FormData();
              sfd.append("topic", cur.topic || "");
              sfd.append("exam_type", cur.exam_type || "Exam 1 (Tech-Free)");
              sfd.append("question_text", cur.question_text || "");
              sfd.append("question_latex", cur.question_latex || "");
              sfd.append("exact_answer_latex", cur.exact_answer_latex || "");
              const sres = await fetch("/vcaa-worked-solution", { method: "POST", body: sfd });
              if (sres.ok) {
                const sdata = await sres.json();
                renderWorkedSteps(sdata.steps || []);
                document.body.classList.add("pane-open");
                const tab = document.querySelector("#rightPane .pane-tab");
                if (tab) tab.textContent = "»";
              }
            } finally {
              showSolBtn.disabled = false;
              showSolBtn.textContent = "Show Worked Solution";
            }
          });
          qBox.appendChild(showSolBtn);
        }
      }
      window.renderMixedText(
        document.getElementById("genQuestionText"),
        qData.question_text
      );

      const mathEl = document.getElementById("genQuestionMath");
      const normText = window.cleanLatex(qData.question_text).replace(/\s+/g, "");
      const normExpr = window.cleanLatex(qData.question_latex).replace(/\s+/g, "");
      if (normExpr && normText.includes(normExpr)) {
        mathEl.innerHTML = "";
        mathEl.classList.add("hidden");
      } else {
        mathEl.classList.remove("hidden");
        window.renderDualMath(mathEl, qData.question_latex);
      }

      activeGroundTruthLatex = qData.exact_answer_latex || "";
      currentGeneratedProblemLatex = qData.question_latex || "";
      document.getElementById("curriculum").value = "VCE";
      qBox.classList.remove("hidden");
    } catch (err) {
      alert("Question generator error: " + err.message);
    } finally {
      clearInterval(genTimer);
      genQuestionBtn.disabled = false;
      genQuestionBtn.textContent = origLabel;
    }
  });

  /* =========================================================================
     SUBMIT WORK — 3-part progressive streaming
     ========================================================================= */
  submitBtn.addEventListener("click", async function () {
    submitBtn.disabled = true;
    let blob;
    try {
      blob = await window.Whiteboard.getCroppedJpeg(0.8);
    } catch (e) {
      submitBtn.disabled = false;
      alert("Could not capture the sheet: " + e.message);
      return;
    }
    if (!blob) {
      submitBtn.disabled = false;
      alert("Nothing to submit — the sheet looks empty.");
      return;
    }

    const formData = new FormData();
    const modeEl = document.getElementById("sessionModeSelect");
    const topicEl = document.getElementById("topicSelect");
    const trackEl = document.getElementById("trackSelect");
    const qTextEl = document.getElementById("genQuestionText");
    const qMarksEl = document.getElementById("genMarksBadge");
    const telem = (window.Whiteboard && window.Whiteboard.getTelemetry) ? window.Whiteboard.getTelemetry() : {};
    const elapsedSec = Math.max(1, Math.round((Date.now() - questionStartedAt) / 1000));
    if (topicEl) formData.append("topic", topicEl.value);
    if (trackEl) formData.append("track", trackEl.value);
    if (qTextEl) formData.append("question_text", qTextEl.textContent.trim());
    if (qMarksEl) formData.append("marks", (qMarksEl.textContent || "3").replace(/\D/g, "") || "3");
    formData.append("session_mode", modeEl ? modeEl.value : "practice");
    formData.append("session_id", currentSessionId);
    formData.append("time_spent_sec", String(elapsedSec));
    formData.append("stroke_count", String(telem.strokeCount || 0));
    formData.append("undo_count", String(telem.undoCount || 0));
    formData.append("erase_count", String(telem.eraseCount || 0));
    formData.append("input_device", telem.lastInputDevice || "unknown");
    formData.append("attempt_number", String(currentAttemptNumber));
    formData.append("parent_submission_id", currentParentSubmissionId);
    formData.append("image", blob, "work.jpg");
    formData.append("curriculum", document.getElementById("curriculum").value);

    const genBox = document.getElementById("generatedQuestionBox") || document.getElementById("questionBox") || document.querySelector(".question-box");
    if (genBox && !genBox.classList.contains("hidden")) {
      const promptText = (document.getElementById("genQuestionText")?.textContent || "").trim();
      const lockedProblem = currentGeneratedProblemLatex || promptText;
      if (lockedProblem) {
        formData.append("ground_truth_problem", lockedProblem);
      }
      if (activeGroundTruthLatex) {
        formData.append("ground_truth_latex", activeGroundTruthLatex);
      }
    }

    openResultsPanel();

    document.getElementById("errorCard").classList.add("hidden");
    document.getElementById("statusBanner").className = "status-banner";
    document.getElementById("statusTitle").textContent = "Checking…";
    document.getElementById("statusFeedback").textContent =
      "Waiting for tutor verification…";
    document.getElementById("hintText").innerHTML = "";
    document.getElementById("problemContainer").innerHTML = "";
    document.getElementById("problemTypeBadge").textContent = "—";
    document.getElementById("stepsList").innerHTML = "";
    document.getElementById("finalRefContainer").innerHTML = "";
    document.getElementById("progressBar").style.width = "10%";
    document.getElementById("elapsedTimer").textContent = "0.0s";

    const startMs = Date.now();
    if (timerId) clearInterval(timerId);
    timerId = setInterval(function () {
      const s = ((Date.now() - startMs) / 1000).toFixed(1);
      document.getElementById("elapsedTimer").textContent = s + "s";
    }, 100);

    try {
      const response = await fetch("/validate-stream", {
        method: "POST",
        body: formData,
      });
      if (!response.ok) {
        throw new Error(
          "HTTP " + response.status + ": " + (await response.text())
        );
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const blocks = buffer.split("\n\n");
        buffer = blocks.pop();

        for (const block of blocks) {
          const lines = block.split("\n");
          let type = "";
          let dataStr = "";
          for (const line of lines) {
            if (line.startsWith("event: ")) type = line.slice(7).trim();
            if (line.startsWith("data: ")) dataStr = line.slice(6).trim();
          }
          if (!type || !dataStr) continue;

          const payload = JSON.parse(dataStr);

          if (type === "status") {
            document.getElementById("statusFeedback").textContent =
              payload.message;
            document.getElementById("progressBar").style.width =
              Math.round((payload.step / payload.total) * 90) + "%";
          } else if (type === "part1_ocr") {
            currentProblemLatex = payload.unsolved_problem_latex || "";
            document.getElementById("statusTitle").textContent =
              "Checking final answer...";
            document.getElementById("statusFeedback").textContent =
              "Awaiting tutor verification...";
            document.getElementById("hintText").innerHTML =
              '<span style="color:#b45309; font-style:italic;">Generating personalized tutor hint...</span>';
            document.getElementById("problemTypeBadge").textContent =
              payload.problem_type || "MATH";
            window.renderDualMath(
              document.getElementById("problemContainer"),
              currentProblemLatex
            );
          } else if (type === "part2_steps") {
            const stepsList = document.getElementById("stepsList");
            stepsList.innerHTML = "";
            (payload.step_by_step || []).forEach(function (step) {
              const row = document.createElement("div");
              row.className = "step-row" + (step.valid ? "" : " invalid");

              const top = document.createElement("div");
              top.className = "step-top";

              const numLabel = document.createElement("span");
              numLabel.className = "step-num";
              numLabel.textContent = "Step " + step.step_number;

              const badge = document.createElement("span");
              badge.className =
                "badge " + (step.valid ? "badge-ok" : "badge-bad");
              badge.textContent = (step.valid ? "✓ " : "✕ ") + step.message;

              top.appendChild(numLabel);
              top.appendChild(badge);

              const dualBox = document.createElement("div");
              window.renderDualMath(dualBox, step.latex);

              row.appendChild(top);
              row.appendChild(dualBox);
              stepsList.appendChild(row);
            });
          } else if (type === "part3_verdict") {
            document.getElementById("progressBar").style.width = "100%";
            const banner = document.getElementById("statusBanner");
            banner.className =
              "status-banner " + (payload.final_answer_correct ? "ok" : "err");
            document.getElementById("statusTitle").textContent =
              payload.final_answer_correct
                ? "Correct Answer!"
                : "Needs Another Look";
            document.getElementById("statusFeedback").textContent =
              payload.overall_feedback;
            window.renderMixedText(
              document.getElementById("hintText"),
              payload.targeted_hint
            );
            window.renderDualMath(
              document.getElementById("finalRefContainer"),
              payload.reference_solution_latex
            );
          } else if (type === "error") {
            throw new Error(payload.message);
          }
        }
      }
    } catch (err) {
      document.getElementById("errorCard").classList.remove("hidden");
      document.getElementById("errorMessage").textContent = err.message;
    } finally {
      clearInterval(timerId);
      submitBtn.disabled = false;
    }
  });
})();


// Auto-submit unsubmitted sheet work with prompt before Next Question clears the canvas
(function () {
  const nextBtn = document.getElementById('genQuestionBtn');
  const submitBtn = document.getElementById('submitBtn');
  const resetBtn = document.getElementById('resetBtn');
  const toastEl = document.getElementById('actionToast');

  if (!nextBtn || !submitBtn) return;

  let sheetSubmitted = false;
  let toastTimer = null;

  function showActionPrompt(msg, durationMs = 3200) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.remove('hidden');
    if (toastTimer) clearTimeout(toastTimer);
    if (durationMs > 0) {
      toastTimer = setTimeout(() => toastEl.classList.add('hidden'), durationMs);
    }
  }

  // Mark sheet as submitted whenever submitBtn runs or finishes
  submitBtn.addEventListener('click', () => {
    sheetSubmitted = true;
  }, true);

  if (resetBtn) {
    resetBtn.addEventListener('click', () => {
      sheetSubmitted = false;
      showActionPrompt('Sheet cleared.', 1800);
    });
  }

  function waitForSubmissionComplete() {
    return new Promise((resolve) => {
      if (!submitBtn.disabled) {
        // Wait one tick for submitBtn click handler to disable the button, then wait until re-enabled
        setTimeout(() => {
          if (!submitBtn.disabled) return resolve();
          const obs = new MutationObserver(() => {
            if (!submitBtn.disabled) {
              obs.disconnect();
              resolve();
            }
          });
          obs.observe(submitBtn, { attributes: true, attributeFilter: ['disabled'] });
          setTimeout(() => { obs.disconnect(); resolve(); }, 30000);
        }, 50);
        return;
      }
      resolve();
    });
  }

  // Capture-phase listener intercepts Next Question before default question fetch
  let bypassAutoSubmit = false;
  nextBtn.addEventListener('click', async (e) => {
    if (bypassAutoSubmit) {
      bypassAutoSubmit = false;
      return;
    }
    const hasInk = window.Whiteboard && typeof window.Whiteboard.isEmpty === 'function'
      ? !window.Whiteboard.isEmpty()
      : false;

    if (hasInk && !sheetSubmitted) {
      e.stopImmediatePropagation();
      e.preventDefault();
      nextBtn.disabled = true;
      showActionPrompt('Submitting your work to History before loading next question...', 0);

      submitBtn.click();
      await waitForSubmissionComplete();

      if (window.Whiteboard && typeof window.Whiteboard.clear === 'function') {
        window.Whiteboard.clear();
      }
      sheetSubmitted = false;
      showActionPrompt('✓ Work saved to History & sheet cleared — loading next question...', 2800);

      nextBtn.disabled = false;
      bypassAutoSubmit = true;
      nextBtn.click();
    } else {
      if (window.Whiteboard && typeof window.Whiteboard.clear === 'function') {
        window.Whiteboard.clear();
      }
      sheetSubmitted = false;
      showActionPrompt('Sheet cleared — loading next question...', 2200);
    }
  }, true);
})();


window.loadProblemOntoWhiteboard = function (item) {
  if (!item) return;
  const qBox = document.getElementById("generatedQuestionBox");
  const topicEl = document.getElementById("topicSelect");
  const trackEl = document.getElementById("trackSelect");
  const examEl = document.getElementById("examTypeSelect");

  if (topicEl && item.topic) topicEl.value = item.topic.toLowerCase();
  if (trackEl && item.track) trackEl.value = item.track.toUpperCase();
  if (examEl && item.exam_type) examEl.value = item.exam_type;

  const marks = item.marks || 3;
  const nextAttempt = (item.attempt_number || 1) + 1;
  currentAttemptNumber = nextAttempt;
  currentParentSubmissionId = item.id || "";

  document.getElementById("genExamBadge").textContent =
    (item.exam_type || "Practice") + " · Attempt #" + nextAttempt;
  document.getElementById("genMarksBadge").textContent =
    marks + (marks === 1 ? " mark" : " marks");

  const qText = item.question_text || ("Solve: \\( " + (item.question_latex || "") + " \\)");
  if (window.renderMixedText) {
    window.renderMixedText(document.getElementById("genQuestionText"), qText);
  } else {
    document.getElementById("genQuestionText").textContent = qText;
  }

  const mathEl = document.getElementById("genQuestionMath");
  if (mathEl) {
    if (item.question_latex && window.renderDualMath) {
      mathEl.classList.remove("hidden");
      window.renderDualMath(mathEl, item.question_latex);
    } else {
      mathEl.innerHTML = "";
      mathEl.classList.add("hidden");
    }
  }

  activeGroundTruthLatex = item.reference_solution_latex || "";
  currentGeneratedProblemLatex = item.question_latex || "";
  if (qBox) qBox.classList.remove("hidden");

  document.body.classList.remove("pane-open", "left-pane-open", "left-pane-expanded");
  if (window.Whiteboard && typeof window.Whiteboard.clear === "function") {
    window.Whiteboard.clear();
  }
  questionStartedAt = Date.now();
};


// Boot whiteboard from Dashboard URL params (?retry=<id> or ?topic=...&skill=...&auto=1)
(function () {
  let pendingTargetSubSkill = '';
  const origFetch = window.fetch;
  window.fetch = function (input, init) {
    const url = typeof input === 'string' ? input : (input && input.url) || '';
    if (url.includes('/generate-question') && init && init.body instanceof FormData && pendingTargetSubSkill) {
      init.body.set('target_sub_skill', pendingTargetSubSkill);
      pendingTargetSubSkill = '';
    }
    return origFetch.apply(this, arguments);
  };

  window.addEventListener('DOMContentLoaded', async () => {
    const params = new URLSearchParams(window.location.search);
    const retryId = params.get('retry');
    if (retryId) {
      const res = await fetch('/history/' + encodeURIComponent(retryId));
      if (res.ok) {
        const item = await res.json();
        if (typeof window.loadProblemOntoWhiteboard === 'function') {
          window.loadProblemOntoWhiteboard(item);
        }
      }
      return;
    }

    const topic = params.get('topic');
    const track = params.get('track');
    const mode = params.get('mode');
    const skill = params.get('skill');
    const auto = params.get('auto');

    if (topic && document.getElementById('topicSelect')) document.getElementById('topicSelect').value = topic;
    if (track && document.getElementById('trackSelect')) document.getElementById('trackSelect').value = track;
    if (mode && document.getElementById('sessionModeSelect')) document.getElementById('sessionModeSelect').value = mode;
    if (skill) pendingTargetSubSkill = skill;
    if (auto === '1' && document.getElementById('genQuestionBtn')) {
      document.getElementById('genQuestionBtn').click();
    }
  });
})();

(function () {
  function ensureSolutionSlider() {
    let pane = document.getElementById("solutionPane");
    if (pane) return pane;

    const style = document.createElement("style");
    style.textContent =
      "#solutionPane{position:fixed;top:0;right:0;height:100vh;width:min(430px,92vw);z-index:1200;" +
      "transform:translateX(100%);transition:transform 0.22s ease;display:flex;flex-direction:column;" +
      "background:#ffffff;border-left:1px solid #d6d3cb;box-shadow:-6px 0 24px rgba(15,23,42,0.12);}" +
      "body.solution-pane-open #solutionPane{transform:translateX(0);}" +
      "#solutionPaneBody{padding:18px 18px 28px;overflow-y:auto;flex:1;}";
    document.head.appendChild(style);

    pane = document.createElement("aside");
    pane.id = "solutionPane";
    pane.className = "right-pane";

    const header = document.createElement("div");
    header.style.cssText =
      "display:flex;align-items:center;justify-content:space-between;padding:14px 18px;" +
      "border-bottom:1px solid #e5e2da;gap:8px;";

    const title = document.createElement("h2");
    title.style.cssText = "margin:0;font-size:1.15rem;";
    title.textContent = "Worked Solution";

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.textContent = "× Close";
    closeBtn.style.cssText = "padding:4px 10px;font-size:0.8rem;cursor:pointer;";
    closeBtn.addEventListener("click", function () {
      document.body.classList.remove("solution-pane-open");
    });

    header.appendChild(title);
    header.appendChild(closeBtn);

    const body = document.createElement("div");
    body.id = "solutionPaneBody";

    pane.appendChild(header);
    pane.appendChild(body);
    document.body.appendChild(pane);
    return pane;
  }

  function renderVcaaStepsInRightPane(steps, fallbackAnswer, source) {
    ensureSolutionSlider();
    const body = document.getElementById("solutionPaneBody");
    if (!body) return;
    body.innerHTML = "";

    // Close the submission results drawer so the two workflows never overlap
    document.body.classList.remove("pane-open");
    const resultsTab = document.querySelector("#rightPane .pane-tab");
    if (resultsTab) resultsTab.textContent = "«";

    const banner = document.createElement("div");
    banner.className = "status-banner ok";
    const bannerTitle = document.createElement("strong");
    bannerTitle.textContent = "VCAA Worked Solution";
    const bannerSub = document.createElement("div");
    bannerSub.style.cssText = "font-size:0.84rem;margin-top:3px;";
    bannerSub.textContent = source === "sympy_vcaa"
      ? steps.length + " step(s) verified symbolically."
      : steps.length + " step(s) drafted by tutor model.";
    banner.appendChild(bannerTitle);
    banner.appendChild(bannerSub);
    body.appendChild(banner);

    const cur = window.__currentQuestion || {};
    if (cur.topic) {
      const topicBadge = document.createElement("div");
      topicBadge.className = "q-badge";
      topicBadge.style.cssText = "display:inline-block;margin-top:8px;";
      topicBadge.textContent = String(cur.topic).replace(/_/g, " ").toUpperCase();
      body.appendChild(topicBadge);
    }

    const stepsHeading = document.createElement("div");
    stepsHeading.className = "section-title";
    stepsHeading.textContent = "Worked Steps";
    body.appendChild(stepsHeading);

    const listWrap = document.createElement("div");
    steps.forEach(function (rawStep, idx) {
      const text = String(rawStep || "").trim();
      const splitIdx = text.indexOf(" — ");
      const label = splitIdx > 0 ? text.slice(0, splitIdx).trim() : "Method";
      const stepBody = splitIdx > 0 ? text.slice(splitIdx + 3).trim() : text;

      const row = document.createElement("div");
      row.className = "step-row";

      const top = document.createElement("div");
      top.className = "step-top";

      const numLabel = document.createElement("span");
      numLabel.className = "step-num";
      numLabel.textContent = "Step " + (idx + 1);

      const badge = document.createElement("span");
      badge.className = "badge badge-ok";
      badge.textContent = "✓ " + label;

      top.appendChild(numLabel);
      top.appendChild(badge);

      const bodyEl = document.createElement("div");
      bodyEl.style.cssText = "margin-top:4px;font-size:0.86rem;line-height:1.45;";
      bodyEl.textContent = stepBody;

      row.appendChild(top);
      row.appendChild(bodyEl);
      listWrap.appendChild(row);
    });
    body.appendChild(listWrap);

    if (fallbackAnswer) {
      const ansHeading = document.createElement("div");
      ansHeading.className = "section-title";
      ansHeading.textContent = "Final Exact Answer";
      body.appendChild(ansHeading);

      const ansBox = document.createElement("div");
      ansBox.style.marginTop = "6px";
      if (typeof window.renderDualMath === "function") {
        window.renderDualMath(ansBox, fallbackAnswer);
      } else {
        ansBox.textContent = "\\(" + fallbackAnswer + "\\)";
      }
      body.appendChild(ansBox);
    }

    if (typeof window.renderMathInElement === "function") {
      window.renderMathInElement(body, {
        delimiters: [
          { left: "\\(", right: "\\)", display: false },
          { left: "\\[", right: "\\]", display: true },
        ],
      });
    }

    document.body.classList.add("solution-pane-open");
  }

  function ensureWorkedSolutionButton() {
    const qBox = document.getElementById("generatedQuestionBox");
    if (!qBox || document.getElementById("showWorkedSolutionBtn")) return;
    const btn = document.createElement("button");
    btn.id = "showWorkedSolutionBtn";
    btn.type = "button";
    btn.textContent = "Show Worked Solution";
    btn.style.cssText = "margin-top:8px;padding:4px 10px;font-size:0.82rem;cursor:pointer;";
    btn.addEventListener("click", async function (ev) {
      ev.preventDefault();
      ev.stopPropagation();
      const cur = window.__currentQuestion || {};
      const topicEl = document.getElementById("topicSelect");
      const examEl = document.getElementById("examTypeSelect");
      const qTextEl = document.getElementById("genQuestionText");
      const qMathEl = document.getElementById("genQuestionMath");
      const qText = (cur.question_text || (qTextEl && qTextEl.textContent) || "").trim();
      let qLatex = (cur.question_latex || (qMathEl && qMathEl.textContent) || "").trim();
      if (!qLatex && qText) {
        const inlineM = qText.match(/\\\((.+?)\\\)/);
        qLatex = inlineM ? inlineM[1].trim() : qText;
      }
      if (!qText && !qLatex) {
        renderVcaaStepsInRightPane(["Generate or load a question first."], "");
        return;
      }
      btn.disabled = true;
      btn.textContent = "Loading steps...";
      try {
        const sfd = new FormData();
        sfd.append("topic", cur.topic || (topicEl && topicEl.value) || "differentiation");
        sfd.append("exam_type", cur.exam_type || (examEl && examEl.value) || "Exam 1 (Tech-Free)");
        sfd.append("question_text", qText);
        sfd.append("question_latex", qLatex);
        sfd.append("exact_answer_latex", cur.exact_answer_latex || "");
        const sres = await fetch("/vcaa-worked-solution", { method: "POST", body: sfd });
        const sdata = await sres.json().catch(function () { return {}; });
        if (!sres.ok) {
          const detail = Array.isArray(sdata.detail)
            ? sdata.detail.map(function (d) { return (d && d.msg) || JSON.stringify(d); }).join("; ")
            : (typeof sdata.detail === "string" ? sdata.detail : "HTTP " + sres.status);
          renderVcaaStepsInRightPane([detail], "");
          return;
        }
        const steps = Array.isArray(sdata.steps) && sdata.steps.length
          ? sdata.steps
          : ["No steps returned for this expression."];
        renderVcaaStepsInRightPane(steps, sdata.exact_answer_latex || "", sdata.source || "");
      } catch (err) {
        renderVcaaStepsInRightPane(["Error: " + (err && err.message ? err.message : String(err))], "");
      } finally {
        btn.disabled = false;
        btn.textContent = "Show Worked Solution";
      }
    });
    qBox.appendChild(btn);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", ensureWorkedSolutionButton);
  } else {
    ensureWorkedSolutionButton();
  }
})();

(function () {
  const hintState = {
    questionKey: "",
    steps: [],
    revealed: 0,
  };

  function ensureHintSlider() {
    let pane = document.getElementById("hintPane");
    if (pane) return pane;

    const style = document.createElement("style");
    style.textContent =
      "#hintPane{position:fixed;top:0;right:0;height:100vh;width:min(430px,92vw);z-index:1210;" +
      "transform:translateX(100%);transition:transform 0.22s ease;display:flex;flex-direction:column;" +
      "background:#ffffff;border-left:1px solid #d6d3cb;box-shadow:-6px 0 24px rgba(15,23,42,0.12);}" +
      "body.hint-pane-open #hintPane{transform:translateX(0);}" +
      "#hintPaneBody{padding:18px 18px 28px;overflow-y:auto;flex:1;}";
    document.head.appendChild(style);

    pane = document.createElement("aside");
    pane.id = "hintPane";
    pane.className = "right-pane";

    const header = document.createElement("div");
    header.style.cssText =
      "display:flex;align-items:center;justify-content:space-between;padding:14px 18px;" +
      "border-bottom:1px solid #e5e2da;gap:8px;";

    const title = document.createElement("h2");
    title.style.cssText = "margin:0;font-size:1.15rem;";
    title.textContent = "Step Hints";

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.textContent = "× Close";
    closeBtn.style.cssText = "padding:4px 10px;font-size:0.8rem;cursor:pointer;";
    closeBtn.addEventListener("click", function () {
      document.body.classList.remove("hint-pane-open");
    });

    header.appendChild(title);
    header.appendChild(closeBtn);

    const body = document.createElement("div");
    body.id = "hintPaneBody";

    pane.appendChild(header);
    pane.appendChild(body);
    document.body.appendChild(pane);
    return pane;
  }

  function renderHintDrawer() {
    ensureHintSlider();
    const body = document.getElementById("hintPaneBody");
    if (!body) return;
    body.innerHTML = "";

    document.body.classList.remove("pane-open", "solution-pane-open");
    const resultsTab = document.querySelector("#rightPane .pane-tab");
    if (resultsTab) resultsTab.textContent = "«";

    const total = hintState.steps.length;
    const shown = Math.min(hintState.revealed, total);

    const banner = document.createElement("div");
    banner.className = "status-banner ok";
    const bannerTitle = document.createElement("strong");
    bannerTitle.textContent = "Progressive Hints (" + shown + " of " + total + ")";
    const bannerSub = document.createElement("div");
    bannerSub.style.cssText = "font-size:0.84rem;margin-top:3px;";
    bannerSub.textContent = "Final answer stays hidden so you can finish the last step.";
    banner.appendChild(bannerTitle);
    banner.appendChild(bannerSub);
    body.appendChild(banner);

    const listWrap = document.createElement("div");
    hintState.steps.slice(0, shown).forEach(function (rawStep, idx) {
      const text = String(rawStep || "").trim();
      const splitIdx = text.indexOf(" — ");
      const label = splitIdx > 0 ? text.slice(0, splitIdx).trim() : "Hint";
      const stepBody = splitIdx > 0 ? text.slice(splitIdx + 3).trim() : text;

      const row = document.createElement("div");
      row.className = "step-row";

      const top = document.createElement("div");
      top.className = "step-top";

      const numLabel = document.createElement("span");
      numLabel.className = "step-num";
      numLabel.textContent = "Hint " + (idx + 1);

      const badge = document.createElement("span");
      badge.className = "badge badge-ok";
      badge.textContent = label;

      top.appendChild(numLabel);
      top.appendChild(badge);

      const bodyEl = document.createElement("div");
      bodyEl.style.cssText = "margin-top:4px;font-size:0.86rem;line-height:1.45;";
      bodyEl.textContent = stepBody;

      row.appendChild(top);
      row.appendChild(bodyEl);
      listWrap.appendChild(row);
    });
    body.appendChild(listWrap);

    if (shown < total) {
      const nextBtn = document.createElement("button");
      nextBtn.type = "button";
      nextBtn.textContent = "Reveal Hint " + (shown + 1) + " of " + total;
      nextBtn.style.cssText = "margin-top:12px;padding:6px 12px;font-size:0.84rem;cursor:pointer;";
      nextBtn.addEventListener("click", function () {
        hintState.revealed += 1;
        renderHintDrawer();
      });
      body.appendChild(nextBtn);
    } else if (total > 0) {
      const doneNote = document.createElement("div");
      doneNote.style.cssText = "margin-top:12px;font-size:0.84rem;opacity:0.8;";
      doneNote.textContent = "All intermediate hints shown. Complete the final line on the grid and click Submit Work.";
      body.appendChild(doneNote);
    }

    if (typeof window.renderMathInElement === "function") {
      window.renderMathInElement(body, {
        delimiters: [
          { left: "\\(", right: "\\)", display: false },
          { left: "\\[", right: "\\]", display: true },
        ],
      });
    }

    document.body.classList.add("hint-pane-open");
  }

  function ensureHintButton() {
    const qBox = document.getElementById("generatedQuestionBox");
    if (!qBox || document.getElementById("getNextHintBtn")) return;

    const btn = document.createElement("button");
    btn.id = "getNextHintBtn";
    btn.type = "button";
    btn.textContent = "Get Next Hint";
    btn.style.cssText = "margin-top:8px;margin-left:8px;padding:4px 10px;font-size:0.82rem;cursor:pointer;";
    btn.addEventListener("click", async function (ev) {
      ev.preventDefault();
      ev.stopPropagation();

      const cur = window.__currentQuestion || {};
      const topicEl = document.getElementById("topicSelect");
      const examEl = document.getElementById("examTypeSelect");
      const qTextEl = document.getElementById("genQuestionText");
      const qMathEl = document.getElementById("genQuestionMath");
      const qText = (cur.question_text || (qTextEl && qTextEl.textContent) || "").trim();
      let qLatex = (cur.question_latex || (qMathEl && qMathEl.textContent) || "").trim();
      if (!qLatex && qText) {
        const inlineM = qText.match(/\\\((.+?)\\\)/);
        qLatex = inlineM ? inlineM[1].trim() : qText;
      }
      if (!qText && !qLatex) return;

      const key = qText + "||" + qLatex;
      if (hintState.questionKey === key && hintState.steps.length > 0) {
        if (hintState.revealed < hintState.steps.length) {
          hintState.revealed += 1;
        }
        renderHintDrawer();
        return;
      }

      btn.disabled = true;
      btn.textContent = "Loading hint...";
      try {
        const sfd = new FormData();
        sfd.append("topic", cur.topic || (topicEl && topicEl.value) || "differentiation");
        sfd.append("exam_type", cur.exam_type || (examEl && examEl.value) || "Exam 1 (Tech-Free)");
        sfd.append("question_text", qText);
        sfd.append("question_latex", qLatex);
        sfd.append("exact_answer_latex", cur.exact_answer_latex || "");
        sfd.append("hints_only", "true");
        const res = await fetch("/vcaa-worked-solution", { method: "POST", body: sfd });
        const data = await res.json().catch(function () { return {}; });
        const rawSteps = Array.isArray(data.steps) ? data.steps : [];
        const safeSteps = rawSteps.filter(function (s) {
          const low = String(s || "").trim().toLowerCase();
          return !low.startsWith("answer —") && !low.startsWith("answer:");
        });
        hintState.questionKey = key;
        hintState.steps = safeSteps.length ? safeSteps : rawSteps.slice(0, Math.max(0, rawSteps.length - 1));
        hintState.revealed = hintState.steps.length > 0 ? 1 : 0;
        renderHintDrawer();
      } finally {
        btn.disabled = false;
        btn.textContent = "Get Next Hint";
      }
    });
    qBox.appendChild(btn);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", ensureHintButton);
  } else {
    ensureHintButton();
  }
})();

(function () {
  const MODE_CLASSES = ["pane-open", "hint-pane-open", "solution-pane-open"];
  let syncing = false;

  function injectTabletSheetStyles() {
    if (document.getElementById("tabletSheetStyles")) return;
    const style = document.createElement("style");
    style.id = "tabletSheetStyles";
    style.textContent =
      "#rightPane,#hintPane,#solutionPane{" +
      "height:100dvh;max-height:100dvh;width:min(420px,88vw);z-index:1200;" +
      "overscroll-behavior:contain;-webkit-overflow-scrolling:touch;}" +
      "body:not(.pane-open) #rightPane{pointer-events:auto;}" +
      "body:not(.hint-pane-open) #hintPane{pointer-events:none;visibility:hidden;}" +
      "body.hint-pane-open #hintPane{pointer-events:auto;visibility:visible;}" +
      "body:not(.solution-pane-open) #solutionPane{pointer-events:none;visibility:hidden;}" +
      "body.solution-pane-open #solutionPane{pointer-events:auto;visibility:visible;}" +
      ".mm-sheet-tabs{display:flex;gap:6px;padding:8px 12px;border-bottom:1px solid #e5e2da;" +
      "background:#faf8f3;position:sticky;top:0;z-index:5;align-items:center;}" +
      ".mm-sheet-tab{flex:1;min-height:44px;border:1px solid #d6d3cb;border-radius:10px;" +
      "background:#ffffff;color:#334155;font-size:0.84rem;font-weight:600;cursor:pointer;" +
      "touch-action:manipulation;}" +
      ".mm-sheet-tab.active{background:#1e293b;color:#ffffff;border-color:#1e293b;}" +
      ".mm-sheet-close{min-width:44px;min-height:44px;border:1px solid #d6d3cb;border-radius:10px;" +
      "background:#ffffff;color:#1e293b;font-size:1.1rem;cursor:pointer;touch-action:manipulation;}";
    document.head.appendChild(style);
  }

  function closeAllModes() {
    syncing = true;
    MODE_CLASSES.forEach(function (cls) {
      document.body.classList.remove(cls);
    });
    const tab = document.querySelector("#rightPane .pane-tab");
    if (tab) tab.textContent = "«";
    syncing = false;
  }

  function setActiveMode(targetClass) {
    syncing = true;
    MODE_CLASSES.forEach(function (cls) {
      document.body.classList.toggle(cls, cls === targetClass);
    });
    const tab = document.querySelector("#rightPane .pane-tab");
    if (tab) tab.textContent = targetClass === "pane-open" ? "»" : "«";
    syncing = false;
    updateTabHighlights(targetClass);
  }

  function triggerMode(targetClass) {
    if (targetClass === "hint-pane-open") {
      if (document.getElementById("hintPane")) {
        setActiveMode("hint-pane-open");
      } else {
        const hintBtn = document.getElementById("getNextHintBtn");
        if (hintBtn) hintBtn.click();
      }
      return;
    }
    if (targetClass === "solution-pane-open") {
      if (document.getElementById("solutionPane")) {
        setActiveMode("solution-pane-open");
      } else {
        const solBtn = document.getElementById("showWorkedSolutionBtn");
        if (solBtn) solBtn.click();
      }
      return;
    }
    setActiveMode("pane-open");
  }

  function updateTabHighlights(activeClass) {
    document.querySelectorAll(".mm-sheet-tab").forEach(function (btn) {
      btn.classList.toggle("active", btn.getAttribute("data-mode") === activeClass);
    });
  }

  function mountTabBar(paneEl) {
    if (!paneEl || paneEl.querySelector(".mm-sheet-tabs")) return;
    const bar = document.createElement("div");
    bar.className = "mm-sheet-tabs";
    const items = [
      ["pane-open", "Results"],
      ["hint-pane-open", "Hints"],
      ["solution-pane-open", "Solution"],
    ];
    items.forEach(function (pair) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "mm-sheet-tab";
      b.setAttribute("data-mode", pair[0]);
      b.textContent = pair[1];
      b.addEventListener("click", function () {
        triggerMode(pair[0]);
      });
      bar.appendChild(b);
    });
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "mm-sheet-close";
    closeBtn.title = "Close drawer";
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", closeAllModes);
    bar.appendChild(closeBtn);
    paneEl.insertBefore(bar, paneEl.firstChild);
  }

  function syncPanes() {
    mountTabBar(document.getElementById("rightPane"));
    mountTabBar(document.getElementById("hintPane"));
    mountTabBar(document.getElementById("solutionPane"));
    const openModes = MODE_CLASSES.filter(function (c) {
      return document.body.classList.contains(c);
    });
    if (openModes.length > 1 && !syncing) {
      setActiveMode(openModes[openModes.length - 1]);
    } else {
      updateTabHighlights(openModes[0] || "");
    }
  }

  function init() {
    injectTabletSheetStyles();
    syncPanes();
    const classObs = new MutationObserver(syncPanes);
    classObs.observe(document.body, { attributes: true, attributeFilter: ["class"] });
    const domObs = new MutationObserver(syncPanes);
    domObs.observe(document.body, { childList: true });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") closeAllModes();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();

(function () {
  function resetAllPanesForNextQuestion() {
    document.body.classList.remove("pane-open", "hint-pane-open", "solution-pane-open");
    const resultsTab = document.querySelector("#rightPane .pane-tab");
    if (resultsTab) resultsTab.textContent = "«";

    const clearIds = [
      "stepsList",
      "finalRefContainer",
      "vcaaStepsPanel",
      "problemContainer",
      "hintText",
      "hintPaneBody",
      "solutionPaneBody",
    ];
    clearIds.forEach(function (id) {
      const el = document.getElementById(id);
      if (el) el.innerHTML = "";
    });

    const typeBadge = document.getElementById("problemTypeBadge");
    if (typeBadge) typeBadge.textContent = "—";
    const errCard = document.getElementById("errorCard");
    if (errCard) errCard.classList.add("hidden");
    const bar = document.getElementById("progressBar");
    if (bar) bar.style.width = "0%";
    const timer = document.getElementById("elapsedTimer");
    if (timer) timer.textContent = "0.0s";
    const banner = document.getElementById("statusBanner");
    if (banner) banner.className = "status-banner";
    const title = document.getElementById("statusTitle");
    if (title) title.textContent = "Ready";
    const feedback = document.getElementById("statusFeedback");
    if (feedback) feedback.textContent = "Submit your work, grab a hint, or view the worked solution.";

    window.__currentQuestion = null;
  }

  window.resetAllPanesForNextQuestion = resetAllPanesForNextQuestion;

  const prevFetch = window.fetch;
  window.fetch = function (input) {
    const url = typeof input === "string" ? input : (input && input.url) || "";
    if (url.includes("/generate-question")) {
      resetAllPanesForNextQuestion();
    }
    return prevFetch.apply(this, arguments);
  };
})();

(function () {
  if (document.getElementById("mmVerticalRail")) return;

  const style = document.createElement("style");
  style.id = "mmVerticalRailStyles";
  style.textContent =
    "#mmVerticalRail{position:fixed;left:0;top:52px;bottom:0;width:44px;z-index:1180;" +
    "background:#f8fafc;border-right:1px solid #e2e8f0;display:flex;flex-direction:column;" +
    "align-items:center;padding-top:10px;gap:6px;}" +
    ".mm-rail-link{display:flex;align-items:center;justify-content:center;width:44px;min-height:84px;" +
    "writing-mode:vertical-rl;transform:rotate(180deg);text-decoration:none;font-size:0.82rem;" +
    "font-weight:500;color:#64748b;border-left:3px solid transparent;cursor:pointer;" +
    "user-select:none;touch-action:manipulation;}" +
    ".mm-rail-link:hover{color:#0f172a;}" +
    ".mm-rail-link.active{color:#0f172a;font-weight:700;border-right:3px solid #0f172a;background:#ffffff;}" +
    "#showWorkedSolutionBtn,#getNextHintBtn{background:none;border:none;padding:2px 6px;" +
    "color:#0f766e;text-decoration:underline;text-underline-offset:3px;font-weight:600;}";
  document.head.appendChild(style);

  const rail = document.createElement("nav");
  rail.id = "mmVerticalRail";
  rail.setAttribute("aria-label", "Workspace views");

  const links = [
    { id: "problem", label: "Problem" },
    { id: "results", label: "Results" },
    { id: "hints", label: "Hints" },
    { id: "solution", label: "Solution" },
  ];

  function setActiveRail(id) {
    rail.querySelectorAll(".mm-rail-link").forEach(function (el) {
      el.classList.toggle("active", el.getAttribute("data-view") === id);
    });
  }

  links.forEach(function (item) {
    const a = document.createElement("a");
    a.href = "#" + item.id;
    a.className = "mm-rail-link" + (item.id === "problem" ? " active" : "");
    a.setAttribute("data-view", item.id);
    a.textContent = item.label;
    a.addEventListener("click", function (ev) {
      ev.preventDefault();
      const qBox = document.getElementById("generatedQuestionBox");
      if (item.id === "problem") {
        document.body.classList.remove("pane-open", "hint-pane-open", "solution-pane-open");
        if (qBox) qBox.classList.remove("hidden");
        setActiveRail("problem");
        return;
      }
      if (item.id === "results") {
        document.body.classList.remove("hint-pane-open", "solution-pane-open");
        document.body.classList.add("pane-open");
        setActiveRail("results");
        return;
      }
      if (item.id === "hints") {
        const hintBtn = document.getElementById("getNextHintBtn");
        if (hintBtn) hintBtn.click();
        setActiveRail("hints");
        return;
      }
      if (item.id === "solution") {
        const solBtn = document.getElementById("showWorkedSolutionBtn");
        if (solBtn) solBtn.click();
        setActiveRail("solution");
      }
    });
    rail.appendChild(a);
  });

  function mount() {
    if (!document.getElementById("mmVerticalRail")) {
      document.body.appendChild(rail);
    }
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mount);
  } else {
    mount();
  }
})();
