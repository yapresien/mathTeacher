/* =========================================================================
   whiteboard.js — canvas engine for the whiteboard flow.
   Exposes window.Whiteboard with:
     getCroppedJpeg(quality)  -> Promise<Blob|null>
     clear()                  -> void
     setPaper(style)          -> void
     isEmpty()                -> boolean
   ========================================================================= */
(function () {
  'use strict';

  const canvas = document.getElementById('boardCanvas');
  if (!canvas) { console.error('whiteboard.js: #boardCanvas not found'); return; }
  const ctx = canvas.getContext('2d', { willReadFrequently: true });

  // Toolbar elements
  const drawBtn      = document.getElementById('drawBtn');
  const eraseBtn     = document.getElementById('eraseBtn');
  const colorSwatches= document.querySelectorAll('.color-swatch');
  const sizeSlider   = document.getElementById('sizeSlider');
  const sizeDisplay  = document.getElementById('sizeDisplay');
  const undoBtn      = document.getElementById('undoBtn');
  const redoBtn      = document.getElementById('redoBtn');
  const paperSelect  = document.getElementById('paperSelect');
  const sheetScroll  = document.getElementById('sheetScroll');

  // ---------- constants ----------
  const BOARD_COLOR   = '#f9f7f2';
  const LOGICAL_WIDTH = 900;
  const INITIAL_HEIGHT= 1100;
  const GROW_STEP     = 600;
  const MAX_HEIGHT    = 20000;
  const DPR           = Math.min(window.devicePixelRatio || 1, 2);
  const MAX_HISTORY   = 40;

  // ---------- state ----------
  let drawing = false;
  let isErasing = false;
  let lastX = 0, lastY = 0;
  let currentColor = '#1e1e2f';
  let currentSize = 3;
  let paperStyle = 'small-grid';
  let logicalHeight = INITIAL_HEIGHT;
  let history = [];   // { logicalX, logicalY, logicalW, logicalH, data }
  let redoStack = [];
  let activePointerId = null;
  let strokeRegion = null;
  let hasInk = false;

  /* ---------- init canvas ---------- */
  function initCanvas() {
    canvas.width  = LOGICAL_WIDTH * DPR;
    canvas.height = logicalHeight * DPR;
    canvas.style.width  = LOGICAL_WIDTH + 'px';
    canvas.style.height = logicalHeight + 'px';
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    paintPaper();
  }

  /* ---------- paper ---------- */
  function paintPaper() {
    ctx.save();
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    ctx.fillStyle = BOARD_COLOR;
    ctx.fillRect(0, 0, LOGICAL_WIDTH, logicalHeight);

    ctx.strokeStyle = '#c8c2b6';
    ctx.lineWidth = 0.8;

    if (paperStyle === 'small-grid') {
      const s = 25;
      for (let x = s; x < LOGICAL_WIDTH; x += s) { ctx.beginPath(); ctx.moveTo(x,0); ctx.lineTo(x,logicalHeight); ctx.stroke(); }
      for (let y = s; y < logicalHeight; y += s) { ctx.beginPath(); ctx.moveTo(0,y); ctx.lineTo(LOGICAL_WIDTH,y); ctx.stroke(); }
    } else if (paperStyle === 'big-grid') {
      const s = 60;
      for (let x = s; x < LOGICAL_WIDTH; x += s) { ctx.beginPath(); ctx.moveTo(x,0); ctx.lineTo(x,logicalHeight); ctx.stroke(); }
      for (let y = s; y < logicalHeight; y += s) { ctx.beginPath(); ctx.moveTo(0,y); ctx.lineTo(LOGICAL_WIDTH,y); ctx.stroke(); }
    } else if (paperStyle === 'ruled') {
      const s = 36;
      for (let y = s; y < logicalHeight; y += s) { ctx.beginPath(); ctx.moveTo(0,y); ctx.lineTo(LOGICAL_WIDTH,y); ctx.stroke(); }
    }
    ctx.restore();
  }

  /* ---------- logical capture / restore ---------- */
  function captureLogical() {
    if (canvas.width === 0 || canvas.height === 0) return null;
    const off = document.createElement('canvas');
    off.width = LOGICAL_WIDTH;
    off.height = logicalHeight;
    off.getContext('2d').drawImage(canvas, 0, 0, canvas.width, canvas.height, 0, 0, LOGICAL_WIDTH, logicalHeight);
    return off.getContext('2d').getImageData(0, 0, LOGICAL_WIDTH, logicalHeight);
  }

  function restoreLogical(imgData) {
    if (!imgData) return;
    const off = document.createElement('canvas');
    off.width = LOGICAL_WIDTH;
    off.height = imgData.height;
    off.getContext('2d').putImageData(imgData, 0, 0);
    ctx.save();
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    ctx.drawImage(off, 0, 0, LOGICAL_WIDTH, imgData.height);
    ctx.restore();
  }

  /* ---------- grow sheet on demand ---------- */
  function ensureHeightForY(y) {
    if (y > logicalHeight - GROW_STEP && logicalHeight < MAX_HEIGHT) {
      const snap = captureLogical();
      const newHeight = Math.min(logicalHeight + GROW_STEP, MAX_HEIGHT);
      logicalHeight = newHeight;
      canvas.width  = LOGICAL_WIDTH * DPR;
      canvas.height = logicalHeight * DPR;
      canvas.style.height = logicalHeight + 'px';
      ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
      paintPaper();
      if (snap) restoreLogical(snap);
    }
  }

  /* ---------- history (region-based pixel undo) ---------- */
  function snapshotRegion(x0, y0, x1, y1) {
    const minX = Math.max(0, Math.floor(Math.min(x0, x1)) - 12);
    const minY = Math.max(0, Math.floor(Math.min(y0, y1)) - 12);
    const maxX = Math.min(LOGICAL_WIDTH, Math.ceil(Math.max(x0, x1)) + 12);
    const maxY = Math.min(logicalHeight, Math.ceil(Math.max(y0, y1)) + 12);
    const w = Math.max(1, maxX - minX);
    const h = Math.max(1, maxY - minY);
    let data;
    try {
      data = ctx.getImageData(minX * DPR, minY * DPR, w * DPR, h * DPR);
    } catch (e) { return null; }
    return { logicalX: minX, logicalY: minY, logicalW: w, logicalH: h, data };
  }

  function pushHistory(region) {
    if (!region) return;
    history.push(region);
    if (history.length > MAX_HISTORY) history.shift();
    redoStack = [];
    updateHistoryBtns();
  }

  function undo() {
    if (history.length === 0) return;
    const region = history.pop();
    const current = snapshotRegion(region.logicalX, region.logicalY,
      region.logicalX + region.logicalW, region.logicalY + region.logicalH);
    redoStack.push(current);
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.putImageData(region.data, region.logicalX * DPR, region.logicalY * DPR);
    ctx.restore();
    updateHistoryBtns();
  }

  function redo() {
    if (redoStack.length === 0) return;
    const region = redoStack.pop();
    const current = snapshotRegion(region.logicalX, region.logicalY,
      region.logicalX + region.logicalW, region.logicalY + region.logicalH);
    history.push(current);
    if (history.length > MAX_HISTORY) history.shift();
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.putImageData(region.data, region.logicalX * DPR, region.logicalY * DPR);
    ctx.restore();
    updateHistoryBtns();
  }

  function updateHistoryBtns() {
    undoBtn.disabled = history.length === 0;
    redoBtn.disabled = redoStack.length === 0;
  }

  /* ---------- drawing ---------- */
  function getLogicalCoords(e) {
    const rect = canvas.getBoundingClientRect();
    const scaleX = LOGICAL_WIDTH / rect.width;
    const scaleY = logicalHeight / rect.height;
    let cx, cy;
    if (e.touches && e.touches.length) { cx = e.touches[0].clientX; cy = e.touches[0].clientY; }
    else if (e.changedTouches && e.changedTouches.length) { cx = e.changedTouches[0].clientX; cy = e.changedTouches[0].clientY; }
    else { cx = e.clientX; cy = e.clientY; }
    return {
      x: Math.min(Math.max((cx - rect.left) * scaleX, 0), LOGICAL_WIDTH),
      y: Math.min(Math.max((cy - rect.top) * scaleY, 0), logicalHeight)
    };
  }

  function drawDot(x, y) {
    ctx.save();
    ctx.beginPath();
    ctx.arc(x, y, currentSize / 2, 0, Math.PI * 2);
    if (isErasing) {
      ctx.fillStyle = BOARD_COLOR;
      ctx.shadowColor = 'transparent';
    } else {
      ctx.fillStyle = currentColor;
      ctx.shadowColor = 'rgba(0,0,0,0.15)';
      ctx.shadowBlur = 3;
      ctx.shadowOffsetX = 1; ctx.shadowOffsetY = 1;
    }
    ctx.fill();
    ctx.restore();
  }

  function drawSegment(x0, y0, x1, y1) {
    ctx.save();
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.lineWidth = currentSize;
    if (isErasing) {
      ctx.strokeStyle = BOARD_COLOR;
      ctx.shadowColor = 'transparent';
    } else {
      ctx.strokeStyle = currentColor;
      ctx.shadowColor = 'rgba(0,0,0,0.18)';
      ctx.shadowBlur = 4;
      ctx.shadowOffsetX = 1; ctx.shadowOffsetY = 1;
    }
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    ctx.restore();
  }

  /* ---------- stroke handlers ---------- */
  function startStroke(e) {
    if (drawing) return;
    if (e.touches && e.touches.length > 1) return;
    e.preventDefault();
    drawing = true;
    const p = getLogicalCoords(e);
    lastX = p.x; lastY = p.y;
    strokeRegion = { x0: p.x, y0: p.y, x1: p.x, y1: p.y };
    drawDot(p.x, p.y);
  }

  function moveStroke(e) {
    if (!drawing) return;
    if (e.touches && e.touches.length > 1) return;
    e.preventDefault();
    const p = getLogicalCoords(e);
    ensureHeightForY(p.y);
    drawSegment(lastX, lastY, p.x, p.y);
    strokeRegion.x1 = p.x; strokeRegion.y1 = p.y;
    lastX = p.x; lastY = p.y;
  }

  function endStroke() {
    if (!drawing) return;
    drawing = false;
    if (strokeRegion) {
      const region = snapshotRegion(strokeRegion.x0, strokeRegion.y0, strokeRegion.x1, strokeRegion.y1);
      pushHistory(region);
      if (!isErasing) hasInk = true;
      strokeRegion = null;
    }
  }

  // Pointer events
  if (window.PointerEvent) {
    canvas.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      activePointerId = e.pointerId;
      canvas.setPointerCapture(e.pointerId);
      startStroke(e);
    });
    canvas.addEventListener('pointermove', (e) => {
      if (e.pointerId !== activePointerId) return;
      moveStroke(e);
    });
    canvas.addEventListener('pointerup', (e) => {
      if (e.pointerId === activePointerId) {
        canvas.releasePointerCapture(e.pointerId);
        activePointerId = null;
        endStroke();
      }
    });
    canvas.addEventListener('pointercancel', () => { activePointerId = null; endStroke(); });
  } else {
    canvas.addEventListener('touchstart', (e) => { if (e.touches.length === 1) { e.preventDefault(); startStroke(e); } }, { passive: false });
    canvas.addEventListener('touchmove',  (e) => { if (e.touches.length === 1) { e.preventDefault(); moveStroke(e); } }, { passive: false });
    canvas.addEventListener('touchend', endStroke);
    canvas.addEventListener('touchcancel', endStroke);
    canvas.addEventListener('mousedown', startStroke);
    canvas.addEventListener('mousemove', (e) => { if (drawing) moveStroke(e); });
    canvas.addEventListener('mouseup', endStroke);
    canvas.addEventListener('mouseleave', endStroke);
  }
  canvas.addEventListener('contextmenu', e => e.preventDefault());
  canvas.addEventListener('dragstart', e => e.preventDefault());

  /* ---------- UI wiring ---------- */
  function setErase(mode) {
    isErasing = mode;
    eraseBtn.classList.toggle('active', mode);
    drawBtn.classList.toggle('active', !mode);
  }
  drawBtn.addEventListener('click', () => setErase(false));
  eraseBtn.addEventListener('click', () => setErase(true));

  colorSwatches.forEach(s => {
    s.addEventListener('click', () => {
      colorSwatches.forEach(x => x.classList.remove('active'));
      s.classList.add('active');
      currentColor = s.dataset.color;
      if (isErasing) setErase(false);
    });
  });

  sizeSlider.addEventListener('input', e => {
    currentSize = parseFloat(e.target.value);
    sizeDisplay.textContent = currentSize % 1 === 0 ? currentSize : currentSize.toFixed(1);
  });

  undoBtn.addEventListener('click', undo);
  redoBtn.addEventListener('click', redo);

  paperSelect.addEventListener('change', e => {
    paperStyle = e.target.value;
    // Repaint paper, then restore ink on top (ink was captured before repaint)
    const ink = captureLogical();
    paintPaper();
    if (ink) restoreLogical(ink);
  });

  /* ---------- public API ---------- */
  function cropToInk() {
    const full = captureLogical();
    if (!full) return null;
    const { data, width, height } = full;
    let minX = width, minY = height, maxX = -1, maxY = -1;
    const pr = 249, pg = 247, pb = 242;
    for (let y = 0; y < height; y += 2) {
      for (let x = 0; x < width; x += 2) {
        const i = (y * width + x) * 4;
        if (data[i + 3] < 10) continue;
        const dr = data[i] - pr, dg = data[i+1] - pg, db = data[i+2] - pb;
        if (dr*dr + dg*dg + db*db > 900) {
          if (x < minX) minX = x;
          if (y < minY) minY = y;
          if (x > maxX) maxX = x;
          if (y > maxY) maxY = y;
        }
      }
    }
    if (maxX < 0) return null;
    const margin = 20;
    minX = Math.max(0, minX - margin);
    minY = Math.max(0, minY - margin);
    maxX = Math.min(width - 1, maxX + margin);
    maxY = Math.min(height - 1, maxY + margin);
    const cw = maxX - minX + 1;
    const ch = maxY - minY + 1;
    const off = document.createElement('canvas');
    off.width = cw;
    off.height = ch;
    const src = document.createElement('canvas');
    src.width = width; src.height = height;
    src.getContext('2d').putImageData(full, 0, 0);
    off.getContext('2d').drawImage(src, minX, minY, cw, ch, 0, 0, cw, ch);
    return off;
  }

  function getCroppedJpeg(quality) {
    quality = typeof quality === 'number' ? quality : 0.8;
    return new Promise((resolve) => {
      const cropped = cropToInk();
      if (!cropped) { resolve(null); return; }
      cropped.toBlob((blob) => resolve(blob), 'image/jpeg', quality);
    });
  }

  function clear() {
    history = [];
    redoStack = [];
    hasInk = false;
    paintPaper();
    updateHistoryBtns();
  }

  function setPaper(style) {
    paperStyle = style;
    paperSelect.value = style;
    const ink = captureLogical();
    paintPaper();
    if (ink) restoreLogical(ink);
  }

  function isEmpty() {
    return !hasInk;
  }

  // ---------- init ----------
  initCanvas();
  updateHistoryBtns();

  window.Whiteboard = { getCroppedJpeg, clear, setPaper, isEmpty };
})();