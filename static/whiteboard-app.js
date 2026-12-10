/* =========================================================================
   whiteboard-app.js — Next Question + Submit Work for the whiteboard flow.
   Mirrors the existing app.js logic, but:
     - Submit Work uses Whiteboard.getCroppedJpeg() instead of a file input
     - Results render in a slide-up panel instead of a separate page
   ========================================================================= */
(function () {
  'use strict';

  // State that was previously global in app.js
  let activeGroundTruthLatex = "";
  let currentProblemLatex = "";
  let timerId = null;

  // DOM refs
  const genQuestionBtn = document.getElementById("genQuestionBtn");
  const submitBtn      = document.getElementById("submitBtn");
  const resultsPanel   = document.getElementById("resultsPanel");
  const closeResultsBtn= document.getElementById("closeResultsBtn");

  /* ---------- Reset Sheet ---------- */
    const resetBtn = document.getElementById("resetBtn");

    resetBtn.addEventListener("click", function () {
    if (window.Whiteboard.isEmpty()) return;           // nothing to clear
    const ok = confirm("Clear the sheet? This cannot be undone after clearing.");
    if (!ok) return;
    Whiteboard.clear();
    // Optional: keep activeGroundTruthLatex so Submit still knows the question
    // (remove the next line if you want a hard reset of the whole session)
    // activeGroundTruthLatex = "";
    });

  /* ---------- KaTeX dual renderer (same as app.js) ---------- */
  function renderDualMath(el, latex) {
    if (!el) return;
    el.innerHTML = "";
    if (!latex) return;
    try {
      katex.render(latex, el, { throwOnError: false, displayMode: true });
    } catch (e) {
      el.textContent = latex;
    }
  }

  /* ---------- results panel ---------- */
  function openResultsPanel() {
    resultsPanel.classList.add("open");
  }
  function closeResultsPanel() {
    resultsPanel.classList.remove("open");
  }
  closeResultsBtn.addEventListener("click", closeResultsPanel);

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
      fd.append("exam_type", document.getElementById("examTypeSelect").value);

      const res = await fetch("/generate-question", { method: "POST", body: fd });
      if (!res.ok) throw new Error("Failed to generate question (" + res.status + ")");
      const qData = await res.json();

      document.getElementById("genExamBadge").textContent = qData.exam_type;
      document.getElementById("genMarksBadge").textContent =
        qData.marks + (qData.marks === 1 ? " mark" : " marks");
      document.getElementById("genQuestionText").textContent = qData.question_text;
      renderDualMath(document.getElementById("genQuestionMath"), qData.question_latex);

      activeGroundTruthLatex = qData.exact_answer_latex || "";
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
     SUBMIT WORK — 3-part progressive streaming (same SSE handler as app.js)
     ========================================================================= */
  submitBtn.addEventListener("click", async function () {
    if (window.Whiteboard && Whiteboard.isEmpty()) {
      alert("Nothing written on the sheet yet.");
      return;
    }

    // Capture the sheet as a cropped JPEG
    submitBtn.disabled = true;
    let blob;
    try {
      blob = await Whiteboard.getCroppedJpeg(0.8);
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
    formData.append("image", blob, "work.jpg");
    formData.append("curriculum", document.getElementById("curriculum").value);
    if (activeGroundTruthLatex) {
      formData.append("ground_truth_latex", activeGroundTruthLatex);
    }

    // Open results panel immediately
    openResultsPanel();

    document.getElementById("errorCard").classList.add("hidden");
    document.getElementById("statusBanner").className = "status-banner";
    document.getElementById("statusTitle").textContent = "Checking…";
    document.getElementById("statusFeedback").textContent = "Waiting for tutor verification…";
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
      const response = await fetch("/validate-stream", { method: "POST", body: formData });
      if (!response.ok) {
        throw new Error("HTTP " + response.status + ": " + (await response.text()));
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
            if (line.startsWith("data: "))  dataStr = line.slice(6).trim();
          }
          if (!type || !dataStr) continue;

          const payload = JSON.parse(dataStr);

          if (type === "status") {
            document.getElementById("statusFeedback").textContent = payload.message;
            document.getElementById("progressBar").style.width =
              Math.round((payload.step / payload.total) * 90) + "%";
          } else if (type === "part1_ocr") {
            currentProblemLatex = payload.unsolved_problem_latex || "";
            document.getElementById("statusTitle").textContent = "Checking final answer...";
            document.getElementById("statusFeedback").textContent = "Awaiting tutor verification...";
            document.getElementById("hintText").innerHTML =
              '<span style="color:#b45309; font-style:italic;">Generating personalized tutor hint...</span>';
            document.getElementById("problemTypeBadge").textContent = payload.problem_type || "MATH";
            renderDualMath(document.getElementById("problemContainer"), currentProblemLatex);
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
              badge.className = "badge " + (step.valid ? "badge-ok" : "badge-bad");
              badge.textContent = (step.valid ? "✓ " : "✕ ") + step.message;
              top.appendChild(numLabel);
              top.appendChild(badge);
              const dualBox = document.createElement("div");
              renderDualMath(dualBox, step.latex);
              row.appendChild(top);
              row.appendChild(dualBox);
              stepsList.appendChild(row);
            });
          } else if (type === "part3_verdict") {
            document.getElementById("progressBar").style.width = "100%";
            const banner = document.getElementById("statusBanner");
            banner.className = "status-banner " + (payload.final_answer_correct ? "ok" : "err");
            document.getElementById("statusTitle").textContent = payload.final_answer_correct
              ? "Correct Answer!" : "Needs Another Look";
            document.getElementById("statusFeedback").textContent = payload.overall_feedback;
            document.getElementById("hintText").textContent = payload.targeted_hint;
            renderDualMath(document.getElementById("finalRefContainer"), payload.reference_solution_latex);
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
