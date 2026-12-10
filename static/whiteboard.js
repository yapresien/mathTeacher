/* =========================================================================
   whiteboard.js — two-layer canvas (paper + ink).
   Exposes window.Whiteboard with:
     getCroppedJpeg(quality) -> Promise<Blob|null>
     clear()                 -> void
     setPaper(style)         -> void
     isEmpty()               -> boolean
   ========================================================================= */
(function () {
  'use strict';

  const canvas      = document.getElementById('boardCanvas');  // ink layer
  const paperCanvas = document.getElementById('paperCanvas');   // paper layer
  if (!canvas || !paperCanvas) { console.error('whiteboard.js: canvases not found'); return; }
  const ctx      = canvas.getContext('2d', { willReadFrequently: true });
  const paperCtx = paperCanvas.getContext('2d');

  const drawBtn      = document.getElementById('drawBtn');
  const eraseBtn     = document.getElementById('eraseBtn');
  const colorSwatches= document.querySelectorAll('.color-swatch');
  const sizeButtons  = document.querySelectorAll('.size-btn');
  const undoBtn      = document.getElementById('undoBtn');
  const redoBtn      = document.getElementById('redoBtn');
  const paperSelect  = document.getElementById('paperSelect');
  const sheetScroll  = document.getElementById('sheetScroll');

  const BOARD_COLOR     = '#f9f7f2';
  const INITIAL_WIDTH   = 900;
  const INITIAL_HEIGHT  = 1100;
  const GROW_STEP_X     = 600;
  const GROW_STEP_Y     = 600;
  const MAX_WIDTH       = 12000;
  const MAX_HEIGHT      = 20000;
  const DPR             = Math.min(window.devicePixelRatio || 1, 2);
  const MAX_HISTORY     = 40;

  let drawing = false;
  let isErasing = false;
  let lastX = 0, lastY = 0;
  let currentColor = '#1e1e2f';
  let currentSize = 4;
  let paperStyle = 'small-grid';
  let logicalWidth = INITIAL_WIDTH;
  let logicalHeight = INITIAL_HEIGHT;
  let history = [];
  let redoStack = [];
  let activePointerId = null;
  let strokeRegion = null;
  let hasInk = false;

  function sizeCanvasPair() {
    [canvas, paperCanvas].forEach(c => {
      c.width  = logicalWidth * DPR;
      c.height = logicalHeight * DPR;
      c.style.width  = logicalWidth + 'px';
      c.style.height = logicalHeight + 'px';
    });
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    paperCtx.setTransform(DPR, 0, 0, DPR, 0, 0);
  }

  function initCanvas() {
    sizeCanvasPair();
    paintPaper();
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
      for (let x = s; x < logicalWidth; x += s) { paperCtx.beginPath(); paperCtx.moveTo(x,0); paperCtx.lineTo(x,logicalHeight); paperCtx.stroke(); }
      for (let y = s; y < logicalHeight; y += s) { paperCtx.beginPath(); paperCtx.moveTo(0,y); paperCtx.lineTo(logicalWidth,y); paperCtx.stroke(); }
    } else if (paperStyle === 'big-grid') {
      const s = 60;
      for (let x = s; x < logicalWidth; x += s) { paperCtx.beginPath(); paperCtx.moveTo(x,0); paperCtx.lineTo(x,logicalHeight); paperCtx.stroke(); }
      for (let y = s; y < logicalHeight; y += s) { paperCtx.beginPath(); paperCtx.moveTo(0,y); paperCtx.lineTo(logicalWidth,y); paperCtx.stroke(); }
    } else if (paperStyle === 'ruled') {
      const s = 36;
      for (let y = s; y < logicalHeight; y += s) { paperCtx.beginPath(); paperCtx.moveTo(0,y); paperCtx.lineTo(logicalWidth,y); paperCtx.stroke(); }
    }
    paperCtx.restore();
  }

  function captureInk() {
    if (canvas.width === 0 || canvas.height === 0) return null;
    const off = document.createElement('canvas');
    off.width = logicalWidth;
    off.height = logicalHeight;
    off.getContext('2d').drawImage(canvas, 0, 0, canvas.width, canvas.height, 0, 0, logicalWidth, logicalHeight);
    return off.getContext('2d').getImageData(0, 0, logicalWidth, logicalHeight);
  }

  function restoreInk(imgData) {
    if (!imgData) return;
    const off = document.createElement('canvas');
    off.width = imgData.width;
    off.height = imgData.height;
    off.getContext('2d').putImageData(imgData, 0, 0);
    ctx.save();
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    ctx.drawImage(off, 0, 0, imgData.width, imgData.height);
    ctx.restore();
  }

  function ensureSizeFor(x, y) {
    let grew = false;
    let newW = logicalWidth, newH = logicalHeight;
    if (x > logicalWidth - GROW_STEP_X && logicalWidth < MAX_WIDTH)  { newW = Math.min(logicalWidth + GROW_STEP_X, MAX_WIDTH); grew = true; }
    if (y > logicalHeight - GROW_STEP_Y && logicalHeight < MAX_HEIGHT){ newH = Math.min(logicalHeight + GROW_STEP_Y, MAX_HEIGHT); grew = true; }
    if (!grew) return;

    const inkSnap = captureInk();
    logicalWidth = newW; logicalHeight = newH;
    sizeCanvasPair();
    paintPaper();
    if (inkSnap) restoreInk(inkSnap);
  }

  function snapshotRegion(x0, y0, x1, y1) {
    const minX = Math.max(0, Math.floor(Math.min(x0, x1)) - 12);
    const minY = Math.max(0, Math.floor(Math.min(y0, y1)) - 12);
    const maxX = Math.min(logicalWidth, Math.ceil(Math.max(x0, x1)) + 12);
    const maxY = Math.min(logicalHeight, Math.ceil(Math.max(y0, y1)) + 12);
    const w = Math.max(1, maxX - minX);
    const h = Math.max(1, maxY - minY);
    let data;
    try { data = ctx.getImageData(minX * DPR, minY * DPR, w * DPR, h * DPR); } catch (e) { return null; }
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
    ctx.save(); ctx.setTransform(1,0,0,1,0,0);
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
    ctx.save(); ctx.setTransform(1,0,0,1,0,0);
    ctx.putImageData(region.data, region.logicalX * DPR, region.logicalY * DPR);
    ctx.restore();
    updateHistoryBtns();
  }

  function updateHistoryBtns() {
    undoBtn.disabled = history.length === 0;
    redoBtn.disabled = redoStack.length === 0;
  }

  function getLogicalCoords(e) {
    const rect = canvas.getBoundingClientRect();
    const scaleX = logicalWidth / rect.width;
    const scaleY = logicalHeight / rect.height;
    let cx, cy;
    if (e.touches && e.touches.length) { cx = e.touches[0].clientX; cy = e.touches[0].clientY; }
    else if (e.changedTouches && e.changedTouches.length) { cx = e.changedTouches[0].clientX; cy = e.changedTouches[0].clientY; }
    else { cx = e.clientX; cy = e.clientY; }
    return {
      x: Math.min(Math.max((cx - rect.left) * scaleX, 0), logicalWidth),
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
      ctx.shadowBlur = 3; ctx.shadowOffsetX = 1; ctx.shadowOffsetY = 1;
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
      ctx.shadowBlur = 4; ctx.shadowOffsetX = 1; ctx.shadowOffsetY = 1;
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
    lastX = p.x; lastY = p.y;
    strokeRegion = { x0: p.x, y0: p.y, x1: p.x, y1: p.y };
    drawDot(p.x, p.y);
  }

  function moveStroke(e) {
    if (!drawing) return;
    if (e.touches && e.touches.length > 1) return;
    e.preventDefault();
    const p = getLogicalCoords(e);
    ensureSizeFor(p.x, p.y);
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

  let panning = false, panStartX = 0, panStartY = 0, panScrollLeft = 0, panScrollTop = 0, panPointerId = null, spaceHeld = false;
  sheetScroll.addEventListener('contextmenu', e => e.preventDefault());
  window.addEventListener('keydown', (e) => {
    if (e.code === 'Space' && !spaceHeld) {
      spaceHeld = true;
      sheetScroll.style.cursor = 'grab';
      const tag = (document.activeElement && document.activeElement.tagName) || '';
      if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') e.preventDefault();
    }
  });
  window.addEventListener('keyup', (e) => {
    if (e.code === 'Space') { spaceHeld = false; if (!panning) sheetScroll.style.cursor = ''; }
  });
  function startPan(e) {
    if (e.button === 2 && e.ctrlKey) return;
    const isRight = (e.button === 2), isMiddle = (e.button === 1), isSpaceLeft = (e.button === 0 && spaceHeld);
    if (!isRight && !isMiddle && !isSpaceLeft) return;
    e.preventDefault(); e.stopPropagation();
    panning = true; panPointerId = e.pointerId;
    panStartX = e.clientX; panStartY = e.clientY;
    panScrollLeft = sheetScroll.scrollLeft; panScrollTop = sheetScroll.scrollTop;
    sheetScroll.style.cursor = 'grabbing';
    try { sheetScroll.setPointerCapture(e.pointerId); } catch (_) {}
  }
  function movePan(e) {
    if (!panning || e.pointerId !== panPointerId) return;
    e.preventDefault();
    sheetScroll.scrollLeft = panScrollLeft - (e.clientX - panStartX);
    sheetScroll.scrollTop  = panScrollTop  - (e.clientY - panStartY);
  }
  function endPan(e) {
    if (!panning) return;
    if (e.pointerId !== undefined && e.pointerId !== panPointerId) return;
    panning = false; panPointerId = null;
    sheetScroll.style.cursor = spaceHeld ? 'grab' : '';
    try { sheetScroll.releasePointerCapture(e.pointerId); } catch (_) {}
  }
  sheetScroll.addEventListener('pointerdown', startPan);
  sheetScroll.addEventListener('pointermove', movePan);
  sheetScroll.addEventListener('pointerup', endPan);
  sheetScroll.addEventListener('pointercancel', endPan);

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

  sizeButtons.forEach(btn => {
    btn.addEventListener('click', () => {
      sizeButtons.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      currentSize = parseFloat(btn.dataset.size);
    });
  });

  undoBtn.addEventListener('click', undo);
  redoBtn.addEventListener('click', redo);

  paperSelect.addEventListener('change', e => setPaper(e.target.value));

  function cropBounds() {
    const full = captureInk();
    if (!full) return null;
    const { data, width, height } = full;
    let minX = width, minY = height, maxX = -1, maxY = -1;
    for (let y = 0; y < height; y += 2) {
      for (let x = 0; x < width; x += 2) {
        const i = (y * width + x) * 4;
        if (data[i + 3] < 10) continue;   // transparent = no ink
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
      }
    }
    if (maxX < 0) return null;
    const margin = 20;
    minX = Math.max(0, minX - margin);
    minY = Math.max(0, minY - margin);
    maxX = Math.min(width - 1, maxX + margin);
    maxY = Math.min(height - 1, maxY + margin);
    return { minX, minY, cw: maxX - minX + 1, ch: maxY - minY + 1 };
  }

  function getCroppedJpeg(quality) {
    quality = typeof quality === 'number' ? quality : 0.8;
    return new Promise((resolve) => {
      const b = cropBounds();
      if (!b) { resolve(null); return; }
      const { minX, minY, cw, ch } = b;

      const out = document.createElement('canvas');
      out.width = cw;
      out.height = ch;
      const octx = out.getContext('2d');

      // composite paper + ink at the crop rect
      octx.drawImage(paperCanvas, minX * DPR, minY * DPR, cw * DPR, ch * DPR, 0, 0, cw, ch);
      octx.drawImage(canvas,      minX * DPR, minY * DPR, cw * DPR, ch * DPR, 0, 0, cw, ch);

      out.toBlob((blob) => resolve(blob), 'image/jpeg', quality);
    });
  }

  function clear() {
    history = [];
    redoStack = [];
    hasInk = false;
    logicalWidth  = INITIAL_WIDTH;
    logicalHeight = INITIAL_HEIGHT;
    sizeCanvasPair();
    ctx.clearRect(0, 0, logicalWidth, logicalHeight);  // transparent ink
    paintPaper();
    updateHistoryBtns();
    if (sheetScroll) { sheetScroll.scrollLeft = 0; sheetScroll.scrollTop = 0; }
  }

  function setPaper(style) {
    paperStyle = style;
    paperSelect.value = style;
    paintPaper();   // only the paper layer changes — ink untouched
  }

  function isEmpty() { return !hasInk; }

  initCanvas();
  updateHistoryBtns();

  window.Whiteboard = { getCroppedJpeg, clear, setPaper, isEmpty };
})();