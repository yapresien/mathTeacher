/* =========================================================================
   whiteboard.js — two-layer canvas (paper + transparent ink/text).
   Exposes window.Whiteboard with:
     getCroppedJpeg(quality) -> Promise<Blob|null>
     clear()                 -> void
     setPaper(style)         -> void
     isEmpty()               -> boolean
     addText(text, x, y)     -> void
   ========================================================================= */
(function () {
  'use strict';

  const canvas      = document.getElementById('boardCanvas');  // ink layer
  const paperCanvas = document.getElementById('paperCanvas');  // paper layer
  if (!canvas || !paperCanvas) {
    console.error('whiteboard.js: canvases not found');
    return;
  }
  const ctx      = canvas.getContext('2d', { willReadFrequently: true });
  const paperCtx = paperCanvas.getContext('2d');

  const drawBtn       = document.getElementById('drawBtn');
  const eraseBtn      = document.getElementById('eraseBtn');
  const colorSwatches = document.querySelectorAll('.color-swatch');
  const sizeButtons   = document.querySelectorAll('.size-btn');
  const undoBtn       = document.getElementById('undoBtn');
  const redoBtn       = document.getElementById('redoBtn');
  const paperSelect   = document.getElementById('paperSelect');
  const sheetScroll   = document.getElementById('sheetScroll');

  const BOARD_COLOR    = '#f9f7f2';
  const INITIAL_WIDTH  = 900;
  const INITIAL_HEIGHT = 1100;
  const GROW_STEP_X    = 600;
  const GROW_STEP_Y    = 600;
  const MAX_WIDTH      = 12000;
  const MAX_HEIGHT     = 20000;
  const DPR            = Math.min(window.devicePixelRatio || 1, 2);
  const MAX_HISTORY    = 35;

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
  let history = [];
  let redoStack = [];
  let textItems = [];
  let activePointerId = null;
  let strokeBeforeSnap = null;
  let hasInk = false;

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

  function renderTextItems() {
    for (const item of textItems) {
      ctx.save();
      ctx.globalCompositeOperation = 'source-over';
      ctx.fillStyle = item.color;
      ctx.font = `${item.fontSize}px system-ui, 'Segoe UI', Roboto, sans-serif`;
      ctx.textBaseline = 'top';
      ctx.fillText(item.text, item.x, item.y);
      ctx.restore();
    }
  }

  function initCanvas() {
    sizeCanvasPair();
    paintPaper();
  }

  function captureSnapshot() {
    if (canvas.width === 0 || canvas.height === 0) return null;
    try {
      return {
        w: canvas.width,
        h: canvas.height,
        data: ctx.getImageData(0, 0, canvas.width, canvas.height),
        texts: textItems.map(t => ({ ...t }))
      };
    } catch (e) {
      return null;
    }
  }

  function restoreSnapshot(snap) {
    if (!snap) return;
    const off = document.createElement('canvas');
    off.width = snap.w;
    off.height = snap.h;
    off.getContext('2d').putImageData(snap.data, 0, 0);
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(off, 0, 0);
    ctx.restore();
    textItems = (snap.texts || []).map(t => ({ ...t }));
  }

  function ensureSizeFor(x, y) {
    let grew = false;
    let newW = logicalWidth;
    let newH = logicalHeight;
    if (x > logicalWidth - 180 && logicalWidth < MAX_WIDTH) {
      newW = Math.min(logicalWidth + GROW_STEP_X, MAX_WIDTH);
      grew = true;
    }
    if (y > logicalHeight - 180 && logicalHeight < MAX_HEIGHT) {
      newH = Math.min(logicalHeight + GROW_STEP_Y, MAX_HEIGHT);
      grew = true;
    }
    if (!grew) return;

    const prevLeft = sheetScroll ? sheetScroll.scrollLeft : 0;
    const prevTop = sheetScroll ? sheetScroll.scrollTop : 0;
    const snap = captureSnapshot();

    logicalWidth = newW;
    logicalHeight = newH;
    sizeCanvasPair();
    paintPaper();
    if (snap) restoreSnapshot(snap);

    if (sheetScroll) {
      sheetScroll.scrollLeft = prevLeft;
      sheetScroll.scrollTop = prevTop;
    }
  }

  function pushHistory(snap) {
    if (!snap) return;
    history.push(snap);
    if (history.length > MAX_HISTORY) history.shift();
    redoStack = [];
    updateHistoryBtns();
  }

  function undo() {
    if (history.length === 0) return;
    const prev = history.pop();
    const curr = captureSnapshot();
    if (curr) redoStack.push(curr);
    restoreSnapshot(prev);
    updateHistoryBtns();
  }

  function redo() {
    if (redoStack.length === 0) return;
    const next = redoStack.pop();
    const curr = captureSnapshot();
    if (curr) history.push(curr);
    restoreSnapshot(next);
    updateHistoryBtns();
  }

  function updateHistoryBtns() {
    if (undoBtn) undoBtn.disabled = history.length === 0;
    if (redoBtn) redoBtn.disabled = redoStack.length === 0;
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

  function eraseVectorTextsAt(x, y) {
    if (textItems.length === 0) return;
    const r = eraserSize / 2;
    textItems = textItems.filter(item => {
      ctx.save();
      ctx.font = `${item.fontSize}px system-ui, 'Segoe UI', Roboto, sans-serif`;
      const w = ctx.measureText(item.text).width;
      const h = item.fontSize * 1.2;
      ctx.restore();
      const hitX = x + r >= item.x && x - r <= item.x + w;
      const hitY = y + r >= item.y && y - r <= item.y + h;
      return !(hitX && hitY);
    });
  }

  function drawDot(x, y) {
    const w = activeWidth();
    ctx.save();
    ctx.beginPath();
    ctx.arc(x, y, w / 2, 0, Math.PI * 2);
    if (isErasing) {
      ctx.globalCompositeOperation = 'destination-out';
      ctx.fillStyle = 'rgba(0,0,0,1)';
      eraseVectorTextsAt(x, y);
    } else {
      ctx.globalCompositeOperation = 'source-over';
      ctx.fillStyle = currentColor;
    }
    ctx.fill();
    ctx.restore();
  }

  function drawSegment(x0, y0, x1, y1) {
    const w = activeWidth();
    ctx.save();
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.lineWidth = w;
    if (isErasing) {
      ctx.globalCompositeOperation = 'destination-out';
      ctx.strokeStyle = 'rgba(0,0,0,1)';
      eraseVectorTextsAt(x1, y1);
    } else {
      ctx.globalCompositeOperation = 'source-over';
      ctx.strokeStyle = currentColor;
    }
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    ctx.restore();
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
    strokeBeforeSnap = captureSnapshot();
    drawDot(p.x, p.y);
    if (!isErasing) hasInk = true;
  }

  function moveStroke(e) {
    if (!drawing) return;
    if (e.touches && e.touches.length > 1) return;
    e.preventDefault();
    const p = getLogicalCoords(e);
    if (p.x > maxStrokeX) maxStrokeX = p.x;
    if (p.y > maxStrokeY) maxStrokeY = p.y;
    drawSegment(lastX, lastY, p.x, p.y);
    lastX = p.x;
    lastY = p.y;
  }

  function endStroke() {
    if (!drawing) return;
    drawing = false;
    pushHistory(strokeBeforeSnap);
    strokeBeforeSnap = null;
    ensureSizeFor(maxStrokeX, maxStrokeY);
  }

  let penSeen = false;

  if (window.PointerEvent) {
    canvas.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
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
      try { canvas.setPointerCapture(e.pointerId); } catch (_) {}
      startStroke(e);
    }, { passive: false });

    canvas.addEventListener('pointermove', (e) => {
      if (e.pointerId !== activePointerId) return;
      e.preventDefault();
      const events = typeof e.getCoalescedEvents === 'function' ? e.getCoalescedEvents() : null;
      if (events && events.length > 0) {
        for (const ce of events) moveStroke(ce);
      } else {
        moveStroke(e);
      }
    }, { passive: false });

    canvas.addEventListener('pointerup', (e) => {
      if (e.pointerId === activePointerId) {
        try { canvas.releasePointerCapture(e.pointerId); } catch (_) {}
        activePointerId = null;
        endStroke();
      }
    });
    canvas.addEventListener('pointercancel', (e) => {
      if (e.pointerId === activePointerId) {
        activePointerId = null;
        endStroke();
      }
    });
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
  }

  function setErase(mode) {
    isErasing = mode;
    if (eraseBtn) eraseBtn.classList.toggle('active', mode);
    if (drawBtn) drawBtn.classList.toggle('active', !mode);
    canvas.style.cursor = mode ? 'cell' : 'crosshair';
  }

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

  function addText(text, x, y, fontSize = 22) {
    const clean = String(text || '').trim();
    if (!clean) return;
    pushHistory(captureSnapshot());
    textItems.push({ text: clean, x, y, color: currentColor, fontSize });
    renderTextItems();
    hasInk = true;
    ensureSizeFor(x + clean.length * fontSize * 0.6, y + fontSize * 1.5);
  }

  function cropBounds() {
    const snap = captureSnapshot();
    if (!snap) return null;
    const { data, w, h } = snap;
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
      const b = cropBounds();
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
      octx.drawImage(canvas, minX, minY, cw, ch, 0, 0, cw, ch);

      out.toBlob((blob) => resolve(blob), 'image/jpeg', quality);
    });
  }

  function clear() {
    history = [];
    redoStack = [];
    textItems = [];
    hasInk = false;
    logicalWidth = INITIAL_WIDTH;
    logicalHeight = INITIAL_HEIGHT;
    sizeCanvasPair();
    ctx.clearRect(0, 0, logicalWidth, logicalHeight);
    paintPaper();
    updateHistoryBtns();
    if (sheetScroll) {
      sheetScroll.scrollLeft = 0;
      sheetScroll.scrollTop = 0;
    }
  }

  function setPaper(style) {
    paperStyle = style;
    if (paperSelect) paperSelect.value = style;
    paintPaper();
  }

  function isEmpty() {
    if (!hasInk && textItems.length === 0) return true;
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    for (let i = 3; i < img.length; i += 16) {
      if (img[i] > 10) return false;
    }
    return false;
  }

  initCanvas();
  updateHistoryBtns();

  window.Whiteboard = { getCroppedJpeg, clear, setPaper, isEmpty, addText };
})();
