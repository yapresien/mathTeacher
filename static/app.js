document.addEventListener("DOMContentLoaded", function () {
  const imageInput = document.getElementById("imageInput");
  const previewImg = document.getElementById("previewImg");
  const submitBtn = document.getElementById("submitBtn");
  const toggleSolBtn = document.getElementById("toggleSolBtn");
  let timerId = null;
  let currentProblemLatex = "";
  let solutionLoaded = false;

  imageInput.addEventListener("change", function () {
    const file = imageInput.files[0];
    if (file) {
      previewImg.src = URL.createObjectURL(file);
      previewImg.classList.remove("hidden");
    }
  });

  // Load Part 4 (Full Worked Solution Steps) on demand with live spinner + timer
  toggleSolBtn.addEventListener("click", async function () {
    const box = document.getElementById("workedSolutionBox");
    const arrow = document.getElementById("solArrow");
    box.classList.toggle("hidden");
    const isOpen = !box.classList.contains("hidden");
    arrow.textContent = isOpen ? "▲" : "▼";

    if (isOpen && !solutionLoaded && currentProblemLatex) {
      const workedList = document.getElementById("workedStepsList");
      toggleSolBtn.disabled = true;

      workedList.innerHTML =
        '<div class="inline-loader">' +
        '<div class="mini-spinner"></div>' +
        '<span id="solLoaderText">Generating step-by-step worked solution... (0.0s)</span>' +
        '</div>';

      const solStart = Date.now();
      const solTimer = setInterval(function () {
        const elapsed = ((Date.now() - solStart) / 1000).toFixed(1);
        const label = document.getElementById("solLoaderText");
        if (label) {
          label.textContent = "Generating step-by-step worked solution... (" + elapsed + "s)";
        }
      }, 100);

      try {
        const fd = new FormData();
        fd.append("problem_latex", currentProblemLatex);
        fd.append("curriculum", document.getElementById("curriculum").value);

        const res = await fetch("/worked-solution", { method: "POST", body: fd });
        if (!res.ok) throw new Error("Server error (" + res.status + ")");
        const solData = await res.json();

        workedList.innerHTML = "";
        const steps = solData.worked_solution || [];
        if (steps.length === 0) {
          workedList.innerHTML = "<p style='color:#64748b; font-size:13px;'>No detailed steps returned.</p>";
        } else {
          steps.forEach(function (w, idx) {
            const boxEl = document.createElement("div");
            boxEl.className = "worked-step";

            const exp = document.createElement("div");
            exp.className = "worked-step-exp";
            exp.textContent = "Step " + (idx + 1) + ": " + w.explanation;

            const dualBox = document.createElement("div");
            renderDualMath(dualBox, w.latex);

            boxEl.appendChild(exp);
            boxEl.appendChild(dualBox);
            workedList.appendChild(boxEl);
          });
        }
        solutionLoaded = true;
      } catch (err) {
        workedList.innerHTML = "<p style='color:#9f1239; font-size:13px;'>Error loading solution: " + err.message + "</p>";
      } finally {
        clearInterval(solTimer);
        toggleSolBtn.disabled = false;
      }
    }
  });

  function cleanLatex(rawLatex) {
    let cleaned = String(rawLatex || "").trim();
    while (cleaned.startsWith("$")) cleaned = cleaned.slice(1);
    while (cleaned.endsWith("$")) cleaned = cleaned.slice(0, -1);
    cleaned = cleaned.replace(/\t/g, "\\t").replace(/\f/g, "\\f").replace(/\r/g, "\\r");
    return cleaned.trim();
  }

  function renderDualMath(container, rawLatex) {
    container.innerHTML = "";
    const cleaned = cleanLatex(rawLatex);

    const mathView = document.createElement("div");
    mathView.className = "math-view";

    if (window.katex) {
      try {
        katex.render(cleaned, mathView, { throwOnError: false, displayMode: true });
      } catch (e) {
        mathView.textContent = cleaned;
      }
    } else {
      mathView.textContent = cleaned;
    }

    const rawBar = document.createElement("div");
    rawBar.className = "latex-raw-bar";

    const codeSpan = document.createElement("code");
    codeSpan.textContent = "LaTeX: " + cleaned;

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "copy-btn";
    copyBtn.textContent = "Copy";
    copyBtn.addEventListener("click", function () {
      navigator.clipboard.writeText(cleaned);
      copyBtn.textContent = "Copied!";
      setTimeout(function () {
        copyBtn.textContent = "Copy";
      }, 1200);
    });

    rawBar.appendChild(codeSpan);
    rawBar.appendChild(copyBtn);

    container.appendChild(mathView);
    container.appendChild(rawBar);
  }

  submitBtn.addEventListener("click", async function () {
    const file = imageInput.files[0];
    if (!file) {
      alert("Please select an image first.");
      return;
    }

    const formData = new FormData();
    formData.append("image", file);
    formData.append("curriculum", document.getElementById("curriculum").value);

    submitBtn.disabled = true;
    document.getElementById("statusCard").classList.remove("hidden");
    document.getElementById("errorCard").classList.add("hidden");
    document.getElementById("results").classList.add("hidden");
    document.getElementById("workedSolutionBox").classList.add("hidden");
    document.getElementById("solArrow").textContent = "▼";
    document.getElementById("progressBar").style.width = "10%";
    document.getElementById("statusStageText").textContent = "Uploading photo to server...";
    document.getElementById("statusSubtext").textContent = "Waiting for backend response...";

    const startMs = Date.now();
    const timerEl = document.getElementById("elapsedTimer");
    timerEl.textContent = "0.0s";
    if (timerId) clearInterval(timerId);
    timerId = setInterval(function () {
      const s = ((Date.now() - startMs) / 1000).toFixed(1);
      timerEl.textContent = s + "s";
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
            if (line.startsWith("data: ")) dataStr = line.slice(6).trim();
          }
          if (!type || !dataStr) continue;

          const payload = JSON.parse(dataStr);

          if (type === "status") {
            document.getElementById("statusStageText").textContent = payload.message;
            document.getElementById("statusSubtext").textContent = payload.message;
            document.getElementById("progressBar").style.width =
              Math.round((payload.step / payload.total) * 90) + "%";
          } else if (type === "part1_ocr") {
            currentProblemLatex = payload.unsolved_problem_latex || "";
            solutionLoaded = false;
            document.getElementById("workedStepsList").innerHTML = "";

            // Show awaiting state for Part 3 verdict & hint while user reads steps
            const banner = document.getElementById("statusBanner");
            banner.className = "card";
            document.getElementById("statusTitle").textContent = "Checking final answer...";
            document.getElementById("statusFeedback").textContent = "Awaiting tutor verification...";
            document.getElementById("hintText").innerHTML =
              '<span style="color:#b45309; font-style:italic;">Generating personalized tutor hint...</span>';

            document.getElementById("results").classList.remove("hidden");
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
            banner.className = "card " + (payload.final_answer_correct ? "banner-ok" : "banner-err");
            document.getElementById("statusTitle").textContent = payload.final_answer_correct
              ? "Correct Answer!"
              : "Needs Another Look";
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
      document.getElementById("statusCard").classList.add("hidden");
    }
  });
});
