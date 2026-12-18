/* =========================================================================
   whiteboard.js — two-layer canvas (paper + transparent ink/text).
   Exposes window.Whiteboard with:
     getCroppedJpeg(quality) -> Promise<Blob|null>  (handwritten Main-sheet ink only;
                                                     copied question text is excluded)
     clear()                 -> void
     setPaper(style)         -> void
     isEmpty()               -> boolean
     addText(text, x, y, size, options) -> void
     setZoom(z) / getZoom()  -> view zoom (sheet display width multiplier)
     getLogicalSize()        -> {width, height} in logical coords
     getInkBounds()          -> logical bounds of visible ink, or null
     copyOpsInRect(ops,rect) -> strokes/text inside rect (source coords)
     opsBounds(ops)          -> logical bounds of an ops array, or null
     appendCopyGroup(ops,h)  -> append copied block as one undoable group
     serializeState()        -> sheet snapshot {ops, logical size, paper}
     restoreState(state)     -> restore a sheet snapshot
     onChange(fn)            -> subscribe to ink changes (autosave hook)
     getTelemetry()          -> {strokeCount, undoCount, eraseCount, lastInputDevice}
   ========================================================================= */
(function () {
  'use strict';

  const canvas      = document.getElementById('boardCanvas');  // ink layer
  const paperCanvas = document.getElementById('paperCanvas');  // paper layer
  if (!canvas || !paperCanvas) {
    console.error('whiteboard.js: canvases not found');
    return;
  }
  const ctx      = canvas.getContext('2d');
  const paperCtx = paperCanvas.getContext('2d');

  const drawBtn       = document.getElementById('drawBtn');
  const eraseBtn      = document.getElementById('eraseBtn');
  const colorSwatches = document.querySelectorAll('.color-swatch');
  const sizeButtons   = document.querySelectorAll('.size-btn');
  const undoBtn       = document.getElementById('undoBtn');
  const redoBtn       = document.getElementById('redoBtn');
  const paperSelect   = document.getElementById('paperSelect');
  const sheetScroll   = document.getElementById('sheetScroll');
  const sheetEl       = document.getElementById('sheet');
  const zoomInBtn     = document.getElementById('zoomInBtn');
  const zoomOutBtn    = document.getElementById('zoomOutBtn');
  const zoomResetBtn  = document.getElementById('zoomResetBtn');
  const zoomLevelLabel = document.getElementById('zoomLevelLabel');

  const BOARD_COLOR    = '#f9f7f2';
  const INITIAL_WIDTH  = 900;
  const INITIAL_HEIGHT = 1100;
  const GROW_STEP_X    = 600;
  const GROW_STEP_Y    = 600;
  const MAX_WIDTH      = 12000;
  const MAX_HEIGHT     = 20000;
  // Safari silently blanks (or refuses) a canvas whose backing store exceeds
  // ~16.7M pixels — writing near the edge used to grow the sheet straight
  // into that limit and appear as a full sheet reset. Stay safely under it.
  const MAX_DEVICE_PIXELS = 12000000;
  const MAX_DEVICE_DIM    = 16384;
  const DPR            = Math.min(window.devicePixelRatio || 1, 2);
  // Vector ops are cheap (points arrays, no bitmaps), so history can be deep.
  // The old cap of 35 silently dropped the oldest strokes from the canvas
  // itself on redraw, destroying long-running work.
  const MAX_HISTORY    = 500;
  const MIN_ZOOM       = 0.5;
  const MAX_ZOOM       = 4;
  const REGION_MIN_W   = 120;
  const REGION_MIN_H   = 80;

  let drawing = false;
  let isErasing = false;
  let lastX = 0;
  let lastY = 0;
  let maxStrokeX = 0;
  let maxStrokeY = 0;
  let currentColor = '#1e1e2f';
  let currentSize = 4;
  let eraserSize = 20;
  let paperStyle = 'small-grid';
  let logicalWidth = INITIAL_WIDTH;
  let logicalHeight = INITIAL_HEIGHT;
  // Vector history: each committed stroke/text is a tiny op, so undo never
  // needs full-canvas ImageData snapshots (which caused iPad memory pressure
  // and multi-second hitches).
  let ops = [];
  let redoOps = [];
  let currentOp = null;
  let activePointerId = null;
  let hasInk = false;
  let viewZoom = 1;
  let changeListeners = [];
  let undoCount = 0;
  let eraseCount = 0;
  let strokeCount = 0;
  let lastInputDevice = 'unknown';

  function notifyChange() {
    changeListeners.forEach((fn) => { try { fn(); } catch (_) {} });
  }

  function activeWidth() {
    return isErasing ? eraserSize : currentSize;
  }

  function sizeCanvasPair() {
    [canvas, paperCanvas].forEach(c => {
      c.width = logicalWidth * DPR;
      c.height = logicalHeight * DPR;
      c.style.width = logicalWidth + 'px';
      c.style.height = logicalHeight + 'px';
    });
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    paperCtx.setTransform(DPR, 0, 0, DPR, 0, 0);
  }

  function paintPaper() {
    paperCtx.save();
    paperCtx.setTransform(DPR, 0, 0, DPR, 0, 0);
    paperCtx.fillStyle = BOARD_COLOR;
    paperCtx.fillRect(0, 0, logicalWidth, logicalHeight);
    paperCtx.strokeStyle = '#c8c2b6';
    paperCtx.lineWidth = 0.8;

    if (paperStyle === 'small-grid') {
      const s = 25;
      for (let x = s; x < logicalWidth; x += s) {
        paperCtx.beginPath();
        paperCtx.moveTo(x, 0);
        paperCtx.lineTo(x, logicalHeight);
        paperCtx.stroke();
      }
      for (let y = s; y < logicalHeight; y += s) {
        paperCtx.beginPath();
        paperCtx.moveTo(0, y);
        paperCtx.lineTo(logicalWidth, y);
        paperCtx.stroke();
      }
    } else if (paperStyle === 'big-grid') {
      const s = 60;
      for (let x = s; x < logicalWidth; x += s) {
        paperCtx.beginPath();
        paperCtx.moveTo(x, 0);
        paperCtx.lineTo(x, logicalHeight);
        paperCtx.stroke();
      }
      for (let y = s; y < logicalHeight; y += s) {
        paperCtx.beginPath();
        paperCtx.moveTo(0, y);
        paperCtx.lineTo(logicalWidth, y);
        paperCtx.stroke();
      }
    } else if (paperStyle === 'ruled') {
      const s = 36;
      for (let y = s; y < logicalHeight; y += s) {
        paperCtx.beginPath();
        paperCtx.moveTo(0, y);
        paperCtx.lineTo(logicalWidth, y);
        paperCtx.stroke();
      }
    }
    paperCtx.restore();
  }

  function initCanvas() {
    sizeCanvasPair();
    paintPaper();
  }

  function applyOpStyle(op, targetCtx) {
    const c = targetCtx || ctx;
    c.lineCap = 'round';
    c.lineJoin = 'round';
    c.lineWidth = op.size;
    if (op.erase) {
      c.globalCompositeOperation = 'destination-out';
      c.strokeStyle = 'rgba(0,0,0,1)';
      c.fillStyle = 'rgba(0,0,0,1)';
    } else {
      c.globalCompositeOperation = 'source-over';
      c.strokeStyle = op.color;
      c.fillStyle = op.color;
    }
  }

  function drawTextOp(op, targetCtx) {
    const c = targetCtx || ctx;
    c.save();
    c.globalCompositeOperation = 'source-over';
    // Optional solid card behind question text (e.g. black box + green ink).
    if (op.background) {
      const bg = op.backgroundBounds || {};
      const pad = typeof op.backgroundPadding === 'number' ? op.backgroundPadding : 0;
      const bx = typeof bg.x === 'number' ? bg.x : op.x - pad;
      const by = typeof bg.y === 'number' ? bg.y : op.y - pad;
      const bw = typeof bg.w === 'number'
        ? bg.w
        : measureTextWidth(op.text, op.fontSize || 22) + pad * 2;
      const bh = typeof bg.h === 'number' ? bg.h : (op.fontSize || 22) + pad * 2;
      c.fillStyle = op.background;
      c.fillRect(bx, by, bw, bh);
    }
    c.fillStyle = op.color;
    c.font = `${op.fontSize}px system-ui, 'Segoe UI', Roboto, sans-serif`;
    c.textBaseline = 'top';
    c.fillText(op.text, op.x, op.y);
    c.restore();
  }

  function drawStrokeOp(op, targetCtx) {
    const pts = op.points;
    if (!pts || pts.length === 0) return;
    const c = targetCtx || ctx;
    c.save();
    applyOpStyle(op, c);
    if (pts.length === 1) {
      c.beginPath();
      c.arc(pts[0].x, pts[0].y, op.size / 2, 0, Math.PI * 2);
      c.fill();
    } else {
      // Midpoint quadratics keep the line smooth and remove pen jitter.
      c.beginPath();
      c.moveTo(pts[0].x, pts[0].y);
      for (let i = 1; i < pts.length - 1; i++) {
        const mx = (pts[i].x + pts[i + 1].x) / 2;
        const my = (pts[i].y + pts[i + 1].y) / 2;
        c.quadraticCurveTo(pts[i].x, pts[i].y, mx, my);
      }
      const last = pts[pts.length - 1];
      c.lineTo(last.x, last.y);
      c.stroke();
    }
    c.restore();
  }

  function drawOp(op, targetCtx) {
    if (op.type === 'group') {
      (op.ops || []).forEach(function (child) { drawOp(child, targetCtx); });
      return;
    }
    if (op.type === 'text') drawTextOp(op, targetCtx);
    else drawStrokeOp(op, targetCtx);
  }

  function redrawInk() {
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.restore();
    for (const op of ops) drawOp(op);
    hasInk = ops.length > 0;
  }

  function fitWithinPixelCap(w, h) {
    const maxLogicalDim = Math.floor(MAX_DEVICE_DIM / DPR);
    w = Math.min(w, maxLogicalDim);
    h = Math.min(h, maxLogicalDim);
    const maxLogicalArea = MAX_DEVICE_PIXELS / (DPR * DPR);
    if (w * h > maxLogicalArea) {
      const scale = Math.sqrt(maxLogicalArea / (w * h));
      w = Math.max(logicalWidth, Math.floor(w * scale));
      h = Math.max(logicalHeight, Math.floor(h * scale));
    }
    return { w, h };
  }

  function ensureSizeFor(x, y) {
    let newW = logicalWidth;
    let newH = logicalHeight;
    if (x > logicalWidth - 180 && logicalWidth < MAX_WIDTH) {
      newW = Math.min(logicalWidth + GROW_STEP_X, MAX_WIDTH);
    }
    if (y > logicalHeight - 180 && logicalHeight < MAX_HEIGHT) {
      newH = Math.min(logicalHeight + GROW_STEP_Y, MAX_HEIGHT);
    }
    // Never grow the backing store past the Safari pixel cap: an oversize
    // resize blanks the canvas and looks exactly like a sheet reset.
    const fitted = fitWithinPixelCap(newW, newH);
    resizePreserving(fitted.w, fitted.h);
  }

  function commitOp(op) {
    ops.push(op);
    if (ops.length > MAX_HISTORY) ops.shift();
    redoOps = [];
    hasInk = true;
    if (op.type === 'group') {
      strokeCount += (op.ops || []).filter((o) => o.type === 'stroke' && !o.erase).length;
    } else if (op.type === 'stroke' && op.erase) eraseCount += 1;
    else if (op.type === 'stroke') strokeCount += 1;
    updateHistoryBtns();
    notifyChange();
  }

  function undo() {
    if (ops.length === 0) return;
    redoOps.push(ops.pop());
    undoCount += 1;
    redrawInk();
    updateHistoryBtns();
    notifyChange();
  }

  function redo() {
    if (redoOps.length === 0) return;
    ops.push(redoOps.pop());
    redrawInk();
    updateHistoryBtns();
    notifyChange();
  }

  function updateHistoryBtns() {
    if (undoBtn) undoBtn.disabled = ops.length === 0;
    if (redoBtn) redoBtn.disabled = redoOps.length === 0;
  }
  function getLogicalCoords(e) {
    const rect = canvas.getBoundingClientRect();
    const scaleX = logicalWidth / rect.width;
    const scaleY = logicalHeight / rect.height;
    let cx, cy;
    if (e.touches && e.touches.length) {
      cx = e.touches[0].clientX;
      cy = e.touches[0].clientY;
    } else if (e.changedTouches && e.changedTouches.length) {
      cx = e.changedTouches[0].clientX;
      cy = e.changedTouches[0].clientY;
    } else {
      cx = e.clientX;
      cy = e.clientY;
    }
    return {
      x: Math.min(Math.max((cx - rect.left) * scaleX, 0), logicalWidth),
      y: Math.min(Math.max((cy - rect.top) * scaleY, 0), logicalHeight)
    };
  }

  function liveBegin(x, y) {
    const op = {
      type: 'stroke',
      erase: isErasing,
      color: currentColor,
      size: activeWidth(),
      points: [{ x, y }],
      midX: x,
      midY: y
    };
    currentOp = op;
    ctx.save();
    applyOpStyle(op);
    ctx.beginPath();
    ctx.arc(x, y, op.size / 2, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  function liveExtend(x, y) {
    const op = currentOp;
    if (!op) return;
    const pts = op.points;
    const prev = pts[pts.length - 1];
    const dx = x - prev.x;
    const dy = y - prev.y;
    if (dx * dx + dy * dy < 0.36) return; // ignore sub-pixel jitter
    pts.push({ x, y });

    // Draw one quadratic from the previous midpoint to the new midpoint,
    // using the sampled point as the control point. This gives smooth,
    // ink-like curves without clearing/redrawing the whole canvas.
    const midX = (prev.x + x) / 2;
    const midY = (prev.y + y) / 2;
    ctx.save();
    applyOpStyle(op);
    ctx.beginPath();
    ctx.moveTo(op.midX, op.midY);
    ctx.quadraticCurveTo(prev.x, prev.y, midX, midY);
    ctx.stroke();
    ctx.restore();
    op.midX = midX;
    op.midY = midY;
  }

  function startStroke(e) {
    if (drawing) return;
    if (e.touches && e.touches.length > 1) return;
    e.preventDefault();
    drawing = true;
    const p = getLogicalCoords(e);
    lastX = p.x;
    lastY = p.y;
    maxStrokeX = p.x;
    maxStrokeY = p.y;
    liveBegin(p.x, p.y);
    if (!isErasing) hasInk = true;
  }

  function moveStroke(e) {
    if (!drawing) return;
    if (e.touches && e.touches.length > 1) return;
    e.preventDefault();
    const p = getLogicalCoords(e);
    if (p.x > maxStrokeX) maxStrokeX = p.x;
    if (p.y > maxStrokeY) maxStrokeY = p.y;
    liveExtend(p.x, p.y);
    lastX = p.x;
    lastY = p.y;
  }

  function endStroke() {
    if (!drawing) return;
    drawing = false;
    const op = currentOp;
    currentOp = null;
    if (op) {
      // Finish the tail of the smoothed curve.
      const pts = op.points;
      if (pts.length > 1) {
        const last = pts[pts.length - 1];
        ctx.save();
        applyOpStyle(op);
        ctx.beginPath();
        ctx.moveTo(op.midX, op.midY);
        ctx.lineTo(last.x, last.y);
        ctx.stroke();
        ctx.restore();
      }
      commitOp(op);
    }
    const wasErasing = isErasing;
    ensureSizeFor(maxStrokeX, maxStrokeY);
    // Quick eraser: drop back to the pen after one erase stroke so the
    // next contact writes again without an extra tap.
    if (wasErasing) setErase(false);
  }

  // A second finger means the user is panning, not drawing. Roll back the
  // partial stroke started by the first finger before scrolling.
  function cancelStroke() {
    if (!drawing) return;
    drawing = false;
    if (activePointerId !== null) {
      try { canvas.releasePointerCapture(activePointerId); } catch (_) {}
      activePointerId = null;
    }
    currentOp = null;
    redrawInk();
  }

  let penSeen = false;

  if (window.PointerEvent) {
    canvas.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      // The second touch is reserved for two-finger panning.
      if (e.pointerType === 'touch' && e.isPrimary === false) return;
      if (e.pointerType === 'pen') {
        penSeen = true;
        // If palm touch was captured first, preempt it immediately for Apple Pencil
        if (drawing && activePointerId !== null && activePointerId !== e.pointerId) {
          try { canvas.releasePointerCapture(activePointerId); } catch (_) {}
          drawing = false;
        }
      } else if (e.pointerType === 'touch' && penSeen) {
        // Palm rejection once Apple Pencil has been used on this session
        return;
      }
      e.preventDefault();
      activePointerId = e.pointerId;
      lastInputDevice = e.pointerType || lastInputDevice;
      try { canvas.setPointerCapture(e.pointerId); } catch (_) {}
      startStroke(e);
    }, { passive: false });

    const handleMove = (e) => {
      if (e.pointerId !== activePointerId) return;
      if (e.cancelable) e.preventDefault();
      const events = typeof e.getCoalescedEvents === 'function' ? e.getCoalescedEvents() : null;
      if (events && events.length > 0) {
        for (const ce of events) moveStroke(ce);
      } else {
        moveStroke(e);
      }
    };
    // Raw pointer updates bypass the browser's frame-aligned event
    // coalescing, cutting Apple Pencil latency on iPadOS/Chrome.
    window.addEventListener('pointermove', handleMove, { passive: false });

    const finishPointer = (e) => {
      if (e.pointerId === activePointerId) {
        try { canvas.releasePointerCapture(e.pointerId); } catch (_) {}
        activePointerId = null;
        endStroke();
      }
    };
    window.addEventListener('pointerup', finishPointer);
    window.addEventListener('pointercancel', finishPointer);

    // Block Safari Scribble / text-selection / palm scroll while writing with Pencil
    canvas.addEventListener('touchstart', (e) => {
      if (penSeen || e.touches.length === 1) e.preventDefault();
    }, { passive: false });
    canvas.addEventListener('touchmove', (e) => {
      if (penSeen || drawing) e.preventDefault();
    }, { passive: false });
  } else {
    canvas.addEventListener('touchstart', (e) => { if (e.touches.length === 1) { e.preventDefault(); startStroke(e); } }, { passive: false });
    canvas.addEventListener('touchmove', (e) => { if (e.touches.length === 1) { e.preventDefault(); moveStroke(e); } }, { passive: false });
    canvas.addEventListener('touchend', endStroke);
    canvas.addEventListener('touchcancel', endStroke);
    canvas.addEventListener('mousedown', startStroke);
    canvas.addEventListener('mousemove', (e) => { if (drawing) moveStroke(e); });
    canvas.addEventListener('mouseup', endStroke);
    canvas.addEventListener('mouseleave', endStroke);
  }
  canvas.addEventListener('contextmenu', e => e.preventDefault());
  canvas.addEventListener('dragstart', e => e.preventDefault());

  // Drag a question from the problem pane (or a test question card) onto the
  // sheet to insert its text exactly where it is dropped.
  function dragHasText(dt) {
    if (!dt) return false;
    const types = Array.prototype.slice.call(dt.types || []);
    return types.indexOf('application/x-mm-question') !== -1 ||
      types.indexOf('text/plain') !== -1;
  }

  function droppedQuestionText(dt) {
    if (!dt) return '';
    try {
      const raw = dt.getData('application/x-mm-question');
      if (raw) {
        const payload = JSON.parse(raw);
        if (payload && typeof payload.text === 'string') return payload.text;
      }
    } catch (_) {}
    try {
      return dt.getData('text/plain') || '';
    } catch (_) {
      return '';
    }
  }

  function setQuestionDropHover(on) {
    document.body.classList.toggle('mm-question-drop-hover', !!on);
  }

  canvas.addEventListener('dragover', function (e) {
    if (!dragHasText(e.dataTransfer)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
    setQuestionDropHover(true);
  });
  canvas.addEventListener('dragleave', function (e) {
    if (e.target === canvas) setQuestionDropHover(false);
  });
  canvas.addEventListener('drop', function (e) {
    if (!dragHasText(e.dataTransfer)) return;
    e.preventDefault();
    e.stopPropagation();
    setQuestionDropHover(false);
    const text = droppedQuestionText(e.dataTransfer);
    if (!text) return;
    // Dropped questions always land at the top-left of the Main sheet,
    // regardless of where the pointer was released (or which rough sheet is
    // currently open).
    if (typeof window.__wbEnsureMainActive === "function") {
      window.__wbEnsureMainActive();
    }
    addText(text, 20, 20, 22, {
      color: '#4ade80',
      background: '#000000',
      padding: 12,
      excludeFromSubmission: true
    });
    if (sheetScroll) {
      sheetScroll.scrollLeft = 0;
      sheetScroll.scrollTop = 0;
    }
  });
  window.addEventListener('dragend', function () {
    setQuestionDropHover(false);
  });
  let panning = false;
  let panStartX = 0;
  let panStartY = 0;
  let panScrollLeft = 0;
  let panScrollTop = 0;
  let panPointerId = null;
  let spaceHeld = false;

  if (sheetScroll) {
    sheetScroll.addEventListener('contextmenu', e => e.preventDefault());
  }

  window.addEventListener('keydown', (e) => {
    const tag = (document.activeElement && document.activeElement.tagName) || '';
    const inField = (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT');

    // Quick pen / eraser shortcuts: E toggles the eraser, P or B returns to
    // the pen. The eraser also auto-reverts after one stroke.
    if (!inField && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const k = e.key.toLowerCase();
      if (k === '+' || k === '=') { e.preventDefault(); setZoom(viewZoom * 1.25); return; }
      if (k === '-' || k === '_') { e.preventDefault(); setZoom(viewZoom / 1.25); return; }
      if (k === '0') { e.preventDefault(); setZoom(1); return; }
      if (k === 'e') {
        e.preventDefault();
        setErase(!isErasing);
        return;
      }
      if (k === 'p' || k === 'b') {
        e.preventDefault();
        setErase(false);
        return;
      }
    }

    if ((e.ctrlKey || e.metaKey) && !inField) {
      const k = e.key.toLowerCase();
      if (k === 'z' && !e.shiftKey) {
        e.preventDefault();
        undo();
        return;
      }
      if (k === 'y' || (k === 'z' && e.shiftKey)) {
        e.preventDefault();
        redo();
        return;
      }
    }

    if (e.code === 'Space' && !spaceHeld) {
      spaceHeld = true;
      if (sheetScroll) sheetScroll.style.cursor = 'grab';
      if (!inField) e.preventDefault();
    }
  });

  window.addEventListener('keyup', (e) => {
    if (e.code === 'Space') {
      spaceHeld = false;
      if (!panning && sheetScroll) sheetScroll.style.cursor = '';
    }
  });

  function startPan(e) {
    if (e.button === 2 && e.ctrlKey) return;
    const isRight = (e.button === 2);
    const isMiddle = (e.button === 1);
    const isSpaceLeft = (e.button === 0 && spaceHeld);
    if (!isRight && !isMiddle && !isSpaceLeft) return;
    e.preventDefault();
    e.stopPropagation();
    panning = true;
    panPointerId = e.pointerId;
    panStartX = e.clientX;
    panStartY = e.clientY;
    panScrollLeft = sheetScroll.scrollLeft;
    panScrollTop = sheetScroll.scrollTop;
    sheetScroll.style.cursor = 'grabbing';
    try { sheetScroll.setPointerCapture(e.pointerId); } catch (_) {}
  }

  function movePan(e) {
    if (!panning || e.pointerId !== panPointerId) return;
    e.preventDefault();
    sheetScroll.scrollLeft = panScrollLeft - (e.clientX - panStartX);
    sheetScroll.scrollTop = panScrollTop - (e.clientY - panStartY);
  }

  function endPan(e) {
    if (!panning) return;
    if (e.pointerId !== undefined && e.pointerId !== panPointerId) return;
    panning = false;
    panPointerId = null;
    sheetScroll.style.cursor = spaceHeld ? 'grab' : '';
    try { sheetScroll.releasePointerCapture(e.pointerId); } catch (_) {}
  }

  if (sheetScroll) {
    sheetScroll.addEventListener('pointerdown', startPan);
    sheetScroll.addEventListener('pointermove', movePan);
    sheetScroll.addEventListener('pointerup', endPan);
    sheetScroll.addEventListener('pointercancel', endPan);

    // Tablet gesture: two fingers pan the sheet without drawing.
    let multiTouchPan = null;
    const touchMidpoint = (e) => ({
      x: (e.touches[0].clientX + e.touches[1].clientX) / 2,
      y: (e.touches[0].clientY + e.touches[1].clientY) / 2,
    });
    const touchDistance = (e) => Math.hypot(
      e.touches[0].clientX - e.touches[1].clientX,
      e.touches[0].clientY - e.touches[1].clientY
    );

    sheetScroll.addEventListener('touchstart', (e) => {
      // Two fingers are always the pinch/pan gesture — even after Apple
      // Pencil use (penSeen only palm-rejects *single* touch strokes).
      if (e.touches.length < 2) return;
      e.preventDefault();
      cancelStroke();
      const mid = touchMidpoint(e);
      const cr = canvas.getBoundingClientRect();
      multiTouchPan = {
        d0: Math.max(10, touchDistance(e)),
        z0: viewZoom,
        anchorX: Math.min(Math.max((mid.x - cr.left) * logicalWidth / cr.width, 0), logicalWidth),
        anchorY: Math.min(Math.max((mid.y - cr.top) * logicalHeight / cr.height, 0), logicalHeight),
      };
      sheetScroll.style.cursor = 'grabbing';
    }, { passive: false, capture: true });

    sheetScroll.addEventListener('touchmove', (e) => {
      if (!multiTouchPan || e.touches.length < 2) return;
      e.preventDefault();
      // Continuous pinch zoom anchored to the finger midpoint, with pan as
      // the zero-scale-change case of the same formula.
      const mid = touchMidpoint(e);
      const target = Math.min(
        MAX_ZOOM,
        Math.max(MIN_ZOOM, multiTouchPan.z0 * touchDistance(e) / multiTouchPan.d0)
      );
      if (Math.round(target * 100) !== Math.round(viewZoom * 100)) {
        setZoom(target, false);
      }
      const cr = canvas.getBoundingClientRect();
      const sr = sheetScroll.getBoundingClientRect();
      const offX = (cr.left - sr.left) + sheetScroll.scrollLeft;
      const offY = (cr.top - sr.top) + sheetScroll.scrollTop;
      sheetScroll.scrollLeft = Math.max(
        0, offX + multiTouchPan.anchorX * cr.width / logicalWidth - (mid.x - sr.left)
      );
      sheetScroll.scrollTop = Math.max(
        0, offY + multiTouchPan.anchorY * cr.height / logicalHeight - (mid.y - sr.top)
      );
    }, { passive: false, capture: true });

    const endMultiTouchPan = (e) => {
      if (e.touches.length < 2 && multiTouchPan) {
        multiTouchPan = null;
        sheetScroll.style.cursor = spaceHeld ? 'grab' : '';
      }
    };
    sheetScroll.addEventListener('touchend', endMultiTouchPan, { capture: true });
    sheetScroll.addEventListener('touchcancel', endMultiTouchPan, { capture: true });
  }

  // Always-visible quick tool toggle next to the drawing palette.
  const quickToolBtn = document.createElement('button');
  quickToolBtn.id = 'quickToolBtn';
  quickToolBtn.type = 'button';
  quickToolBtn.className = 'rail-quick';
  quickToolBtn.title = 'Toggle pen / eraser (E)';
  quickToolBtn.setAttribute('aria-label', 'Toggle pen or eraser');
  const sideToolbarEl = document.getElementById('sideToolbar');
  if (sideToolbarEl) sideToolbarEl.appendChild(quickToolBtn);

  function setErase(mode) {
    isErasing = mode;
    if (eraseBtn) eraseBtn.classList.toggle('active', mode);
    if (drawBtn) drawBtn.classList.toggle('active', !mode);
    canvas.style.cursor = mode ? 'cell' : 'crosshair';
    quickToolBtn.textContent = mode ? '🧽' : '✏️';
    quickToolBtn.classList.toggle('erasing', mode);
    quickToolBtn.title = mode ? 'Erasing — tap for pen (E)' : 'Tap for eraser (E)';
  }

  quickToolBtn.addEventListener('click', () => setErase(!isErasing));
  setErase(false);

  if (drawBtn) drawBtn.addEventListener('click', () => setErase(false));
  if (eraseBtn) eraseBtn.addEventListener('click', () => setErase(true));

  colorSwatches.forEach(s => {
    s.addEventListener('click', () => {
      colorSwatches.forEach(x => x.classList.remove('active'));
      s.classList.add('active');
      currentColor = s.dataset.color;
      if (isErasing) setErase(false);
    });
  });

  sizeButtons.forEach(btn => {
    btn.addEventListener('click', () => {
      sizeButtons.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const val = parseFloat(btn.dataset.size) || 4;
      if (isErasing) {
        eraserSize = val * 5;
      } else {
        currentSize = val;
      }
    });
  });

  if (undoBtn) undoBtn.addEventListener('click', undo);
  if (redoBtn) redoBtn.addEventListener('click', redo);
  if (paperSelect) paperSelect.addEventListener('change', e => setPaper(e.target.value));

  function textFont(fontSize) {
    return `${fontSize}px system-ui, 'Segoe UI', Roboto, sans-serif`;
  }

  function measureTextWidth(text, fontSize) {
    ctx.save();
    ctx.font = textFont(fontSize);
    const width = ctx.measureText(String(text || '')).width;
    ctx.restore();
    return width;
  }

  function wrapTextLines(text, fontSize, maxWidth) {
    const lines = [];
    String(text || '').replace(/\r/g, '').split('\n').forEach(function (paragraph) {
      const cleanParagraph = paragraph.replace(/\s+$/g, '');
      if (!cleanParagraph.trim()) {
        lines.push('');
        return;
      }
      let line = '';
      cleanParagraph.split(/\s+/).forEach(function (word) {
        const candidate = line ? line + ' ' + word : word;
        if (line && measureTextWidth(candidate, fontSize) > maxWidth) {
          lines.push(line);
          line = word;
        } else {
          line = candidate;
        }
      });
      if (line) lines.push(line);
    });
    return lines;
  }

  function addText(text, x, y, fontSize = 22, options = null) {
    const clean = String(text || '').replace(/\r/g, '').trim();
    if (!clean) return;
    const opts = options || {};
    const textColor = opts.color || currentColor;
    const background = opts.background || null;
    const excludeFromSubmission = opts.excludeFromSubmission === true;
    const pad = background
      ? (typeof opts.padding === 'number' ? opts.padding : 12)
      : 0;
    const maxWidth = Math.max(220, Math.min(logicalWidth - x - 28 - pad * 2, 620));
    const lines = wrapTextLines(clean, fontSize, maxWidth);
    if (!lines.length) return;
    const lineHeight = fontSize * 1.38;
    let widest = 0;
    lines.forEach(function (line) {
      if (line) widest = Math.max(widest, measureTextWidth(line, fontSize));
    });
    if (!widest) return;
    const blockWidth = widest + pad * 2;
    const textOps = [];
    lines.forEach(function (line, i) {
      const lineTop = y + i * lineHeight;
      const op = {
        type: 'text',
        text: line || ' ',
        x: x,
        y: lineTop,
        color: textColor,
        fontSize: fontSize
      };
      if (excludeFromSubmission) op.excludeFromSubmission = true;
      if (background) {
        let bgY;
        let bgH;
        if (lines.length === 1) {
          bgY = y - pad;
          bgH = lineHeight + pad * 2;
        } else if (i === 0) {
          bgY = y - pad;
          bgH = lineHeight + pad;
        } else if (i === lines.length - 1) {
          bgY = lineTop;
          bgH = lineHeight + pad;
        } else {
          bgY = lineTop;
          bgH = lineHeight;
        }
        op.background = background;
        op.backgroundPadding = pad;
        op.backgroundBounds = {
          x: x - pad,
          y: bgY,
          w: blockWidth,
          h: bgH
        };
      }
      textOps.push(op);
    });
    if (!textOps.length) return;
    if (textOps.length === 1) {
      drawTextOp(textOps[0]);
      commitOp(textOps[0]);
    } else {
      // Keep a wrapped question as one undoable operation.
      const group = { type: 'group', ops: textOps };
      textOps.forEach(function (op) { drawTextOp(op); });
      commitOp(group);
    }
    ensureSizeFor(
      x + widest + pad * 2 + 28,
      y + lines.length * lineHeight + pad * 2 + 18
    );
  }

  function isExcludedFromSubmission(op) {
    // Text on the sheet is the copied question card (reference material), not
    // handwriting. Exclude it from OCR/evaluation captures. The explicit flag
    // also keeps older persisted copies identifiable.
    return !!(op && op.type === 'text');
  }

  function hasSubmissionOpsIn(opList) {
    return (opList || []).some(function (op) {
      if (!op) return false;
      if (op.type === 'group') return hasSubmissionOpsIn(op.ops || []);
      return !isExcludedFromSubmission(op);
    });
  }

  function hasSubmissionOps() {
    return hasSubmissionOpsIn(ops);
  }

  function hasExcludedOpsIn(opList) {
    return (opList || []).some(function (op) {
      if (!op) return false;
      if (op.type === 'group') return hasExcludedOpsIn(op.ops || []);
      return isExcludedFromSubmission(op);
    });
  }

  function drawCaptureOp(op, targetCtx) {
    if (!op || isExcludedFromSubmission(op)) return;
    if (op.type === 'group') {
      (op.ops || []).forEach(function (child) { drawCaptureOp(child, targetCtx); });
      return;
    }
    drawOp(op, targetCtx);
  }

  function cropBounds(sourceCanvas) {
    const src = sourceCanvas || canvas;
    const srcCtx = src === canvas ? ctx : src.getContext('2d');
    let data;
    try {
      data = srcCtx.getImageData(0, 0, src.width, src.height);
    } catch (e) {
      return null;
    }
    const w = src.width;
    const h = src.height;
    let minX = w, minY = h, maxX = -1, maxY = -1;
    for (let y = 0; y < h; y += 2) {
      for (let x = 0; x < w; x += 2) {
        const i = (y * w + x) * 4;
        if (data.data[i + 3] < 10) continue;
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
    }
    if (maxX < 0) return null;
    const margin = Math.round(20 * DPR);
    minX = Math.max(0, minX - margin);
    minY = Math.max(0, minY - margin);
    maxX = Math.min(w - 1, maxX + margin);
    maxY = Math.min(h - 1, maxY + margin);
    return { minX, minY, cw: maxX - minX + 1, ch: maxY - minY + 1 };
  }

  function getCroppedJpeg(quality) {
    quality = typeof quality === 'number' ? quality : 0.85;
    return new Promise((resolve) => {
      // Evaluation captures only the handwritten solution. Copied question
      // cards are reference material, so render submission-eligible ops onto a
      // clean transparent layer and crop to those strokes only.
      let sourceCanvas = canvas;
      if (hasExcludedOpsIn(ops)) {
        const layer = document.createElement('canvas');
        layer.width = canvas.width;
        layer.height = canvas.height;
        const lctx = layer.getContext('2d');
        lctx.setTransform(DPR, 0, 0, DPR, 0, 0);
        ops.forEach(function (op) { drawCaptureOp(op, lctx); });
        sourceCanvas = layer;
      }

      const b = cropBounds(sourceCanvas);
      if (!b) {
        resolve(null);
        return;
      }
      const { minX, minY, cw, ch } = b;

      const out = document.createElement('canvas');
      out.width = cw;
      out.height = ch;
      const octx = out.getContext('2d');

      octx.fillStyle = BOARD_COLOR;
      octx.fillRect(0, 0, cw, ch);
      octx.drawImage(sourceCanvas, minX, minY, cw, ch, 0, 0, cw, ch);

      out.toBlob((blob) => resolve(blob), 'image/jpeg', quality);
    });
  }

  // Non-destructive reset slot: clear() parks the full state here first, so
  // an accidental Reset (or any other clear) can be undone in one tap.
  let lastClearedState = null;

  function clear() {
    if (ops.length > 0) lastClearedState = serializeState();
    ops = [];
    redoOps = [];
    currentOp = null;
    hasInk = false;
    logicalWidth = INITIAL_WIDTH;
    logicalHeight = INITIAL_HEIGHT;
    sizeCanvasPair();
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.restore();
    paintPaper();
    updateHistoryBtns();
    if (sheetScroll) {
      sheetScroll.scrollLeft = 0;
      sheetScroll.scrollTop = 0;
    }
    notifyChange();
  }

  function undoClear() {
    if (!lastClearedState) return false;
    const snap = lastClearedState;
    lastClearedState = null;
    return restoreState(snap);
  }

  function hasLastCleared() {
    return !!lastClearedState;
  }

  function setPaper(style) {
    paperStyle = style;
    if (paperSelect) paperSelect.value = style;
    paintPaper();
  }

  function isEmpty() {
    if (!hasInk) return true;
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    for (let i = 3; i < img.length; i += 16) {
      if (img[i] > 10) return false;
    }
    return true;
  }

  /* =======================================================================
     Ink bounds, selection copy, and lossless canvas growth helpers.
     (Answer-region cropping was replaced by the multi-sheet rough-work
     model in whiteboard-app.js; submission is always the main sheet.)
     ======================================================================= */
  function collectPoints(op, out) {
    if (!op) return;
    if (op.type === 'group') {
      (op.ops || []).forEach((o) => collectPoints(o, out));
    } else if (op.type === 'stroke' && !op.erase && Array.isArray(op.points)) {
      op.points.forEach((pt) => out.push({ x: pt.x, y: pt.y }));
    } else if (op.type === 'text') {
      const fs = op.fontSize || 22;
      out.push({ x: op.x, y: op.y });
      out.push({ x: op.x + String(op.text || '').length * fs * 0.6, y: op.y + fs });
    }
  }

  function opsBounds(opList) {
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    const pts = [];
    (opList || []).forEach((op) => collectPoints(op, pts));
    pts.forEach((pt) => {
      if (pt.x < minX) minX = pt.x;
      if (pt.y < minY) minY = pt.y;
      if (pt.x > maxX) maxX = pt.x;
      if (pt.y > maxY) maxY = pt.y;
    });
    return maxX >= 0 && isFinite(minX) ? { minX, minY, maxX, maxY } : null;
  }

  function inkLogicalBounds() {
    return opsBounds(ops);
  }

  function getLogicalSize() {
    return { width: logicalWidth, height: logicalHeight };
  }

  // Copy the parts of ops inside rect (source-sheet coords), splitting
  // strokes at the boundary. Eraser ops are not transferred: the destination
  // area on the main sheet is blank, so there is nothing to erase there.
  function copyOpsInRect(opList, rect) {
    const out = [];
    function visit(op) {
      if (!op) return;
      if (op.type === 'group') { (op.ops || []).forEach(visit); return; }
      if (op.type === 'text') {
        if (op.x >= rect.x && op.x <= rect.x + rect.w && op.y >= rect.y && op.y <= rect.y + rect.h) {
          out.push({ ...op });
        }
        return;
      }
      if (op.type !== 'stroke' || op.erase || !Array.isArray(op.points)) return;
      let run = [];
      const flush = () => {
        if (run.length) {
          out.push({ type: 'stroke', erase: false, color: op.color, size: op.size, points: run });
        }
        run = [];
      };
      op.points.forEach((pt) => {
        if (pt.x >= rect.x && pt.x <= rect.x + rect.w && pt.y >= rect.y && pt.y <= rect.y + rect.h) {
          run.push({ x: pt.x, y: pt.y });
        } else {
          flush();
        }
      });
      flush();
    }
    (opList || []).forEach(visit);
    return out;
  }

  // Resize backing store without losing live pixels: snapshot blit first,
  // replay vector ops if the bitmap snapshot is unavailable. Callers must
  // keep the result under fitWithinPixelCap().
  function resizePreserving(newW, newH) {
    if (newW === logicalWidth && newH === logicalHeight) return;
    const prevLeft = sheetScroll ? sheetScroll.scrollLeft : 0;
    const prevTop = sheetScroll ? sheetScroll.scrollTop : 0;
    let backup = null;
    try {
      backup = document.createElement('canvas');
      backup.width = canvas.width;
      backup.height = canvas.height;
      backup.getContext('2d').drawImage(canvas, 0, 0);
    } catch (_) {
      backup = null;
    }
    logicalWidth = newW;
    logicalHeight = newH;
    sizeCanvasPair();
    paintPaper();
    if (backup && backup.width > 0 && backup.height > 0) {
      ctx.save();
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.drawImage(backup, 0, 0);
      ctx.restore();
    } else {
      redrawInk();
    }
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    if (sheetScroll) {
      sheetScroll.scrollLeft = prevLeft;
      sheetScroll.scrollTop = prevTop;
    }
  }

  // Append a copied rough-work block as one undoable group op, growing the
  // sheet height if needed. Returns false when there is nothing to append.
  function appendCopyGroup(subOps, neededHeight) {
    if (!subOps || !subOps.length) return false;
    const targetH = Math.max(logicalHeight, Math.ceil(neededHeight || 0));
    if (targetH !== logicalHeight) {
      const fitted = fitWithinPixelCap(logicalWidth, targetH);
      resizePreserving(logicalWidth, fitted.h);
    }
    const group = { type: 'group', ops: subOps };
    commitOp(group);
    drawOp(group);
    return true;
  }


  function baseDisplayWidth() {
    const avail = sheetScroll ? sheetScroll.clientWidth - 86 : 900;
    return Math.min(900, Math.max(280, avail || 900));
  }

  function applyZoomWidth() {
    if (!sheetEl) return;
    if (viewZoom === 1) {
      sheetEl.style.removeProperty('width');
      sheetEl.style.removeProperty('max-width');
    } else {
      sheetEl.style.setProperty('width', (baseDisplayWidth() * viewZoom) + 'px', 'important');
      sheetEl.style.setProperty('max-width', 'none', 'important');
    }
    if (zoomLevelLabel) zoomLevelLabel.textContent = Math.round(viewZoom * 100) + '%';
  }

  function setZoom(z, keepCenter = true) {
    const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round(z * 100) / 100));
    if (next === viewZoom) return;
    let fx = 0.5, fy = 0.5;
    if (keepCenter && sheetScroll && sheetScroll.scrollWidth > 0) {
      fx = (sheetScroll.scrollLeft + sheetScroll.clientWidth / 2) / sheetScroll.scrollWidth;
      fy = (sheetScroll.scrollTop + sheetScroll.clientHeight / 2) / sheetScroll.scrollHeight;
    }
    viewZoom = next;
    applyZoomWidth();
    if (keepCenter && sheetScroll) {
      sheetScroll.scrollLeft = Math.max(0, fx * sheetScroll.scrollWidth - sheetScroll.clientWidth / 2);
      sheetScroll.scrollTop = Math.max(0, fy * sheetScroll.scrollHeight - sheetScroll.clientHeight / 2);
    }
    notifyChange();
  }

  function getZoom() { return viewZoom; }

  if (zoomInBtn) zoomInBtn.addEventListener('click', () => setZoom(viewZoom * 1.25));
  if (zoomOutBtn) zoomOutBtn.addEventListener('click', () => setZoom(viewZoom / 1.25));
  if (zoomResetBtn) zoomResetBtn.addEventListener('click', () => setZoom(1));
  if (sheetScroll) {
    sheetScroll.addEventListener('wheel', (e) => {
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault();
        setZoom(viewZoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15));
      }
    }, { passive: false });
    // Stop Safari's own page pinch-zoom from competing with sheet pinch.
    sheetScroll.addEventListener('gesturestart', (e) => e.preventDefault(), { passive: false });
    sheetScroll.addEventListener('gesturechange', (e) => e.preventDefault(), { passive: false });
  }

  /* =======================================================================
     Draft serialization (autosave / resume / undo-reset snapshots)
     ======================================================================= */
  function serializeOp(op) {
    if (op.type === 'group') return { type: 'group', ops: (op.ops || []).map(serializeOp) };
    if (op.type === 'text') return { ...op };
    return {
      ...op,
      points: (op.points || []).map((p) => ({ x: Math.round(p.x * 10) / 10, y: Math.round(p.y * 10) / 10 })),
    };
  }

  function serializeState() {
    return {
      v: 1,
      savedAt: Date.now(),
      logicalWidth,
      logicalHeight,
      paperStyle,
      zoom: viewZoom,
      ops: ops.map(serializeOp),
    };
  }

  function finiteOr(v, fallback) {
    return typeof v === 'number' && isFinite(v) ? v : fallback;
  }

  function isValidOp(op) {
    if (!op || typeof op !== 'object') return false;
    if (op.type === 'group') return Array.isArray(op.ops) && op.ops.every(isValidOp);
    if (op.type === 'text') return typeof op.text === 'string' && op.text.length > 0;
    return Array.isArray(op.points) && op.points.length > 0 &&
      op.points.every((p) => p && isFinite(p.x) && isFinite(p.y));
  }

  function restoreState(state) {
    if (!state || !Array.isArray(state.ops)) return false;
    logicalWidth = Math.min(Math.max(finiteOr(state.logicalWidth, INITIAL_WIDTH), 200), MAX_WIDTH);
    logicalHeight = Math.min(Math.max(finiteOr(state.logicalHeight, INITIAL_HEIGHT), 200), MAX_HEIGHT);
    sizeCanvasPair();
    if (state.paperStyle) setPaper(state.paperStyle); else paintPaper();
    ops = state.ops.filter(isValidOp).map(serializeOp);
    redoOps = [];
    currentOp = null;
    drawing = false;
    hasInk = ops.length > 0;
    redrawInk();
    updateHistoryBtns();
    notifyChange();
    return true;
  }

  function getTelemetry() {
    return { strokeCount, undoCount, eraseCount, lastInputDevice };
  }

  function onChange(fn) {
    if (typeof fn === 'function') changeListeners.push(fn);
  }

  initCanvas();
  updateHistoryBtns();

  window.Whiteboard = {
    getCroppedJpeg, clear, setPaper, isEmpty, addText,
    setZoom, getZoom,
    getLogicalSize, getInkBounds: inkLogicalBounds,
    hasSubmissionInk: hasSubmissionOps,
    opsHaveSubmissionInk: hasSubmissionOpsIn,
    copyOpsInRect, opsBounds, appendCopyGroup,
    serializeState, restoreState,
    undoClear, hasLastCleared,
    onChange, getTelemetry,
  };
})();
