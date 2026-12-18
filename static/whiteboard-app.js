let currentAttemptNumber = 1;
let currentParentSubmissionId = '';
let questionStartedAt = Date.now();
let currentSessionId = 'sess_' + Math.random().toString(36).slice(2, 10);

// Test modes (SAC / Mock Exam) never use the per-question submission flow.
// Check both the body class and the mode select so a transient class change
// can never fall back to /validate-stream or open the results drawer.
window.__wbIsExamMode = function () {
  if (document.body && document.body.classList.contains("mm-session-exam")) return true;
  const sel = document.getElementById("sessionModeSelect");
  const mode = ((sel && sel.value) || "").toLowerCase();
  return mode === "sac" || mode === "mock_exam";
};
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

  // Lets autosave/recovery restore the exact question (ground-truth fields
  // live in this closure).
  window.__wbSetQuestion = function (groundTruth, problemLatex) {
    activeGroundTruthLatex = groundTruth || "";
    currentGeneratedProblemLatex = problemLatex || "";
  };

  const genQuestionBtn = document.getElementById("genQuestionBtn");
  const submitBtn = document.getElementById("submitBtn");
  const resultsPanel = document.getElementById("resultsPanel");
  const closeResultsBtn = document.getElementById("closeResultsBtn");
  const resetBtn = document.getElementById("resetBtn");

  if (resetBtn) {
    resetBtn.addEventListener("click", function () {
      if (window.Whiteboard && window.Whiteboard.isEmpty()) return;
      const ok = confirm("Clear the sheet? Your work is autosaved — you can undo this reset right after.");
      if (!ok) return;
      // clear() parks the full state in Whiteboard's lastClearedOps slot and
      // the autosave layer keeps the keyed draft, so this reset is undoable
      // even after a reload/crash (see __wbOfferUndoReset below).
      window.Whiteboard.clear();
      questionStartedAt = Date.now();
      if (window.__wbOfferUndoReset) window.__wbOfferUndoReset();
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
     QUESTION DISPLAY + NEXT QUESTION
     ========================================================================= */
  function displayGeneratedQuestion(qData) {
    if (!qData) return;
    const qBox = document.getElementById("generatedQuestionBox");

    document.getElementById("genExamBadge").textContent = qData.exam_type || "";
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
    if (!showSolBtn && qBox) {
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

    window.renderMixedText(
      document.getElementById("genQuestionText"),
      qData.question_text
    );

    const mathEl = document.getElementById("genQuestionMath");
    const normText = window.cleanLatex(qData.question_text || "").replace(/\s+/g, "");
    const normExpr = window.cleanLatex(qData.question_latex || "").replace(/\s+/g, "");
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
    if (qBox) qBox.classList.remove("hidden");
    questionStartedAt = Date.now();
    const scoreEl = document.getElementById("resultScore");
    if (scoreEl) {
      scoreEl.hidden = true;
      scoreEl.textContent = "";
    }
    const errCardEl = document.getElementById("errorCard");
    if (errCardEl) errCardEl.classList.add("hidden");
    const statusBannerEl = document.getElementById("statusBanner");
    if (statusBannerEl) statusBannerEl.className = "status-banner";
    const progressEl = document.getElementById("progressBar");
    if (progressEl) progressEl.style.width = "0%";
    const elapsedEl = document.getElementById("elapsedTimer");
    if (elapsedEl) elapsedEl.textContent = "0.0s";
    const examMode = typeof window.__wbIsExamMode === "function" && window.__wbIsExamMode();
    const statusTitleEl = document.getElementById("statusTitle");
    if (statusTitleEl) {
      statusTitleEl.textContent = examMode ? "Test mode" : "Awaiting submission";
    }
    const statusFeedbackEl = document.getElementById("statusFeedback");
    if (statusFeedbackEl) {
      statusFeedbackEl.textContent = examMode
        ? "This answer stays in its own question workspace. Click Finish Test to evaluate all questions."
        : "Write your solution on the main sheet, then click Submit Work.";
    }
    const hintEl = document.getElementById("hintText");
    if (hintEl) hintEl.textContent = "";
    const problemEl = document.getElementById("problemContainer");
    if (problemEl) problemEl.innerHTML = "";
    const typeEl = document.getElementById("problemTypeBadge");
    if (typeEl) typeEl.textContent = "—";
    const stepsEl = document.getElementById("stepsList");
    if (stepsEl) stepsEl.innerHTML = "";
    const refEl = document.getElementById("finalRefContainer");
    if (refEl) refEl.innerHTML = "";
    const vcaaEl = document.getElementById("vcaaStepsPanel");
    if (vcaaEl) vcaaEl.innerHTML = "";
    if (document.body.classList.contains("mm-session-exam")) {
      // Test mode is evaluation-only: never leave a worked solution open
      // from an earlier practice question.
      document.body.classList.remove("solution-pane-open");
      const solPaneBody = document.getElementById("solutionPaneBody");
      if (solPaneBody) solPaneBody.innerHTML = "";
    }
    if (window.__wbNewQuestion) window.__wbNewQuestion(qData);
  }
  window.__wbDisplayQuestion = displayGeneratedQuestion;

  // Turn a LaTeX expression into readable mathematical plain text for the
  // canvas. The whiteboard stores text, not HTML, so KaTeX markup cannot be
  // pasted directly; convert the common VCE notation into proper Unicode
  // maths (superscripts, subscripts, fractions, roots, symbols) instead.
  function readableLatex(raw) {
    const SUPERSCRIPT = {
      "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶",
      "7": "⁷", "8": "⁸", "9": "⁹", "+": "⁺", "-": "⁻", "=": "⁼",
      "(": "⁽", ")": "⁾", "n": "ⁿ", "i": "ⁱ"
    };
    const SUBSCRIPT = {
      "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄", "5": "₅", "6": "₆",
      "7": "₇", "8": "₈", "9": "₉", "+": "₊", "-": "₋", "=": "₌",
      "(": "₍", ")": "₎", "a": "ₐ", "e": "ₑ", "h": "ₕ", "i": "ᵢ",
      "j": "ⱼ", "k": "ₖ", "l": "ₗ", "m": "ₘ", "n": "ₙ", "o": "ₒ",
      "p": "ₚ", "r": "ᵣ", "s": "ₛ", "t": "ₜ", "u": "ᵤ", "v": "ᵥ", "x": "ₓ"
    };
    const GREEK = {
      alpha: "α", beta: "β", gamma: "γ", delta: "δ", epsilon: "ε",
      varepsilon: "ε", zeta: "ζ", eta: "η", theta: "θ", vartheta: "ϑ",
      iota: "ι", kappa: "κ", lambda: "λ", mu: "μ", nu: "ν", xi: "ξ",
      pi: "π", rho: "ρ", sigma: "σ", tau: "τ", upsilon: "υ", phi: "φ",
      varphi: "φ", chi: "χ", psi: "ψ", omega: "ω", Gamma: "Γ", Delta: "Δ",
      Theta: "Θ", Lambda: "Λ", Xi: "Ξ", Pi: "Π", Sigma: "Σ", Phi: "Φ",
      Psi: "Ψ", Omega: "Ω"
    };
    const SYMBOLS = {
      times: "×", cdot: "·", div: "÷", pm: "±", mp: "∓",
      le: "≤", leq: "≤", ge: "≥", geq: "≥", ne: "≠", neq: "≠",
      approx: "≈", equiv: "≡", sim: "∼", cong: "≅", propto: "∝",
      to: "→", rightarrow: "→", leftarrow: "←", leftrightarrow: "↔",
      Rightarrow: "⇒", Leftarrow: "⇐", Leftrightarrow: "⇔",
      implies: "⇒", iff: "⇔", infty: "∞", in: "∈", notin: "∉",
      ni: "∋", subset: "⊂", subseteq: "⊆", supset: "⊃", supseteq: "⊇",
      cup: "∪", cap: "∩", emptyset: "∅", varnothing: "∅",
      forall: "∀", exists: "∃", therefore: "∴", because: "∵",
      prime: "′", degree: "°", angle: "∠", perp: "⊥", parallel: "∥",
      triangle: "△", square: "□", ldots: "…", cdots: "⋯", dots: "⋱",
      langle: "⟨", rangle: "⟩", lfloor: "⌊", rfloor: "⌋",
      lceil: "⌈", rceil: "⌉", lbrace: "{", rbrace: "}",
      vert: "|", Vert: "‖", lvert: "|", rvert: "|", lVert: "‖", rVert: "‖",
      backslash: "\\", setminus: "∖", oplus: "⊕", otimes: "⊗",
      ast: "∗", star: "⋆", circ: "∘", bullet: "•", partial: "∂",
      nabla: "∇", sum: "∑", prod: "∏", int: "∫", oint: "∮"
    };
    const FUNCTIONS = {
      sin: "sin", cos: "cos", tan: "tan", sec: "sec", csc: "csc",
      cot: "cot", sinh: "sinh", cosh: "cosh", tanh: "tanh",
      arcsin: "arcsin", arccos: "arccos", arctan: "arctan",
      log: "log", ln: "ln", lg: "lg", exp: "exp", lim: "lim",
      max: "max", min: "min", sup: "sup", inf: "inf", det: "det",
      gcd: "gcd", lcm: "lcm", deg: "deg", dim: "dim", ker: "ker",
      arg: "arg", Pr: "Pr"
    };

    let src = String(raw || "");
    let i = 0;

    function skipSpaces() {
      while (i < src.length && /\s/.test(src[i])) i++;
    }

    function mapScript(text, table, marker) {
      const value = String(text || "").trim();
      if (!value) return "";
      let out = "";
      for (const ch of value) {
        if (table[ch] !== undefined) out += table[ch];
        else return marker + "(" + value + ")";
      }
      return out;
    }

    function readCommandName() {
      if (i >= src.length) return "";
      if (/[A-Za-z]/.test(src[i])) {
        const start = i;
        while (i < src.length && /[A-Za-z]/.test(src[i])) i++;
        return src.slice(start, i);
      }
      return src[i++];
    }

    function parseFragment(text) {
      const savedSrc = src;
      const savedI = i;
      src = String(text || "");
      i = 0;
      const out = parseUntil("");
      src = savedSrc;
      i = savedI;
      return out;
    }

    function parseUntil(stop) {
      let out = "";
      while (i < src.length) {
        if (stop && src[i] === stop) {
          i++;
          break;
        }
        const ch = src[i];
        if (ch === "^" || ch === "_") {
          i++;
          const arg = parseArgument();
          out += ch === "^"
            ? mapScript(arg, SUPERSCRIPT, "^")
            : mapScript(arg, SUBSCRIPT, "_");
          continue;
        }
        if (ch === "\\") {
          i++;
          if (i < src.length && !/[A-Za-z]/.test(src[i])) {
            const single = src[i++];
            if (single === "\\") out += "\n";
            else out += parseCommand(single);
            continue;
          }
          out += parseCommand(readCommandName());
          continue;
        }
        if (ch === "{") {
          i++;
          out += parseUntil("}");
          continue;
        }
        if (ch === "}") {
          i++;
          break;
        }
        if (ch === "&" || ch === "~") {
          i++;
          out += " ";
          continue;
        }
        out += ch;
        i++;
      }
      return out;
    }

    function parseArgument() {
      skipSpaces();
      if (i >= src.length) return "";
      if (src[i] === "{") {
        i++;
        return parseUntil("}");
      }
      return parseAtom();
    }

    function parseAtom() {
      skipSpaces();
      if (i >= src.length) return "";
      const ch = src[i];
      if (ch === "\\") {
        i++;
        if (i < src.length && !/[A-Za-z]/.test(src[i])) {
          const single = src[i++];
          if (single === "\\") return "\n";
          return parseCommand(single);
        }
        return parseCommand(readCommandName());
      }
      if (ch === "{") {
        i++;
        return parseUntil("}");
      }
      if (ch === "^" || ch === "_") {
        i++;
        const arg = parseArgument();
        return ch === "^"
          ? mapScript(arg, SUPERSCRIPT, "^")
          : mapScript(arg, SUBSCRIPT, "_");
      }
      i++;
      return ch;
    }

    function readDelimiter() {
      skipSpaces();
      if (i >= src.length) return "";
      if (src[i] === "\\") {
        i++;
        if (i < src.length && !/[A-Za-z]/.test(src[i])) {
          const single = src[i++];
          return single === "." ? "" : single;
        }
        const name = readCommandName();
        if (name === "lt") return "<";
        if (name === "gt") return ">";
        if (name === "langle") return "⟨";
        if (name === "rangle") return "⟩";
        return SYMBOLS[name] || GREEK[name] || "";
      }
      const ch = src[i++];
      return ch === "." ? "" : ch;
    }

    function wrapFracPart(expr) {
      const text = String(expr || "").trim();
      if (!text) return "";
      if (/^\(.*\)$/.test(text)) return text;
      if (/^[A-Za-z0-9.'′°²³¹⁰⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾₀₁₂₃₄₅₆₇₈₉ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓπθαβγδλμσφωϕ]+$/.test(text)) {
        return text;
      }
      return "(" + text + ")";
    }

    function skipBraced() {
      skipSpaces();
      if (src[i] !== "{") return;
      let depth = 0;
      while (i < src.length) {
        if (src[i] === "{") depth++;
        else if (src[i] === "}") {
          depth--;
          if (depth === 0) { i++; break; }
        }
        i++;
      }
    }

    function parseCommand(name) {
      if (!name) return "";
      if (name === " " || name === "," || name === ":" || name === ";") return " ";
      if (name === "!" || name === "limits" || name === "nolimits" ||
          name === "displaystyle" || name === "textstyle" ||
          name === "scriptstyle" || name === "scriptscriptstyle") {
        return "";
      }
      if (name === "quad" || name === "qquad" || name === "enspace" ||
          name === "thinspace" || name === "medspace" || name === "thickspace") {
        return " ";
      }
      if (name === "{" || name === "}" || name === "%" || name === "$" ||
          name === "&" || name === "#" || name === "_") {
        return name;
      }
      if (name === "left" || name === "right" || name === "middle") {
        return readDelimiter();
      }
      if (name === "frac" || name === "dfrac" || name === "tfrac" || name === "cfrac") {
        const num = parseArgument();
        const den = parseArgument();
        return wrapFracPart(num) + "/" + wrapFracPart(den);
      }
      if (name === "sqrt") {
        skipSpaces();
        let index = "";
        if (src[i] === "[") {
          let depth = 0;
          let j = i + 1;
          for (; j < src.length; j++) {
            if (src[j] === "[") depth++;
            else if (src[j] === "]") {
              if (depth === 0) break;
              depth--;
            }
          }
          if (j < src.length) {
            index = parseFragment(src.slice(i + 1, j));
            i = j + 1;
          }
        }
        const body = parseArgument();
        const prefix = index ? mapScript(index, SUPERSCRIPT, "^") : "";
        return prefix + "√(" + body + ")";
      }
      if (name === "binom" || name === "dbinom" || name === "tbinom") {
        return "C(" + parseArgument() + ", " + parseArgument() + ")";
      }
      if (name === "text" || name === "textrm" || name === "textbf" ||
          name === "textit" || name === "mathrm" || name === "mathbf" ||
          name === "mathit" || name === "mathsf" || name === "mathtt" ||
          name === "operatorname" || name === "mbox" || name === "boldsymbol" ||
          name === "bm") {
        return parseArgument();
      }
      if (name === "begin" || name === "end") {
        skipBraced();
        return "";
      }
      if (name === "overline" || name === "bar") return parseArgument() + "\u0305";
      if (name === "underline") return parseArgument();
      if (name === "hat" || name === "widehat") return parseArgument() + "\u0302";
      if (name === "tilde" || name === "widetilde") return parseArgument() + "\u0303";
      if (name === "vec") return parseArgument() + "\u20d7";
      if (name === "dot") return parseArgument() + "\u0307";
      if (name === "ddot") return parseArgument() + "\u0308";
      if (name === "not") {
        skipSpaces();
        if (src[i] === "=") { i++; return "≠"; }
        if (src[i] === "\\") { i++; return SYMBOLS[readCommandName()] ? "∉" : "¬"; }
        return "¬";
      }
      if (GREEK[name]) return GREEK[name];
      if (SYMBOLS[name]) return SYMBOLS[name];
      if (FUNCTIONS[name]) return " " + FUNCTIONS[name];
      return name;
    }

    const result = parseUntil("");
    return result
      .replace(/[ \t]+\n/g, "\n")
      .replace(/\n[ \t]+/g, "\n")
      .replace(/[ \t]{2,}/g, " ")
      .replace(/\([ \t]+/g, "(")
      .replace(/[ \t]+\)/g, ")")
      .replace(/[ \t]+([,.;:])/g, "$1")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  // Reproduce the visible problem-pane content (prose + rendered math) as
  // plain text so a dragged question lands on the sheet exactly as read.
  function questionCopyText(qData) {
    if (!qData) return "";
    const holder = document.createElement("div");
    holder.style.cssText =
      "position:absolute;left:-99999px;top:0;width:640px;" +
      "opacity:0;pointer-events:none;white-space:pre-wrap;";
    holder.setAttribute("aria-hidden", "true");
    document.body.appendChild(holder);

    const textEl = document.createElement("div");
    if (window.renderMixedText) {
      window.renderMixedText(textEl, qData.question_text || "");
    } else {
      textEl.textContent = qData.question_text || "";
    }
    holder.appendChild(textEl);

    const normText = (window.cleanLatex
      ? window.cleanLatex(qData.question_text || "")
      : String(qData.question_text || "")).replace(/\s+/g, "");
    const normExpr = (window.cleanLatex
      ? window.cleanLatex(qData.question_latex || "")
      : String(qData.question_latex || "")).replace(/\s+/g, "");
    if (qData.question_latex && !(normExpr && normText.includes(normExpr))) {
      const mathEl = document.createElement("div");
      if (window.renderDualMath) {
        window.renderDualMath(mathEl, qData.question_latex);
      } else {
        mathEl.textContent = qData.question_latex;
      }
      holder.appendChild(mathEl);
    }

    // KaTeX renders a hidden MathML copy next to the visible HTML, which
    // would otherwise duplicate every formula. Replace each rendered formula
    // with its readable source expression instead.
    Array.prototype.forEach.call(holder.querySelectorAll(".katex"), function (node) {
      const annotation = node.querySelector('annotation[encoding="application/x-tex"]');
      const readable = readableLatex(
        annotation ? annotation.textContent : node.textContent
      );
      const replacement = document.createElement("span");
      replacement.textContent = readable;
      node.replaceWith(replacement);
    });

    const out = (holder.innerText || holder.textContent || "")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    holder.remove();
    return out;
  }
  window.__wbQuestionCopyText = questionCopyText;

  function enableQuestionDrag(node, getText) {
    if (!node) return;
    node.setAttribute("draggable", "true");
    node.title = "Drag this question onto the sheet to copy it";
    node.addEventListener("dragstart", function (ev) {
      // Child drag sources (test question cards live inside the question box)
      // own their own payload; never overwrite them as the event bubbles.
      if (ev.target !== node) return;
      const text = (getText() || "").trim();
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
      node.classList.add("mm-question-dragging");
      if (window.__wbSessionToast) {
        window.__wbSessionToast("Drop the question on the sheet to copy it.");
      }
    });
    node.addEventListener("dragend", function (ev) {
      if (ev.target !== node) return;
      document.body.classList.remove("mm-question-dragging");
      node.classList.remove("mm-question-dragging");
    });
  }

  enableQuestionDrag(
    document.getElementById("generatedQuestionBox"),
    function () {
      const cur = window.__currentQuestion;
      const fromData = questionCopyText(cur);
      if (fromData) return fromData;
      const textEl = document.getElementById("genQuestionText");
      const mathEl = document.getElementById("genQuestionMath");
      return [
        textEl ? textEl.innerText : "",
        mathEl && !mathEl.classList.contains("hidden") ? mathEl.innerText : ""
      ].filter(Boolean).join("\n\n");
    }
  );

  genQuestionBtn.addEventListener("click", async function () {
    genQuestionBtn.disabled = true;
    const origLabel = genQuestionBtn.textContent;

    const startGen = Date.now();
    const genTimer = setInterval(function () {
      const s = ((Date.now() - startGen) / 1000).toFixed(1);
      genQuestionBtn.textContent = "Generating VCE Methods question... (" + s + "s)";
    }, 100);

    try {
      const seriesMode = typeof window.__wbSessionUsesSeries === "function"
        ? window.__wbSessionUsesSeries()
        : (typeof window.__wbIsExamMode === "function" && window.__wbIsExamMode());
      if (seriesMode && typeof window.__wbSessionTakeNextQuestion === "function") {
        await window.__wbSessionTakeNextQuestion();
      } else {
        // Practice: generate exactly one fresh question per Next click.
        const fd = new FormData();
        fd.append("topic", document.getElementById("topicSelect").value);
        const trackEl = document.getElementById("trackSelect");
        if (trackEl) fd.append("track", trackEl.value);
        const subtopicEl = document.getElementById("subtopicSelect");
        if (subtopicEl && subtopicEl.value) {
          fd.append("target_sub_skill", subtopicEl.value);
        }
        fd.append("exam_type", document.getElementById("examTypeSelect").value);

        const res = await fetch("/generate-question", { method: "POST", body: fd });
        if (!res.ok) throw new Error("Failed to generate question (" + res.status + ")");
        const qData = await res.json();
        displayGeneratedQuestion(qData);
      }
    } catch (err) {
      alert("Question generator error: " + err.message);
    } finally {
      clearInterval(genTimer);
      genQuestionBtn.disabled = false;
      genQuestionBtn.textContent = origLabel;
    }
  });

  /* =========================================================================
     TEST MODE — save answer per question, evaluate only on Finish Test
     ========================================================================= */
  async function handleTestSubmit(formData) {
    const qIndex = typeof window.__wbSessionCurrentIndex === "function"
      ? window.__wbSessionCurrentIndex()
      : 0;
    formData.append("session_question_index", String(qIndex));

    openResultsPanel();
    if (timerId) clearInterval(timerId);
    document.getElementById("errorCard").classList.add("hidden");
    document.getElementById("statusBanner").className = "status-banner pending";
    document.getElementById("statusTitle").textContent = "Answer saved — pending evaluation";
    document.getElementById("statusFeedback").textContent =
      "Question " + (qIndex + 1) + " is recorded for this test. You can reattempt it; evaluation runs only when Finish Test is clicked.";
    const scoreEl = document.getElementById("resultScore");
    if (scoreEl) {
      scoreEl.hidden = false;
      scoreEl.textContent = "Score: pending final evaluation";
    }
    document.getElementById("hintText").textContent =
      "SAC / Mock Exam mode is evaluation-only — hints and worked solutions are not available.";
    document.getElementById("problemContainer").innerHTML = "";
    document.getElementById("problemTypeBadge").textContent = "—";
    document.getElementById("stepsList").innerHTML = "";
    document.getElementById("finalRefContainer").innerHTML = "";
    const vcaaPanel = document.getElementById("vcaaStepsPanel");
    if (vcaaPanel) vcaaPanel.innerHTML = "";
    document.getElementById("progressBar").style.width = "100%";

    try {
      const res = await fetch("/test-submit", { method: "POST", body: formData });
      const data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        throw new Error(data.detail || ("HTTP " + res.status));
      }
      if (window.__wbMarkSubmitted) window.__wbMarkSubmitted();
      if (window.__wbSetSheetSubmitted) window.__wbSetSheetSubmitted(true);
      if (window.__wbSessionMarkPending) window.__wbSessionMarkPending(qIndex, data);
      if (window.__wbSessionToast) {
        window.__wbSessionToast("✓ Answer saved for Question " + (qIndex + 1) + " — pending evaluation.");
      }
    } catch (err) {
      document.getElementById("errorCard").classList.remove("hidden");
      document.getElementById("errorMessage").textContent = err.message;
      document.getElementById("statusBanner").className = "status-banner err";
      document.getElementById("statusTitle").textContent = "Save failed";
      document.getElementById("statusFeedback").textContent =
        "Your work is still on the sheet — check the connection and submit again.";
      if (scoreEl) {
        scoreEl.hidden = true;
        scoreEl.textContent = "";
      }
    } finally {
      submitBtn.disabled = false;
    }
  }

  /* =========================================================================
     SUBMIT WORK — 3-part progressive streaming
     ========================================================================= */
  submitBtn.addEventListener("click", async function () {
    submitBtn.disabled = true;
    // Test mode has no per-question submission: the only submit action is
    // the final Finish Test evaluation over every question workspace.
    if (typeof window.__wbIsExamMode === "function" && window.__wbIsExamMode()) {
      submitBtn.disabled = false;
      if (typeof window.__wbFinishTest === "function") {
        window.__wbFinishTest();
      }
      return;
    }
    // Submission always captures the Main sheet, even if the student is
    // currently looking at a rough stage.
    if (window.__wbEnsureMainActive) window.__wbEnsureMainActive();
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
      alert("Nothing to submit — the sheet looks empty, or there is no ink inside the answer region.");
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
    formData.append("session_id", window.__wbSessionId || currentSessionId);
    formData.append("session_title", window.__wbSessionTitle || "");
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

    const submitMode = ((modeEl && modeEl.value) || "practice").toLowerCase();
    if (submitMode === "sac" || submitMode === "mock_exam") {
      await handleTestSubmit(formData);
      return;
    }
    const submitQuestionIndex = typeof window.__wbSessionCurrentIndex === "function"
      ? window.__wbSessionCurrentIndex()
      : 0;
    formData.append("session_question_index", String(submitQuestionIndex));

    openResultsPanel();

    document.getElementById("errorCard").classList.add("hidden");
    document.getElementById("statusBanner").className = "status-banner";
    document.getElementById("statusTitle").textContent = "Checking…";
    document.getElementById("statusFeedback").textContent =
      "Waiting for tutor verification…";
    const resultScoreEl = document.getElementById("resultScore");
    if (resultScoreEl) {
      resultScoreEl.hidden = true;
      resultScoreEl.textContent = "";
    }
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
            // Submitted: archive the workspace (rough sheets stay intact for
            // correction/review) instead of purging the draft.
            if (window.__wbMarkSubmitted) window.__wbMarkSubmitted();
            if (window.__wbSetSheetSubmitted) window.__wbSetSheetSubmitted(true);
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
            const scoreNode = document.getElementById("resultScore");
            if (scoreNode) {
              if (typeof payload.marks_earned === "number" && typeof payload.marks === "number") {
                scoreNode.hidden = false;
                scoreNode.textContent =
                  "Score: " + payload.marks_earned + " / " + payload.marks + " marks";
              } else {
                scoreNode.hidden = true;
              }
            }
            if (window.__wbSessionRecordResult) {
              window.__wbSessionRecordResult(submitQuestionIndex, payload);
            }
            if (document.body.classList.contains("mm-session-exam")) {
              document.getElementById("hintText").textContent =
                "Evaluation only — hints and worked solutions are not available during SAC / Mock Exam.";
              document.getElementById("finalRefContainer").innerHTML = "";
            } else {
              window.renderMixedText(
                document.getElementById("hintText"),
                payload.targeted_hint
              );
              window.renderDualMath(
                document.getElementById("finalRefContainer"),
                payload.reference_solution_latex
              );
            }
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

  window.__wbSetSheetSubmitted = function (value) {
    sheetSubmitted = !!value;
  };
  window.__wbIsSheetSubmitted = function () {
    return !!sheetSubmitted;
  };
  window.__wbResetQuestionTimer = function () {
    questionStartedAt = Date.now();
  };
  window.__wbBeginReattempt = function () {
    sheetSubmitted = false;
    if (window.__wbReattemptWorkspace) window.__wbReattemptWorkspace();
    if (window.__wbResetQuestionTimer) window.__wbResetQuestionTimer();
    showActionPrompt("↻ Reattempt started — your next submission replaces the saved answer.", 3200);
  };

  function showActionPrompt(msg, durationMs = 3200) {
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.remove('hidden');
    if (toastTimer) clearTimeout(toastTimer);
    if (durationMs > 0) {
      toastTimer = setTimeout(() => toastEl.classList.add('hidden'), durationMs);
    }
  }

  if (resetBtn) {
    resetBtn.addEventListener('click', () => {
      sheetSubmitted = false;
      showActionPrompt('Sheet cleared.', 1800);
    });
  }

  function waitForSubmissionComplete() {
    return new Promise((resolve) => {
      let done = false;
      const finish = () => {
        if (done) return;
        done = true;
        try { obs && obs.disconnect(); } catch (_) {}
        if (timeoutId) clearTimeout(timeoutId);
        resolve();
      };
      let obs = null;
      let timeoutId = null;
      const waitForEnabled = () => {
        obs = new MutationObserver(() => {
          if (!submitBtn.disabled) finish();
        });
        obs.observe(submitBtn, { attributes: true, attributeFilter: ['disabled'] });
        // LLM grading / test evaluation can take a while; keep waiting until
        // the real final state instead of racing ahead and clearing the sheet.
        timeoutId = setTimeout(finish, 180000);
      };
      if (submitBtn.disabled) {
        waitForEnabled();
      } else {
        // The submit click handler disables the button synchronously before
        // its first await, so check again on the next tick.
        setTimeout(() => {
          if (submitBtn.disabled) waitForEnabled();
          else finish();
        }, 50);
      }
    });
  }

  window.__wbAutoSubmitIfInk = async function () {
    // Test mode never submits while navigating between questions; answers
    // stay in their per-question workspace until Finish Test.
    if (typeof window.__wbIsExamMode === "function" && window.__wbIsExamMode()) {
      return true;
    }
    const hasInk = window.__wbHasMainInk
      ? window.__wbHasMainInk()
      : (window.Whiteboard && typeof window.Whiteboard.isEmpty === 'function'
        ? !window.Whiteboard.isEmpty()
        : false);
    if (!hasInk || sheetSubmitted) return true;
    submitBtn.click();
    await waitForSubmissionComplete();
    const errCardEl = document.getElementById('errorCard');
    if (errCardEl && !errCardEl.classList.contains('hidden')) return false;
    return true;
  };

  // Capture-phase listener intercepts Next Question before default question fetch
  let bypassAutoSubmit = false;
  nextBtn.addEventListener('click', async (e) => {
    // In test mode question switches are handled by session-mode as pure
    // workspace toggles; never auto-submit an individual answer there.
    if (typeof window.__wbIsExamMode === "function" && window.__wbIsExamMode()) {
      return;
    }
    if (bypassAutoSubmit) {
      bypassAutoSubmit = false;
      return;
    }
    if (typeof window.__wbSessionCanAdvance === "function" && !window.__wbSessionCanAdvance()) {
      e.preventDefault();
      e.stopImmediatePropagation();
      const reason = typeof window.__wbSessionBlockedReason === "function"
        ? window.__wbSessionBlockedReason()
        : "Cannot advance right now.";
      if (window.__wbSessionToast) window.__wbSessionToast(reason);
      return;
    }
    const hasInk = window.__wbHasMainInk
      ? window.__wbHasMainInk()
      : (window.Whiteboard && typeof window.Whiteboard.isEmpty === 'function'
        ? !window.Whiteboard.isEmpty()
        : false);

    if (hasInk && !sheetSubmitted) {
      e.stopImmediatePropagation();
      e.preventDefault();
      nextBtn.disabled = true;
      showActionPrompt('Submitting your work to History before loading next question...', 0);

      submitBtn.click();
      await waitForSubmissionComplete();

      // Never destroy the only copy on a failed submission: keep the sheet
      // (and its autosaved draft) so the student can retry.
      const errCardEl = document.getElementById('errorCard');
      if (errCardEl && !errCardEl.classList.contains('hidden')) {
        nextBtn.disabled = false;
        showActionPrompt('Submission failed — your work is still on the sheet.', 4500);
        return;
      }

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
  if (window.__wbSetQuestion) {
    window.__wbSetQuestion(item.reference_solution_latex || "", item.question_latex || "");
  }
  if (qBox) qBox.classList.remove("hidden");

  document.body.classList.remove("pane-open", "left-pane-open", "left-pane-expanded");
  if (window.Whiteboard && typeof window.Whiteboard.clear === "function") {
    window.Whiteboard.clear();
  }
  questionStartedAt = Date.now();
  if (window.__wbRetryQuestion) window.__wbRetryQuestion(item);
};


// Boot whiteboard from Dashboard URL params (?retry=<id> or ?topic=...&skill=...&auto=1)
(function () {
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
    const subEl = document.getElementById('subtopicSelect');
    if (subEl && window.MM_populateSubtopicSelect) {
      window.MM_populateSubtopicSelect(
        subEl,
        (document.getElementById('topicSelect') || {}).value || topic || 'differentiation',
        (document.getElementById('trackSelect') || {}).value || track || 'METHODS',
        skill || ''
      );
    }
    if (auto === '1' && document.getElementById('genQuestionBtn') && !window.__wbSessionAutoHandlesBoot) {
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


/* =========================================================================
   Multi-sheet workspace: Main (submitted) + numbered rough stages.
   - Select an area on a rough sheet, tap the "Copy to Main" tag on the
     selection; the ink lands on Main below a page-icon chip linking back
     to that rough stage (view-only, never submitted).
   - 3-layer draft recovery: live memory (lastCleared undo slot) ->
     localStorage keyed by question (400ms) -> server draft store
     (throttled sync + sendBeacon). Submission does NOT purge rough
     sheets: the workspace is archived intact (correct or incorrect),
     and only stops being active on Next Question / retry rotation.
   ========================================================================= */
(function () {
  "use strict";

  const STORE_KEY = "mathmentor.wbDrafts.v1";
  const TOMBSTONE_KEY = "mathmentor.wbDraftTombstone.v1";
  const SERVER_SYNC_MS = 10000;
  const LINK_ROW_H = 52;
  const BLOCK_GAP = 36;
  const BLOCK_MARGIN_X = 48;
  const PAGE_ICON_SVG =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/></svg>';

  let workspace = null;
  let saveTimer = null;
  let serverTimer = null;
  let pendingServerEnv = null;
  let lastServerSyncAt = 0;
  let lastEnvelope = null;
  let keepOnEmpty = false;
  let restoring = false;
  let userDrewSinceLoad = false;
  let lastErrorFlushAt = 0;
  let returnView = null;
  let pendingPrimary = null;
  let pendingDiscard = null;
  let selectMode = false;
  let selectionRect = null;
  let selDrag = null;

  const sheetEl = document.getElementById("sheet");
  const sheetScrollEl = document.getElementById("sheetScroll");
  const canvasEl = document.getElementById("boardCanvas");
  const tabMainBtn = document.getElementById("tabMainBtn");
  const stageTabsEl = document.getElementById("stageTabs");
  const newStageBtn = document.getElementById("newStageBtn");
  const selectToolBtn = document.getElementById("selectToolBtn");
  const trashStageBtn = document.getElementById("trashStageBtn");
  const backToMainBtn = document.getElementById("backToMainBtn");
  const sheetModeNote = document.getElementById("sheetModeNote");
  const banner = document.getElementById("resumeBanner");
  const bannerText = document.getElementById("resumeBannerText");
  const resumeBtn = document.getElementById("resumeDraftBtn");
  const discardBtn = document.getElementById("discardDraftBtn");

  const outlinesEl = document.createElement("div");
  outlinesEl.id = "stageCopyOutlines";
  outlinesEl.className = "stage-copy-outlines";
  const captureEl = document.createElement("div");
  captureEl.id = "roughSelectCapture";
  captureEl.className = "rough-select-capture";
  const linksEl = document.createElement("div");
  linksEl.id = "stageLinksLayer";
  linksEl.className = "stage-links-layer";
  const selectionEl = document.createElement("div");
  selectionEl.id = "roughSelection";
  selectionEl.className = "rough-selection";
  const tagBtn = document.createElement("button");
  tagBtn.type = "button";
  tagBtn.className = "rough-selection-tag";
  tagBtn.textContent = "Copy to Main →";
  const cancelSelBtn = document.createElement("button");
  cancelSelBtn.type = "button";
  cancelSelBtn.className = "rough-selection-cancel";
  cancelSelBtn.textContent = "✕";
  cancelSelBtn.setAttribute("aria-label", "Cancel selection");
  selectionEl.appendChild(tagBtn);
  selectionEl.appendChild(cancelSelBtn);
  if (sheetEl) {
    sheetEl.appendChild(outlinesEl);
    sheetEl.appendChild(captureEl);
    sheetEl.appendChild(linksEl);
    sheetEl.appendChild(selectionEl);
  }

  /* ---------------- small helpers ---------------- */
  function val(id) {
    const el = document.getElementById(id);
    return el ? el.value : "";
  }
  function domText(id) {
    const el = document.getElementById(id);
    return el ? (el.textContent || "").trim() : "";
  }
  function hashStr(s) {
    let h = 5381;
    for (let i = 0; i < s.length; i++) h = (((h << 5) + h) + s.charCodeAt(i)) >>> 0;
    return h.toString(36);
  }
  function clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }
  function toastAction(msg) {
    const t = document.getElementById("actionToast");
    if (!t) return;
    t.textContent = msg;
    t.classList.remove("hidden");
    setTimeout(function () { t.classList.add("hidden"); }, 2400);
  }
  function readStore() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORE_KEY) || "null");
      if (raw && raw.byKey) return raw;
    } catch (_) {}
    return { byKey: {}, latestKey: null };
  }
  function writeTombstone(t) {
    try { localStorage.setItem(TOMBSTONE_KEY, JSON.stringify(t)); } catch (_) {}
  }
  function readTombstone() {
    try { return JSON.parse(localStorage.getItem(TOMBSTONE_KEY) || "null"); } catch (_) { return null; }
  }
  function isTombstonedKey(key, savedAt) {
    const t = readTombstone();
    return !!(t && key === t.key && (savedAt || 0) <= t.at);
  }
  function hasWorkspaceWork(ws) {
    return !!(
      ws &&
      ((ws.main && ws.main.ops && ws.main.ops.length) ||
        (ws.stages || []).some(function (s) { return s.state && s.state.ops && s.state.ops.length; }) ||
        (ws.links || []).length)
    );
  }
  function activeStageObj() {
    if (!workspace || workspace.active.kind !== "stage") return null;
    return workspace.stages.find(function (s) { return s.id === workspace.active.stageId; }) || null;
  }
  function logicalFromClient(cx, cy) {
    const r = canvasEl.getBoundingClientRect();
    const size = window.Whiteboard.getLogicalSize();
    return {
      x: Math.min(Math.max((cx - r.left) * size.width / r.width, 0), size.width),
      y: Math.min(Math.max((cy - r.top) * size.height / r.height, 0), size.height),
    };
  }

  /* ---------------- context + question identity ---------------- */
  function currentContext() {
    const q =
      window.__currentQuestion ||
      (workspace && workspace.context && workspace.context.question) ||
      null;
    return {
      question: q,
      dom: q ? null : {
        text: domText("genQuestionText"),
        marks: domText("genMarksBadge"),
        exam: domText("genExamBadge"),
      },
      topic: val("topicSelect"),
      track: val("trackSelect"),
      examType: val("examTypeSelect"),
      mode: val("sessionModeSelect"),
      startedAt: questionStartedAt,
    };
  }
  function questionKeyOf(ctx) {
    const q = ctx && ctx.question;
    const qt = (q && q.question_text) || domText("genQuestionText") || "";
    const ql = (q && q.question_latex) || "";
    const topic = (ctx && ctx.topic) || val("topicSelect") || "";
    const track = (ctx && ctx.track) || val("trackSelect") || "";
    return "q" + hashStr(topic + "|" + track + "|" + qt + "|" + ql);
  }

  /* ---------------- workspace model ---------------- */
  function freshSheetState() {
    const size = window.Whiteboard ? window.Whiteboard.getLogicalSize() : { width: 900, height: 1100 };
    return {
      v: 1,
      logicalWidth: size.width || 900,
      logicalHeight: size.height || 1100,
      paperStyle: val("paperSelect") || "small-grid",
      ops: [],
    };
  }
  function freshWorkspace(key, ctx) {
    return {
      key: key,
      context: ctx || currentContext(),
      main: freshSheetState(),
      stages: [],
      links: [],
      active: { kind: "main", stageId: null },
      viewZoom: 1,
      submitted: false,
      nextStageNum: 1,
    };
  }
  function captureLiveToActiveSlot(force) {
    if (!workspace || !window.Whiteboard || !window.Whiteboard.serializeState) return;
    let st;
    try { st = window.Whiteboard.serializeState(); } catch (_) { return; }
    const stage = activeStageObj();
    const slot = workspace.active.kind === "main" ? workspace.main : stage && stage.state;
    const slotOps = slot && slot.ops ? slot.ops : [];
    // Protect archived work from blank-live overwrites (clear() paths during
    // Next Question / retry load happen before the new workspace rotates in).
    if (!force && (!st.ops || st.ops.length === 0) && slotOps.length > 0) return;
    if (workspace.active.kind === "main") workspace.main = st;
    else if (stage) stage.state = st;
    workspace.viewZoom = window.Whiteboard.getZoom();
  }
  function applyWorkspaceToCanvas() {
    if (!workspace || !window.Whiteboard) return;
    const stage = activeStageObj();
    const target = workspace.active.kind === "stage" && stage ? stage.state : workspace.main;
    restoring = true;
    try {
      window.Whiteboard.restoreState(target || freshSheetState());
      window.Whiteboard.setZoom(workspace.viewZoom || 1, false);
    } finally {
      restoring = false;
    }
    renderTabs();
    renderLinks();
    renderCopyOutlines(null);
    updateHeaderActions();
  }

  /* ---------------- persistence (layers 2 + 3) ---------------- */
  function persistLocal(env) {
    try {
      const store = readStore();
      store.byKey[env.workspaceKey] = env;
      store.latestKey = env.workspaceKey;
      const keys = Object.keys(store.byKey);
      if (keys.length > 25) {
        keys.sort(function (a, b) { return (store.byKey[a].savedAt || 0) - (store.byKey[b].savedAt || 0); });
        keys.slice(0, keys.length - 25).forEach(function (k) {
          if (k !== env.workspaceKey) delete store.byKey[k];
        });
      }
      localStorage.setItem(STORE_KEY, JSON.stringify(store));
      lastEnvelope = env;
    } catch (err) {
      console.warn("wb autosave (local) failed", err);
    }
  }
  function deleteDraftKey(key, server) {
    try {
      const store = readStore();
      delete store.byKey[key];
      if (store.latestKey === key) store.latestKey = null;
      localStorage.setItem(STORE_KEY, JSON.stringify(store));
    } catch (_) {}
    writeTombstone({ key: key, at: Date.now() });
    if (lastEnvelope && lastEnvelope.workspaceKey === key) lastEnvelope = null;
    if (server) {
      try {
        fetch("/drafts/" + encodeURIComponent(key), { method: "DELETE", keepalive: true }).catch(function () {});
      } catch (_) {}
    }
  }
  function sendServer(env) {
    lastServerSyncAt = Date.now();
    pendingServerEnv = null;
    try {
      fetch("/drafts/" + encodeURIComponent(env.workspaceKey), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(env),
        keepalive: true,
      }).catch(function () {});
    } catch (_) {}
  }
  function scheduleServerSync(env) {
    pendingServerEnv = env;
    const wait = SERVER_SYNC_MS - (Date.now() - lastServerSyncAt);
    if (wait <= 0) { sendServer(env); return; }
    if (serverTimer) clearTimeout(serverTimer);
    serverTimer = setTimeout(function () {
      if (pendingServerEnv) sendServer(pendingServerEnv);
    }, wait);
  }
  function flushServerSync() {
    if (pendingServerEnv) sendServer(pendingServerEnv);
  }
  function persistSoon() {
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(persistNow, 400);
  }
  function persistNow() {
    if (restoring || !workspace) return;
    captureLiveToActiveSlot(false);
    if (window.Whiteboard) workspace.viewZoom = window.Whiteboard.getZoom();
    if (!hasWorkspaceWork(workspace)) {
      if (!keepOnEmpty) deleteDraftKey(workspace.key, true);
      return;
    }
    keepOnEmpty = false;
    const env = {
      v: 2,
      workspaceKey: workspace.key,
      draftId: workspace.key,
      savedAt: Date.now(),
      context: workspace.context,
      workspace: clone(workspace),
    };
    lastEnvelope = env;
    persistLocal(env);
    scheduleServerSync(env);
  }
  function flushBeacon() {
    if (restoring || !workspace || !window.Whiteboard) return;
    try { captureLiveToActiveSlot(false); } catch (_) { return; }
    if (!hasWorkspaceWork(workspace)) return;
    const env = {
      v: 2,
      workspaceKey: workspace.key,
      draftId: workspace.key,
      savedAt: Date.now(),
      context: workspace.context,
      workspace: clone(workspace),
    };
    persistLocal(env);
    try {
      const blob = new Blob([JSON.stringify(env)], { type: "application/json" });
      if (navigator.sendBeacon) {
        navigator.sendBeacon("/drafts/" + encodeURIComponent(env.workspaceKey), blob);
      }
    } catch (_) {}
  }
  function flushOnError() {
    const now = Date.now();
    if (now - lastErrorFlushAt < 2000) return;
    lastErrorFlushAt = now;
    persistNow();
  }
  window.addEventListener("pagehide", function () { persistNow(); flushBeacon(); });
  window.addEventListener("beforeunload", persistNow);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "hidden") { persistNow(); flushBeacon(); }
  });
  window.addEventListener("error", flushOnError);
  window.addEventListener("unhandledrejection", flushOnError);

  /* ---------------- banner (restore / undo offers) ---------------- */
  function showBanner(text, primaryLabel, discardLabel, onPrimary, onDiscard) {
    if (!banner || !bannerText || !resumeBtn || !discardBtn) return;
    bannerText.textContent = text;
    resumeBtn.textContent = primaryLabel;
    discardBtn.textContent = discardLabel;
    pendingPrimary = onPrimary;
    pendingDiscard = onDiscard;
    banner.classList.remove("hidden");
  }
  function hideBanner() {
    if (banner) banner.classList.add("hidden");
    pendingPrimary = null;
    pendingDiscard = null;
  }
  if (resumeBtn) resumeBtn.addEventListener("click", function () {
    const f = pendingPrimary; hideBanner(); if (f) { try { f(); } catch (_) {} }
  });
  if (discardBtn) discardBtn.addEventListener("click", function () {
    const f = pendingDiscard; hideBanner(); if (f) { try { f(); } catch (_) {} }
  });

  window.__wbOfferUndoReset = function () {
    keepOnEmpty = true;
    showBanner(
      "Sheet cleared — your work is autosaved and can be restored.",
      "Undo reset", "Keep cleared",
      function () {
        keepOnEmpty = false;
        if (window.Whiteboard && window.Whiteboard.undoClear) window.Whiteboard.undoClear();
      },
      function () {
        keepOnEmpty = false;
        captureLiveToActiveSlot(true);
        persistNow();
      }
    );
  };

  /* ---------------- question context rendering ---------------- */
  function setSelect(id, v) {
    const el = document.getElementById(id);
    if (el && v) { try { el.value = v; } catch (_) {} }
  }
  function renderQuestion(q) {
    if (!q) return;
    window.__currentQuestion = q;
    const examEl = document.getElementById("genExamBadge");
    if (examEl) examEl.textContent = q.exam_type || "—";
    const marksEl = document.getElementById("genMarksBadge");
    if (marksEl) marksEl.textContent = (q.marks || 3) + ((q.marks || 3) === 1 ? " mark" : " marks");
    const textEl = document.getElementById("genQuestionText");
    if (textEl && window.renderMixedText) window.renderMixedText(textEl, q.question_text || "");
    const mathEl = document.getElementById("genQuestionMath");
    if (mathEl) {
      const normText = window.cleanLatex ? window.cleanLatex(q.question_text || "").replace(/\s+/g, "") : "";
      const normExpr = window.cleanLatex ? window.cleanLatex(q.question_latex || "").replace(/\s+/g, "") : "";
      if (normExpr && normText.includes(normExpr)) {
        mathEl.innerHTML = "";
        mathEl.classList.add("hidden");
      } else if (q.question_latex && window.renderDualMath) {
        mathEl.classList.remove("hidden");
        window.renderDualMath(mathEl, q.question_latex);
      } else {
        mathEl.innerHTML = "";
        mathEl.classList.add("hidden");
      }
    }
    const qBox = document.getElementById("generatedQuestionBox");
    if (qBox) qBox.classList.remove("hidden");
    const cur = document.getElementById("curriculum");
    if (cur) cur.value = "VCE";
    if (window.__wbSetQuestion) {
      window.__wbSetQuestion(q.exact_answer_latex || "", q.question_latex || "");
    }
  }
  function applyContext(ctx) {
    if (!ctx) return;
    setSelect("topicSelect", ctx.topic);
    setSelect("trackSelect", ctx.track);
    setSelect("examTypeSelect", ctx.examType);
    setSelect("sessionModeSelect", ctx.mode);
    if (ctx.question) {
      renderQuestion(ctx.question);
    } else if (ctx.dom && ctx.dom.text) {
      const qBox = document.getElementById("generatedQuestionBox");
      if (qBox) qBox.classList.remove("hidden");
      const t = document.getElementById("genQuestionText");
      if (t) {
        if (window.renderMixedText) window.renderMixedText(t, ctx.dom.text);
        else t.textContent = ctx.dom.text;
      }
      const m = document.getElementById("genMarksBadge");
      if (m && ctx.dom.marks) m.textContent = ctx.dom.marks;
      const e = document.getElementById("genExamBadge");
      if (e && ctx.dom.exam) e.textContent = ctx.dom.exam;
    }
    if (ctx.startedAt) {
      try { questionStartedAt = ctx.startedAt; } catch (_) {}
    }
  }
  function snippet(ctx) {
    const q = ctx && ctx.question;
    let s = (q && q.question_text) || (ctx && ctx.dom && ctx.dom.text) || (ctx && ctx.topic) || "your last question";
    s = String(s).replace(/\s+/g, " ").trim();
    if (s.length > 90) s = s.slice(0, 90) + "…";
    return s;
  }

  /* ---------------- sheet tabs / switching ---------------- */
  function updateHeaderActions() {
    if (!workspace) return;
    const stage = activeStageObj();
    const isStage = !!stage;
    if (sheetModeNote) {
      const exam = document.body.classList.contains("mm-session-exam");
      sheetModeNote.textContent = isStage
        ? "Rough " + stage.num + (exam ? "" : " · not submitted")
        : "Main sheet" + (exam ? "" : " · submitted");
    }
    if (selectToolBtn) selectToolBtn.classList.toggle("hidden", !isStage);
    if (trashStageBtn) trashStageBtn.classList.toggle("hidden", !isStage);
    if (backToMainBtn) backToMainBtn.classList.toggle("hidden", !(isStage && returnView));
    if (selectToolBtn) selectToolBtn.classList.toggle("active", selectMode);
  }
  function renderTabs() {
    if (!workspace) return;
    if (tabMainBtn) tabMainBtn.classList.toggle("active", workspace.active.kind === "main");
    if (stageTabsEl) {
      stageTabsEl.innerHTML = "";
      workspace.stages.forEach(function (st) {
        const b = document.createElement("button");
        b.type = "button";
        b.className =
          "sheet-tab" +
          (workspace.active.kind === "stage" && workspace.active.stageId === st.id ? " active" : "");
        b.textContent = "Rough " + st.num;
        b.setAttribute("role", "tab");
        b.addEventListener("click", function () { switchSheet("stage", st.id, {}); });
        stageTabsEl.appendChild(b);
      });
    }
    updateHeaderActions();
  }
  function scrollToLogicalY(y) {
    if (!sheetScrollEl || !canvasEl || !window.Whiteboard) return;
    const cr = canvasEl.getBoundingClientRect();
    const sr = sheetScrollEl.getBoundingClientRect();
    const size = window.Whiteboard.getLogicalSize();
    const contentY = (cr.top - sr.top) + sheetScrollEl.scrollTop;
    sheetScrollEl.scrollTop = Math.max(0, contentY + (y * cr.height) / size.height - 90);
  }
  function switchSheet(kind, stageId, opts) {
    if (!workspace || !window.Whiteboard) return;
    opts = opts || {};
    captureLiveToActiveSlot(false);
    if (kind === "stage" && !workspace.stages.find(function (s) { return s.id === stageId; })) return;
    workspace.active = { kind: kind, stageId: kind === "stage" ? stageId : null };
    setSelectMode(false);
    clearSelection();
    const stage = activeStageObj();
    const target = kind === "stage" && stage ? stage.state : workspace.main;
    restoring = true;
    try {
      window.Whiteboard.restoreState(target || freshSheetState());
      window.Whiteboard.setZoom(workspace.viewZoom || 1, false);
    } finally {
      restoring = false;
    }
    renderTabs();
    renderLinks();
    renderCopyOutlines(opts.highlightLinkId || null);
    updateHeaderActions();
    if (opts.restoreView && sheetScrollEl) {
      sheetScrollEl.scrollLeft = opts.restoreView.scrollLeft;
      sheetScrollEl.scrollTop = opts.restoreView.scrollTop;
    }
    if (typeof opts.scrollToLogicalY === "number") scrollToLogicalY(opts.scrollToLogicalY);
    persistSoon();
  }

  /* ---------------- stage link chips (view-only) ---------------- */
  function linkTop(link) {
    return link.y - LINK_ROW_H / 2;
  }
  function renderLinks() {
    linksEl.innerHTML = "";
    if (!workspace || workspace.active.kind !== "main") return;
    const size = window.Whiteboard.getLogicalSize();
    workspace.links.forEach(function (link) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "stage-link-chip";
      b.style.left = (link.x / size.width) * 100 + "%";
      b.style.top = (link.y / size.height) * 100 + "%";
      b.innerHTML = PAGE_ICON_SVG + '<span class="chip-num">' + link.stageNum + "</span>";
      b.title = "Rough sheet " + link.stageNum + " — tap to view";
      b.setAttribute("aria-label", "View rough sheet " + link.stageNum);
      b.addEventListener("click", function () { jumpToStage(link); });
      linksEl.appendChild(b);
    });
  }
  function renderCopyOutlines(highlightLinkId) {
    outlinesEl.innerHTML = "";
    if (!workspace) return;
    const stage = activeStageObj();
    if (!stage) return;
    const size = window.Whiteboard.getLogicalSize();
    (stage.copiedRects || []).forEach(function (r) {
      const d = document.createElement("div");
      d.className = "copy-outline" + (highlightLinkId && r.linkId === highlightLinkId ? " emphasis" : "");
      d.style.left = (r.x / size.width) * 100 + "%";
      d.style.top = (r.y / size.height) * 100 + "%";
      d.style.width = (r.w / size.width) * 100 + "%";
      d.style.height = (r.h / size.height) * 100 + "%";
      outlinesEl.appendChild(d);
    });
  }
  function jumpToStage(link) {
    if (!workspace) return;
    returnView = {
      scrollLeft: sheetScrollEl ? sheetScrollEl.scrollLeft : 0,
      scrollTop: sheetScrollEl ? sheetScrollEl.scrollTop : 0,
    };
    switchSheet("stage", link.stageId, { highlightLinkId: link.id });
  }
  function backToMain() {
    const rv = returnView;
    returnView = null;
    switchSheet("main", null, { restoreView: rv });
  }

  /* ---------------- stages: add / trash ---------------- */
  function addStage() {
    if (!workspace) return;
    captureLiveToActiveSlot(false);
    const num = workspace.nextStageNum || 1;
    workspace.nextStageNum = num + 1;
    const stage = {
      id: "stage" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
      num: num,
      state: freshSheetState(),
      copiedRects: [],
    };
    workspace.stages.push(stage);
    switchSheet("stage", stage.id, {});
    persistNow();
    toastAction("Rough " + num + " created — not submitted.");
  }
  function trashActiveStage() {
    if (!workspace) return;
    const stage = activeStageObj();
    if (!stage) return;
    if (!confirm("Trash Rough " + stage.num + "? Work already copied to Main stays.")) return;
    captureLiveToActiveSlot(true);
    const idx = workspace.stages.findIndex(function (s) { return s.id === stage.id; });
    const removed = workspace.stages.splice(idx, 1)[0];
    const removedLinks = workspace.links.filter(function (l) { return l.stageId === stage.id; });
    workspace.links = workspace.links.filter(function (l) { return l.stageId !== stage.id; });
    switchSheet("main", null, {});
    showBanner(
      "Rough " + removed.num + " trashed. Copied work on Main is untouched.",
      "Undo trash", "Keep trashed",
      function () {
        workspace.stages.splice(Math.min(idx, workspace.stages.length), 0, removed);
        removedLinks.forEach(function (l) { workspace.links.push(l); });
        renderTabs();
        renderLinks();
        persistNow();
      },
      function () { persistNow(); }
    );
    persistNow();
  }

  /* ---------------- rough selection + copy to main ---------------- */
  function setSelectMode(on) {
    selectMode = !!on;
    captureEl.classList.toggle(
      "active",
      selectMode && !!workspace && workspace.active.kind === "stage"
    );
    if (!selectMode) clearSelection();
    updateHeaderActions();
  }
  function clearSelection() {
    selectionRect = null;
    selDrag = null;
    selectionEl.classList.remove("active");
  }
  function layoutSelection() {
    if (!selectionRect) {
      selectionEl.classList.remove("active");
      return;
    }
    const size = window.Whiteboard.getLogicalSize();
    selectionEl.classList.add("active");
    selectionEl.classList.toggle("tag-below", selectionRect.y < 76);
    selectionEl.style.left = (selectionRect.x / size.width) * 100 + "%";
    selectionEl.style.top = (selectionRect.y / size.height) * 100 + "%";
    selectionEl.style.width = (selectionRect.w / size.width) * 100 + "%";
    selectionEl.style.height = (selectionRect.h / size.height) * 100 + "%";
  }
  captureEl.addEventListener("pointerdown", function (e) {
    if (!selectMode || !workspace || workspace.active.kind !== "stage") return;
    if (!e.isPrimary) { selDrag = null; return; }
    e.preventDefault();
    e.stopPropagation();
    const p = logicalFromClient(e.clientX, e.clientY);
    selDrag = { pointerId: e.pointerId, startX: p.x, startY: p.y };
    selectionRect = { x: p.x, y: p.y, w: 0, h: 0 };
    try { captureEl.setPointerCapture(e.pointerId); } catch (_) {}
    layoutSelection();
  }, { passive: false });
  window.addEventListener("pointermove", function (e) {
    if (!selDrag || e.pointerId !== selDrag.pointerId || !selectionRect) return;
    e.preventDefault();
    const p = logicalFromClient(e.clientX, e.clientY);
    selectionRect = {
      x: Math.min(selDrag.startX, p.x),
      y: Math.min(selDrag.startY, p.y),
      w: Math.abs(p.x - selDrag.startX),
      h: Math.abs(p.y - selDrag.startY),
    };
    layoutSelection();
  }, { passive: false });
  function endSelDrag(e) {
    if (!selDrag || e.pointerId !== selDrag.pointerId) return;
    selDrag = null;
    if (selectionRect && (selectionRect.w < 24 || selectionRect.h < 24)) clearSelection();
    else layoutSelection();
  }
  window.addEventListener("pointerup", endSelDrag);
  window.addEventListener("pointercancel", endSelDrag);
  cancelSelBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    clearSelection();
  });

  function transformOps(opList, fnPoint, scale) {
    return (opList || []).map(function (op) {
      if (op.type === "group") return { type: "group", ops: transformOps(op.ops, fnPoint, scale) };
      if (op.type === "text") {
        const pt = fnPoint({ x: op.x, y: op.y });
        return { ...op, x: pt.x, y: pt.y, fontSize: Math.max(8, Math.round((op.fontSize || 22) * scale)) };
      }
      return {
        ...op,
        size: Math.max(1, (op.size || 4) * scale),
        points: (op.points || []).map(fnPoint),
      };
    });
  }

  function performCopy() {
    if (!workspace || !window.Whiteboard) return;
    const stage = activeStageObj();
    if (!stage || !selectionRect) return;
    captureLiveToActiveSlot(true);
    const rawCopied = window.Whiteboard.copyOpsInRect(stage.state.ops || [], selectionRect);
    if (!rawCopied.length) {
      toastAction("Nothing inside the selection to copy yet.");
      clearSelection();
      return;
    }
    const bounds = window.Whiteboard.opsBounds(rawCopied);
    if (!bounds) { clearSelection(); return; }

    const mainState = workspace.main || freshSheetState();
    const mainLogicalW = mainState.logicalWidth || 900;
    const mainBounds = window.Whiteboard.opsBounds(mainState.ops || []);
    let cursorY = 48;
    if (mainBounds) cursorY = Math.max(cursorY, mainBounds.maxY + BLOCK_GAP);
    (workspace.links || []).forEach(function (l) {
      cursorY = Math.max(cursorY, linkTop(l) + (l.copyH || 0) + BLOCK_GAP);
    });

    const contentW = Math.max(1, bounds.maxX - bounds.minX);
    const contentH = Math.max(1, bounds.maxY - bounds.minY);
    const scale = Math.min(1, (mainLogicalW - BLOCK_MARGIN_X * 2) / contentW);
    const inkTop = cursorY + LINK_ROW_H + 14;
    const transformed = transformOps(
      rawCopied,
      function (pt) {
        return {
          x: BLOCK_MARGIN_X + (pt.x - bounds.minX) * scale,
          y: inkTop + (pt.y - bounds.minY) * scale,
        };
      },
      scale
    );
    const blockH = LINK_ROW_H + 14 + contentH * scale;
    const link = {
      id: "link" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
      stageId: stage.id,
      stageNum: stage.num,
      x: BLOCK_MARGIN_X,
      y: cursorY + LINK_ROW_H / 2,
      copyH: blockH,
    };
    workspace.links.push(link);
    stage.copiedRects = stage.copiedRects || [];
    stage.copiedRects.push({
      x: selectionRect.x, y: selectionRect.y, w: selectionRect.w, h: selectionRect.h,
      linkId: link.id,
    });

    clearSelection();
    setSelectMode(false);
    switchSheet("main", null, {});
    window.Whiteboard.appendCopyGroup(transformed, linkTop(link) + blockH + 80);
    renderLinks();
    scrollToLogicalY(Math.max(0, linkTop(link) - 20));
    toastAction("Copied to Main sheet.");
    persistSoon();
  }
  tagBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    performCopy();
  });

  /* ---------------- workspace lifecycle ---------------- */
  function startWorkspaceForQuestion(qLike, mode) {
    const ctx = currentContext();
    ctx.question = qLike;
    const key = questionKeyOf(ctx);
    if (workspace && workspace.key === key) {
      workspace.context = ctx;
      workspace.submitted = false;
      persistSoon();
      return;
    }
    if (workspace) {
      captureLiveToActiveSlot(false);
      persistNow();
      flushServerSync();
    }
    let adopted = null;
    try {
      const store = readStore();
      const env = store.byKey[key];
      if (env && env.v === 2 && env.workspace) adopted = clone(env.workspace);
      else if (env && env.v === 1 && env.state) {
        adopted = freshWorkspace(key, ctx);
        adopted.main = env.state;
      }
    } catch (_) {}
    workspace = adopted || freshWorkspace(key, ctx);
    workspace.key = key;
    workspace.context = ctx;
    if (!Array.isArray(workspace.stages)) workspace.stages = [];
    if (!Array.isArray(workspace.links)) workspace.links = [];
    if (!workspace.main) workspace.main = freshSheetState();
    workspace.nextStageNum =
      workspace.nextStageNum ||
      workspace.stages.reduce(function (m, s) { return Math.max(m, s.num || 0); }, 0) + 1;
    if (mode === "retry" || workspace.submitted) {
      // Fresh attempt on this question: rough stages are retained for
      // reference, previously copied blocks/links belonged to the old attempt.
      workspace.main = freshSheetState();
      workspace.links = [];
    }
    workspace.submitted = false;
    workspace.active = { kind: "main", stageId: null };
    returnView = null;
    setSelectMode(false);
    clearSelection();
    applyWorkspaceToCanvas();
    persistSoon();
  }

  window.__wbNewQuestion = function (qData) {
    startWorkspaceForQuestion(qData, "generated");
  };
  window.__wbRetryQuestion = function (item) {
    startWorkspaceForQuestion(
      {
        question_text: item.question_text || "",
        question_latex: item.question_latex || "",
        exact_answer_latex: item.reference_solution_latex || "",
        exam_type: item.exam_type || "",
        marks: item.marks || 3,
        topic: item.topic || "",
      },
      "retry"
    );
  };
  window.__wbMarkSubmitted = function () {
    if (!workspace) return;
    workspace.submitted = true;
    captureLiveToActiveSlot(false);
    persistNow();
  };
  window.__wbReattemptWorkspace = function () {
    if (!workspace) return;
    workspace.submitted = false;
    workspace.main = freshSheetState();
    workspace.links = [];
    workspace.active = { kind: "main", stageId: null };
    applyWorkspaceToCanvas();
    persistSoon();
  };
  window.__wbClearDraft = window.__wbMarkSubmitted;
  window.__wbEnsureMainActive = function () {
    if (workspace && workspace.active.kind !== "main") switchSheet("main", null, {});
  };
  window.__wbHasMainInk = function () {
    if (!workspace) return false;
    const hasSubmission = function (opList) {
      if (window.Whiteboard && typeof window.Whiteboard.opsHaveSubmissionInk === "function") {
        return window.Whiteboard.opsHaveSubmissionInk(opList);
      }
      return !!(opList && opList.length);
    };
    if (workspace.active.kind === "main") {
      return !!(window.Whiteboard &&
        (typeof window.Whiteboard.hasSubmissionInk === "function"
          ? window.Whiteboard.hasSubmissionInk()
          : window.Whiteboard.serializeState().ops.length));
    }
    return hasSubmission(workspace.main && workspace.main.ops || []);
  };

  // Flush the live canvas into the active workspace and persist all layers.
  window.__wbFlushWorkspace = function () {
    if (!workspace) return;
    captureLiveToActiveSlot(false);
    persistNow();
    flushServerSync();
  };

  // Capture a question's Main sheet (not rough stages) as a JPEG blob without
  // disturbing the live workspace or the post-question's rough sheets.
  window.__wbCaptureQuestionMain = async function (qLike, quality) {
    if (!workspace || !window.Whiteboard) return null;
    captureLiveToActiveSlot(false);
    persistNow();

    const ctx = qLike ? Object.assign({}, currentContext(), { question: qLike }) : currentContext();
    const key = questionKeyOf(ctx);
    let targetState = null;
    if (workspace.key === key) {
      targetState = workspace.main;
    } else {
      try {
        const store = readStore();
        const env = store.byKey[key];
        const ws = env ? envelopeToWorkspace(env) : null;
        if (ws && ws.main) targetState = ws.main;
      } catch (_) {}
    }
    if (!targetState || !Array.isArray(targetState.ops) || targetState.ops.length === 0) {
      return null;
    }

    let blob = null;
    restoring = true;
    try {
      window.Whiteboard.restoreState(targetState);
      window.Whiteboard.setZoom(1, false);
      blob = await window.Whiteboard.getCroppedJpeg(typeof quality === "number" ? quality : 0.8);
    } catch (_) {
      blob = null;
    } finally {
      restoring = false;
      if (workspace) applyWorkspaceToCanvas();
    }
    return blob;
  };

  /* ---------------- recovery ---------------- */
  function envelopeToWorkspace(env) {
    if (env && env.v === 2 && env.workspace) {
      const ws = clone(env.workspace);
      ws.key = env.workspaceKey || env.workspace.key;
      return ws;
    }
    if (env && env.v === 1 && env.state) {
      const ws = freshWorkspace(env.questionKey || questionKeyOf(env.context || {}), env.context || null);
      ws.main = env.state;
      return ws;
    }
    return null;
  }
  function validRecoveryEnv(env) {
    const ws = env ? envelopeToWorkspace(env) : null;
    return !!(ws && hasWorkspaceWork(ws));
  }
  function restoreFromEnvelope(env) {
    const ws = envelopeToWorkspace(env);
    if (!ws) return false;
    workspace = ws;
    workspace.context = env.context || workspace.context || currentContext();
    if (!workspace.main) workspace.main = freshSheetState();
    if (!Array.isArray(workspace.stages)) workspace.stages = [];
    if (!Array.isArray(workspace.links)) workspace.links = [];
    if (workspace.active.kind === "stage" && !activeStageObj()) {
      workspace.active = { kind: "main", stageId: null };
    }
    applyContext(workspace.context);
    applyWorkspaceToCanvas();
    persistLocal(env);
    return true;
  }
  function discardRestored(env) {
    const key = env.workspaceKey || env.questionKey;
    keepOnEmpty = false;
    deleteDraftKey(key, true);
    workspace = freshWorkspace(key, env.context || currentContext());
    returnView = null;
    setSelectMode(false);
    clearSelection();
    restoring = true;
    try {
      if (window.Whiteboard) {
        window.Whiteboard.restoreState(workspace.main);
        window.Whiteboard.setZoom(1, false);
      }
    } finally {
      restoring = false;
    }
    renderTabs();
    renderLinks();
    renderCopyOutlines(null);
    updateHeaderActions();
  }
  function offerRestored(env) {
    const when = env.savedAt ? new Date(env.savedAt).toLocaleString() : "recently";
    showBanner(
      "Autosaved work restored from " + when + " for \u201C" + snippet(env.context) + "\u201D. Keep it, or discard and start fresh.",
      "Keep restored work", "Discard & start fresh",
      function () {},
      function () { discardRestored(env); }
    );
  }
  function recoverLocal() {
    const params = new URLSearchParams(window.location.search);
    if (
      params.get("retry") ||
      params.get("auto") === "1" ||
      params.get("test") === "1"
    ) return null;
    let env = null;
    try {
      const store = readStore();
      env = store.latestKey ? store.byKey[store.latestKey] : null;
    } catch (_) { return null; }
    if (!validRecoveryEnv(env)) return null;
    const key = env.workspaceKey || env.questionKey;
    if (isTombstonedKey(key, env.savedAt)) return null;
    if (!restoreFromEnvelope(env)) return null;
    offerRestored(env);
    return env;
  }
  async function recoverFromServer(localEnv) {
    const params = new URLSearchParams(window.location.search);
    if (
      params.get("retry") ||
      params.get("auto") === "1" ||
      params.get("test") === "1"
    ) {
      return;
    }
    try {
      const r = await fetch("/drafts/latest");
      if (!r.ok) return;
      const env = await r.json();
      if (!validRecoveryEnv(env)) return;
      const key = env.workspaceKey || env.questionKey;
      if (isTombstonedKey(key, env.savedAt)) return;
      if (userDrewSinceLoad) return;
      if (localEnv && key === (localEnv.workspaceKey || localEnv.questionKey) &&
          (env.savedAt || 0) <= (localEnv.savedAt || 0)) return;
      if (restoreFromEnvelope(env)) offerRestored(env);
    } catch (_) {}
  }

  /* ---------------- wiring + init ---------------- */
  if (tabMainBtn) tabMainBtn.addEventListener("click", function () {
    if (returnView) backToMain();
    else switchSheet("main", null, {});
  });
  if (newStageBtn) newStageBtn.addEventListener("click", addStage);
  if (selectToolBtn) selectToolBtn.addEventListener("click", function () {
    setSelectMode(!selectMode);
  });
  if (trashStageBtn) trashStageBtn.addEventListener("click", trashActiveStage);
  if (backToMainBtn) backToMainBtn.addEventListener("click", backToMain);
  ["drawBtn", "eraseBtn"].forEach(function (id) {
    const el = document.getElementById(id);
    if (el) el.addEventListener("click", function () { setSelectMode(false); });
  });

  function init() {
    const wb = window.Whiteboard;
    if (wb && wb.onChange) {
      wb.onChange(function () {
        if (restoring || !workspace) return;
        userDrewSinceLoad = true;
        persistSoon();
      });
    }
    if (workspace) {
      renderTabs();
      renderLinks();
      renderCopyOutlines(null);
      updateHeaderActions();
      return;
    }
    const localEnv = recoverLocal();
    if (!workspace) {
      workspace = freshWorkspace(questionKeyOf(currentContext()), currentContext());
      renderTabs();
      renderLinks();
      renderCopyOutlines(null);
      updateHeaderActions();
    }
    recoverFromServer(localEnv);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
