document.addEventListener("DOMContentLoaded", function () {
  if (document.getElementById("rightPane")) return;

  function isSafeResultsHost(el) {
    if (!el || el === document.body || el === document.documentElement) return false;
    // Never move any wrapper that holds the topbar, question generator, or canvas
    if (
      el.querySelector("#genQuestionBtn") ||
      el.querySelector("#boardCanvas") ||
      el.querySelector(".topbar")
    ) {
      return false;
    }
    return true;
  }

  let resultsHost =
    document.getElementById("results") ||
    document.getElementById("resultsPanel") ||
    document.getElementById("resultsOverlay");

  if (!isSafeResultsHost(resultsHost)) {
    resultsHost = null;
    const heading = Array.from(
      document.querySelectorAll("h1, h2, h3, h4, strong, span, div")
    ).find(function (el) {
      return (
        el.children.length === 0 &&
        /^Your Results$/i.test((el.textContent || "").trim())
      );
    });
    let curr = heading ? heading.parentElement : null;
    while (curr && curr !== document.body) {
      if (isSafeResultsHost(curr) && curr.parentElement === document.body) {
        resultsHost = curr;
        break;
      }
      curr = curr.parentElement;
    }
  }

  if (!isSafeResultsHost(resultsHost)) {
    console.warn("right-pane.js: skipped reparenting to protect page controls");
    return;
  }

  const rightPane = document.createElement("aside");
  rightPane.id = "rightPane";
  rightPane.className = "right-pane";

  const paneTab = document.createElement("button");
  paneTab.type = "button";
  paneTab.className = "pane-tab";
  paneTab.title = "Toggle analysis pane";
  paneTab.textContent = "«";

  const paneBody = document.createElement("div");
  paneBody.className = "pane-body";

  resultsHost.classList.remove("hidden");
  resultsHost.style.position = "static";
  resultsHost.style.inset = "auto";
  resultsHost.style.width = "100%";
  resultsHost.style.maxWidth = "none";
  resultsHost.style.height = "auto";
  resultsHost.style.transform = "none";
  paneBody.appendChild(resultsHost);

  rightPane.appendChild(paneTab);
  rightPane.appendChild(paneBody);
  document.body.appendChild(rightPane);

  function setPaneOpen(open) {
    document.body.classList.toggle("pane-open", open);
    paneTab.textContent = open ? "»" : "«";
  }

  paneTab.addEventListener("click", function () {
    setPaneOpen(!document.body.classList.contains("pane-open"));
  });

  const submitBtn =
    document.getElementById("submitBtn") ||
    Array.from(document.querySelectorAll("button")).find(function (b) {
      return (
        b.id !== "genQuestionBtn" &&
        /^(check|submit)/i.test((b.textContent || "").trim())
      );
    });
  if (submitBtn) {
    submitBtn.addEventListener("click", function () {
      if (typeof window.__wbIsExamMode === "function" && window.__wbIsExamMode()) {
        return;
      }
      setPaneOpen(true);
    });
  }

  const backBtn = Array.from(document.querySelectorAll("button")).find(function (b) {
    return /^Back to Sheet$/i.test((b.textContent || "").trim());
  });
  if (backBtn) {
    backBtn.addEventListener("click", function (e) {
      e.preventDefault();
      e.stopPropagation();
      setPaneOpen(false);
    });
  }
});
