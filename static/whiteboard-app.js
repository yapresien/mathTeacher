let questionStartedAt = Date.now();
let currentSessionId = 'sess_' + Math.random().toString(36).slice(2, 10);
/* =========================================================================
   whiteboard-app.js — Next Question + Submit Work for the whiteboard flow.
   ========================================================================= */
(function () {
  "use strict";

  let activeGroundTruthLatex = "";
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
