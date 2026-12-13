window.MathUI = (function () {
  function cleanLatex(rawLatex) {
    let cleaned = String(rawLatex || "").trim();
    cleaned = cleaned.split("\\\\(").join("").split("\\\\)").join("");
    cleaned = cleaned.split("\\\\[").join("").split("\\\\]").join("");
    cleaned = cleaned.split("\\(").join("").split("\\)").join("");
    cleaned = cleaned.split("\\[").join("").split("\\]").join("");
    while (cleaned.startsWith("$")) cleaned = cleaned.slice(1);
    while (cleaned.endsWith("$")) cleaned = cleaned.slice(0, -1);
    cleaned = cleaned
      .replace(/\t/g, "\\t")
      .replace(/\f/g, "\\f")
      .replace(/\r/g, "\\r");
    return cleaned.trim();
  }

  function renderDualMath(container, rawLatex) {
    if (!container) return;
    container.innerHTML = "";
    const cleaned = cleanLatex(rawLatex);
    if (!cleaned) return;

    const mathView = document.createElement("div");
    mathView.className = "math-view";

    if (window.katex) {
      katex.render(cleaned, mathView, {
        throwOnError: false,
        strict: false,
        displayMode: true,
      });
    } else {
      mathView.textContent = cleaned;
    }

    container.appendChild(mathView);
  }

  function renderMixedText(container, text) {
    if (!container) return;
    container.innerHTML = "";
    let raw = String(text || "").trim();

    raw = raw.split("\\\\(").join("\\(").split("\\\\)").join("\\)");
    raw = raw.split("\\\\[").join("\\(").split("\\\\]").join("\\)");
    raw = raw.split("\\[").join("\\(").split("\\]").join("\\)");

    const appendInline = function (latexStr) {
      const cleaned = cleanLatex(latexStr);
      if (!cleaned) return;
      const span = document.createElement("span");
      if (window.katex) {
        katex.render(cleaned, span, {
          throwOnError: false,
          strict: false,
          displayMode: false,
        });
      } else {
        span.textContent = cleaned;
      }
      container.appendChild(span);
    };

    const appendProse = function (proseStr) {
      if (!proseStr) return;
      const withBreaks = proseStr
        .replace(/\s+(?=\([a-z]\)\s)/g, "\n")
        .replace(/\.\s+(?=[A-Z])/g, ".\n");

      withBreaks.split("\n").forEach(function (segment, idx) {
        if (idx > 0) {
          container.appendChild(document.createElement("br"));
          container.appendChild(document.createElement("br"));
        }
        if (segment) {
          container.appendChild(document.createTextNode(segment));
        }
      });
    };

    let cursor = 0;
    while (cursor < raw.length) {
      const sp = raw.indexOf("\\(", cursor);
      const sd = raw.indexOf("$", cursor);
      let start = -1;
      let openD = "";
      let closeD = "";

      if (sp !== -1 && (sd === -1 || sp < sd)) {
        start = sp;
        openD = "\\(";
        closeD = "\\)";
      } else if (sd !== -1) {
        const dbl = raw[sd + 1] === "$";
        start = sd;
        openD = dbl ? "$$" : "$";
        closeD = openD;
      }

      if (start === -1) {
        appendProse(raw.slice(cursor));
        break;
      }

      appendProse(raw.slice(cursor, start));
      const end = raw.indexOf(closeD, start + openD.length);
      if (end === -1) {
        appendInline(raw.slice(start + openD.length));
        break;
      }

      appendInline(raw.slice(start + openD.length, end));
      cursor = end + closeD.length;
    }
  }

  return {
    cleanLatex: cleanLatex,
    renderMixedText: renderMixedText,
    renderDualMath: renderDualMath,
  };
})();

window.cleanLatex = window.MathUI.cleanLatex;
window.renderMixedText = window.MathUI.renderMixedText;
window.renderDualMath = window.MathUI.renderDualMath;
