(function () {
  if (document.getElementById("mmSplitLeftPane")) return;

  const VIEW_NAMES = ["problem", "results", "hints", "solution"];
  const VIEW_TITLES = {
    problem: "Problem",
    results: "Submission Results",
    hints: "Step Hints",
    solution: "Worked Solution",
  };

  const leftPane = document.createElement("aside");
  leftPane.id = "mmSplitLeftPane";
  leftPane.setAttribute("aria-label", "Problem and tutor pane");

  const views = {};
  let activeView = "problem";

  function updateRail(selected) {
    document.querySelectorAll("#mmVerticalRail .mm-rail-link").forEach(function (el) {
      el.classList.toggle("active", el.getAttribute("data-view") === selected);
    });
  }

  function makeHeader(titleText) {
    const hdr = document.createElement("div");
    hdr.className = "mm-pane-hdr";

    const h = document.createElement("h3");
    h.textContent = titleText;

    const hideBtn = document.createElement("button");
    hideBtn.type = "button";
    hideBtn.className = "mm-collapse-link";
    hideBtn.textContent = "Hide pane";
    hideBtn.addEventListener("click", function () {
      document.body.classList.add("mm-left-collapsed");
      updateRail("");
    });

    hdr.appendChild(h);
    hdr.appendChild(hideBtn);
    return hdr;
  }

  function syncProblemEmptyState() {
    const empty = document.getElementById("mmProblemEmpty");
    const qBox = document.getElementById("generatedQuestionBox");
    if (!empty || !qBox) return;
    empty.hidden = !qBox.classList.contains("hidden");
  }

  VIEW_NAMES.forEach(function (name) {
    const sec = document.createElement("section");
    sec.id = "mmView-" + name;
    sec.className = "mm-view-section" + (name === "problem" ? " active" : "");
    sec.appendChild(makeHeader(VIEW_TITLES[name]));
    if (name === "problem") {
      const empty = document.createElement("p");
      empty.id = "mmProblemEmpty";
      empty.className = "mm-empty-state";
      empty.textContent = "No question yet. Tap Next Question to generate one.";
      sec.appendChild(empty);
    }
    views[name] = sec;
    leftPane.appendChild(sec);
  });

  function switchView(viewName, allowToggleClose) {
    if (
      viewName !== "problem" &&
      typeof window.__wbIsExamMode === "function" &&
      window.__wbIsExamMode()
    ) {
      viewName = "problem";
      allowToggleClose = false;
    }
    setScopeDrawerOpen(false);
    if (
      allowToggleClose &&
      activeView === viewName &&
      !document.body.classList.contains("mm-left-collapsed")
    ) {
      document.body.classList.add("mm-left-collapsed");
      updateRail("");
      return;
    }
    activeView = viewName;
    document.body.classList.remove("mm-left-collapsed");
    VIEW_NAMES.forEach(function (k) {
      views[k].classList.toggle("active", k === viewName);
    });
    updateRail(viewName);
    leftPane.scrollTop = 0;
  }
  window.mmSwitchLeftView = switchView;

  function adoptExistingNodes() {
    const qBox = document.getElementById("generatedQuestionBox");
    if (qBox && qBox.parentElement !== views.problem) {
      // Leave the box hidden until a question actually exists; showing the
      // empty placeholder badges on first load is confusing.
      views.problem.appendChild(qBox);
      if (!qBox.dataset.mmObserved) {
        qBox.dataset.mmObserved = "1";
        new MutationObserver(syncProblemEmptyState).observe(qBox, {
          attributes: true,
          attributeFilter: ["class"],
        });
      }
      let linkRow = qBox.querySelector(".mm-inline-links");
      if (!linkRow) {
        linkRow = document.createElement("div");
        linkRow.className = "mm-inline-links";
        qBox.appendChild(linkRow);
      }
      ["getNextHintBtn", "showWorkedSolutionBtn"].forEach(function (id) {
        const el = document.getElementById(id);
        if (el && el.parentElement !== linkRow) {
          linkRow.appendChild(el);
        }
      });
    }

    const statusBanner = document.getElementById("statusBanner");
    if (
      statusBanner &&
      statusBanner.parentElement &&
      !views.results.querySelector("#statusBanner")
    ) {
      const resultsHost = statusBanner.parentElement;
      if (resultsHost !== document.body && resultsHost.id !== "mmSplitLeftPane") {
        views.results.appendChild(resultsHost);
      }
    }

    const hintBody = document.getElementById("hintPaneBody");
    if (hintBody && hintBody.parentElement !== views.hints) {
      views.hints.appendChild(hintBody);
    }

    const solBody = document.getElementById("solutionPaneBody");
    if (solBody && solBody.parentElement !== views.solution) {
      views.solution.appendChild(solBody);
    }

    syncProblemEmptyState();
  }

  function mirrorDisabled(source, target) {
    if (!source || !target) return;
    const sync = function () {
      target.disabled = !!source.disabled;
    };
    new MutationObserver(sync).observe(source, {
      attributes: true,
      attributeFilter: ["disabled"],
    });
    sync();
  }

  const RAIL_ACTIONS = [
    { key: "next", icon: "✚", label: "Next", title: "Next question" },
    { key: "submit", icon: "✓", label: "Submit", title: "Submit work" },
    { key: "reset", icon: "↺", label: "Reset", title: "Reset sheet" },
    { key: "history", icon: "◷", label: "History", title: "Practice history" },
    { key: "options", icon: "⚙", label: "Options", title: "Topic and exam options" },
    { key: "dashboard", icon: "⌂", label: "Home", title: "Back to dashboard" },
  ];

  function findButton(pattern, exclude) {
    return Array.from(document.querySelectorAll("button")).find(function (el) {
      return el !== exclude && pattern.test(el.textContent || "");
    });
  }

  function makeRailAction(spec) {
    const el = document.createElement(spec.key === "dashboard" ? "a" : "button");
    el.className = "mm-rail-action";
    el.setAttribute("data-action", spec.key);
    el.title = spec.title;
    el.setAttribute("aria-label", spec.title);
    if (spec.key === "dashboard") {
      el.href = "/";
    } else {
      el.type = "button";
    }

    const icon = document.createElement("span");
    icon.className = "mm-rail-ico";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = spec.icon;

    const label = document.createElement("span");
    label.className = "mm-rail-lbl";
    label.textContent = spec.label;

    el.appendChild(icon);
    el.appendChild(label);

    if (spec.key === "next") {
      el.addEventListener("click", function () {
        const orig = document.getElementById("genQuestionBtn");
        if (orig) orig.click();
        syncTopbarAndDuplicates();
        switchView("problem", false);
      });
    } else if (spec.key === "submit") {
      el.addEventListener("click", function () {
        const orig = document.getElementById("submitBtn") || findButton(/submit\s*work/i, el);
        if (orig) orig.click();
        switchView("results", false);
      });
    } else if (spec.key === "reset") {
      el.addEventListener("click", function () {
        const orig = document.getElementById("resetBtn") || findButton(/reset\s*sheet/i, el);
        if (orig) orig.click();
      });
    } else if (spec.key === "history") {
      el.addEventListener("click", function () {
        const topBtn = document.getElementById("historyBtn");
        const edge = document.getElementById("lhpEdgeTab");
        if (topBtn) topBtn.click();
        else if (edge) edge.click();
      });
    } else if (spec.key === "options") {
      el.addEventListener("click", function () {
        setScopeDrawerOpen(el.getAttribute("aria-expanded") !== "true");
      });
    }
    return el;
  }

  let railActionsBuilt = false;

  /* The action controls live in the side rail: views on top, actions at the
     bottom, so the sheet gets the whole workspace height. */
  function ensureRailActions() {
    if (railActionsBuilt) return;
    const rail = document.getElementById("mmVerticalRail");
    if (!rail) return;
    railActionsBuilt = true;

    const views = document.createElement("div");
    views.className = "mm-rail-group mm-rail-views";
    Array.from(rail.querySelectorAll(".mm-rail-link")).forEach(function (el) {
      views.appendChild(el);
    });
    rail.appendChild(views);

    const spacer = document.createElement("div");
    spacer.className = "mm-rail-spacer";
    spacer.setAttribute("aria-hidden", "true");
    rail.appendChild(spacer);

    const actions = document.createElement("div");
    actions.className = "mm-rail-group mm-rail-actions";
    RAIL_ACTIONS.forEach(function (spec) {
      actions.appendChild(makeRailAction(spec));
    });
    rail.appendChild(actions);

    // The real controls live in the hidden topbar. Mirror their busy state
    // so the visible rail buttons cannot silently swallow repeated taps.
    mirrorDisabled(
      document.getElementById("genQuestionBtn"),
      actions.querySelector('[data-action="next"]')
    );
    mirrorDisabled(
      document.getElementById("submitBtn"),
      actions.querySelector('[data-action="submit"]')
    );
  }

  let railBound = false;

  function wireRailClicks() {
    // Delegate at the document capture phase so the rail links' own
    // (older) bubble handlers never run and fight the drawer state.
    if (railBound) return;
    railBound = true;
    document.addEventListener(
      "click",
      function (ev) {
        const link =
          ev.target &&
          ev.target.closest &&
          ev.target.closest("#mmVerticalRail .mm-rail-link");
        if (!link) return;
        ev.preventDefault();
        ev.stopImmediatePropagation();
        const view = link.getAttribute("data-view") || "problem";
        adoptExistingNodes();
        if (view === "hints" && !document.getElementById("hintPaneBody")) {
          const b = document.getElementById("getNextHintBtn");
          if (b) b.click();
        } else if (view === "solution" && !document.getElementById("solutionPaneBody")) {
          const b = document.getElementById("showWorkedSolutionBtn");
          if (b) b.click();
        }
        switchView(view, true);
      },
      true
    );
  }


  function syncTopbarAndDuplicates() {
    const tablet = document.body.classList.contains("mm-tablet");
    const topBtn = document.getElementById("genQuestionBtn") || document.getElementById("topicSelect");
    const headerBar =
      (topBtn && (topBtn.closest("header, nav, .topbar") || topBtn.parentElement)) ||
      document.querySelector("header, .topbar");
    if (headerBar && headerBar !== document.body) {
      // Only park the topbar offscreen on tablets, where its controls are
      // duplicated in the rail. Desktop keeps it as the scope bar.
      headerBar.classList.toggle("mm-hidden-topbar", tablet);
    }
    if (tablet) {
      document.documentElement.style.setProperty("--mm-top", "0px");
    } else {
      document.documentElement.style.removeProperty("--mm-top");
    }
    window.dispatchEvent(new Event("resize"));
  }


  let palmGuardInstalled = false;

  function installPalmRejectionGuard() {
    if (palmGuardInstalled) return;
    palmGuardInstalled = true;
    let penPointerId = null;
    window.addEventListener(
      "pointerdown",
      function (ev) {
        if (ev.pointerType === "pen") {
          penPointerId = ev.pointerId;
          return;
        }
        // Reject palm/knuckle touches only while the pen is actually in
        // contact; ordinary finger input stays usable the rest of the time.
        if (
          penPointerId !== null &&
          ev.pointerType === "touch" &&
          ev.target &&
          ev.target.tagName === "CANVAS"
        ) {
          ev.preventDefault();
          ev.stopImmediatePropagation();
        }
      },
      { capture: true, passive: false }
    );
    const releasePen = function (ev) {
      if (ev.pointerType === "pen" && ev.pointerId === penPointerId) {
        penPointerId = null;
      }
    };
    window.addEventListener("pointerup", releasePen, true);
    window.addEventListener("pointercancel", releasePen, true);
  }


  const selectHomes = new Map();
  let scopeDrawer = null;

  /* The scope selects (topic / track / mode / exam) are moved out of the
     hidden topbar into a floating panel anchored to the side rail. */
  function ensureScopeDrawer() {
    if (scopeDrawer && scopeDrawer.isConnected) return scopeDrawer;

    const drawer = document.createElement("div");
    drawer.id = "mmScopeDrawer";
    drawer.hidden = true;
    drawer.setAttribute("role", "dialog");
    drawer.setAttribute("aria-label", "Topic and exam options");

    const head = document.createElement("div");
    head.className = "mm-scope-head";

    const title = document.createElement("h3");
    title.textContent = "Topic & Exam";

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "mm-scope-close";
    closeBtn.textContent = "✕";
    closeBtn.setAttribute("aria-label", "Close options");
    closeBtn.addEventListener("click", function () {
      setScopeDrawerOpen(false);
    });

    head.appendChild(title);
    head.appendChild(closeBtn);

    const grid = document.createElement("div");
    grid.className = "mm-scope-grid";

    ["topicSelect", "subtopicSelect", "trackSelect", "sessionModeSelect", "examTypeSelect"].forEach(
      function (id) {
        const sel = document.getElementById(id);
        if (!sel) return;
        if (!selectHomes.has(id) && sel.parentElement) {
          selectHomes.set(id, {
            parent: sel.parentElement,
            index: Array.prototype.indexOf.call(sel.parentElement.children, sel),
          });
        }
        grid.appendChild(sel);
      }
    );

    drawer.appendChild(head);
    drawer.appendChild(grid);
    document.body.appendChild(drawer);
    scopeDrawer = drawer;
    return drawer;
  }

  function setScopeDrawerOpen(open) {
    const optionsBtn = document.querySelector(
      '#mmVerticalRail .mm-rail-action[data-action="options"]'
    );
    if (!open) {
      if (scopeDrawer) scopeDrawer.hidden = true;
      if (optionsBtn) optionsBtn.setAttribute("aria-expanded", "false");
      // Desktop keeps the topbar visible, so put the scope selects back
      // there when the options drawer closes. Tablets keep them in the
      // drawer because their topbar is hidden.
      if (!document.body.classList.contains("mm-tablet")) restoreScopeSelects();
      return;
    }
    const drawer = ensureScopeDrawer();
    drawer.hidden = false;
    if (optionsBtn) optionsBtn.setAttribute("aria-expanded", "true");
  }

  function restoreScopeSelects() {
    Array.from(selectHomes.entries())
      .sort(function (a, b) {
        return a[1].index - b[1].index;
      })
      .forEach(function (entry) {
        const id = entry[0];
        const home = entry[1];
        const sel = document.getElementById(id);
        if (!sel || !home.parent || !home.parent.isConnected) return;
        if (sel.parentElement === home.parent) return;
        const ref = home.parent.children[home.index] || null;
        home.parent.insertBefore(sel, ref);
      });
  }

  // Returning to desktop puts the scope selects back in the topbar instead
  // of leaving them hidden inside the (closed) options panel.
  function unmountScopeOptions() {
    setScopeDrawerOpen(false);
    const topbar = document.querySelector(".topbar");
    if (!scopeDrawer || !topbar) return;
    restoreScopeSelects();
    scopeDrawer.remove();
    scopeDrawer = null;
  }

  const tabletMq = window.matchMedia("(max-width: 1100px)");

  function applyTabletLayout() {
    const tablet = tabletMq.matches;
    document.body.classList.toggle("mm-tablet", tablet);
    if (tablet) {
      // The pane is an overlay on tablets; start with it out of the way.
      document.body.classList.add("mm-left-collapsed");
      document.documentElement.style.setProperty("--mm-top", "0px");
      updateRail("");
      ensureRailActions();
    } else {
      document.body.classList.remove("mm-left-collapsed");
      document.documentElement.style.removeProperty("--mm-top");
      const topbar = document.querySelector(".topbar");
      if (topbar) topbar.classList.remove("mm-hidden-topbar");
      unmountScopeOptions();
    }
  }

  function init() {
    document.body.appendChild(leftPane);
    ensureRailActions();
    adoptExistingNodes();
    wireRailClicks();
    installPalmRejectionGuard();
    switchView("problem", false);
    applyTabletLayout();

    document.addEventListener(
      "pointerdown",
      function (ev) {
        if (!scopeDrawer || scopeDrawer.hidden) return;
        if (scopeDrawer.contains(ev.target)) return;
        if (
          ev.target &&
          ev.target.closest &&
          ev.target.closest('#mmVerticalRail .mm-rail-action[data-action="options"]')
        ) {
          return;
        }
        setScopeDrawerOpen(false);
      },
      true
    );
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") setScopeDrawerOpen(false);
    });

    if (tabletMq.addEventListener) {
      tabletMq.addEventListener("change", applyTabletLayout);
    } else if (tabletMq.addListener) {
      tabletMq.addListener(applyTabletLayout);
    }

    const obs = new MutationObserver(function () {
      adoptExistingNodes();
      wireRailClicks();
      ensureRailActions();
      if (document.body.classList.contains("hint-pane-open")) {
        document.body.classList.remove("hint-pane-open");
        switchView("hints", false);
      } else if (document.body.classList.contains("solution-pane-open")) {
        document.body.classList.remove("solution-pane-open");
        switchView("solution", false);
      } else if (document.body.classList.contains("pane-open")) {
        document.body.classList.remove("pane-open");
        switchView("results", false);
      }
    });
    obs.observe(document.body, {
      childList: true,
      attributes: true,
      attributeFilter: ["class"],
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
