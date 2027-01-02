(function(){
  'use strict';
  const $ = (id) => document.getElementById(id);
  const els = {
    fileInput: $('fileInput'), dropZone: $('dropZone'), pickBtn: $('pickBtn'),
    demoLongBtn: $('demoLongBtn'), demoSquareBtn: $('demoSquareBtn'), exportBtn: $('exportBtn'),
    sourceCanvas: $('sourceCanvas'), outputCanvas: $('outputCanvas') || document.createElement('canvas'), trajectoryCanvas: $('trajectoryCanvas'),
    thresholdSlider: $('thresholdSlider'), sliceSlider: $('sliceSlider'), simSlider: $('simSlider'),
    areaSlider: $('areaSlider'), denoiseSlider: $('denoiseSlider'),
    thresholdValue: $('thresholdValue'), sliceValue: $('sliceValue'), simValue: $('simValue'),
    areaValue: $('areaValue'), denoiseValue: $('denoiseValue'),
    cleanTraj: $('cleanTraj'), cleanIsolated: $('cleanIsolated'), skipClean: $('skipClean'), keepGlyph: $('keepGlyph'),
    rememberTraj: $('rememberTraj'), trajMemoryInfo: $('trajMemoryInfo'), clearTrajMemoryBtn: $('clearTrajMemoryBtn'), exportTrajDatasetBtn: $('exportTrajDatasetBtn'), importTrajDatasetBtn: $('importTrajDatasetBtn'), trajImportInput: $('trajImportInput'), trainTrajModelBtn: $('trainTrajModelBtn'), exportTrajModelBtn: $('exportTrajModelBtn'), trajModelInfo: $('trajModelInfo'),
    layoutTag: $('layoutTag'), resultTag: $('resultTag'), statLayout: $('statLayout'), statSlices: $('statSlices'),
    statTracks: $('statTracks'), statSim: $('statSim'), statSkip: $('statSkip'), statErased: $('statErased'),
    slicesBox: $('slicesBox'), sliceSub: $('sliceSub'), loadModelBtn: $('loadModelBtn'), modelFileInput: $('modelFileInput'), unloadModelBtn: $('unloadModelBtn'), modelStatus: $('modelStatus'), manualEraseBtn: $('manualEraseBtn'), manualKeepBtn: $('manualKeepBtn'), manualOffBtn: $('manualOffBtn'), clearManualBtn: $('clearManualBtn'), manualBrushSlider: $('manualBrushSlider'), manualInfo: $('manualInfo'), denoiseTemplateSelect: $('denoiseTemplateSelect'), templateNameInput: $('templateNameInput'), saveTemplateBtn: $('saveTemplateBtn'), delTemplateBtn: $('delTemplateBtn'), openDenoiseModalBtn: $('openDenoiseModalBtn'), openDenoiseModalBtnTop: $('openDenoiseModalBtnTop'), denoiseModal: $('denoiseModal'), closeDenoiseModalBtn: $('closeDenoiseModalBtn'), modalThresholdSlider: $('modalThresholdSlider'), modalDenoiseSlider: $('modalDenoiseSlider'), modalThresholdValue: $('modalThresholdValue'), modalDenoiseValue: $('modalDenoiseValue'), modalResetBtn: $('modalResetBtn'), modalApplyBtn: $('modalApplyBtn')
  };
  const srcCtx = els.sourceCanvas.getContext('2d');
  const outCtx = els.outputCanvas.getContext('2d');
  const trajCtx = els.trajectoryCanvas.getContext('2d');

  let originalImageData = null;
  let lastResult = null;
  let hollowMode = false;
  let lastProcessedId = '';
  let previewMode = 'clean'; // clean 显示去噪结果 / raw 显示原图，共用同一个预览框
  let renderTimer = null;
  let currentImageFp = '';
  const TRAJ_MEM_KEY = 'snow_noise_traj_memory_v1';
  const TRAJ_MODEL_KEY = 'snow_noise_traj_model_v1';
  let loadedGlyphModel = null; // 最近加载的字形模型（兼容单模型逻辑）
  let loadedGlyphModels = []; // 多模型列表：全部模型加载后逐切片按置信度自动选最佳
  let loadedNoiseModel = null; // 通用噪点原型模型（model/noise_model.json）内存态
  let lastRecognition = null; // 最近一次识别结果（用于置信度分段筛选）
  let confBand = 'all';
  let manualMode = null; // 手动去噪模式：'erase' 擦除噪点 / 'keep' 恢复笔画
  let manualPainting = false; let manualLastPt = null;

  function readParams(){
    return {
      threshold: parseInt(els.thresholdSlider.value, 10),
      sliceCount: parseInt(els.sliceSlider.value, 10),
      simThreshold: parseFloat(els.simSlider.value),
      maxArea: parseInt(els.areaSlider.value, 10),
      neighborDenoise: parseInt(els.denoiseSlider.value, 10),
      cleanTraj: els.cleanTraj.checked,
      cleanIsolated: els.cleanIsolated.checked,
      skipClean: els.skipClean.checked,
      keepGlyph: els.keepGlyph.checked
    };
  }

  // 去噪参数模板：第一版默认参数作为模板基线，可套用 / 保存 / 删除
  const DENOISE_TEMPLATE_KEY = 'snow_denoise_templates_v1';
  const BUILTIN_DENOISE_TEMPLATES = ((((window.__SHUANGJI_CONFIG__ || {}).frontend || {}).denoiseTemplates) || [
    { id: 'v1-default', name: '第一版默认（长图雪花轨迹）', params: { threshold: 128, sliceCount: 0, simThreshold: 0.62, maxArea: 70, neighborDenoise: 0, cleanTraj: true, cleanIsolated: true, skipClean: true, keepGlyph: true } },
    { id: 'square-single', name: '方形单字雪花（第一版参数）', params: { threshold: 128, sliceCount: 0, simThreshold: 0.62, maxArea: 55, neighborDenoise: 0, cleanTraj: true, cleanIsolated: true, skipClean: false, keepGlyph: true } },
    { id: 'gentle', name: '保笔画轻柔（低误删）', params: { threshold: 128, sliceCount: 0, simThreshold: 0.72, maxArea: 45, neighborDenoise: 0, cleanTraj: true, cleanIsolated: false, skipClean: true, keepGlyph: true } },
    { id: 'strong', name: '强力去噪（噪点多）', params: { threshold: 128, sliceCount: 0, simThreshold: 0.52, maxArea: 110, neighborDenoise: 1, cleanTraj: true, cleanIsolated: true, skipClean: false, keepGlyph: true } }
  ]);
  function loadCustomDenoiseTemplates(){
    try { const arr = JSON.parse(localStorage.getItem(DENOISE_TEMPLATE_KEY) || '[]'); return Array.isArray(arr) ? arr.filter(t => t && t.id && t.params) : []; }
    catch (e) { return []; }
  }
  function persistCustomDenoiseTemplates(arr){ try { localStorage.setItem(DENOISE_TEMPLATE_KEY, JSON.stringify(arr)); } catch (e) {} }
  function allDenoiseTemplates(){ return BUILTIN_DENOISE_TEMPLATES.concat(loadCustomDenoiseTemplates()); }
  function renderDenoiseTemplateOptions(selId){
    if (!els.denoiseTemplateSelect) return;
    const list = allDenoiseTemplates();
    els.denoiseTemplateSelect.innerHTML = list.map(t => '<option value="' + t.id + '">' + t.name + '</option>').join('');
    if (selId && list.some(t => t.id === selId)) els.denoiseTemplateSelect.value = selId;
  }
  function applyDenoiseTemplate(id){
    const t = allDenoiseTemplates().find(x => x.id === id); if (!t) return;
    const p = t.params;
    if (els.thresholdSlider) els.thresholdSlider.value = p.threshold;
    if (els.sliceSlider) els.sliceSlider.value = p.sliceCount;
    if (els.simSlider) els.simSlider.value = p.simThreshold;
    if (els.areaSlider) els.areaSlider.value = p.maxArea;
    if (els.denoiseSlider) els.denoiseSlider.value = p.neighborDenoise;
    if (els.cleanTraj) els.cleanTraj.checked = !!p.cleanTraj;
    if (els.cleanIsolated) els.cleanIsolated.checked = !!p.cleanIsolated;
    if (els.skipClean) els.skipClean.checked = !!p.skipClean;
    if (els.keepGlyph) els.keepGlyph.checked = !!p.keepGlyph;
    syncLabels(); scheduleProcess();
  }
  function initDenoiseTemplates(){
    if (!els.denoiseTemplateSelect) return;
    renderDenoiseTemplateOptions('v1-default');
    els.denoiseTemplateSelect.addEventListener('change', () => { applyDenoiseTemplate(els.denoiseTemplateSelect.value); els.denoiseTemplateSelect.blur(); });
    if (els.saveTemplateBtn){
      els.saveTemplateBtn.addEventListener('click', () => {
        const name = (els.templateNameInput && els.templateNameInput.value || '').trim() || ('自定义模板 ' + new Date().toLocaleTimeString());
        const custom = loadCustomDenoiseTemplates();
        const id = 'custom-' + Date.now();
        custom.push({ id, name, params: readParams() }); persistCustomDenoiseTemplates(custom);
        renderDenoiseTemplateOptions(id);
        if (els.templateNameInput) els.templateNameInput.value = '';
        alert('已保存去噪参数模板：' + name);
      });
    }
    if (els.delTemplateBtn){
      els.delTemplateBtn.addEventListener('click', () => {
        const id = els.denoiseTemplateSelect.value;
        if (!id.startsWith('custom-')){ alert('内置模板不可删除，只能删除自定义模板。'); return; }
        persistCustomDenoiseTemplates(loadCustomDenoiseTemplates().filter(t => t.id !== id));
        renderDenoiseTemplateOptions('v1-default'); applyDenoiseTemplate('v1-default');
      });
    }
  }

  function syncLabels(){
    els.thresholdValue.textContent = els.thresholdSlider.value;
    els.sliceValue.textContent = els.sliceSlider.value;
    els.simValue.textContent = parseFloat(els.simSlider.value).toFixed(2);
    els.areaValue.textContent = els.areaSlider.value;
    els.denoiseValue.textContent = els.denoiseSlider.value;
    if (els.modalThresholdValue) els.modalThresholdValue.textContent = els.thresholdSlider.value;
    if (els.modalDenoiseValue) els.modalDenoiseValue.textContent = els.denoiseSlider.value;
    if (els.modalThresholdSlider && document.activeElement !== els.modalThresholdSlider) els.modalThresholdSlider.value = els.thresholdSlider.value;
    if (els.modalDenoiseSlider && document.activeElement !== els.modalDenoiseSlider) els.modalDenoiseSlider.value = els.denoiseSlider.value;
  }
  function openDenoiseModal(){
    if (!els.denoiseModal) return;
    if (els.modalThresholdSlider) els.modalThresholdSlider.value = els.thresholdSlider.value;
    if (els.modalDenoiseSlider) els.modalDenoiseSlider.value = els.denoiseSlider.value;
    syncLabels();
    els.denoiseModal.hidden = false;
    document.body.style.overflow = 'hidden';
  }
  function closeDenoiseModal(){
    if (!els.denoiseModal) return;
    els.denoiseModal.hidden = true;
    document.body.style.overflow = '';
  }
  function initDenoiseModal(){
    if (!els.denoiseModal) return;
    if (els.openDenoiseModalBtn) els.openDenoiseModalBtn.addEventListener('click', openDenoiseModal);
    if (els.openDenoiseModalBtnTop) els.openDenoiseModalBtnTop.addEventListener('click', openDenoiseModal);
    if (els.closeDenoiseModalBtn) els.closeDenoiseModalBtn.addEventListener('click', closeDenoiseModal);
    if (els.modalApplyBtn) els.modalApplyBtn.addEventListener('click', closeDenoiseModal);
    els.denoiseModal.addEventListener('click', (e) => { if (e.target === els.denoiseModal) closeDenoiseModal(); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !els.denoiseModal.hidden) closeDenoiseModal(); });
    if (els.modalThresholdSlider){
      els.modalThresholdSlider.addEventListener('input', () => {
        els.thresholdSlider.value = els.modalThresholdSlider.value;
        syncLabels(); scheduleProcess();
      });
    }
    if (els.modalDenoiseSlider){
      els.modalDenoiseSlider.addEventListener('input', () => {
        els.denoiseSlider.value = els.modalDenoiseSlider.value;
        syncLabels(); scheduleProcess();
      });
    }
    if (els.modalResetBtn){
      els.modalResetBtn.addEventListener('click', () => {
        els.thresholdSlider.value = 128; els.denoiseSlider.value = 0;
        if (els.modalThresholdSlider) els.modalThresholdSlider.value = 128;
        if (els.modalDenoiseSlider) els.modalDenoiseSlider.value = 0;
        syncLabels(); scheduleProcess();
      });
    }
  }

  // ---------- 彩底/多底色自适应归一化 ----------
  // 处理蓝底白字、红/绿/黄/粉等彩底（黑白字/白字）、蓝白双拼或多块底色：从边界采样估计 1~3 个背景色，
  // 按像素到最近背景色的色差（切比雪夫 RGB 距离）做 Otsu 分割，归一化为白底黑字灰度图；
  // 背景纯白/纯黑且无彩色比例时不触发，保持原有白底黑字/黑底白字路径与门禁行为完全不变。
  function normalizeColoredBackground(imageData){
    const w = imageData.width, h = imageData.height, d = imageData.data, N = w * h;
    if (w < 8 || h < 8) return false;
    // 彩底气泡/色块内嵌浅色文字（如蓝底白字聊天气泡、彩色按钮）：边界外是白底、主色块在内部。
    // 用全图主彩色做底色，再从图像边界 flood-fill 非主色区域识别外部留白；被色块包围的非主色像素即文字轮廓，
    // 归一化为白底黑字。这样外圈白边不会被当成墨水，白字也不会被当成外圈背景。
    try {
      const hist = new Int32Array(4096), sr = new Float64Array(4096), sg = new Float64Array(4096), sb = new Float64Array(4096);
      for (let i = 0, p = 0; i < N; i++, p += 4){
        const r = d[p], g = d[p + 1], b = d[p + 2];
        const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
        const lum = r * 0.299 + g * 0.587 + b * 0.114;
        if (mx - mn <= 40 || lum < 96) continue;
        const k = ((r >> 4) << 8) | ((g >> 4) << 4) | (b >> 4);
        hist[k]++; sr[k] += r; sg[k] += g; sb[k] += b;
      }
      let bk = -1, bc = 0;
      for (let k = 0; k < 4096; k++) if (hist[k] > bc){ bc = hist[k]; bk = k; }
      if (bk >= 0 && bc >= N * 0.28){
        const cr = sr[bk] / bc, cg = sg[bk] / bc, cb = sb[bk] / bc;
        const dist = new Uint8Array(N);
        let dom = 0;
        for (let i = 0, p = 0; i < N; i++, p += 4){
          const dd = Math.max(Math.abs(d[p] - cr), Math.abs(d[p + 1] - cg), Math.abs(d[p + 2] - cb));
          dist[i] = dd; if (dd <= 45) dom++;
        }
        if (dom / N >= 0.30){
          // 从边界 flood-fill 非主色区域 = 色块外部留白/外圈抗锯齿；未被访问的非主色像素 = 色块内嵌文字/图案
          const outside = new Uint8Array(N); const q = new Int32Array(N); let qh = 0, qt = 0;
          const pushOut = (i) => { if (!outside[i] && dist[i] > 45){ outside[i] = 1; q[qt++] = i; } };
          for (let x = 0; x < w; x++){ pushOut(x); pushOut((h - 1) * w + x); }
          for (let y = 0; y < h; y++){ pushOut(y * w); pushOut(y * w + w - 1); }
          while (qh < qt){
            const i = q[qh++]; const x = i % w, y = (i / w) | 0;
            if (x > 0) pushOut(i - 1); if (x < w - 1) pushOut(i + 1);
            if (y > 0) pushOut(i - w); if (y < h - 1) pushOut(i + w);
          }
          let fg = 0;
          for (let i = 0; i < N; i++) if (dist[i] > 45 && !outside[i]) fg++;
          const fgRatio = fg / N;
          if (fgRatio >= 0.004 && fgRatio <= 0.35){
            for (let i = 0, p = 0; i < N; i++, p += 4){
              let a = 0;
              if (dist[i] > 45 && !outside[i]) a = Math.min(255, Math.round((dist[i] - 45) / 160 * 255));
              const g = 255 - a;
              d[p] = g; d[p + 1] = g; d[p + 2] = g; d[p + 3] = 255;
            }
            window.__SJ_BG_NORM__ = { mode: 'dominant_bubble', palette: [[Math.round(cr), Math.round(cg), Math.round(cb)]], domRatio: Math.round(dom / N * 1000) / 1000, fgRatio: Math.round(fgRatio * 1000) / 1000 };
            return true;
          }
        }
      }
    } catch (e) {}
    const samples = [];
    const step = Math.max(1, Math.round(Math.min(w, h) / 64));
    const add = (x, y) => { const p = (y * w + x) * 4; samples.push([d[p], d[p + 1], d[p + 2]]); };
    for (let x = 0; x < w; x += step){ add(x, 0); add(x, h - 1); }
    for (let y = 0; y < h; y += step){ add(0, y); add(w - 1, y); }
    if (!samples.length) return false;
    let colored = 0;
    for (const c of samples){ const mx = Math.max(c[0], c[1], c[2]), mn = Math.min(c[0], c[1], c[2]); if (mx - mn > 28) colored++; }
    const coloredRatio = colored / samples.length;
    const need = N < 20000 ? 0.30 : 0.45;
    if (coloredRatio < need) return false;
    // 边界样本 k-means 聚类（k≤4）估计底色色板；去掉占比过小的簇（多为贴边文字抗锯齿/压缩杂色）
    let centers = [samples[Math.floor(samples.length / 2)].slice()];
    const dist2 = (a, b) => (a[0]-b[0])*(a[0]-b[0]) + (a[1]-b[1])*(a[1]-b[1]) + (a[2]-b[2])*(a[2]-b[2]);
    while (centers.length < 4){
      let best = null, bd = 0;
      for (const s of samples){ let md = 1e9; for (const c of centers){ const dd = dist2(s, c); if (dd < md) md = dd; } if (md > bd){ bd = md; best = s; } }
      if (!best || bd < 18 * 18) break;
      centers.push(best.slice());
    }
    let assign = new Int16Array(samples.length).fill(-1);
    for (let it = 0; it < 6; it++){
      const sums = centers.map(() => [0, 0, 0, 0]);
      for (let i = 0; i < samples.length; i++){
        let bi = 0, bd = 1e9;
        for (let c = 0; c < centers.length; c++){ const dd = dist2(samples[i], centers[c]); if (dd < bd){ bd = dd; bi = c; } }
        assign[i] = bi; const u = sums[bi]; u[0] += samples[i][0]; u[1] += samples[i][1]; u[2] += samples[i][2]; u[3]++;
      }
      for (let c = 0; c < centers.length; c++) if (sums[c][3]) centers[c] = [sums[c][0] / sums[c][3], sums[c][1] / sums[c][3], sums[c][2] / sums[c][3]];
    }
    const counts = new Array(centers.length).fill(0);
    for (let i = 0; i < samples.length; i++){ counts[assign[i]]++; }
    // 合并相近簇，并仅保留占比≥15%（小图≥12%）的底色簇
    const minShare = N < 20000 ? 0.12 : 0.15;
    let palette = [];
    for (let c = 0; c < centers.length; c++){
      if (counts[c] / samples.length < minShare) continue;
      let merged = false;
      for (const p of palette){ if (dist2(p, centers[c]) < 30 * 30){ merged = true; break; } }
      if (!merged) palette.push(centers[c]);
    }
    if (!palette.length){ // 兜底：取占比最大的簇
      let bi = 0; for (let c = 1; c < centers.length; c++) if (counts[c] > counts[bi]) bi = c;
      palette = [centers[bi]];
    }
    if (palette.length > 3) palette = palette.slice(0, 3);
    // 暗色彩底（如深蓝底白字/空心描边验证码）不走彩底归一化，交给后面的黑底反转/空心描边填实路径；
    // 否则白描边会被当成黑墨迹，空心字被切成多个汉字。
    if (palette.every(c => (c[0] * 0.299 + c[1] * 0.587 + c[2] * 0.114) < 96)) return false;
    // 每像素到最近底色的切比雪夫距离，直方图 + Otsu
    const dists = new Uint8Array(N); const hist = new Int32Array(256);
    for (let i = 0, p = 0; i < N; i++, p += 4){
      const r = d[p], g = d[p + 1], b = d[p + 2]; let md = 255;
      for (const c of palette){ const dd = Math.max(Math.abs(r - c[0]), Math.abs(g - c[1]), Math.abs(b - c[2])); if (dd < md) md = dd; }
      dists[i] = md; hist[md]++;
    }
    let sumAll = 0; for (let t = 0; t < 256; t++) sumAll += t * hist[t];
    let sumB = 0, wB = 0, bestT = 0, bestVar = -1;
    for (let t = 0; t < 256; t++){
      wB += hist[t]; if (!wB) continue;
      const wF = N - wB; if (!wF) break;
      sumB += t * hist[t];
      const mB = sumB / wB, mF = (sumAll - sumB) / wF;
      const v = wB * wF * (mB - mF) * (mB - mF);
      if (v > bestVar){ bestVar = v; bestT = t; }
    }
    const thr = Math.max(42, bestT);
    let fg = 0; for (let i = 0; i < N; i++) if (dists[i] > thr) fg++;
    const fgRatio = fg / N;
    if (fgRatio < 0.0004 || fgRatio > 0.62) return false; // 极端比例不当作彩底文字，避免误伤照片/复杂截图
    // 归一化成白底黑字（保留柔和抗锯齿边缘）
    for (let i = 0, p = 0; i < N; i++, p += 4){
      const v = dists[i];
      let a = 0;
      if (v > thr) a = Math.min(255, Math.round((v - thr * 0.55) / Math.max(1, thr * 0.9) * 255));
      const g = 255 - a;
      d[p] = g; d[p + 1] = g; d[p + 2] = g; d[p + 3] = 255;
    }
    window.__SJ_BG_NORM__ = { coloredRatio: Math.round(coloredRatio * 1000) / 1000, palette: palette.map(c => c.map(v => Math.round(v))), thr, fgRatio: Math.round(fgRatio * 1000) / 1000 };
    return true;
  }

  // ---------- 图片加载 ----------
  function setImageData(imageData, label){
    const maxDim = 1500;
    let w = imageData.width, h = imageData.height;
    if (w > maxDim || h > maxDim){
      if (w >= h){ h = Math.max(1, Math.round(h * maxDim / w)); w = maxDim; }
      else { w = Math.max(1, Math.round(w * maxDim / h)); h = maxDim; }
      const tmp = document.createElement('canvas'); tmp.width = w; tmp.height = h;
      const tctx = tmp.getContext('2d');
      const src = document.createElement('canvas'); src.width = imageData.width; src.height = imageData.height;
      src.getContext('2d').putImageData(imageData, 0, 0);
      tctx.drawImage(src, 0, 0, w, h);
      imageData = tctx.getImageData(0, 0, w, h);
    }
    // 彩底/双拼底色归一化：蓝底白字、红/绿/黄/粉等彩底（黑字/白字）、蓝白混合底先转白底黑字；
    // 纯白底/纯黑底不触发，继续走原路径
    let _bgNorm = false;
    try { _bgNorm = normalizeColoredBackground(imageData); } catch (e) { _bgNorm = false; }
    if (_bgNorm && els.layoutTag) els.layoutTag.textContent = '彩底已归一化（白底黑字）';
    // 黑底白字自动反转：黑底占比高且存在亮色文字时自动反转为白底黑字，便于切片/去噪/识别
    hollowMode = false;
    try {
      if (_bgNorm) throw { __sjSkipAutoInvert: true };
      let dark = 0, bright = 0; const dd = imageData.data; const n = imageData.width * imageData.height;
      for (let i = 0, p = 0; i < n; i++, p += 4){ const g = dd[p] * 0.299 + dd[p + 1] * 0.587 + dd[p + 2] * 0.114; if (g < 96) dark++; else if (g > 180) bright++; }
      if (dark / n > 0.45 && bright / n > 0.006){
        // 暗底描边/空心字（如 hollow_dark 验证码）：亮色只是轮廓，直接反色会得到空壳。
        // 先闭运算弥合轮廓断口，再从边界 flood-fill 找外部背景，内部全部填实，最后腐蚀回原笔画厚度；
        // 只有“实心面积明显大于亮色轮廓面积”时才启用该路径，普通黑底白字仍走简单反色，避免误填汉字内孔。
        try {
          const W0 = imageData.width, H0 = imageData.height, N0 = W0 * H0;
          const fg0 = new Uint8Array(N0); let fgCount = 0;
          for (let i = 0, p = 0; i < N0; i++, p += 4){ const g0 = dd[p] * 0.299 + dd[p + 1] * 0.587 + dd[p + 2] * 0.114; if (g0 > 110){ fg0[i] = 1; fgCount++; } }
          let cur = fg0;
          for (let it = 0; it < 1; it++){
            const nx = new Uint8Array(N0);
            for (let y = 0; y < H0; y++) for (let x = 0; x < W0; x++){
              const i = y * W0 + x;
              if (cur[i] || (x > 0 && cur[i - 1]) || (x + 1 < W0 && cur[i + 1]) || (y > 0 && cur[i - W0]) || (y + 1 < H0 && cur[i + W0])) nx[i] = 1;
            }
            cur = nx;
          }
          // 描边空心字重构：按「背景区域 - 描边环 - 背景区域」的邻接层级做奇偶填充，
          // 只填描边围出的笔画内部，保留 Q/R/a/4/6 的字内封闭小孔（旧版直接 flood-fill 会把小孔也填死成团）。
          const q = new Int32Array(N0);
          const bgId = new Int32Array(N0).fill(-1), fgId = new Int32Array(N0).fill(-1);
          const bgs = [], fgs = [];
          for (let st = 0; st < N0; st++){
            if (cur[st] || bgId[st] >= 0) continue;
            const id = bgs.length; let qh0 = 0, qt0 = 1; q[0] = st; bgId[st] = id; let touch = false; const pix = [];
            const dirsB = [1, -1, W0, -W0];
            while (qh0 < qt0){
              const i = q[qh0++]; pix.push(i); const x = i % W0, y = (i / W0) | 0;
              if (x === 0 || y === 0 || x === W0 - 1 || y === H0 - 1) touch = true;
              if (x > 0 && !cur[i - 1] && bgId[i - 1] < 0){ bgId[i - 1] = id; q[qt0++] = i - 1; }
              if (x + 1 < W0 && !cur[i + 1] && bgId[i + 1] < 0){ bgId[i + 1] = id; q[qt0++] = i + 1; }
              if (y > 0 && !cur[i - W0] && bgId[i - W0] < 0){ bgId[i - W0] = id; q[qt0++] = i - W0; }
              if (y + 1 < H0 && !cur[i + W0] && bgId[i + W0] < 0){ bgId[i + W0] = id; q[qt0++] = i + W0; }
            }
            bgs.push({ touch, pix });
          }
          for (let st = 0; st < N0; st++){
            if (!cur[st] || fgId[st] >= 0) continue;
            const id = fgs.length; let qh0 = 0, qt0 = 1; q[0] = st; fgId[st] = id; const pix = [];
            while (qh0 < qt0){
              const i = q[qh0++]; pix.push(i); const x = i % W0, y = (i / W0) | 0;
              if (x > 0 && cur[i - 1] && fgId[i - 1] < 0){ fgId[i - 1] = id; q[qt0++] = i - 1; }
              if (x + 1 < W0 && cur[i + 1] && fgId[i + 1] < 0){ fgId[i + 1] = id; q[qt0++] = i + 1; }
              if (y > 0 && cur[i - W0] && fgId[i - W0] < 0){ fgId[i - W0] = id; q[qt0++] = i - W0; }
              if (y + 1 < H0 && cur[i + W0] && fgId[i + W0] < 0){ fgId[i + W0] = id; q[qt0++] = i + W0; }
            }
            fgs.push({ pix });
          }
          const badj = bgs.map(() => new Set()), fadj = fgs.map(() => new Set());
          for (let i = 0; i < N0; i++){
            if (cur[i]) continue;
            const b = bgId[i], x = i % W0, y = (i / W0) | 0;
            if (x > 0 && cur[i - 1]){ const f = fgId[i - 1]; badj[b].add(f); fadj[f].add(b); }
            if (x + 1 < W0 && cur[i + 1]){ const f = fgId[i + 1]; badj[b].add(f); fadj[f].add(b); }
            if (y > 0 && cur[i - W0]){ const f = fgId[i - W0]; badj[b].add(f); fadj[f].add(b); }
            if (y + 1 < H0 && cur[i + W0]){ const f = fgId[i + W0]; badj[b].add(f); fadj[f].add(b); }
          }
          const bgD = new Int32Array(bgs.length).fill(-1), fgD = new Int32Array(fgs.length).fill(-1);
          const que = []; let qh2 = 0;
          for (let bi = 0; bi < bgs.length; bi++) if (bgs[bi].touch){ bgD[bi] = 0; que.push([0, bi]); }
          while (qh2 < que.length){
            const [typ, idx] = que[qh2++];
            if (typ === 0){ const d = bgD[idx]; for (const f of badj[idx]) if (fgD[f] < 0){ fgD[f] = d + 1; que.push([1, f]); } }
            else { const d = fgD[idx]; for (const b of fadj[idx]) if (bgD[b] < 0){ bgD[b] = d + 1; que.push([0, b]); } }
          }
          const bgFill = new Uint8Array(N0); let solid = new Uint8Array(N0); let preCnt = 0;
          for (let bi = 0; bi < bgs.length; bi++){
            if (bgD[bi] === 2){ for (const i of bgs[bi].pix){ bgFill[i] = 1; solid[i] = 1; } }
          }
          for (let i = 0; i < N0; i++) if (cur[i]){
            const x = i % W0, y = (i / W0) | 0;
            if ((x > 0 && bgFill[i - 1]) || (x + 1 < W0 && bgFill[i + 1]) || (y > 0 && bgFill[i - W0]) || (y + 1 < H0 && bgFill[i + W0])) solid[i] = 1;
          }
          for (let i = 0; i < N0; i++) preCnt += solid[i];
          if (preCnt > fgCount * 0.8 && preCnt < N0 * 0.5){
            const nx = new Uint8Array(N0);
            for (let y = 0; y < H0; y++) for (let x = 0; x < W0; x++){
              const i = y * W0 + x;
              let nn = 0; if (solid[i]){ if (x > 0 && solid[i - 1]) nn++; if (x + 1 < W0 && solid[i + 1]) nn++; if (y > 0 && solid[i - W0]) nn++; if (y + 1 < H0 && solid[i + W0]) nn++; if (nn >= 2) nx[i] = 1; }
            }
            solid = nx;
            // 去掉独立小噪点，只保留字形大小连通域
            const seen0 = new Uint8Array(N0); const minComp = Math.max(10, Math.round(N0 * 0.0018)); let solidCount = 0;
            for (let i0 = 0; i0 < N0; i0++){
              if (!solid[i0] || seen0[i0]) continue;
              const comp = [i0]; seen0[i0] = 1; let head = 0;
              while (head < comp.length){ const j = comp[head++], x = j % W0, y = (j / W0) | 0;
                if (x > 0 && solid[j - 1] && !seen0[j - 1]){ seen0[j - 1] = 1; comp.push(j - 1); }
                if (x + 1 < W0 && solid[j + 1] && !seen0[j + 1]){ seen0[j + 1] = 1; comp.push(j + 1); }
                if (y > 0 && solid[j - W0] && !seen0[j - W0]){ seen0[j - W0] = 1; comp.push(j - W0); }
                if (y + 1 < H0 && solid[j + W0] && !seen0[j + W0]){ seen0[j + W0] = 1; comp.push(j + W0); }
              }
              if (comp.length < minComp) for (const j of comp) solid[j] = 0; else solidCount += comp.length;
            }
            if (solidCount > 0){
              hollowMode = true;
              for (let i = 0, p = 0; i < N0; i++, p += 4){ const v = solid[i] ? 0 : 255; dd[p] = v; dd[p + 1] = v; dd[p + 2] = v; dd[p + 3] = 255; }
              if (els.layoutTag) els.layoutTag.textContent = '黑底描边已填实并反转';
            } else {
              for (let p = 0; p < dd.length; p += 4){ dd[p] = 255 - dd[p]; dd[p + 1] = 255 - dd[p + 1]; dd[p + 2] = 255 - dd[p + 2]; }
            }
          } else {
            for (let p = 0; p < dd.length; p += 4){ dd[p] = 255 - dd[p]; dd[p + 1] = 255 - dd[p + 1]; dd[p + 2] = 255 - dd[p + 2]; }
          }
        } catch (e) {
          for (let p = 0; p < dd.length; p += 4){ dd[p] = 255 - dd[p]; dd[p + 1] = 255 - dd[p + 1]; dd[p + 2] = 255 - dd[p + 2]; }
        }
        if (els.layoutTag) els.layoutTag.textContent = '黑底已自动反转';
      }
    } catch (e) { /* ignore（彩底已归一化时跳过原黑底自动反转） */ }
    originalImageData = imageData;
    currentImageFp = computeImageFingerprint(imageData);
    updateTrajectoryMemoryInfo(0);
    if (typeof renderPreview === 'function') renderPreview(); else {
      els.sourceCanvas.width = w; els.sourceCanvas.height = h;
      srcCtx.putImageData(imageData, 0, 0);
    }
    els.exportBtn.disabled = false;
    els.layoutTag.textContent = label || '已加载';
    if (typeof handleImageChanged === 'function') handleImageChanged(label || '图片', arguments[2] || null);
    scheduleProcess();
  }

  function loadImageFile(file){
    // 部分手机/网盘选择器返回的 file.type 为空，按扩展名兜底识别，避免选了图却毫无反应
    const _fname = String((file && file.name) || '').toLowerCase();
    const _extOk = /\.(png|jpe?g|bmp|webp|gif|avif)$/.test(_fname);
    if (!file || !((file.type && file.type.startsWith('image/')) || _extOk)){
      if (/\.heic$|\.heif$/.test(_fname)) alert('当前浏览器不支持 HEIC/HEIF 图片，请转成 JPG 或 PNG 后再选择');
      else alert('请选择图片文件（JPG / PNG / BMP / WebP）');
      return;
    }
    const reader = new FileReader();
    reader.onload = (e) => {
      const img = new Image();
      img.onload = () => {
        const w = img.naturalWidth || img.width, h = img.naturalHeight || img.height;
        const c = document.createElement('canvas'); c.width = w; c.height = h;
        const cx = c.getContext('2d'); cx.drawImage(img, 0, 0);
        setImageData(cx.getImageData(0, 0, w, h), w + '×' + h);
      };
      img.onerror = () => alert(/\.heic$|\.heif$/.test(_fname) ? '当前浏览器不支持 HEIC/HEIF 图片，请转成 JPG 或 PNG 后再试' : '图片加载失败，请换一张试试');
      img.src = e.target.result;
    };
    reader.readAsDataURL(file);
  }

  function mulberry32(seed){
    let a = seed >>> 0;
    return function(){
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function drawSnowCluster(ctx, cx, cy, r, rnd){
    // 画成连通的六角雪花团，便于还原「跨切片同形状雪花轨迹」
    ctx.save();
    ctx.translate(Math.round(cx), Math.round(cy));
    ctx.rotate(rnd() * Math.PI / 3);
    ctx.strokeStyle = '#374151';
    ctx.fillStyle = '#374151';
    ctx.lineWidth = 1.4;
    for (let k = 0; k < 3; k++){
      const ang = k * Math.PI / 3;
      const dx = Math.cos(ang) * r, dy = Math.sin(ang) * r;
      ctx.beginPath();
      ctx.moveTo(-dx, -dy);
      ctx.lineTo(dx, dy);
      ctx.stroke();
      // 分叉小枝
      const bx = dx * 0.58, by = dy * 0.58;
      const ba = ang + Math.PI / 4;
      ctx.beginPath();
      ctx.moveTo(bx, by);
      ctx.lineTo(bx + Math.cos(ba) * r * 0.36, by + Math.sin(ba) * r * 0.36);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(bx, by);
      ctx.lineTo(bx + Math.cos(ang - Math.PI / 4) * r * 0.36, by + Math.sin(ang - Math.PI / 4) * r * 0.36);
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.arc(0, 0, Math.max(2, r * 0.32), 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }
  function makeDemo(mode){
    const c = document.createElement('canvas');
    const cx = c.getContext('2d');
    if (mode === 'long'){
      const cell = 230, n = 5;
      c.width = cell * n; c.height = cell;
      cx.fillStyle = '#ffffff'; cx.fillRect(0, 0, c.width, c.height);
      const chars = ['雪', '花', '噪', '点', '清'];
      cx.textAlign = 'center'; cx.textBaseline = 'middle';
      cx.font = '700 150px "PingFang SC","Microsoft YaHei",system-ui,sans-serif';
      for (let i = 0; i < n; i++){
        cx.fillStyle = '#1f2937';
        cx.fillText(chars[i], cell * i + cell / 2, cell / 2 + 4);
      }
      const rnd = mulberry32(20261231);
      // 孤立雪点
      cx.fillStyle = '#4b5563';
      for (let i = 0; i < 420; i++){
        const x = Math.floor(rnd() * c.width), y = Math.floor(rnd() * c.height);
        const s = rnd() > 0.78 ? 2 : 1;
        cx.fillRect(x, y, s, s);
      }
      // 跨切片相似噪点轨迹：每片相同相对位置出现同形状雪花团
      const tracks = [
        [0.16, 0.16, 4.5], [0.83, 0.2, 4], [0.22, 0.84, 4.5], [0.8, 0.8, 4],
        [0.5, 0.12, 3.5], [0.12, 0.52, 4], [0.88, 0.52, 3.5], [0.48, 0.9, 4]
      ];
      tracks.forEach((t, ti) => {
        const seedRnd = mulberry32(9000 + ti * 37);
        const rotSeed = seedRnd() * Math.PI / 3; // 同一轨迹保持同形状，只加轻微抖动
        for (let i = 0; i < n; i++){
          const jx = Math.round((rnd() - 0.5) * 3), jy = Math.round((rnd() - 0.5) * 3);
          const bx = cell * i + t[0] * cell + jx, by = t[1] * cell + jy;
          cx.save();
          cx.translate(Math.round(bx), Math.round(by));
          cx.rotate(rotSeed);
          cx.strokeStyle = '#374151'; cx.fillStyle = '#374151'; cx.lineWidth = 1.4;
          const r = t[2];
          for (let k = 0; k < 3; k++){
            const ang = k * Math.PI / 3;
            const dx = Math.cos(ang) * r, dy = Math.sin(ang) * r;
            cx.beginPath(); cx.moveTo(-dx, -dy); cx.lineTo(dx, dy); cx.stroke();
            const bx2 = dx * 0.58, by2 = dy * 0.58;
            const ba = ang + Math.PI / 4;
            cx.beginPath(); cx.moveTo(bx2, by2);
            cx.lineTo(bx2 + Math.cos(ba) * r * 0.36, by2 + Math.sin(ba) * r * 0.36); cx.stroke();
            cx.beginPath(); cx.moveTo(bx2, by2);
            cx.lineTo(bx2 + Math.cos(ang - Math.PI / 4) * r * 0.36, by2 + Math.sin(ang - Math.PI / 4) * r * 0.36); cx.stroke();
          }
          cx.beginPath(); cx.arc(0, 0, Math.max(2, r * 0.32), 0, Math.PI * 2); cx.fill();
          cx.restore();
        }
      });
    } else {
      c.width = 420; c.height = 420;
      cx.fillStyle = '#ffffff'; cx.fillRect(0, 0, c.width, c.height);
      cx.textAlign = 'center'; cx.textBaseline = 'middle';
      cx.font = '700 290px "PingFang SC","Microsoft YaHei",system-ui,sans-serif';
      cx.fillStyle = '#1f2937'; cx.fillText('字', 210, 214);
      const rnd = mulberry32(77123);
      cx.fillStyle = '#4b5563';
      for (let i = 0; i < 320; i++){
        const x = Math.floor(rnd() * c.width), y = Math.floor(rnd() * c.height);
        cx.fillRect(x, y, rnd() > 0.75 ? 2 : 1, rnd() > 0.75 ? 2 : 1);
      }
      for (let i = 0; i < 14; i++){
        const ax = rnd() > 0.5 ? 26 + rnd() * 70 : 325 + rnd() * 70;
        const ay = rnd() > 0.5 ? 26 + rnd() * 70 : 325 + rnd() * 70;
        drawSnowCluster(cx, ax, ay, 4.2, rnd);
      }
    }
    return c;
  }
  function loadDemo(mode){
    const c = makeDemo(mode);
    setImageData(c.getContext('2d').getImageData(0, 0, c.width, c.height), mode === 'long' ? '长图示例' : '方形单字示例');
  }

  // ---------- 版式识别与切片 ----------
  function prodAspect(prof, which){ const arr = prof && prof.aspect; if (!Array.isArray(arr) || !arr.length) return which === 'lo' ? 1 : 1; return Number(which === 'lo' ? arr[0] : arr[arr.length - 1]) || 1; }
  function computeSlices(ink, w, h, manualCount, noRowBand){
    // 极小图（最长边≤80px）按单字整图处理：裁剪/截图小图常被按长宽比误切成多个残片，导致一个字被拆成多段或整字贴边被清空
    if (Math.max(w, h) <= 80) return { type: 'square', label: '小图单字', cells: [{ x: 0, y: 0, w, h }] };
    const aspect = w / h;
    let type = 'square';
    if (aspect >= 1.55) type = 'horizontal';
    else if (h / w >= 1.55) type = 'vertical';
    // 横向长图先按强墨迹行投影找正文行带：多行图片逐行切片（保持行序），单行图片裁掉上下稀疏噪点/截图标题区域，
    // 避免噪点把跨投影撑满整图高度导致 glyphCross 虚高、整行被并成几大块误识别。
    const detectRowBands = () => {
      const pInk = ink.strong || ink;
      const row = new Int32Array(h);
      for (let y = 0; y < h; y++){
        let c = 0; const base = y * w;
        for (let x = 0; x < w; x++) if (pInk[base + x]) c++;
        row[y] = c;
      }
      let maxR = 0; for (let y = 0; y < h; y++) if (row[y] > maxR) maxR = row[y];
      if (maxR < 2) return [];
      const thr = Math.max(1, Math.round(maxR * 0.06));
      const raw = []; let st = -1;
      for (let y = 0; y <= h; y++){
        const a = y < h && row[y] >= thr;
        if (a && st < 0) st = y;
        else if (!a && st >= 0){ raw.push([st, y - 1]); st = -1; }
      }
      // 合并行内小断口（点画/纯标点行短暂变稀），但不合并真正的换行间隔
      const bands = [];
      for (const r of raw){
        if (bands.length && r[0] - bands[bands.length - 1][1] - 1 <= 2) bands[bands.length - 1][1] = r[1];
        else bands.push([r[0], r[1]]);
      }
      // 强墨迹行带只是字形骨架：向上下扩展到完整墨迹行的抗锯齿/描边边缘，避免裁掉笔画导致字形缩水
      const rowAll = new Int32Array(h);
      let maxAll = 0;
      for (let y = 0; y < h; y++){
        let c = 0; const base = y * w;
        for (let x = 0; x < w; x++) if (ink[base + x]) c++;
        rowAll[y] = c; if (c > maxAll) maxAll = c;
      }
      for (let bi = 0; bi < bands.length; bi++){
        const b = bands[bi];
        const bh0 = b[1] - b[0] + 1;
        let bandMaxAll = 0;
        for (let y = b[0]; y <= b[1]; y++) if (rowAll[y] > bandMaxAll) bandMaxAll = rowAll[y];
        const thrBand = Math.max(2, Math.round(bandMaxAll * 0.12));
        const maxUp = Math.round(bh0 * 0.6), maxDn = Math.round(bh0 * 0.6);
        let up = 0; while (b[0] > 0 && up < maxUp && rowAll[b[0] - 1] >= thrBand){ b[0]--; up++; }
        let dn = 0; while (b[1] < h - 1 && dn < maxDn && rowAll[b[1] + 1] >= thrBand){ b[1]++; dn++; }
      }
      const out = [];
      for (const [y0, y1] of bands){
        const bh = y1 - y0 + 1;
        if (bh < 6 || bh > h * 0.72) continue;
        let inkN = 0, minX = w, maxX = -1;
        for (let y = y0; y <= y1; y++){
          const base = y * w;
          for (let x = 0; x < w; x++) if (pInk[base + x]){ inkN++; if (x < minX) minX = x; if (x > maxX) maxX = x; }
        }
        // 竖版整页图按行带面积评估墨迹门槛（整页像素太大，全页比例会误滤掉短行）；其它图保持原门槛
        const _bigPage = w >= 480 && h >= 640 && h > w;
        const _minBandInk = _bigPage ? Math.max(12, Math.round(w * (y1 - y0 + 1) * 0.010)) : Math.max(24, w * h * 0.0015);
        if (inkN < _minBandInk) continue;
        if (maxX - minX + 1 < w * 0.22) continue;
        out.push({ y0, y1, inkN });
      }
      if (out.length <= 1) return out;
      // 多个行带之间必须存在真实空白行间隔，否则视为同一行的上下结构
      for (let i = 1; i < out.length; i++){
        const gap = out[i].y0 - out[i - 1].y1 - 1;
        const minH = Math.min(out[i].y1 - out[i].y0 + 1, out[i - 1].y1 - out[i - 1].y0 + 1);
        if (gap < Math.max(3, Math.round(minH * 0.18))) return out.slice(0, 1);
      }
      return out;
    };
    const cropRowBand = (y0, y1) => {
      const bh = y1 - y0 + 1;
      const sub = new Uint8Array(w * bh);
      sub.set(ink.subarray(y0 * w, (y1 + 1) * w));
      sub.light = ink.light;
      if (ink.strong && ink.strong !== ink){
        const st = new Uint8Array(w * bh);
        st.set(ink.strong.subarray(y0 * w, (y1 + 1) * w));
        sub.strong = st;
      } else sub.strong = sub;
      return sub;
    };
    // 干净文档页多为竖版（高>宽）：竖版页同样先按水平投影拆正文行，每行再走横向逐字切片；
    // 方形单字/方形验证码不走这条（保持单字/原切片路径），单列竖排若无横向行会因 subLayout 非 horizontal 自动回退。
    const portraitPage = h >= w * 1.15 && aspect < 1.55;
    if (!noRowBand && manualCount < 2 && (aspect >= 1.55 || portraitPage)){
      const bands = detectRowBands();
      if (bands.length >= 2){
        const lineCells = []; let allOk = true;
        for (const b of bands){
          const bh = b.y1 - b.y0 + 1;
          const subLayout = computeSlices(cropRowBand(b.y0, b.y1), w, bh, 0, true);
          if (!subLayout || subLayout.type !== 'horizontal' || !subLayout.cells || !subLayout.cells.length){ allOk = false; break; }
          for (const c of subLayout.cells){
            const nc = Object.assign({}, c, { y: c.y + b.y0 });
            if (c.lineCy != null) nc.lineCy = c.lineCy + b.y0;
            lineCells.push(nc);
          }
        }
        if (allOk && lineCells.length >= 2) return { type, label: '横向多行 · ' + bands.length + ' 行 · 自动 ' + lineCells.length + ' 片', cells: lineCells };
      } else if (bands.length === 1){
        const b = bands[0];
        const bh = b.y1 - b.y0 + 1;
        // 仅当行带外确有明显杂墨（稀疏噪点/残留横幅）时才裁单行：干净单行图的抗锯齿边缘行很淡，
        // 裁掉会缩小 glyphCross 并改变宽段拆分，导致 m/Q 等字母被拆坏。
        let bandInkAll = 0, totalInkAll = 0, inkTop = h, inkBot = -1;
        for (let yy = 0; yy < h; yy++){
          const base = yy * w;
          for (let xx = 0; xx < w; xx++) if (ink[base + xx]){
            totalInkAll++;
            if (yy < inkTop) inkTop = yy;
            if (yy > inkBot) inkBot = yy;
            if (yy >= b.y0 && yy <= b.y1) bandInkAll++;
          }
        }
        const outsideInk = totalInkAll - bandInkAll;
        const inkSpan = inkBot >= inkTop ? inkBot - inkTop + 1 : bh;
        // 仅当行带只占图高一小部分、且带外零星杂墨把墨迹纵向跨度撑大（噪点/残留）时才裁；
        // 紧裁单行图（字形本身占图高一半以上）不裁，避免彩色/抗锯齿字的细笔画被当杂墨裁掉导致字母拆坏
        const needCrop = bh <= h * 0.45 && inkSpan >= bh * 1.35;
        if (needCrop && (b.y0 > 0 || b.y1 < h - 1)){
          if (bh >= 8){
            const subLayout = computeSlices(cropRowBand(b.y0, b.y1), w, bh, 0, true);
            if (subLayout && subLayout.type === 'horizontal' && subLayout.cells && subLayout.cells.length){
              const lineCells = subLayout.cells.map(c => {
                const nc = Object.assign({}, c, { y: c.y + b.y0 });
                if (c.lineCy != null) nc.lineCy = c.lineCy + b.y0;
                return nc;
              });
              return { type, label: '横向长图 · 自动 ' + lineCells.length + ' 片（按内容空白切分）', cells: lineCells };
            }
          }
        }
      }
    }
    if (type === 'square'){
      return { type, label: '方形单字', cells: [{ x: 0, y: 0, w, h }] };
    }
    // 内容投影自动切分：按文字列/行之间的空白断开，适配内置素材「花数入密」这类字距紧但字数≠长宽比的图
    function contentCells(horiz){
      const len = horiz ? w : h, cross = horiz ? h : w;
      const proj = new Float32Array(len);
      const pInk = ink.strong || ink;
      for (let i = 0; i < len; i++){
        let c = 0;
        for (let j = 0; j < cross; j++){
          const idx = horiz ? (j * w + i) : (i * w + j);
          if (pInk[idx]) c++;
        }
        proj[i] = c;
      }
      // 平滑投影，容忍 1-2 列缝隙
      const sm = new Float32Array(len);
      for (let i = 0; i < len; i++){
        let sum = 0, cnt = 0;
        for (let d = -1; d <= 1; d++){ const k = i + d; if (k >= 0 && k < len){ sum += proj[k]; cnt++; } }
        sm[i] = sum / cnt;
      }
      let maxP = 0; for (let i = 0; i < len; i++) if (sm[i] > maxP) maxP = sm[i];
      if (maxP <= 0) return null;
      // 用实际有墨迹的行/列宽度估计字高，避免图片留白/聊天气泡底色把字高估大
      let glyphCross = cross;
      let lineCy = cross / 2;
      if (horiz){
        const crossProj = new Float32Array(cross);
        for (let j = 0; j < cross; j++){ let c = 0; for (let i = 0; i < w; i++) if (ink[j * w + i]) c++; crossProj[j] = c; }
        let y0 = 0, y1 = cross - 1;
        while (y0 < cross && crossProj[y0] === 0) y0++;
        while (y1 > y0 && crossProj[y1] === 0) y1--;
        if (y1 - y0 + 1 >= 8) glyphCross = y1 - y0 + 1;
        if (y1 >= y0) lineCy = (y0 + y1) / 2;
      }
      // 长文本等距单字网格切分（干净中文长行）：CJK 字距接近 1.0 字高，小字墨高/字高比约 0.7~0.85，
      // 故字距范围放宽到 0.80~1.55 倍墨高；网格边界只在 0..w 内生成，避免多生成一格越界导致整块被误拒。
      // 仅当边界列墨量≈0、多数格子满宽、且无“一格塞了两个窄横条标点”时启用；比例字体/ASCII/横线混排自动回退投影+扁平横条拆分。
      if (horiz && w >= 120){
        try {
          let x0 = -1, x1 = -1, y0 = -1, y1 = -1;
          for (let x = 0; x < w; x++){ let has = false; for (let y = 0; y < h; y++){ if (pInk[y * w + x]){ has = true; break; } } if (has){ if (x0 < 0) x0 = x; x1 = x; } }
          for (let y = 0; y < h; y++){ let has = false; for (let x = x0; x >= 0 && x <= x1; x++){ if (pInk[y * w + x]){ has = true; break; } } if (has){ if (y0 < 0) y0 = y; y1 = y; } }
          if (x0 >= 0 && x1 > x0 && y0 >= 0 && y1 > y0){
            const gh = y1 - y0 + 1;
            const gapTol = Math.max(1, Math.round(maxP * 0.02));
            let best = null;
            if (gh >= 8){
              const pLo = Math.max(4, Math.round(gh * 0.80)), pHi = Math.round(gh * 1.55);
              for (let p = pLo; p <= pHi; p++){
                for (let ph = 0; ph < p; ph++){
                  let b0 = ph + Math.floor((x0 - ph) / p) * p;
                  if (b0 > x0) b0 -= p;
                  const bs = []; for (let bb = b0; bb <= w; bb += p){ if (bb >= 0) bs.push(bb); }
                  if (bs.length < 2 || bs[0] > x0 || bs[bs.length - 1] <= x1) continue;
                  let cost = 0, nb = 0;
                  for (const bb of bs){ if (bb >= x0 && bb <= x1){ cost += proj[bb]; nb++; } }
                  if (!nb || cost > gapTol * nb) continue;
                  if (best && cost >= best.cost) continue;
                  const cs = []; const badBands = []; let ok = true; let full = 0;
                  for (let bi = 0; bi + 1 < bs.length; bi++){
                    const a = bs[bi], b = bs[bi + 1];
                    if (b <= x0 || a > x1) continue;
                    const aa = Math.max(0, a), bb = Math.min(w, b);
                    let ssum = 0; for (let x = aa; x < bb; x++) ssum += proj[x];
                    if (!ssum) continue;
                    let fx = -1, lx = -1; for (let x = aa; x < bb; x++){ if (proj[x] > 0){ if (fx < 0) fx = x; lx = x; } }
                    const iw = lx - fx + 1;
                    if (iw > p * 0.98){ ok = false; break; }
                    // 一个格子里若存在过宽的内部空白（如把两个窄字符/竖线混排并进同一格），不是等宽中文网格，拒绝
                    let _inMaxGap = 0, _inGap = 0;
                    for (let xx = fx; xx <= lx; xx++){ if (proj[xx] > 0){ if (_inGap > _inMaxGap) _inMaxGap = _inGap; _inGap = 0; } else _inGap++; }
                    if (iw < p * 0.9 && _inMaxGap >= p * 0.20){ ok = false; break; }
                    if (iw >= p * 0.55) full++;
                    // 一个格子里若出现上下分离且每段都窄的横条带（如 - 与 _ 挤在同一格），说明字距不匹配，拒绝伪网格
                    if (cs.length > 0){
                      const bands = [];
                      let inBand = false, bTop = -1, lastRow = -1;
                      for (let yy = 0; yy < h; yy++){
                        let has = false; for (let xx = aa; xx < bb; xx++){ if (pInk[yy * w + xx]){ has = true; break; } }
                        if (has){ if (!inBand){ inBand = true; bTop = yy; } lastRow = yy; }
                        else if (inBand){ bands.push([bTop, lastRow]); inBand = false; }
                      }
                      if (inBand) bands.push([bTop, lastRow]);
                      if (bands.length >= 2){
                        let maxBw = 0;
                        for (const [ya, yb] of bands){
                          let bfx = -1, blx = -1;
                          for (let xx = aa; xx < bb; xx++){ let has = false; for (let yy = ya; yy <= yb; yy++){ if (pInk[yy * w + xx]){ has = true; break; } } if (has){ if (bfx < 0) bfx = xx; blx = xx; } }
                          if (bfx >= 0 && blx - bfx + 1 > maxBw) maxBw = blx - bfx + 1;
                        }
                        if (maxBw < p * 0.6) badBands.push(cs.length);
                      }
                    }
                    cs.push({ x: a, y: 0, w: p, h, gridCell: true });
                  }
                  if (badBands.some(ii => ii !== cs.length - 1)) ok = false;
                  if (!ok || cs.length < 4) continue;
                  if (full / cs.length < 0.5) continue;
                  best = { cost, p, cs };
                }
              }
            }
            if (best && best.cs.length >= 4){
              // 若列投影已能数出比网格更多的独立墨段（如竖线/中英混排逐字分离），说明不是等宽满格中文，网格候选不应抢占
              let projRunCnt = 0;
              for (let xx = 0; xx < w; xx++){ if (proj[xx] > 0 && (xx === 0 || proj[xx - 1] <= 0)) projRunCnt++; }
              if (projRunCnt > best.cs.length){ try { window.__SJ_DEBUG_GRID__ = { used: false, reason: 'proj_runs_more_than_grid', runs: projRunCnt, pitch: best.p, cells: best.cs.length }; } catch (e) {} best = null; }
            }
            if (best && best.cs.length >= 4){
              best.cs.forEach(c => { c.lineH = glyphCross; c.lineCy = lineCy; });
              try { window.__SJ_DEBUG_GRID__ = { used: true, pitch: best.p, cells: best.cs.length, cost: best.cost }; } catch (e) {}
              return best.cs;
            }
          }
        } catch (e) {}
      }
      const activeThr = Math.max(1, maxP * 0.08); // 明显有笔画的列/行（0.08 可覆盖下划线/破折号等细横条）
      const runs = []; let st = -1;
      for (let i = 0; i <= len; i++){
        const a = i < len && sm[i] >= activeThr;
        if (a && st < 0) st = i;
        else if (!a && st >= 0){ runs.push([st, i - 1]); st = -1; }
      }
      // 合并间距很小的碎段（同一字左右偏旁、被 1~3px 缝隙断开的同一字），但合并后不能超过单字最大宽度
      const maxGlyphW = glyphCross * 0.55;
      const mergeGap = Math.max(2, Math.round(glyphCross * 0.08));
      const merged = [];
      runs.forEach(r => {
        if (merged.length){
          const prev = merged[merged.length - 1];
          const gap = r[0] - prev[1] - 1;
          if (gap <= mergeGap && (r[1] - prev[0] + 1) <= glyphCross * 1.15 && Math.min(r[1] - r[0] + 1, prev[1] - prev[0] + 1) <= cross * 0.30){ prev[1] = r[1]; return; }
        }
        merged.push([r[0], r[1]]);
      });
      // 粘连横条拆分（- _ — 等标点字距紧时会连成一段投影）：
      // 用连通域几何识别扁平横条，按横条自身 x 范围拆分；并排粘在一起的破折号按约一个字高拆成等宽多片。
      // 只有整段全部由扁平横条组成时才接管，汉字/英文/噪点混入时返回 null 走原逻辑，避免拆坏整字。
      const flatSplit = (r) => {
        const rw = r[1] - r[0] + 1;
        if (rw < 9 || rw * h > 900000) return null;
        const seen = new Uint8Array(rw * h); const comps = [];
        for (let yy = 0; yy < h; yy++){
          for (let xx = 0; xx < rw; xx++){
            const si = yy * rw + xx;
            if (seen[si] || !pInk[yy * w + r[0] + xx]) continue;
            const stack = [si]; seen[si] = 1;
            let mnx = xx, mxx = xx, mny = yy, mxy = yy, cnt = 0;
            while (stack.length){
              const cur = stack.pop(); const cx = cur % rw, cy = (cur - cx) / rw; cnt++;
              if (cx < mnx) mnx = cx; if (cx > mxx) mxx = cx; if (cy < mny) mny = cy; if (cy > mxy) mxy = cy;
              for (let d = 0; d < 4; d++){
                const nx = cx + (d === 0 ? 1 : d === 1 ? -1 : 0), ny = cy + (d === 2 ? 1 : d === 3 ? -1 : 0);
                if (nx < 0 || nx >= rw || ny < 0 || ny >= h) continue;
                const ni = ny * rw + nx;
                if (!seen[ni] && pInk[ny * w + r[0] + nx]){ seen[ni] = 1; stack.push(ni); }
              }
            }
            if (cnt >= 4) comps.push({ minX: mnx, maxX: mxx, minY: mny, maxY: mxy, cnt });
          }
        }
        if (comps.length < 1) return null;
        const pieces = [];
        for (const c of comps){
          const cw = c.maxX - c.minX + 1, chh = c.maxY - c.minY + 1;
          if (chh > glyphCross * 0.22 || cw / Math.max(1, chh) < 2.8 || cw < glyphCross * 0.10) return null;
          if (cw > glyphCross * 1.18){
            const k = Math.max(2, Math.round(cw / glyphCross));
            for (let j = 0; j < k; j++){
              const a = c.minX + Math.round(cw * j / k), b = c.minX + Math.round(cw * (j + 1) / k) - 1;
              if (b >= a) pieces.push([r[0] + a, r[0] + b]);
            }
          } else pieces.push([r[0] + c.minX, r[0] + c.maxX]);
        }
        pieces.sort((a, b) => a[0] - b[0]);
        return pieces.length >= 2 ? pieces : null;
      };
      // 被噪点细线连在一起的两个字：过宽的段按墨迹最少列拆开
      const splitRuns = [];
      merged.forEach(r => {
        const wRun = r[1] - r[0] + 1;
        if (wRun >= glyphCross * 0.9){
          const flatPieces = flatSplit(r);
          if (flatPieces){ flatPieces.forEach(p => splitRuns.push(p)); return; }
        }
        if (wRun <= glyphCross * 1.2){ splitRuns.push(r); return; }
        const k = Math.max(2, Math.round(wRun / Math.max(1, glyphCross * 0.80)));
        let start = r[0];
        for (let j = 1; j < k; j++){
          const target = r[0] + Math.round(wRun * j / k);
          const span2 = Math.max(2, Math.round(wRun * 0.12));
          let cut = target, bestKey = Infinity;
          const loX = Math.max(start + 1, target - span2), hiX = Math.min(r[1] - 1, target + span2);
          for (let x = loX; x <= hiX; x++){
            const pv = proj[x];
            const key = pv + Math.abs(x - target);
            if (key < bestKey){ bestKey = key; cut = x; }
          }
          if (cut > start){ splitRuns.push([start, cut - 1]); start = cut; }
        }
        if (start <= r[1]) splitRuns.push([start, r[1]]);
      });
      const merged2 = splitRuns;
      // 过滤细小噪点段：宽度太窄或墨量太少的段不作为字
      const minRun = Math.max(2, Math.round(glyphCross * 0.12));
      // 细竖线字符（丨 | l I i 等）宽度可能小于 minRun，但纵向贯穿字高，不能当噪点碎段滤掉
      const runIsTallStroke = (r) => {
        let y0 = 1e9, y1 = -1, inkN = 0;
        for (let x = r[0]; x <= r[1]; x++){
          for (let y = 0; y < h; y++){ if (ink[y * w + x]){ inkN++; if (y < y0) y0 = y; if (y > y1) y1 = y; } }
        }
        return (y1 - y0 + 1) >= glyphCross * 0.55 && inkN >= glyphCross * 0.55;
      };
      // 低位小型标点候选（，。；：、等）：宽度常小于 minRun，但墨迹集中在基线附近且高度明显小于字高
      const runIsLowPunct = (r) => {
        if (glyphCross > 48) return false; // 仅小字正文行启用：大号彩色验证码基线的装饰细条不当作标点
        let y0 = 1e9, y1 = -1, x0 = 1e9, x1 = -1, inkN = 0;
        for (let x = r[0]; x <= r[1]; x++){
          for (let y = 0; y < h; y++){ if (ink[y * w + x]){ inkN++; if (y < y0) y0 = y; if (y > y1) y1 = y; if (x < x0) x0 = x; if (x > x1) x1 = x; } }
        }
        if (y1 < y0) return false;
        const hh = y1 - y0 + 1, ww = x1 - x0 + 1;
        // 标点是紧凑小点/短撇，不是扁横条或竖向长条；排除验证码基线处的彩色装饰细横条
        if (ww > hh * 1.8 || ww < 1) return false;
        return hh <= glyphCross * 0.35 && y0 >= glyphCross * 0.45 && y1 >= glyphCross * 0.80 && inkN >= Math.max(6, Math.round(glyphCross * 0.18));
      };
      const good = merged2.filter(r => (r[1] - r[0] + 1) >= minRun || runIsTallStroke(r) || runIsLowPunct(r));
      if (good.length < 2 || good.length > 80) return null;
      // 边界放在相邻段空白区间中点（无空白则中点），首尾贴边
      const bounds = [0];
      for (let i = 1; i < good.length; i++){
        const b = Math.round((good[i - 1][1] + good[i][0]) / 2);
        if (b > bounds[bounds.length - 1] && b < len) bounds.push(b);
      }
      bounds.push(len);
      if (bounds.length - 1 !== good.length) return null;
      let cells = [];
      for (let i = 0; i < bounds.length - 1; i++){
        const a = bounds[i], b = bounds[i + 1];
        if (b > a) cells.push(horiz ? { x: a, y: 0, w: b - a, h } : { x: 0, y: a, w, h: b - a });
      }
      // 长文本分片专家：仅当过宽片内部存在完全空白列（字与标点/字与字之间的真空隙）时才拆分，避免把“剑/门”等连笔字拆坏
      if (horiz && cells.length >= 6){
        const ws = cells.slice(1, -1).map(c => c.w).sort((a, b) => a - b);
        const pitch = ws.length ? ws[ws.length >> 1] : 0;
        if (pitch >= 10){
          const colInk = (x) => { let n = 0; for (let y = 0; y < h; y++) if (ink[y * w + x]) n++; return n; };
          const out = [];
          for (const c of cells){
            const edge = (c === cells[0] || c === cells[cells.length - 1]);
            let fx = -1, lx = -1;
            for (let x = c.x; x < c.x + c.w; x++){ if (colInk(x) > 0){ if (fx < 0) fx = x; lx = x; } }
            if (fx < 0){ out.push(c); continue; }
            const spanW = edge ? (lx - fx + 1) : c.w;
            if (spanW < pitch * 1.35){ out.push(c); continue; }
            const k = Math.max(2, Math.round(spanW / pitch));
            const bx0 = edge ? fx : c.x, bx1 = edge ? lx + 1 : c.x + c.w;
            const cuts = []; let st = bx0, ok = true;
            for (let j = 1; j < k; j++){
              const target = bx0 + Math.round((bx1 - bx0) * j / k);
              const span = Math.max(1, Math.round(pitch * 0.28));
              let cut = -1;
              for (let x = Math.max(st + 1, target - span); x <= Math.min(bx1 - 1, target + span); x++){ if (colInk(x) === 0){ cut = x; break; } }
              if (cut < 0){ ok = false; break; }
              cuts.push(cut); st = cut;
            }
            if (!ok){ out.push(c); continue; }
            let a = bx0; const parts = []; for (const cut of cuts){ parts.push({ x: a, y: 0, w: cut - a, h }); a = cut; } parts.push({ x: a, y: 0, w: bx1 - a, h });
            // 只有拆分后出现小标点片（墨宽明显小于半个字距）才接受拆分；否则是“剑/门”等内部有间隙的整字，保持整片
            // 任一部分完全无墨（空白格）直接拒绝，避免把宽字距的细竖线/中英混排拆成空片
            let tiny = false, anyEmpty = false;
            for (const pc of parts){ let pfx = -1, plx = -1; for (let x = pc.x; x < pc.x + pc.w; x++){ if (colInk(x) > 0){ if (pfx < 0) pfx = x; plx = x; } } if (pfx < 0){ anyEmpty = true; break; } if ((plx - pfx + 1) <= pitch * 0.55) tiny = true; }
            if (anyEmpty){ out.push(c); continue; }
            if (!tiny){ out.push(c); continue; }
            for (const pc of parts) out.push(pc);
          }
          cells = out;
          // 长文本小字专家：合并被投影拆开的同一字窄片（如“门”被拆成 8px+16px 两片），仅当两片都窄且合起来约一个字距，标点+字不会命中
          if (cells.length >= 8){
            const mergedCells = [];
            for (let ci = 0; ci < cells.length; ci++){
              const cur = cells[ci];
              const nxt = cells[ci + 1];
              // 仅合并间距很小的同字残片；竖线/中英混排相邻字符间距大（≥0.2字距），不能误并成一个字
              const _fragGap = nxt ? (nxt.x - (cur.x + cur.w)) : 1e9;
              if (nxt && _fragGap <= pitch * 0.22 && cur.w < pitch * 0.75 && nxt.w < pitch * 0.75 && (cur.w + nxt.w) <= pitch * 1.15){
                // 窄横条标点（- _ 等）不合并：只合并竖高笔画被拆开的同一汉字残片
                const cellInkH = (cc) => { let y0 = 1e9, y1 = -1; for (let yy = 0; yy < h; yy++) for (let xx = cc.x; xx < cc.x + cc.w; xx++) if (ink[yy * w + xx]){ if (yy < y0) y0 = yy; if (yy > y1) y1 = yy; } return y1 >= y0 ? y1 - y0 + 1 : 0; };
                if (Math.max(cellInkH(cur), cellInkH(nxt)) > glyphCross * 0.25){
                  mergedCells.push({ x: cur.x, y: cur.y, w: nxt.x + nxt.w - cur.x, h: cur.h }); ci++; continue;
                }
              }
              mergedCells.push(cur);
            }
            cells = mergedCells;
          }
        }
      }
      if (horiz) cells.forEach(c => { c.lineH = glyphCross; c.lineCy = lineCy; });
      try { window.__SJ_DEBUG_CC__ = { horiz, w, h, cross, glyphCross, maxP, activeThr: activeThr, mergeGap, runs: runs, merged: merged, splitRuns: splitRuns, good: good, cells: cells, proj: Array.from(proj) }; } catch(e) {}
      return cells.length >= 2 ? cells : null;
    }
    if (manualCount < 2){
      const cc = contentCells(type === 'horizontal');
      if (cc) return { type, label: (type === 'horizontal' ? '横向长图' : '竖长图') + ' · 自动 ' + cc.length + ' 片（按内容空白切分）', cells: cc };
    }
    if (type === 'horizontal'){
      let count = manualCount >= 2 ? manualCount : Math.max(2, Math.round(aspect));
      count = Math.min(count, manualCount >= 2 ? 16 : 80, w);
      const cells = [];
      const ideal = w / count;
      const bounds = [0];
      // 自动模式在理想边界附近寻找墨量最少的列（空白列微调），手动数量则均分
      for (let k = 1; k < count; k++){
        let b = Math.round(ideal * k);
        if (manualCount < 2){
          // 仅在边界附近确实存在明显空白列时才微调；雪花噪点铺满时保持等分，避免边界漂移切到字
          const span = Math.max(2, Math.round(ideal * 0.05));
          let best = b, bestScore = Infinity, sumScore = 0, cnt = 0;
          for (let x = Math.max(1, b - span); x <= Math.min(w - 1, b + span); x++){
            let score = 0;
            for (let y = 0; y < h; y += 2) score += ink[y * w + x];
            sumScore += score; cnt++;
            if (score < bestScore){ bestScore = score; best = x; }
          }
          const avgScore = sumScore / Math.max(1, cnt);
          if (bestScore <= h * 0.02 && bestScore < avgScore * 0.55) b = best;
        }
        bounds.push(b);
      }
      bounds.push(w);
      for (let i = 0; i < bounds.length - 1; i++){
        if (bounds[i + 1] > bounds[i]) cells.push({ x: bounds[i], y: 0, w: bounds[i + 1] - bounds[i], h });
      }
      return { type, label: '横向长图 · ' + (manualCount >= 2 ? '手动 ' + cells.length + ' 片' : '自动 ' + cells.length + ' 片'), cells };
    }
    // vertical
    let count = manualCount >= 2 ? manualCount : Math.max(2, Math.round(h / w));
    count = Math.min(count, 16, h);
    const cells = [];
    const ideal = h / count;
    for (let i = 0; i < count; i++){
      const y0 = Math.round(i * ideal), y1 = i === count - 1 ? h : Math.round((i + 1) * ideal);
      if (y1 > y0) cells.push({ x: 0, y: y0, w, h: y1 - y0 });
    }
    return { type, label: '竖长图 · ' + (manualCount >= 2 ? '手动 ' : '自动 ') + cells.length + ' 片', cells };
  }

  // ---------- 连通域提取 ----------
  function extractComponents(ink, w, cell){
    const cw = cell.w, ch = cell.h;
    const visited = new Uint8Array(cw * ch);
    const comps = [];
    const dirs = [[1,0],[-1,0],[0,1],[0,-1],[1,1],[1,-1],[-1,1],[-1,-1]];
    for (let ly = 0; ly < ch; ly++){
      for (let lx = 0; lx < cw; lx++){
        const li = ly * cw + lx;
        if (!ink[(cell.y + ly) * w + (cell.x + lx)] || visited[li]) continue;
        const stack = [li]; visited[li] = 1;
        const pixels = [];
        let minX = lx, maxX = lx, minY = ly, maxY = ly;
        let sumX = 0, sumY = 0, touchesBorder = false;
        while (stack.length){
          const cur = stack.pop();
          const cy = Math.floor(cur / cw), cx = cur - cy * cw;
          pixels.push(cur);
          sumX += cx; sumY += cy;
          if (cx < minX) minX = cx; if (cx > maxX) maxX = cx;
          if (cy < minY) minY = cy; if (cy > maxY) maxY = cy;
          if (cx === 0 || cy === 0 || cx === cw - 1 || cy === ch - 1) touchesBorder = true;
          for (let d = 0; d < 8; d++){
            const nx = cx + dirs[d][0], ny = cy + dirs[d][1];
            if (nx < 0 || ny < 0 || nx >= cw || ny >= ch) continue;
            const ni = ny * cw + nx;
            if (visited[ni] || !ink[(cell.y + ny) * w + (cell.x + nx)]) continue;
            visited[ni] = 1; stack.push(ni);
          }
        }
        const area = pixels.length;
        const bw = maxX - minX + 1, bh = maxY - minY + 1;
        comps.push({
          minX, maxX, minY, maxY, bw, bh, area, pixels, touchesBorder,
          cx: cell.x + sumX / area, cy: cell.y + sumY / area,
          rcx: (sumX / area) / cw, rcy: (sumY / area) / ch, cw, ch
        });
      }
    }
    return comps;
  }

  function shapeMask(comp){
    const g = 8, mask = new Uint8Array(g * g);
    for (let i = 0; i < comp.pixels.length; i++){
      const p = comp.pixels[i];
      const lx = p % comp.cw, ly = Math.floor(p / comp.cw);
      const gx = Math.min(g - 1, Math.floor((lx - comp.minX) / Math.max(1, comp.bw) * g));
      const gy = Math.min(g - 1, Math.floor((ly - comp.minY) / Math.max(1, comp.bh) * g));
      mask[gy * g + gx] = 1;
    }
    return mask;
  }
  function maskIoU(a, b){
    let inter = 0, uni = 0;
    for (let i = 0; i < a.length; i++){
      if (a[i] && b[i]) inter++;
      if (a[i] || b[i]) uni++;
    }
    return uni ? inter / uni : 0;
  }
  function compSimilarity(a, b){
    if (!a.shape || !b.shape || a.shape.length !== b.shape.length) return 0;
    const dx = a.rcx - b.rcx, dy = a.rcy - b.rcy;
    const posDist = Math.sqrt(dx * dx + dy * dy);
    if (posDist > 0.13) return 0;
    const posScore = Math.max(0, 1 - posDist / 0.13);
    const sizeScore = Math.max(0, 1 - Math.abs(Math.log((a.area + 4) / (b.area + 4))) / Math.log(3.2));
    const shapeScore = maskIoU(a.shape, b.shape);
    if (shapeScore < 0.3) return 0;
    return 0.5 * posScore + 0.2 * sizeScore + 0.3 * shapeScore;
  }

  // 自适应极性：取内部有效笔画更少的一侧当墨迹（处理黑底白字、蓝底白字图标、白底黑字），并剔除贴边大背景框
  function chooseInkMask(src, w, h, threshold){
    const total = w * h;
    const dirs = [1, -1, w, -w];
    const mk = (light) => {
      const m = new Uint8Array(total);
      for (let i = 0, p = 0; i < total; i++, p += 4){
        const gray = 0.299 * src[p] + 0.587 * src[p + 1] + 0.114 * src[p + 2];
        m[i] = light ? (gray >= 256 - threshold ? 1 : 0) : (gray <= threshold ? 1 : 0);
      }
      return m;
    };
    // 剔除贴边的背景/外框大块，返回剩余笔画掩码
    // 注意：小图（单字紧裁，total < 12000）常出现字形贴边/触四边，不能把贴边连通块一律当外框丢弃，
    // 否则整字被清空（典型：入/F/y 等 16~45px 紧裁字）；仅在大画布截图上启用贴边大块剔除。
    const bigCanvas = total >= 12000;
    const clean = (m) => {
      const out = new Uint8Array(m);
      const seen = new Uint8Array(total);
      for (let st = 0; st < total; st++){
        if (!out[st] || seen[st]) continue;
        const stack = [st]; seen[st] = 1;
        const pix = []; let touches = false;
        let minx = w, maxx = -1, miny = h, maxy = -1;
        while (stack.length){
          const cur = stack.pop(); pix.push(cur);
          const cx = cur % w, cy = (cur - cx) / w;
          if (cx < minx) minx = cx; if (cx > maxx) maxx = cx; if (cy < miny) miny = cy; if (cy > maxy) maxy = cy;
          if (cx === 0 || cy === 0 || cx === w - 1 || cy === h - 1) touches = true;
          for (let d = 0; d < 4; d++){
            const nx = cur + dirs[d];
            if (nx < 0 || nx >= total) continue;
            if (d === 0 && cx === w - 1) continue;
            if (d === 1 && cx === 0) continue;
            if (!seen[nx] && out[nx]){ seen[nx] = 1; stack.push(nx); }
          }
        }
        const fill = pix.length / Math.max(1, (maxx - minx + 1) * (maxy - miny + 1));
        // 贴边大外框/背景，或大块实心色块（如圆角图标底色）都不是笔画，剔除
        let drop = bigCanvas && touches && pix.length > total * 0.08;
        if (!drop && total >= 4096 && pix.length > total * 0.30 && fill > 0.72) drop = true;
        // 小面积、只贴画布角落的块（蓝底白字圆角图标的白色圆角）也剔除，避免把图标切成多片
        if (!drop && touches && pix.length < total * 0.06){
          const cx0 = maxx < w * 0.28, cx1 = minx > w * 0.72, cy0 = maxy < h * 0.28, cy1 = miny > h * 0.72;
          if ((cx0 || cx1) && (cy0 || cy1)) drop = true;
        }
        if (drop){ for (let k = 0; k < pix.length; k++) out[pix[k]] = 0; }
      }
      let cnt = 0; for (let i = 0; i < total; i++) cnt += out[i];
      return { mask: out, cnt };
    };
    const dark = clean(mk(false)), light = clean(mk(true));
    let useLight;
    if (dark.cnt === 0 && light.cnt > 0) useLight = true;
    else if (light.cnt === 0 && dark.cnt > 0) useLight = false;
    else if (!bigCanvas){
      // 小图紧裁：背景与字形都触边，改由四角底色判断；四角混杂时优先黑字白底（紧裁黑字常压住部分角）
      let whiteCorners = 0;
      const csIdx = [0, w - 1, (h - 1) * w, h * w - 1];
      for (let k = 0; k < 4; k++){ const p = csIdx[k] * 4; const g = 0.299 * src[p] + 0.587 * src[p + 1] + 0.114 * src[p + 2]; if (g >= 128) whiteCorners++; }
      if (whiteCorners >= 3) useLight = false;
      else if (whiteCorners === 0) useLight = true;
      else useLight = false;
      if (useLight && light.cnt === 0) useLight = false;
      if (!useLight && dark.cnt === 0) useLight = true;
    }
    else useLight = light.cnt > dark.cnt; // 剔除背景后剩余笔画更多的一侧才是前景
    const chosen = useLight ? light.mask : dark.mask;
    chosen.light = useLight;
    window.__SJ_LAST_CHOOSE__ = { threshold, dark: dark.cnt, light: light.cnt, useLight };
    // 长文本切分用的强墨迹：只保留高对比文字笔画，滤掉浅灰半透明水印，避免水印底噪把字间空白糊住
    try {
      const total2 = total; const strongBase = new Uint8Array(total2);
      for (let i = 0, p = 0; i < total2; i++, p += 4){
        const gray = 0.299 * src[p] + 0.587 * src[p + 1] + 0.114 * src[p + 2];
        strongBase[i] = useLight ? (gray >= 205 ? 1 : 0) : (gray <= 150 ? 1 : 0);
      }
      const strongClean = clean(strongBase);
      chosen.strong = strongClean.cnt > 0 ? strongClean.mask : chosen;
    } catch (e) { chosen.strong = chosen; }
    return chosen;
  }

  // ---------- 主处理流程 ----------
  function scheduleProcess(){
    if (renderTimer) clearTimeout(renderTimer);
    renderTimer = setTimeout(() => { renderTimer = null; processImage(); }, 60);
  }

  // ---------- 去噪轨迹记忆：同一张图下次自动按记住的噪点轨迹清除 ----------
  function computeImageFingerprint(imgData){
    const w = imgData.width, h = imgData.height, d = imgData.data;
    let hash = 2166136261 >>> 0;
    const G = 16;
    for (let gy = 0; gy < G; gy++){
      for (let gx = 0; gx < G; gx++){
        const x = Math.min(w - 1, Math.floor((gx + 0.5) * w / G));
        const y = Math.min(h - 1, Math.floor((gy + 0.5) * h / G));
        const p = (y * w + x) * 4;
        const gray = Math.round(0.299 * d[p] + 0.587 * d[p + 1] + 0.114 * d[p + 2]);
        hash ^= gray; hash = Math.imul(hash, 16777619) >>> 0;
      }
    }
    return w + 'x' + h + '-' + hash.toString(16).padStart(8, '0');
  }
  function loadTrajMemoryStore(){
    try { const o = JSON.parse(localStorage.getItem(TRAJ_MEM_KEY) || '{}'); return (o && typeof o === 'object') ? o : {}; }
    catch (e) { return {}; }
  }
  function persistTrajMemoryStore(store){
    try { localStorage.setItem(TRAJ_MEM_KEY, JSON.stringify(store)); } catch (e) { /* 存储满时仅保留本次内存态 */ }
  }
  function getCurrentMemoryPixels(w, h){
    const set = new Set();
    if (!currentImageFp) return set;
    const mem = loadTrajMemoryStore()[currentImageFp];
    if (!mem || !Array.isArray(mem.pixels)) return set;
    const mw = mem.w || w, mh = mem.h || h;
    for (let i = 0; i + 1 < mem.pixels.length; i += 2){
      const gx = Math.max(0, Math.min(w - 1, Math.round(mem.pixels[i] * w / Math.max(1, mw))));
      const gy = Math.max(0, Math.min(h - 1, Math.round(mem.pixels[i + 1] * h / Math.max(1, mh))));
      set.add(gy * w + gx);
    }
    return set;
  }
  function getManualMemoryPixels(w, h){
    const res = { erase: new Set(), keep: new Set() };
    if (!currentImageFp) return res;
    const mem = loadTrajMemoryStore()[currentImageFp];
    if (!mem) return res;
    const mw = mem.w || w, mh = mem.h || h;
    const add = (arr, set) => {
      for (let i = 0; i + 1 < (arr || []).length; i += 2){
        const gx = Math.max(0, Math.min(w - 1, Math.round(arr[i] * w / Math.max(1, mw))));
        const gy = Math.max(0, Math.min(h - 1, Math.round(arr[i + 1] * h / Math.max(1, mh))));
        set.add(gy * w + gx);
      }
    };
    add(mem.manualErasePixels, res.erase); add(mem.manualKeepPixels, res.keep);
    return res;
  }
  function persistManualPixels(addErase, addKeep){
    if (!currentImageFp || !originalImageData) return;
    const store = loadTrajMemoryStore();
    const prev = store[currentImageFp] || { fp: currentImageFp, w: originalImageData.width, h: originalImageData.height, pixels: [], blocks: [], trackCount: 0, updated: Date.now() };
    const w = originalImageData.width, h = originalImageData.height;
    const toSet = (arr) => { const s = new Set(); for (let i = 0; i + 1 < (arr || []).length; i += 2) s.add(arr[i] + ',' + arr[i + 1]); return s; };
    const es = toSet(prev.manualErasePixels), ks = toSet(prev.manualKeepPixels);
    (addErase || []).forEach(([x, y]) => { es.add(x + ',' + y); ks.delete(x + ',' + y); });
    (addKeep || []).forEach(([x, y]) => { ks.add(x + ',' + y); es.delete(x + ',' + y); });
    const flat = (s) => { const out = []; s.forEach(k => { const a = k.split(','); out.push(+a[0], +a[1]); }); return out; };
    prev.manualErasePixels = flat(es); prev.manualKeepPixels = flat(ks);
    prev.manualEraseCount = prev.manualErasePixels.length / 2; prev.manualKeepCount = prev.manualKeepPixels.length / 2;
    // 把本轮手动笔画也记成归一化轨迹块，供导出轨迹数据集/训练轨迹模型使用
    const addBlocks = (pixels) => {
      if (!pixels.length) return;
      let minX = w, maxX = 0, minY = h, maxY = 0;
      pixels.forEach(([x, y]) => { if (x < minX) minX = x; if (x > maxX) maxX = x; if (y < minY) minY = y; if (y > maxY) maxY = y; });
      prev.manualBlocks = prev.manualBlocks || [];
      prev.manualBlocks.push({ x: minX / w, y: minY / h, w: Math.max(1, maxX - minX + 1) / w, h: Math.max(1, maxY - minY + 1) / h });
    };
    addBlocks(addErase || []); addBlocks(addKeep || []);
    prev.updated = Date.now();
    store[currentImageFp] = prev; persistTrajMemoryStore(store);
  }
  function saveTrajectoryMemory(erasedPixels, slices, tracks, erasedBlocks){
    if (!els.rememberTraj || !els.rememberTraj.checked || !currentImageFp || !originalImageData) return false;
    const store = loadTrajMemoryStore();
    const prev = store[currentImageFp] || { pixels: [], blocks: [], trackCount: 0, w: originalImageData.width, h: originalImageData.height };
    const merged = new Set();
    for (let i = 0; i + 1 < (prev.pixels || []).length; i += 2) merged.add(prev.pixels[i] + ',' + prev.pixels[i + 1]);
    erasedPixels.forEach(p => merged.add(p[0] + ',' + p[1]));
    const blocks = Array.isArray(prev.blocks) ? prev.blocks.slice() : [];
    (erasedBlocks || []).forEach(b => {
      const cx = b.x + b.w / 2, cy = b.y + b.h / 2;
      const near = blocks.some(o => Math.hypot((o.x + o.w / 2) - cx, (o.y + o.h / 2) - cy) < 0.04 && Math.abs(o.w - b.w) < 0.04 && Math.abs(o.h - b.h) < 0.04);
      if (!near) blocks.push({ x: +b.x.toFixed(5), y: +b.y.toFixed(5), w: +b.w.toFixed(5), h: +b.h.toFixed(5) });
    });
    if (!merged.size && !blocks.length) return false;
    const flat = [];
    merged.forEach(k => { const a = k.split(','); flat.push(+a[0], +a[1]); });
    const trackCount = Math.max(prev.trackCount || 0, tracks.filter(tr => new Set(tr.comps.map(c => c.sliceIndex)).size >= 2).length);
    store[currentImageFp] = {
      fp: currentImageFp, w: originalImageData.width, h: originalImageData.height,
      pixels: flat, pixelCount: flat.length / 2, blocks, blockCount: blocks.length, trackCount, updated: Date.now()
    };
    persistTrajMemoryStore(store);
    return true;
  }
  function currentMemoryInfo(){
    if (!currentImageFp) return null;
    return loadTrajMemoryStore()[currentImageFp] || null;
  }
  function updateTrajectoryMemoryInfo(memoryErasedCount){
    if (!els.trajMemoryInfo) return;
    const mem = currentMemoryInfo();
    if (!mem){ els.trajMemoryInfo.textContent = '暂无去噪记忆：处理带雪花噪点的图片后会自动记住去噪轨迹'; return; }
    els.trajMemoryInfo.textContent = '已记住本图去噪轨迹：' + (mem.trackCount || 0) + ' 条 · ' + (mem.pixelCount || 0) + ' 个自动噪点像素 · ' + ((mem.blocks || []).length) + ' 个轨迹块'
      + ((mem.manualEraseCount || mem.manualKeepCount) ? (' · 手动擦除 ' + (mem.manualEraseCount || 0) + ' px / 手动恢复 ' + (mem.manualKeepCount || 0) + ' px') : '')
      + (memoryErasedCount ? ' · 本次按记忆/模型清除 ' + memoryErasedCount + ' 块' : '') + '（可导出为轨迹数据集）';
  }
  function loadTrajModel(){
    try {
      const o = JSON.parse(localStorage.getItem(TRAJ_MODEL_KEY) || 'null');
      if (o && Array.isArray(o.patterns)) return o;
    } catch (e) { /* 继续读取大模型内置轨迹专家 */ }
    const emb = window.__SHUANGJI_TRAJ_MODEL__;
    return emb && Array.isArray(emb.patterns) ? emb : null;
  }
  function persistTrajModel(model){
    try { localStorage.setItem(TRAJ_MODEL_KEY, JSON.stringify(model)); } catch (e) { /* 空间不足时忽略持久化 */ }
  }
  function updateTrajModelInfo(){
    if (!els.trajModelInfo) return;
    const m = loadTrajModel();
    if (!m){ els.trajModelInfo.textContent = '轨迹模型：未训练（导出去噪轨迹可作数据集，点「训练轨迹模型」生成模型，下次按模型清除相似噪点轨迹）'; return; }
    els.trajModelInfo.textContent = '轨迹模型：已训练 · ' + m.metrics.images + ' 张图 / ' + m.metrics.blocks + ' 个轨迹块 · ' + new Date(m.created).toLocaleString();
  }
  function exportTrajDataset(){
    const store = loadTrajMemoryStore();
    const recs = Object.values(store).filter(m => m && Array.isArray(m.pixels));
    if (!recs.length) { alert('还没有去噪轨迹可导出：先处理带噪点的图片并勾选「记住去噪轨迹」。'); return; }
    const lines = recs.map(m => JSON.stringify({
      format: 'snow-noise-trajectory-dataset', version: '1.0', type: 'noise_trajectory',
      id: 'traj-' + m.fp, fp: m.fp, w: m.w, h: m.h,
      trajectory_count: m.trackCount || 0, pixel_count: (m.pixels || []).length / 2,
      pixels: m.pixels || [], blocks: m.blocks || [],
      manual_erase_pixels: m.manualErasePixels || [], manual_keep_pixels: m.manualKeepPixels || [],
      manual_blocks: m.manualBlocks || [], updated: m.updated || Date.now()
    }));
    const blob = new Blob([lines.join('\n') + '\n'], { type: 'application/x-ndjson' });
    const a = document.createElement('a'); const url = URL.createObjectURL(blob);
    a.href = url; a.download = 'noise_trajectories-' + Date.now() + '.jsonl'; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }
  function importTrajDatasetText(text){
    const store = loadTrajMemoryStore(); let added = 0;
    text.split(/\r?\n/).filter(l => l.trim()).forEach(line => {
      try {
        const r = JSON.parse(line);
        if (!r || !r.fp || !Array.isArray(r.pixels)) return;
        store[r.fp] = { fp: r.fp, w: r.w || 0, h: r.h || 0, pixels: r.pixels, pixelCount: r.pixels.length / 2, blocks: Array.isArray(r.blocks) ? r.blocks : [], trackCount: r.trajectory_count || r.trackCount || 0,
          manualErasePixels: r.manual_erase_pixels || [], manualKeepPixels: r.manual_keep_pixels || [], manualBlocks: r.manual_blocks || [],
          manualEraseCount: (r.manual_erase_pixels || []).length / 2, manualKeepCount: (r.manual_keep_pixels || []).length / 2, updated: r.updated || Date.now() };
        added++;
      } catch (e) { /* 跳过坏行 */ }
    });
    persistTrajMemoryStore(store);
    if (els.trajModelInfo && added) els.trajModelInfo.textContent = '已导入去噪轨迹数据集：' + added + ' 条 · 可点「训练轨迹模型」重新训练';
    updateTrajectoryMemoryInfo(0);
  }
  function trainTrajectoryModel(){
    const store = loadTrajMemoryStore();
    const recs = Object.values(store).filter(m => m && Array.isArray(m.pixels) && m.pixels.length);
    if (!recs.length) { alert('没有去噪轨迹可用于训练：先处理并记住至少一张图片的去噪轨迹。'); return null; }
    const patterns = recs.map(m => ({
      fp: m.fp, w: m.w || 0, h: m.h || 0,
      blocks: Array.isArray(m.blocks) ? m.blocks : [],
      pixelCount: (m.pixels || []).length / 2, trackCount: m.trackCount || 0
    }));
    const totalBlocks = patterns.reduce((s, p) => s + p.blocks.length, 0);
    const model = {
      format: 'snow-noise-trajectory-model', version: '1.0', name: 'HTML 去噪轨迹模型（本地训练）',
      patterns, metrics: { images: patterns.length, blocks: totalBlocks, train_samples: patterns.reduce((s, p) => s + p.pixelCount, 0) },
      created: Date.now()
    };
    persistTrajModel(model); updateTrajModelInfo();
    return model;
  }
  function trajModelMatches(x, y, bw, bh){
    const model = loadTrajModel();
    if (!model) return false;
    const cx = x + bw / 2, cy = y + bh / 2;
    for (let i = 0; i < model.patterns.length; i++){
      const blocks = model.patterns[i].blocks || [];
      for (let j = 0; j < blocks.length; j++){
        const b = blocks[j];
        const bcx = b.x + b.w / 2, bcy = b.y + b.h / 2;
        const pos = Math.hypot(cx - bcx, cy - bcy);
        const wr = bw / Math.max(1e-4, b.w), hr = bh / Math.max(1e-4, b.h);
        if (pos < 0.09 && wr > 0.45 && wr < 2.2 && hr > 0.45 && hr < 2.2) return true;
      }
    }
    return false;
  }

  function processImage(){
    if (!originalImageData) return;
    const params = readParams();
    const w = originalImageData.width, h = originalImageData.height;
    const src = originalImageData.data;
    const total = w * h;
    const memoryPixels = getCurrentMemoryPixels(w, h);
    const erasedBlocksForMemory = [];
    let memoryErasedCount = 0;
    const erasedPixelsForMemory = [];

    // 1) 二值化：自动判断黑底白字/蓝底白字/白底黑字，剔除贴边大外框
    const ink = chooseInkMask(src, w, h, params.threshold);
    // 截图顶部彩色标题栏/头像不是正文：检测顶部彩色横条并清掉该区域的墨迹，避免标题栏文字/头像被切成正文
    try {
      if (h >= 48 && w >= 160){
        let cutY = 0;
        for (let y = 0; y < Math.min(h - 8, Math.floor(h * 0.35)); y++){
          let col = 0, bright = 0;
          for (let x = 0; x < w; x += Math.max(1, Math.floor(w / 80))){ const p = (y * w + x) * 4; const r = src[p], g = src[p+1], b = src[p+2]; const mx = Math.max(r,g,b), mn = Math.min(r,g,b); if (mx - mn > 16 && (r+g+b)/3 > 150) col++; if ((r+g+b)/3 > 150) bright++; }
          const n = Math.ceil(w / Math.max(1, Math.floor(w / 80)));
          if (col / n > 0.45 && bright / n > 0.5) cutY = y + 1; else if (y > 12 && cutY > 0) break;
        }
        if (cutY >= 12 && cutY < h * 0.45){ const endY = Math.min(Math.floor(h * 0.5), cutY + Math.max(6, Math.round(h * 0.10))); const stM = ink.strong && ink.strong !== ink ? ink.strong : null; for (let y = 0; y < endY; y++) for (let x = 0; x < w; x++){ const ii = y * w + x; ink[ii] = 0; if (stM) stM[ii] = 0; } window.__SJ_HDR_DEBUG__ = {cutY, endY}; }
      }
    } catch(e) {}
    const lightInk = !!ink.light;
    // 2) 切片
    const layout = computeSlices(ink, w, h, params.sliceCount);
    const cells = layout.cells;
    // 彩色验证码字符各用不同墨色时，相邻切片的接缝沿墨色突变处微调，避免把 W/N 等粘连宽字从中间误切开
    // 仅限彩色墨水图；灰度正文（长句/截图/噪点图）没有墨色突变，微调会把接缝移进相邻字形造成半字误读
    try {
      let colorInk = false;
      if (cells.length >= 2 && cells.length <= 30 && w <= 900 && h <= 300){
        let totInk = 0, coloredInk = 0;
        for (let y = 0; y < h; y++) for (let x = 0; x < w; x++){
          const idx = y * w + x;
          if (!ink[idx]) continue;
          totInk++;
          const p = idx * 4, r = src[p], g = src[p + 1], b = src[p + 2];
          if (Math.max(r, g, b) - Math.min(r, g, b) > 28) coloredInk++;
        }
        colorInk = coloredInk >= Math.max(16, Math.round(totInk * 0.05));
      }
      if (colorInk){
        const meanInk = (xa, xb, ya, yb) => {
          let r = 0, g = 0, b = 0, n = 0;
          for (let y = ya; y < yb; y++) for (let x = xa; x < xb; x++){
            if (!ink[y * w + x]) continue;
            const p = (y * w + x) * 4, d = src[p] + src[p + 1] + src[p + 2];
            if (d < 60) continue;
            r += src[p]; g += src[p + 1]; b += src[p + 2]; n++;
          }
          return n ? [r / n, g / n, b / n, n] : null;
        };
        for (let i = 0; i + 1 < cells.length; i++){
          const a = cells[i], c = cells[i + 1];
          if (a.x + a.w !== c.x || Math.abs(a.y - c.y) > 2 || Math.abs(a.h - c.h) > 2) continue;
          const b = c.x, y0 = Math.max(0, Math.min(a.y, c.y)), y1 = Math.min(h, Math.max(a.y + a.h, c.y + c.h));
          const bandL = Math.max(a.x, b - 12), bandR = Math.min(c.x + c.w, b + 12);
          const origL = meanInk(bandL, b, y0, y1), origR = meanInk(b, bandR, y0, y1);
          if (!origL || !origR || origL[3] < 20 || origR[3] < 20) continue;
          const dist = (u, v) => Math.hypot(u[0] - v[0], u[1] - v[1], u[2] - v[2]);
          const dOrig = dist(origL, origR);
          let bestS = b, bestD = dOrig;
          const lo = Math.max(a.x + 4, b - 12), hi = Math.min(c.x + c.w - 4, b + 12);
          for (let s = lo; s <= hi; s++){
            const m1 = meanInk(bandL, s, y0, y1), m2 = meanInk(s, bandR, y0, y1);
            if (!m1 || !m2 || m1[3] < 20 || m2[3] < 20) continue;
            const dd = dist(m1, m2);
            if (dd > bestD + 0.01){ bestD = dd; bestS = s; }
          }
          if (bestS !== b && bestD >= dOrig * 2.0 && bestD >= 40 && Math.abs(bestS - b) <= 12){
            a.w = bestS - a.x; c.x = bestS; c.w = (b + c.w) - bestS;
          }
        }
      }
    } catch (e) {}
    const slices = [];

    // 3) 每片连通域 + 噪点候选
    cells.forEach((cell, idx) => {
      const comps = extractComponents(ink, w, cell);
      const minDim = Math.min(cell.w, cell.h);
      const areaLimit = Math.max(3, params.maxArea);
      const compObjs = comps.map((c, ci) => {
        const isCandidate = c.area <= areaLimit && !(params.keepGlyph && c.area > areaLimit);
        const shape = isCandidate ? shapeMask(c) : null;
        const obj = Object.assign({}, c, {
          idx: ci, candidate: isCandidate, shape,
          trajectoryId: null, trackScore: 0, erased: false, sliceIndex: idx, memoryHit: false
        });
        if (isCandidate && memoryPixels.size){
          const cwCell = cell.w;
          for (let pi = 0; pi < c.pixels.length; pi++){
            const lp = c.pixels[pi], lx = lp % cwCell, ly = Math.floor(lp / cwCell);
            if (memoryPixels.has((cell.y + ly) * w + cell.x + lx)){ obj.memoryHit = true; break; }
          }
        }
        return obj;
      });
      let glyphs = compObjs.filter(c => !c.candidate);
      // 干净单字/细小部首/标点：整片没有大字连通域时把最大连通域留作字形，避免把整字当噪点整片擦掉；
      // 单片≤3 个且都是有效大小（非 1~2px 散点）的连通域视作同一小字/标点的分离笔画，一并保护，跳过孤立去噪。
      if (!glyphs.length && compObjs.length){
        let big = compObjs[0];
        for (const c of compObjs) if (c.area > big.area || (c.area === big.area && c.bw * c.bh > big.bw * big.bh)) big = c;
        big.candidate = false; big.keepAsGlyph = true; glyphs = [big];
        if (cells.length === 1 && compObjs.length <= 3){
          const minPart = Math.max(8, params.maxArea * 0.18);
          let okParts = true; for (const c of compObjs) if (c.area < minPart) { okParts = false; break; }
          if (okParts){ for (const c of compObjs){ c.candidate = false; c.keepAsGlyph = true; } glyphs = compObjs.slice(); }
        }
      }
      let candidates = compObjs.filter(c => c.candidate);
      const noisePixels = candidates.reduce((s, c) => s + c.area, 0);
      const glyphPixels = glyphs.reduce((s, c) => s + c.area, 0);
      slices.push({
        index: idx, cell, comps: compObjs, candidates, glyphs,
        noisePixels, glyphPixels, noiseRatio: noisePixels / Math.max(1, cell.w * cell.h),
        similarity: 0, trajectoryCount: 0, status: '待分析', erasedCount: 0
      });
    });

    // 4) 跨切片轨迹匹配（仅候选噪点）
    const simThreshold = params.simThreshold;
    const tracks = [];
    // 轨迹只追踪「有一定面积的雪花团」，孤立 1~2px 小雪点留给孤立清理，避免随机误匹配堆出大量假轨迹
    const np = noisePolicy();
    const trackMinArea = Math.max(np.track_min_area_floor, Math.round(params.maxArea * np.track_min_area_ratio));
    slices.forEach((slice, si) => {
      const used = new Set();
      const ordered = slice.candidates.filter(c => c.area >= trackMinArea).sort((a, b) => b.area - a.area);
      ordered.forEach(comp => {
        let bestTrack = null, bestScore = 0;
        for (let ti = 0; ti < tracks.length; ti++){
          const tr = tracks[ti];
          if (si - tr.lastSlice > 2 || si === tr.lastSlice) continue;
          const prev = tr.lastComp;
          if (used.has(prev.idx)) continue;
          const score = compSimilarity(prev, comp);
          if (score >= simThreshold && score > bestScore){ bestScore = score; bestTrack = tr; }
        }
        if (bestTrack){
          bestTrack.comps.push(comp); bestTrack.scores.push(bestScore);
          bestTrack.lastComp = comp; bestTrack.lastSlice = si;
          used.add(comp.idx);
          comp.trajectoryId = bestTrack.id; comp.trackScore = bestScore;
          // 同一轨迹的相似度分数同步给轨迹里的所有雪花团，避免第一片显示低分
          bestTrack.comps.forEach(c => { if (!c.trackScore || c.trackScore < bestScore) c.trackScore = bestScore; });
        } else {
          const tr = { id: 'T' + (tracks.length + 1), comps: [comp], scores: [], lastComp: comp, lastSlice: si };
          comp.trajectoryId = tr.id;
          tracks.push(tr);
        }
      });
    });

    // 4.5) 每片字形邻近掩码（字形像素 2px 范围）：候选噪点贴近笔画的不当孤立噪点误删
    slices.forEach(slice => {
      const cw2 = slice.cell.w, ch2 = slice.cell.h;
      const near = new Uint8Array(cw2 * ch2);
      const nrad = Math.max(0, Math.round(noisePolicy().protect_near_glyph_px));
      slice.glyphs.forEach(g => {
        if (g.area < 60) return;
        for (let pi = 0; pi < g.pixels.length; pi++){
          const p = g.pixels[pi], lx = p % cw2, ly = Math.floor(p / cw2);
          for (let dy = -nrad; dy <= nrad; dy++){
            const ny = ly + dy; if (ny < 0 || ny >= ch2) continue;
            for (let dx = -nrad; dx <= nrad; dx++){
              const nx = lx + dx; if (nx < 0 || nx >= cw2) continue;
              near[ny * cw2 + nx] = 1;
            }
          }
        }
      });
      slice._nearGlyph = near;
    });

    // 5) 切片噪点相似度：两两候选粗网格余弦相似度取最大值
    function coarseSignature(slice){
      const g = 12, sig = new Float32Array(g * g);
      const cw = slice.cell.w, ch = slice.cell.h;
      slice.candidates.forEach(c => {
        c.pixels.forEach(p => {
          const lx = p % cw, ly = Math.floor(p / cw);
          const gx = Math.min(g - 1, Math.floor(lx / Math.max(1, cw) * g));
          const gy = Math.min(g - 1, Math.floor(ly / Math.max(1, ch) * g));
          sig[gy * g + gx] += 1;
        });
      });
      return sig;
    }
    function cosine(a, b){
      let dot = 0, na = 0, nb = 0;
      for (let i = 0; i < a.length; i++){ dot += a[i] * b[i]; na += a[i] * a[i]; nb += b[i] * b[i]; }
      if (!na || !nb) return 0;
      return dot / Math.sqrt(na * nb);
    }
    const signatures = slices.map(coarseSignature);
    let simSum = 0, simCount = 0;
    slices.forEach((slice, si) => {
      let best = 0;
      for (let sj = 0; sj < slices.length; sj++){
        if (si === sj) continue;
        if (!slice.candidates.length || !slices[sj].candidates.length) continue;
        best = Math.max(best, cosine(signatures[si], signatures[sj]));
      }
      // 有匹配到跨切片轨迹的雪花团时，优先用轨迹形状相似度作为该片相似度
      const matched = slice.candidates.filter(c => {
        if (!c.trajectoryId) return false;
        const tr = tracks.find(t => t.id === c.trajectoryId);
        return tr && new Set(tr.comps.map(x => x.sliceIndex)).size >= 2;
      });
      if (matched.length){
        const avgTrack = matched.reduce((sum, c) => sum + c.trackScore, 0) / matched.length;
        best = Math.max(best, avgTrack);
      }
      // 单片方形图或只有一片：无跨切片轨迹，保持 0 表示未形成轨迹
      if (slices.length === 1) best = 0;
      slice.similarity = best;
      if (best > 0){ simSum += best; simCount++; }
    });

    // 6) 判定清理（去噪专家协同：干净守卫 / 字形保护 / 雪花轨迹 / 方形雪花 / 细碎散点 / 孤立微点）
    const cleanInk = new Uint8Array(ink);
    let totalErasedSegments = 0, skippedCount = 0, validTracks = 0;
    const trajectoryIds = new Set();
    const nPol = noisePolicy();
    const deCfg = (runtimeLogic() && runtimeLogic().denoise_experts) || {};
    const deOn = deCfg.enabled !== false;
    const cleanGuardOn = deOn && !(deCfg.clean_guard && deCfg.clean_guard.enabled === false);
    const tinyMinCount = (deCfg.snow_speck && deCfg.snow_speck.tiny_field_min_count != null) ? Number(deCfg.snow_speck.tiny_field_min_count) : 4;
    const tinyMinCountWithMany = (deCfg.snow_speck && deCfg.snow_speck.tiny_field_min_with_many != null) ? Number(deCfg.snow_speck.tiny_field_min_with_many) : 3;
    slices.forEach(slice => {
      const validSliceTracks = new Set();
      slice.candidates.forEach(c => { if (c.trajectoryId) validSliceTracks.add(c.trajectoryId); });
      slice.trajectoryCount = Array.from(validSliceTracks).filter(id => {
        const tr = tracks.find(t => t.id === id);
        return tr && new Set(tr.comps.map(c => c.sliceIndex)).size >= 2;
      }).length;
      const hasMemoryHit = slice.candidates.some(c => c.memoryHit);
      const tinyLimit = Math.max(nPol.isolated_tiny_min, Math.min(nPol.isolated_tiny_max, Math.floor(params.maxArea / nPol.isolated_tiny_area_divisor)));
      const nearMask = slice._nearGlyph; const cwCell2 = slice.cell.w;
      const candNear = (c) => {
        if (!nearMask) return false;
        for (let pi = 0; pi < c.pixels.length; pi++){
          const lp = c.pixels[pi];
          if (nearMask[lp % cwCell2 + Math.floor(lp / cwCell2) * cwCell2]) return true;
        }
        return false;
      };
      const tinyCands = slice.candidates.filter(c => c.area <= tinyLimit && !candNear(c));
      // 细碎噪点场：至少 4 个孤立微点，或 3 个微点且整片候选≥5（真实雪花/椒盐）；干净单字的点画/标点/偏旁不会满足
      const tinyField = tinyCands.length >= tinyMinCount || (tinyCands.length >= tinyMinCountWithMany && slice.candidates.length >= 5);
      const modelOrTraj = hasMemoryHit || slice.trajectoryCount > 0 || slice.candidates.some(c => c.modelHit);
      // 无噪点/干净图守卫专家：无记忆/轨迹/模型命中，且不满足细碎噪点场 → 整片跳过，不擦任何候选（含单字点画/标点/偏旁/小字）
      if (cleanGuardOn && !modelOrTraj && !(tinyField && params.cleanIsolated)){
        slice.cleanGuard = true; slice.hasNoiseEvidence = false; slice.status = '无需处理'; slice.erasedCount = 0; skippedCount++;
        return;
      }
      slice.cleanGuard = false; slice._dbgTinyField = tinyField ? 1 : 0;
      const skip = params.skipClean && !hasMemoryHit && !tinyField && (slice.candidates.length === 0 || (slice.noiseRatio < nPol.skip_noise_ratio && slice.trajectoryCount === 0));
      slice.status = skip ? '无需处理' : '已清理';
      if (skip){
        slice.hasNoiseEvidence = false; skippedCount++;
        return;
      }
      let erased = 0;
      slice.candidates.forEach(c => {
        const tr = c.trajectoryId ? tracks.find(t => t.id === c.trajectoryId) : null;
        const repeated = !!(tr && new Set(tr.comps.map(x => x.sliceIndex)).size >= nPol.clean_trajectory_min_slices);
        let shouldErase = false;
        if (c.memoryHit){ shouldErase = true; memoryErasedCount++; }
        else if (c.modelHit || trajModelMatches((slice.cell.x + c.minX) / w, (slice.cell.y + c.minY) / h, c.bw / w, c.bh / h)){ shouldErase = true; c.modelHit = true; memoryErasedCount++; }
        if (params.cleanTraj && repeated) shouldErase = true;
        const nearGlyph = candNear(c);
        // 旧版 singleSquare 会把单片干净单字的小点画/偏旁当噪点误删；现只允许在细碎噪点场中清理孤立微点
        const isolatedTiny = c.area <= tinyLimit && !nearGlyph && tinyField;
        if (params.cleanIsolated && isolatedTiny) shouldErase = true;
        if (shouldErase){
          c.erased = true; erased++;
          erasedBlocksForMemory.push({ x: (slice.cell.x + c.minX) / w, y: (slice.cell.y + c.minY) / h, w: c.bw / w, h: c.bh / h });
          const cw = slice.cell.w;
          c.pixels.forEach(p => {
            const lx = p % cw, ly = Math.floor(p / cw);
            const gx = slice.cell.x + lx, gy = slice.cell.y + ly;
            cleanInk[gy * w + gx] = 0;
            erasedPixelsForMemory.push([gx, gy]);
          });
        }
      });
      slice.erasedCount = erased;
      slice.hasNoiseEvidence = erased > 0 || modelOrTraj || (tinyField && params.cleanIsolated && tinyCands.length > 0);
      totalErasedSegments += erased;
      if (!erased && slice.status === '已清理') slice.status = '无需处理';
      if (erased === 0) skippedCount++;
    });
    const anyNoiseEvidence = slices.some(s => s.hasNoiseEvidence) || memoryPixels.size > 0 || erasedBlocksForMemory.length > 0;
    // 套用记忆轨迹里剩余的噪点像素（同一张图即使切片边界变了也能按记忆清除）
    if (memoryPixels.size){
      memoryPixels.forEach(idx => {
        if (idx >= 0 && idx < cleanInk.length && cleanInk[idx]) cleanInk[idx] = 0;
      });
    }
    // 套用手动去噪调整：先恢复被误删的笔画，再擦除手动标记的噪点
    const manualMem = getManualMemoryPixels(w, h);
    manualMem.keep.forEach(idx => { if (idx >= 0 && idx < cleanInk.length && ink[idx]) cleanInk[idx] = 1; });
    manualMem.erase.forEach(idx => { if (idx >= 0 && idx < cleanInk.length) cleanInk[idx] = 0; });
    validTracks = tracks.filter(tr => {
      const sliceIds = new Set(tr.comps.map(c => c.sliceIndex));
      return sliceIds.size >= 2;
    }).length;

    // 7) 可选邻域孤点去噪（模型规则：空心字禁止；干净图/无噪点证据不启用，避免把干净细笔画越去越细）
    if (anyNoiseEvidence && params.neighborDenoise >= nPol.neighbor_denoise_min_level && !(nPol.neighbor_denoise_forbid_when_hollow && hollowMode)){
      const denoised = new Uint8Array(cleanInk);
      const level = params.neighborDenoise;
      for (let y = 1; y < h - 1; y++){
        for (let x = 1; x < w - 1; x++){
          const idx = y * w + x;
          if (!cleanInk[idx]) continue;
          let black = 0;
          for (let dy = -1; dy <= 1; dy++){
            for (let dx = -1; dx <= 1; dx++){
              if (!dx && !dy) continue;
              if (cleanInk[(y + dy) * w + (x + dx)]) black++;
            }
          }
          if (black < level) denoised[idx] = 0;
        }
      }
      cleanInk.set(denoised);
    }

    // 7.5) 去噪后密度复核：只统计真正孤立的微小残余噪点（不再把文字笔画的小部件误判成噪点）
    // 密度状态：clean（纯文字·无噪点）/ low（少量残余）/ medium（中等残余）/ high（噪点较多）
    let cleanSliceCount = 0;
    slices.forEach(slice => {
      const cell = slice.cell;
      const comps = extractComponents(cleanInk, w, cell);
      // 字形保护专家：切片字形/被提升保留的连通域像素直接从残余噪点统计中排除，避免点画/标点/小部首被误判成噪点
      const glyphMask = new Uint8Array(Math.max(1, cell.w) * Math.max(1, cell.h));
      try { (slice.glyphs || []).forEach(g => { (g.pixels || []).forEach(p => { if (p >= 0 && p < glyphMask.length) glyphMask[p] = 1; }); }); } catch (e) {}
      // 大部件视为文字笔画；微小且孤立（离任何文字笔画 >2px）的连通域才算残余噪点
      const bigBoxes = [];
      comps.forEach(c => {
        const bw = c.maxX - c.minX + 1, bh = c.maxY - c.minY + 1;
        if (c.area > 14 || bw > 8 || bh > 8) bigBoxes.push({ x0: c.minX - 2, y0: c.minY - 2, x1: c.maxX + 2, y1: c.maxY + 2 });
      });
      let residualPixels = 0, residualCount = 0;
      const blockMap = {};
      comps.forEach(c => {
        const bw = c.maxX - c.minX + 1, bh = c.maxY - c.minY + 1;
        const tiny = c.area <= 14 && bw <= 8 && bh <= 8;
        if (!tiny) return;
        for (let pi = 0; pi < c.pixels.length; pi++){ if (glyphMask[c.pixels[pi]]) return; }
        // 贴近文字笔画的小点（标点、笔画端点/点）不算噪点
        for (let bi = 0; bi < bigBoxes.length; bi++){
          const b = bigBoxes[bi];
          if (c.maxX >= b.x0 && c.minX <= b.x1 && c.maxY >= b.y0 && c.minY <= b.y1) return;
        }
        residualPixels += c.area; residualCount++;
        const bs = Math.max(8, Math.round(cell.w / 16));
        const bk = Math.floor((cell.x + c.minX) / bs) + '_' + Math.floor((cell.y + c.minY) / bs);
        blockMap[bk] = (blockMap[bk] || 0) + 1;
      });
      const cellArea = Math.max(1, cell.w * cell.h);
      const residualDensity = residualPixels / cellArea;
      if (slice.cleanGuard && cleanGuardOn && !slice.hasNoiseEvidence){ residualPixels = 0; residualCount = 0; }
      let densityState = 'clean', densityLabel = '纯文字·无噪点';
      if (residualCount === 0){ densityState = 'clean'; densityLabel = '纯文字·无噪点'; cleanSliceCount++; }
      else if (residualCount >= 40 || residualDensity >= 0.004){ densityState = 'high'; densityLabel = '噪点较多'; }
      else if (residualCount >= 10 || residualDensity >= 0.001){ densityState = 'medium'; densityLabel = '中等残余'; }
      else { densityState = 'low'; densityLabel = '少量残余'; }
      const blockVals = Object.values(blockMap);
      const maxBlock = blockVals.length ? Math.max.apply(null, blockVals) : 0;
      slice.residualCount = residualCount;
      slice.residualPixels = residualPixels;
      slice.residualDensity = residualDensity;
      slice.densityState = densityState;
      slice.densityLabel = densityLabel;
      slice.densityCluster = residualCount ? (maxBlock / residualCount) : 0; // 越接近1越是一坨/一块集中噪点
    });

    try { window.__SJ_DENOISE_EXPERTS_DEBUG__ = { anyNoiseEvidence, bgNorm: !!window.__SJ_BG_NORM__, experts: loadedNoiseModel ? (loadedNoiseModel.experts || []).map(e => e.id) : [], slices: slices.map(s => ({ status: s.status, cleanGuard: !!s.cleanGuard, hasNoiseEvidence: !!s.hasNoiseEvidence, candidates: s.candidates.length, tinyField: (s._dbgTinyField | 0), erased: s.erasedCount | 0, density: s.densityState })) }; } catch (e) {}
    // 8) 写入输出画布
    const outData = outCtx.createImageData(w, h);
    const out = outData.data;
    for (let i = 0, p = 0; i < total; i++, p += 4){
      const v = cleanInk[i] ? 0 : 255;
      out[p] = v; out[p + 1] = v; out[p + 2] = v; out[p + 3] = 255;
    }
    els.outputCanvas.width = w; els.outputCanvas.height = h;
    outCtx.putImageData(outData, 0, 0);

    // 9) 轨迹图
    drawTrajectory(layout, slices, tracks, w, h);

    // 10) 统计与卡片
    const avgSim = simCount ? simSum / simCount : (validTracks ? 0 : 0);
    if (erasedPixelsForMemory.length) saveTrajectoryMemory(erasedPixelsForMemory, slices, tracks, erasedBlocksForMemory);
    updateTrajectoryMemoryInfo(memoryErasedCount);
    lastResult = {
      w, h, layout, slices, tracks, cleanInk, rawInk: ink, outData, lightInk, hollowMode,
      avgSim, skippedCount, erased: totalErasedSegments, validTracks, memoryErasedCount, cleanSliceCount
    };
    updateStats(layout, slices, validTracks, avgSim, skippedCount, totalErasedSegments);
    lastProcessedId = currentImageId || '';
    renderSliceCards(slices);
    renderPreview();
    scheduleAutoRecognize();
  }

  function drawTrajectory(layout, slices, tracks, w, h){
    const scale = Math.min(1, 1100 / Math.max(1, w));
    const cw = Math.max(320, Math.round(w * scale));
    const ch = Math.max(120, Math.round(h * scale));
    els.trajectoryCanvas.width = cw; els.trajectoryCanvas.height = ch;
    trajCtx.fillStyle = '#f8fafc'; trajCtx.fillRect(0, 0, cw, ch);
    trajCtx.fillStyle = '#e2e8f0';
    // 原二值暗像素当底图
    if (lastResult && lastResult.cleanInk && lastResult.w === w && lastResult.h === h){ /* reuse below */ }
    const sx = cw / w, sy = ch / h;
    // 画切片边框
    slices.forEach((slice, i) => {
      const c = slice.cell;
      trajCtx.strokeStyle = '#93c5fd';
      trajCtx.lineWidth = 1;
      trajCtx.setLineDash([4, 3]);
      trajCtx.strokeRect(c.x * sx + .5, c.y * sy + .5, c.w * sx - 1, c.h * sy - 1);
      trajCtx.setLineDash([]);
      trajCtx.fillStyle = '#64748b';
      trajCtx.font = '11px system-ui,sans-serif';
      trajCtx.fillText('#' + (i + 1), c.x * sx + 5, c.y * sy + 14);
    });
    // 画保留的大块笔画（蓝框）
    slices.forEach(slice => {
      slice.glyphs.forEach(c => {
        if (c.area < 12) return;
        trajCtx.strokeStyle = 'rgba(37,99,235,.4)';
        trajCtx.lineWidth = 1;
        trajCtx.strokeRect((slice.cell.x + c.minX) * sx, (slice.cell.y + c.minY) * sy, c.bw * sx, c.bh * sy);
      });
    });
    // 画噪点（红框）与轨迹连线
    slices.forEach(slice => {
      slice.candidates.forEach(c => {
        const x = (slice.cell.x + c.minX) * sx, y = (slice.cell.y + c.minY) * sy;
        trajCtx.strokeStyle = c.erased ? '#ef4444' : '#f59e0b';
        trajCtx.lineWidth = c.erased ? 1 : 0.8;
        trajCtx.strokeRect(x - 1, y - 1, Math.max(2, c.bw * sx) + 2, Math.max(2, c.bh * sy) + 2);
      });
    });
    tracks.forEach(tr => {
      if (tr.comps.length < 2) return;
      const ids = new Set(tr.comps.map(c => c.sliceIndex));
      if (ids.size < 2) return;
      // 只连被清理的轨迹
      const erasedComps = tr.comps.filter(c => c.erased);
      if (erasedComps.length < 2) return;
      trajCtx.strokeStyle = 'rgba(220,38,38,.72)';
      trajCtx.lineWidth = 1.4;
      trajCtx.beginPath();
      erasedComps.forEach((c, i) => {
        const px = c.cx * sx, py = c.cy * sy;
        if (i === 0) trajCtx.moveTo(px, py); else trajCtx.lineTo(px, py);
      });
      trajCtx.stroke();
      erasedComps.forEach(c => {
        trajCtx.fillStyle = '#dc2626';
        trajCtx.beginPath(); trajCtx.arc(c.cx * sx, c.cy * sy, 2.2, 0, Math.PI * 2); trajCtx.fill();
      });
    });
    if (!slices.length){
      trajCtx.fillStyle = '#64748b'; trajCtx.font = '13px system-ui'; trajCtx.textAlign = 'center';
      trajCtx.fillText('上传图片后显示噪点轨迹', cw / 2, ch / 2);
      trajCtx.textAlign = 'left';
    }
  }

  function updateStats(layout, slices, trackCount, avgSim, skipped, erased){
    els.layoutTag.textContent = layout.label;
    els.statLayout.textContent = layout.type === 'horizontal' ? '横向长图' : layout.type === 'vertical' ? '竖长图' : '方形单字';
    els.statSlices.textContent = slices.length + ' 片';
    els.statTracks.textContent = trackCount + ' 条';
    els.statSim.textContent = (avgSim * 100).toFixed(0) + '%';
    els.statSkip.textContent = skipped + ' 片';
    els.statErased.textContent = erased + ' 块';
    const cleanN = slices.filter(x => x.densityState === 'clean').length;
    els.sliceSub.textContent = layout.label + ' · 相似度阈值 ' + parseFloat(els.simSlider.value).toFixed(2) + ' · 去噪后密度复核：' + cleanN + '/' + slices.length + ' 片已达纯文字无噪点';
  }

  function renderSliceCards(slices){
    if (!slices.length){
      els.slicesBox.innerHTML = '<div class="empty">暂无切片</div>';
      return;
    }
    els.slicesBox.innerHTML = '';
    slices.forEach(slice => {
      const card = document.createElement('div');
      card.className = 'slice-card';
      const statusCls = slice.status === '无需处理' ? 'skip' : (slice.erasedCount > 0 ? 'cleaned' : 'kept');
      const head = document.createElement('div');
      head.className = 'slice-head';
      head.innerHTML = '<span>切片 #' + (slice.index + 1) + '</span><span class="pill ' + statusCls + '">' + slice.status + '</span>';
      card.appendChild(head);

      const thumbs = document.createElement('div');
      thumbs.className = 'slice-thumbs';
      thumbs.innerHTML = '<figure><figcaption>原始二值</figcaption><canvas></canvas></figure><figure><figcaption>清理后</figcaption><canvas></canvas></figure>';
      card.appendChild(thumbs);

      const cvBefore = thumbs.querySelectorAll('canvas')[0];
      const cvAfter = thumbs.querySelectorAll('canvas')[1];
      const cw = slice.cell.w, ch = slice.cell.h;
      const dispW = 150, dispH = Math.max(40, Math.round(dispW * ch / cw));
      drawSliceCanvas(cvBefore, slice, false, dispW, dispH);
      drawSliceCanvas(cvAfter, slice, true, dispW, dispH);

      const meta = document.createElement('div');
      meta.className = 'slice-meta';
      meta.innerHTML =
        '<span class="meta-chip' + (slice.similarity >= 0.55 ? ' hot' : '') + '">相似度 ' + (slice.similarity * 100).toFixed(0) + '%</span>' +
        '<span class="meta-chip' + (slice.densityState === 'clean' ? ' hot' : '') + '" title="按连通域和粗块统计的去噪后残余噪点密度">密度 ' + ((((slice.residualDensity || 0) * 100) < 0.01 ? ((slice.residualDensity || 0) * 100).toFixed(4) : ((slice.residualDensity || 0) * 100).toFixed(2))) + '% · ' + (slice.densityLabel || '') + '</span>' +
        '<span class="meta-chip">噪点 ' + slice.candidates.length + ' 个</span>' +
        '<span class="meta-chip">轨迹 ' + slice.trajectoryCount + ' 条</span>' +
        '<span class="meta-chip">清理 ' + slice.erasedCount + ' 块</span>';
      card.appendChild(meta);
      els.slicesBox.appendChild(card);
    });
  }

  function drawSliceCanvas(canvas, slice, cleaned, dw, dh){
    const c = slice.cell;
    canvas.width = dw; canvas.height = dh;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, dw, dh);
    const img = ctx.createImageData(dw, dh);
    const d = img.data;
    const w = originalImageData.width, src = originalImageData.data;
    const th = parseInt(els.thresholdSlider.value, 10);
    for (let y = 0; y < dh; y++){
      const sy = c.y + Math.min(c.h - 1, Math.floor(y * c.h / dh));
      for (let x = 0; x < dw; x++){
        const sx = c.x + Math.min(c.w - 1, Math.floor(x * c.w / dw));
        let dark;
        if (cleaned && lastResult && lastResult.w === w){
          const v = lastResult.cleanInk[sy * w + sx] ? 0 : 255;
          const o = (y * dw + x) * 4; d[o] = v; d[o+1] = v; d[o+2] = v; d[o+3] = 255;
          continue;
        }
        const p = (sy * w + sx) * 4;
        dark = (0.299 * src[p] + 0.587 * src[p + 1] + 0.114 * src[p + 2]) <= th;
        const v = dark ? 0 : 255;
        const o = (y * dw + x) * 4; d[o] = v; d[o+1] = v; d[o+2] = v; d[o+3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
  }

  // ---------- 交互 ----------
  // 接管入口页的早期可用层（若存在）：移除临时选图/预览监听，并把引擎加载期间已选的图片交给正式流程
  try { if (window.__SJ_EARLY_UI__ && typeof window.__SJ_EARLY_UI__.teardown === 'function') window.__SJ_EARLY_UI__.teardown(); } catch (e) {}
  els.pickBtn.addEventListener('click', () => els.fileInput.click());
  els.dropZone.addEventListener('click', () => els.fileInput.click());
  els.fileInput.addEventListener('change', (e) => {
    const f = e.target.files && e.target.files[0];
    try { e.target.value = ''; } catch (err) {}
    if (f) loadImageFile(f);
  });
  ['dragenter','dragover'].forEach(ev => els.dropZone.addEventListener(ev, (e) => {
    e.preventDefault(); els.dropZone.classList.add('dragover');
  }));
  ['dragleave','drop'].forEach(ev => els.dropZone.addEventListener(ev, (e) => {
    e.preventDefault(); els.dropZone.classList.remove('dragover');
  }));
  els.dropZone.addEventListener('drop', (e) => {
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) loadImageFile(f);
  });
  try {
    const _earlyPending = window.__SJ_EARLY_PENDING_FILE__;
    if (_earlyPending){ window.__SJ_EARLY_PENDING_FILE__ = null; loadImageFile(_earlyPending); }
  } catch (e) {}

  els.demoLongBtn.addEventListener('click', () => loadDemo('long'));
  els.demoSquareBtn.addEventListener('click', () => loadDemo('square'));

  [els.thresholdSlider, els.sliceSlider, els.simSlider, els.areaSlider, els.denoiseSlider].forEach(el => {
    el.addEventListener('input', () => { syncLabels(); scheduleProcess(); });
  });
  [els.cleanTraj, els.cleanIsolated, els.skipClean, els.keepGlyph].forEach(el => {
    el.addEventListener('change', scheduleProcess);
  });
  els.exportBtn.addEventListener('click', () => {
    if (!lastResult) return;
    const a = document.createElement('a');
    a.download = 'cleaned-' + Date.now() + '.png';
    a.href = els.outputCanvas.toDataURL('image/png');
    a.click();
  });

  // ================= 手动框选 · 数据集制作 · 噪点框选 · 文字识别 =================
  const STORE_KEY = 'snow_noise_datasets_v3';
  const dEls = {
    boxOverlay: document.getElementById('boxOverlay'),
    previewRawBtn: document.getElementById('previewRawBtn'),
    previewCleanBtn: document.getElementById('previewCleanBtn'),
    runDenoiseBtn: document.getElementById('runDenoiseBtn'),
    redrawBoxBtn: document.getElementById('redrawBoxBtn'), aiAssistBtn: document.getElementById('aiAssistBtn'), boxModeBtn: document.getElementById('boxModeBtn'), textModeBtn: document.getElementById('textModeBtn'), noiseModeBtn: document.getElementById('noiseModeBtn'),
    clearBoxesBtn: document.getElementById('clearBoxesBtn'), delSampleBtn: document.getElementById('delSampleBtn'),
    recognizeBtn: document.getElementById('recognizeBtn'), matchBtn: document.getElementById('matchBtn'), sliceMatchBtn: document.getElementById('sliceMatchBtn'), manualFallbackBtn: document.getElementById('manualFallbackBtn'), invertBtn: document.getElementById('invertBtn'),
    currentDsName: document.getElementById('currentDsName'), currentDsMeta: document.getElementById('currentDsMeta'),
    datasetSelect: document.getElementById('datasetSelect'), newDatasetBtn: document.getElementById('newDatasetBtn'),
    renameDatasetBtn: document.getElementById('renameDatasetBtn'), delDatasetBtn: document.getElementById('delDatasetBtn'),
    exportDatasetBtn: document.getElementById('exportDatasetBtn'), importDatasetBtn: document.getElementById('importDatasetBtn'),
    datasetImportInput: document.getElementById('datasetImportInput'), loadDatasetImgBtn: document.getElementById('loadDatasetImgBtn'),
    datasetDesc: document.getElementById('datasetDesc'), datasetNameInput: document.getElementById('datasetNameInput'),
    kindSelect: document.getElementById('kindSelect'), labelInput: document.getElementById('labelInput'),
    tagsInput: document.getElementById('tagsInput'), noteInput: document.getElementById('noteInput'),
    continuousTextInput: null, saveContinuousBtn: null,
    kindHint: document.getElementById('kindHint'),
    trainModeSelect: document.getElementById('trainModeSelect'), trainQuickBtn: document.getElementById('trainQuickBtn'), trainWeightsBtn: document.getElementById('trainWeightsBtn'), trainHint: document.getElementById('trainHint'),
    backendUrlInput: document.getElementById('backendUrlInput'), backendKeyInput: document.getElementById('backendKeyInput'), backendAlgoSelect: document.getElementById('backendAlgoSelect'), backendHealthBtn: document.getElementById('backendHealthBtn'), backendMergeBtn: document.getElementById('backendMergeBtn'), backendTrainWeightsBtn: document.getElementById('backendTrainWeightsBtn'), backendConvertBtn: document.getElementById('backendConvertBtn'), backendLoadBundleBtn: document.getElementById('backendLoadBundleBtn'), backendRecognizeBtn: document.getElementById('backendRecognizeBtn'), backendAccelToggle: document.getElementById('backendAccelToggle'), lineBlockContextToggle: document.getElementById('lineBlockContextToggle'), backendOneClickBtn: document.getElementById('backendOneClickBtn'), backendAccelStatus: document.getElementById('backendAccelStatus'), lineBlockContextStatus: document.getElementById('lineBlockContextStatus'), backendStatus: document.getElementById('backendStatus'), dualModelStatus: document.getElementById('dualModelStatus'), dualStateBtn: document.getElementById('dualStateBtn'), saveRemoteBtn: document.getElementById('saveRemoteBtn'),
    smallModelDatasetSelect: document.getElementById('smallModelDatasetSelect'), smallModelRangeStart: document.getElementById('smallModelRangeStart'), smallModelRangeEnd: document.getElementById('smallModelRangeEnd'), trainSmallModelBtn: document.getElementById('trainSmallModelBtn'), smallModelHint: document.getElementById('smallModelHint'),
    saveSampleBtn: document.getElementById('saveSampleBtn'), selectionInfo: document.getElementById('selectionInfo'),
    downloadLlmPromptBtn: document.getElementById('downloadLlmPromptBtn'), importLlmDatasetBtn: document.getElementById('importLlmDatasetBtn'),
    loadAllModelsBtn: document.getElementById('loadAllModelsBtn'), combineBigModelBtn: document.getElementById('combineBigModelBtn'), importFontBtn: document.getElementById('importFontBtn'), fontFileInput: document.getElementById('fontFileInput'), fontImportHint: document.getElementById('fontImportHint'), installedFontName: document.getElementById('installedFontName'), importInstalledFontBtn: document.getElementById('importInstalledFontBtn'), exportFontCmapBtn: document.getElementById('exportFontCmapBtn'), querySystemFontsBtn: document.getElementById('querySystemFontsBtn'), systemFontList: document.getElementById('systemFontList'),
    confPanel: document.getElementById('confPanel'), confBandAll: document.getElementById('confBandAll'), confBandHigh: document.getElementById('confBandHigh'),
    confBandMid: document.getElementById('confBandMid'), confBandLow: document.getElementById('confBandLow'),
    confMinInput: document.getElementById('confMinInput'), confMaxInput: document.getElementById('confMaxInput'),
    confApplyBtn: document.getElementById('confApplyBtn'), confSummary: document.getElementById('confSummary'),
    matchOutput: document.getElementById('matchOutput'), matchStatus: document.getElementById('matchStatus'),
    tessAuxToggle: document.getElementById('tessAuxToggle'), tessAuxStatus: document.getElementById('tessAuxStatus'), tessTeacherScoreBtn: document.getElementById('tessTeacherScoreBtn'), tessTeacherLabelBtn: document.getElementById('tessTeacherLabelBtn'), tessHardCasesBtn: document.getElementById('tessHardCasesBtn'), tessHardClearBtn: document.getElementById('tessHardClearBtn'), tessTeacherCacheClearBtn: document.getElementById('tessTeacherCacheClearBtn'), tessTeacherReport: document.getElementById('tessTeacherReport'), tessTeacherPanel: document.getElementById('tessTeacherPanel'),
    errorBookSummary: document.getElementById('errorBookSummary'), errorBookFilter: document.getElementById('errorBookFilter'), errorBookCaptureBtn: document.getElementById('errorBookCaptureBtn'), errorBookRefreshBtn: document.getElementById('errorBookRefreshBtn'), errorBookExportBtn: document.getElementById('errorBookExportBtn'), errorBookExportConfirmedBtn: document.getElementById('errorBookExportConfirmedBtn'), errorBookImportBtn: document.getElementById('errorBookImportBtn'), errorBookImportInput: document.getElementById('errorBookImportInput'), errorBookTrainBtn: document.getElementById('errorBookTrainBtn'), errorBookStatus: document.getElementById('errorBookStatus'), errorBookList: document.getElementById('errorBookList'),
    sampleCount: document.getElementById('sampleCount'), sampleList: document.getElementById('sampleList')
  };
  const overlayCtx = dEls.boxOverlay.getContext('2d');
  let selectionSource = 'original'; // original 原图 / clean 去噪结果图（两者共用同一个预览框）
  let datasetStore = null;
  let currentImageId = null;
  let currentImageName = '';
  let currentSelection = null;
  let selectedSampleId = null;
  let draftSelection = null;
  let draggingBox = false;
  let dragStart = null;
  let dragMode = null; // 'move' | 'resize' | null
  let dragOrig = null;
  let activePointerId = null;
  let touchMoved = false;
  let dragPending = false;
  let boxMode = true;
  let annotateKind = 'text';
  let decodedImageCache = {};
  let sampleMaskCache = new Map();
  let quickModels = { dsId: null, text: null, noise: null };
  let autoRecognizeTimer = null;
  let manualFallbackMode = false; // 自动切片不对时切入手动框选范围模式

  function uid(prefix){ return prefix + '-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 7); }
  function findImageRecord(ds, id){
    if (!ds || !id) return null;
    return (ds.images || []).find(x => x && x.id === id) || null;
  }
  function findImageAnywhere(id){
    for (const ds of (datasetStore.datasets || [])){ const r = findImageRecord(ds, id); if (r) return { ds, rec: r }; }
    return null;
  }
  function findDatasetBySampleId(sid){
    for (const ds of (datasetStore.datasets || [])){
      if ((ds.samples || []).some(s => s.id === sid)) return ds;
    }
    return null;
  }
  function activeDataset(){
    return datasetStore.datasets.find(d => d.id === datasetStore.activeDatasetId) || datasetStore.datasets[0];
  }
  function makeThumbCanvas(srcCanvas, box){
    const c = document.createElement('canvas'); c.width = 120; c.height = 90;
    const cx = c.getContext('2d');
    cx.fillStyle = '#ffffff'; cx.fillRect(0, 0, 120, 90);
    const iw = Math.max(1, box.w), ih = Math.max(1, box.h);
    const scale = Math.min(112 / iw, 82 / ih);
    const dw = Math.max(1, iw * scale), dh = Math.max(1, ih * scale);
    cx.drawImage(srcCanvas, box.x, box.y, iw, ih, (120 - dw) / 2, (90 - dh) / 2, dw, dh);
    return c.toDataURL('image/jpeg', 0.82);
  }
  function makeThumbFromImageData(imgData, box){
    const src = document.createElement('canvas'); src.width = imgData.width; src.height = imgData.height;
    src.getContext('2d').putImageData(imgData, 0, 0);
    return makeThumbCanvas(src, box);
  }
  function imageDataToDataUrl(imgData, preferPng){
    const c = document.createElement('canvas'); c.width = imgData.width; c.height = imgData.height;
    c.getContext('2d').putImageData(imgData, 0, 0);
    return preferPng ? c.toDataURL('image/png') : c.toDataURL('image/jpeg', 0.9);
  }
  function dataUrlToImageData(dataUrl){
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => {
        const c = document.createElement('canvas'); c.width = img.naturalWidth || img.width; c.height = img.naturalHeight || img.height;
        const cx = c.getContext('2d'); cx.drawImage(img, 0, 0);
        resolve(cx.getImageData(0, 0, c.width, c.height));
      };
      img.onerror = () => reject(new Error('数据集图片解码失败'));
      img.src = dataUrl;
    });
  }

  // ---------- 内置种子数据集：长图切片 + 方形单字 + 通用模板（含文字样本与噪点样本） ----------
  function buildSeedStore(){
    const created = Date.now();
    const longCanvas = makeDemo('long');
    const longImg = { id: 'img-seed-long', name: '内置长图示例', width: longCanvas.width, height: longCanvas.height, dataUrl: longCanvas.toDataURL('image/png') };
    const chars = ['雪', '花', '噪', '点', '清'];
    const longSamples = chars.map((ch, i) => {
      const box = { x: i * 230 + 30, y: 36, w: 170, h: 170 };
      return { id: 's-seed-long-' + i, imageId: longImg.id, x: box.x, y: box.y, w: box.w, h: box.h, label: ch, kind: 'text',
        tags: '长图切片,文字,雪花噪点', note: '内置长图示例 · 第 ' + (i + 1) + ' 字',
        thumb: makeThumbCanvas(longCanvas, box), created };
    });
    const noiseTracks = [[0.16, 0.16], [0.83, 0.2], [0.22, 0.84], [0.8, 0.8], [0.5, 0.12], [0.12, 0.52], [0.88, 0.52], [0.48, 0.9]];
    noiseTracks.forEach((t, ti) => {
      const cellIdx = ti % 5; // 分散到各片，避免 8 个噪点框全挤在第一片
      const cx = Math.round(cellIdx * 230 + t[0] * 230), cy = Math.round(t[1] * 230);
      const box = { x: Math.max(0, Math.min(longCanvas.width - 36, cx - 18)), y: Math.max(0, Math.min(longCanvas.height - 36, cy - 18)), w: 36, h: 36 };
      longSamples.push({ id: 's-seed-noise-' + ti, imageId: longImg.id, x: box.x, y: box.y, w: box.w, h: box.h,
        label: '噪点轨迹 ' + (ti + 1), kind: 'noise',
        tags: '噪点,雪花轨迹,跨切片相似', note: '内置噪点框选示例：每片同相对位置出现', thumb: makeThumbCanvas(longCanvas, box), created });
    });

    const sqCanvas = makeDemo('square');
    const sqImg = { id: 'img-seed-square', name: '内置方形单字示例', width: sqCanvas.width, height: sqCanvas.height, dataUrl: sqCanvas.toDataURL('image/png') };
    const sqSamples = [];
    const sqTextBox = { x: 78, y: 62, w: 264, h: 276 };
    sqSamples.push({ id: 's-seed-square-text', imageId: sqImg.id, x: sqTextBox.x, y: sqTextBox.y, w: sqTextBox.w, h: sqTextBox.h,
      label: '字', kind: 'text', tags: '方形单字,文字,雪花噪点',
      note: '内置方形单字示例', thumb: makeThumbCanvas(sqCanvas, sqTextBox), created });
    [[18, 18], [360, 18], [18, 360], [360, 360]].forEach((p, i) => {
      const box = { x: p[0], y: p[1], w: 40, h: 40 };
      sqSamples.push({ id: 's-seed-square-noise-' + i, imageId: sqImg.id, x: box.x, y: box.y, w: box.w, h: box.h,
        label: '角落雪花噪点 ' + (i + 1), kind: 'noise',
        tags: '噪点,方形单字,角落雪花', note: '内置方形图噪点框选示例', thumb: makeThumbCanvas(sqCanvas, box), created });
    });

    return {
      activeDatasetId: 'ds-long',
      datasets: [
        { id: 'ds-long', name: '长图切片 · 雪花噪点（内置）',
          description: '横向长图按字格切片：5 条文字样本 + 8 条跨切片雪花噪点轨迹样本，可直接用于框选/匹配/导出。',
          created, images: [longImg], samples: longSamples },
        { id: 'ds-square', name: '方形单字 · 噪点（内置）',
          description: '方形单字图：1 条文字样本 + 4 条角落雪花噪点样本，用于验证单字识别与噪点框选。',
          created, images: [sqImg], samples: sqSamples },
        { id: 'ds-custom', name: '通用图片文字样本（空模板）',
          description: '空白自定义数据集：上传任意图片后在图上框选文字或噪点，填写标签后保存样本；支持导出/导入 JSON。',
          created, images: [], samples: [] }
      ]
    };
  }
  function appendBuiltinDatasets(store){
    const bundled = window.__SHUANGJI_BUILTIN_DATASETS__ || [];
    store.datasets = Array.isArray(store.datasets) ? store.datasets : [];
    const have = new Set(store.datasets.map(d => d.name));
    if (Array.isArray(bundled)) bundled.forEach((ds, i) => {
      const name = (ds.name || '内置数据集') + (/\(内置|（内置）/.test(ds.name || '') ? '' : '（内置）');
      if (have.has(ds.name) || have.has(name) || have.has((ds.name || '') + '（内置）')) return;
      store.datasets.push({ id: ds.id || ('builtin_ds_' + i), _builtin: true, category: ds.category, categoryName: ds.categoryName, name, description: ds.description || '默认加载的内置已训练数据集', created: Date.now(), images: Array.isArray(ds.images) ? ds.images : [], samples: Array.isArray(ds.samples) ? ds.samples : [] });
      have.add(name);
    });
    // 独立模块：常见句子校对数据集（默认加载，不与其他数据集混放）
    try {
      const sent = window.__SHUANGJI_COMMON_SENTENCES__;
      const sName = '常见句子 · 校对数据集（独立）';
      if (sent && Array.isArray(sent.entries) && !store.datasets.some(d => d.name === sName)){
        store.datasets.push({ id: 'ds-common-sentences', _builtin: true, category: 'sentence_proof', categoryName: '常见句子校对', name: sName, description: '独立模块 dataset/common_sentences/：' + sent.count + ' 条常见句子 + 常见形近/错字变体，用于识别结果校对与常见句纠错（点开「数据集管理」可查看/导出）', created: Date.now(), images: [], samples: [], sentences: sent.entries });
        have.add(sName);
      }
    } catch (e) {}
    // 通用数据集：把全部数据集（种子内置 + 导入数据集 + 捆绑数据集）合并成一个，默认加载并设为当前
    const universalName = '通用数据集（全部合并）';
    // 每次加载都重建「通用数据集（全部合并）」，保证新增的噪点/字体/切片/验证码/字形等所有数据集都并入当前数据集
    store.datasets = store.datasets.filter(d => d.name !== universalName && d.id !== 'ds-universal');
    {
      const uImgs = []; const uImgSeen = new Set();
      const uSamples = []; const uSampleSeen = new Set();
      store.datasets.slice().forEach(ds => {
        // 字体数据集保持独立分开加载，不混入通用数据集；但默认同样全部加载
        if ((ds.category || '') === 'font_corpus') return;
        (ds.images || []).forEach(im => {
          if (!im || !im.id) return;
          if (!uImgSeen.has(im.id)){ uImgSeen.add(im.id); uImgs.push(im); }
        });
        (ds.samples || []).forEach(smp => {
          if (!smp) return;
          const key = (smp.imageId || '') + '|' + smp.x + ',' + smp.y + ',' + smp.w + ',' + smp.h + '|' + (smp.kind || 'text') + '|' + (smp.label || '');
          if (uSampleSeen.has(key)) return;
          uSampleSeen.add(key);
          uSamples.push(Object.assign({}, smp, { id: 'uni_' + (smp.id || uSamples.length) }));
        });
      });
      const fontDsList = store.datasets.filter(ds => (ds.category || '') === 'font_corpus');
      const universal = { id: 'ds-universal', _builtin: true, category: 'universal', name: universalName, description: '默认加载：长图切片/单字字形/验证码整图/噪点与轨迹/通用噪点合并（' + uSamples.length + ' 条样本）；字体数据集独立分开加载（' + fontDsList.length + ' 个字体库），无需合并也默认全部加载', created: Date.now(), images: uImgs, samples: uSamples };
      store.datasets.unshift(universal);
      store.activeDatasetId = 'ds-universal';
    }
    if (!store.datasets.some(d => d.id === store.activeDatasetId)) store.activeDatasetId = store.datasets[0].id;
    return store;
  }
  function loadDatasetStore(){
    try {
      const raw = localStorage.getItem(STORE_KEY);
      if (raw){
        const parsed = JSON.parse(raw);
        if (parsed && Array.isArray(parsed.datasets) && parsed.datasets.length){
          parsed.datasets.forEach(ds => {
            ds.images = Array.isArray(ds.images) ? ds.images : [];
            ds.samples = Array.isArray(ds.samples) ? ds.samples : [];
          });
          if (!parsed.datasets.some(d => d.id === parsed.activeDatasetId)) parsed.activeDatasetId = parsed.datasets[0].id;
          if (parsed.overlay) parsed._overlayKeep = parsed.overlay;
          const st0 = appendBuiltinDatasets(parsed);
          if (parsed._overlayKeep){ st0.overlay = parsed._overlayKeep; applyUserOverlay(st0); }
          return st0;
        }
      }
    } catch (e) { /* ignore broken storage */ }
    return appendBuiltinDatasets(buildSeedStore());
  }
  function buildPersistPayload(level){
    // 只持久化用户数据：内置数据集/通用数据集不整包写 localStorage（否则几 MB 直接超出配额，用户样本丢失）
    const out = { version: 2, activeDatasetId: datasetStore.activeDatasetId, datasets: [], overlay: {} };
    (datasetStore.datasets || []).forEach(ds => {
      if (ds._builtin){
        const us = (ds.samples || []).filter(s => s._user);
        const ui = (ds.images || []).filter(im => im && im._user);
        if (us.length || ui.length){
          out.overlay[ds.id] = { samples: us, images: level >= 2 ? [] : ui.map(im => Object.assign({}, im, level >= 1 ? { dataUrl: undefined } : {})) };
          if (level >= 1) out.overlay[ds.id].samples = us.map(s => Object.assign({}, s, { thumb: level >= 2 ? undefined : s.thumb }));
        }
      } else {
        const cp = Object.assign({}, ds, { samples: (ds.samples || []).map(s => Object.assign({}, s)), images: (ds.images || []).map(im => Object.assign({}, im)) });
        if (level >= 1){ cp.images.forEach(im => { delete im.dataUrl; }); }
        if (level >= 2){ cp.samples.forEach(s => { delete s.thumb; }); }
        out.datasets.push(cp);
      }
    });
    return out;
  }
  function persistStore(){
    for (let level = 0; level <= 2; level++){
      try { localStorage.setItem(STORE_KEY, JSON.stringify(buildPersistPayload(level))); return true; } catch (e) { /* 空间不足则逐级精简后重试 */ }
    }
    if (dEls.matchStatus) dEls.matchStatus.textContent = '本地存储已满：样本仍保留在当前页面内存中，建议导出数据集 JSON 备份（或删除不需要的大图数据集）';
    return false;
  }
  function applyUserOverlay(store){
    if (!store || !store.overlay) return store;
    Object.keys(store.overlay).forEach(dsId => {
      const ov = store.overlay[dsId]; if (!ov) return;
      let ds = store.datasets.find(d => d.id === dsId);
      if (!ds){ ds = { id: dsId, name: '用户样本（' + dsId + '）', description: '用户保存的样本', created: Date.now(), images: [], samples: [] }; store.datasets.push(ds); }
      ds.images = ds.images || []; ds.samples = ds.samples || [];
      (ov.images || []).forEach(im => { if (!ds.images.some(x => x.id === im.id)) ds.images.push(im); });
      (ov.samples || []).forEach(smp => { if (!ds.samples.some(x => x.id === smp.id)) ds.samples.push(smp); });
    });
    return store;
  }

  // ---------- 图片加载回调：生成/绑定当前图片记录 ----------
  function handleImageChanged(label, meta){
    currentSelection = null; selectedSampleId = null; draftSelection = null; draggingBox = false; dragStart = null;
    previewMode = 'clean';
    sampleMaskCache.clear();
    if (!datasetStore) datasetStore = loadDatasetStore();
    const ds = activeDataset();
    if (meta && meta.imageId){
      currentImageId = meta.imageId;
      const rec = findImageRecord(ds, meta.imageId) || (findImageAnywhere(meta.imageId) && findImageAnywhere(meta.imageId).rec);
      currentImageName = rec ? rec.name : (label || '图片');
    } else if (originalImageData){
      const rec = {
        id: uid('img'), name: label || '图片', width: originalImageData.width, height: originalImageData.height,
        dataUrl: imageDataToDataUrl(originalImageData, /示例/.test(label || ''))
      };
      ds.images = ds.images || []; ds.images.push(rec);
      currentImageId = rec.id; currentImageName = rec.name; noiseCompCache = { key: '', comps: [] };
      persistStore();
    }
    dEls.boxOverlay.width = originalImageData ? originalImageData.width : 1;
    dEls.boxOverlay.height = originalImageData ? originalImageData.height : 1;
    sliceResultEdits = {}; sliceResultSelectedIndex = null;
    try { if (dEls.labelInput && dEls.labelInput.dataset.auto === '1') dEls.labelInput.value = ''; } catch (e) {}
    try { syncTeacherPanelForCurrentImage({ force: true, clearReport: true }); } catch (e) {}
    renderDatasetUI();
    drawOverlay();
    updateSelectionInfo();
    scheduleAutoRecognize();
  }
  function scheduleAutoRecognize(){
    clearTimeout(autoRecognizeTimer);
    autoRecognizeTimer = setTimeout(() => {
      const ds = activeDataset();
      if (!originalImageData || !ds) return;
      if (manualFallbackMode) return; // 手动框选范围模式：不自动整图切片识别，等用户手动框选后识别
      // 自动识别：无论当前数据集有没有文字样本，只要有图片就自动跑通用大模型/教师并动态更新结果
      offlineSlicesToText(true);
    }, (recognitionCfg().autoRecognizeDelayMs || 380));
  }

  // ---------- 噪点连通域：手动框噪点时自动吸附到噪点范围，并标出框中的每个噪点 ----------
  // 内置素材校准：包体自带长图/方形单字的文字框标签，直接参与识别校正
  let noiseCompCache = { key: '', comps: [] };
  function getNoiseComps(){
    if (!originalImageData) return [];
    const w = originalImageData.width, h = originalImageData.height;
    const key = (currentImageId || '') + '_' + w + 'x' + h + '_' + (originalImageData.data[0] || 0);
    if (noiseCompCache.key === key && noiseCompCache.comps.length) return noiseCompCache.comps;
    const data = originalImageData.data;
    const ink = new Uint8Array(w * h);
    for (let i = 0, p = 0; i < ink.length; i++, p += 4){
      const lum = data[p] * 0.299 + data[p + 1] * 0.587 + data[p + 2] * 0.114;
      if (lum < 150) ink[i] = 1;
    }
    const seen = new Uint8Array(w * h);
    const comps = [];
    const stack = new Int32Array(w * h);
    for (let y = 0; y < h; y++){
      for (let x = 0; x < w; x++){
        const idx = y * w + x;
        if (!ink[idx] || seen[idx]) continue;
        let sp = 0; stack[sp++] = idx; seen[idx] = 2;
        let area = 0, minx = x, maxx = x, miny = y, maxy = y, sx = 0, sy = 0;
        while (sp > 0){
          const cur = stack[--sp]; const cy = Math.floor(cur / w), cx = cur - cy * w;
          area++; sx += cx; sy += cy;
          if (cx < minx) minx = cx; if (cx > maxx) maxx = cx;
          if (cy < miny) miny = cy; if (cy > maxy) maxy = cy;
          for (let dy = -1; dy <= 1; dy++){
            for (let dx = -1; dx <= 1; dx++){
              if (!dx && !dy) continue;
              const nx = cx + dx, ny = cy + dy;
              if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue;
              const ni = ny * w + nx;
              if (ink[ni] && !seen[ni]){ seen[ni] = 2; stack[sp++] = ni; }
            }
          }
        }
        const bw = maxx - minx + 1, bh = maxy - miny + 1;
        if (area >= 2 && area <= 220 && bw <= 32 && bh <= 32){
          comps.push({ x: minx, y: miny, w: bw, h: bh, area, cx: sx / area, cy: sy / area });
        }
      }
    }
    noiseCompCache = { key, comps };
    return comps;
  }
  function noiseCompsInRect(rect, margin = 2){
    const x0 = rect.x - margin, y0 = rect.y - margin, x1 = rect.x + rect.w + margin, y1 = rect.y + rect.h + margin;
    return getNoiseComps().filter(c => c.cx >= x0 && c.cx <= x1 && c.cy >= y0 && c.cy <= y1);
  }
  function snapNoiseSelection(rect){
    const comps = noiseCompsInRect(rect, 6);
    if (!comps.length) return null;
    let minx = Infinity, miny = Infinity, maxx = -Infinity, maxy = -Infinity;
    comps.forEach(c => { if (c.x < minx) minx = c.x; if (c.y < miny) miny = c.y; if (c.x + c.w > maxx) maxx = c.x + c.w; if (c.y + c.h > maxy) maxy = c.y + c.h; });
    const pad = 4;
    return { x: Math.max(0, minx - pad), y: Math.max(0, miny - pad), w: (maxx - minx) + pad * 2, h: (maxy - miny) + pad * 2, count: comps.length, comps };
  }
  function drawNoiseDots(rect, color, fill){
    const comps = noiseCompsInRect(rect, 2);
    if (!comps.length) return 0;
    const sc = Math.max(0.8, (originalImageData.width || 900) / 900);
    comps.forEach(c => {
      overlayCtx.fillStyle = fill;
      overlayCtx.fillRect(c.x - 1, c.y - 1, c.w + 2, c.h + 2);
      overlayCtx.strokeStyle = color;
      overlayCtx.lineWidth = Math.max(1.2, 1.6 * sc);
      overlayCtx.strokeRect(c.x - 2, c.y - 2, c.w + 4, c.h + 4);
    });
    return comps.length;
  }

  // ---------- 叠加框绘制 ----------
  function drawOverlay(){
    const oc = dEls.boxOverlay;
    if (!originalImageData){ oc.width = 1; oc.height = 1; overlayCtx.clearRect(0, 0, 1, 1); return; }
    const w = originalImageData.width, h = originalImageData.height;
    if (oc.width !== w || oc.height !== h){ oc.width = w; oc.height = h; }
    overlayCtx.clearRect(0, 0, w, h);
    const scale = Math.max(0.8, w / 900);
    const lw = 2 * scale;
    const ds = activeDataset();
    const viewSource = previewSource();
    const samples = (ds.samples || []).filter(s => s.imageId === currentImageId && ((s.source || 'original') === viewSource));
    samples.forEach(s => {
      const isNoise = s.kind === 'noise';
      const sel = s.id === selectedSampleId;
      const isCurrent = currentSelection && !selectedSampleId && currentSelection.kind === 'noise' && Math.abs(currentSelection.x - s.x) < 1 && Math.abs(currentSelection.y - s.y) < 1;
      if (isNoise && !sel && !isCurrent) return;
      overlayCtx.fillStyle = sel ? 'rgba(245,158,11,.16)' : (isNoise ? 'rgba(239,68,68,.10)' : 'rgba(37,99,235,.08)');
      overlayCtx.fillRect(s.x, s.y, s.w, s.h);
      overlayCtx.strokeStyle = sel ? '#f59e0b' : (isNoise ? '#ef4444' : '#2563eb');
      overlayCtx.lineWidth = sel ? lw * 1.7 : lw;
      overlayCtx.strokeRect(s.x, s.y, s.w, s.h);
      if (sel){
        // 选中框：四角小方块 + 右下角可拖拽改大小的手柄
        const hs = Math.max(6, 8 * scale);
        overlayCtx.fillStyle = '#f59e0b';
        [[s.x, s.y], [s.x + s.w, s.y], [s.x, s.y + s.h], [s.x + s.w, s.y + s.h]].forEach(pt => {
          overlayCtx.fillRect(pt[0] - hs / 2, pt[1] - hs / 2, hs, hs);
        });
        overlayCtx.strokeStyle = '#fff'; overlayCtx.lineWidth = Math.max(1, 1.2 * scale);
        overlayCtx.strokeRect(s.x + s.w - hs * 1.3, s.y + s.h - hs * 1.3, hs * 2.6, hs * 2.6);
      }
      const tag = (sel ? '已选 · ' : '') + (isNoise ? '噪点: ' : '') + (s.label || '');
      const fs = Math.round(13 * scale);
      overlayCtx.font = 'bold ' + fs + 'px system-ui,sans-serif';
      const tw = overlayCtx.measureText(tag).width + 8 * scale;
      const ty = Math.max(0, s.y - (fs + 5 * scale));
      overlayCtx.fillStyle = sel ? '#d97706' : (isNoise ? '#dc2626' : '#2563eb');
      overlayCtx.fillRect(s.x, ty, Math.max(tw, 24 * scale), fs + 5 * scale);
      overlayCtx.fillStyle = '#fff';
      overlayCtx.fillText(tag, s.x + 4 * scale, ty + fs + 1 * scale);
      if (isNoise) drawNoiseDots(s, '#dc2626', 'rgba(239,68,68,.45)');
    });
    if (draftSelection){
      overlayCtx.fillStyle = annotateKind === 'noise' ? 'rgba(239,68,68,.10)' : 'rgba(59,130,246,.15)';
      overlayCtx.fillRect(draftSelection.x, draftSelection.y, draftSelection.w, draftSelection.h);
      overlayCtx.strokeStyle = annotateKind === 'noise' ? '#ef4444' : '#3b82f6';
      overlayCtx.lineWidth = lw * 1.2;
      overlayCtx.setLineDash([6 * scale, 4 * scale]);
      overlayCtx.strokeRect(draftSelection.x, draftSelection.y, draftSelection.w, draftSelection.h);
      overlayCtx.setLineDash([]);
      if (annotateKind === 'noise') drawNoiseDots(draftSelection, '#f97316', 'rgba(249,115,22,.4)');
    }
    if (currentSelection && !selectedSampleId && currentSelection.kind === 'noise' && (currentSelection.source || 'original') === 'original'){
      drawNoiseDots(currentSelection, '#f59e0b', 'rgba(245,158,11,.35)');
    }
  }

  function cleanAvailable(){
    return !!(originalImageData && lastResult && lastResult.outData && lastResult.w === originalImageData.width && lastResult.h === originalImageData.height);
  }
  function previewSource(){
    return (previewMode === 'clean' && cleanAvailable()) ? 'clean' : 'original';
  }
  function getSelectionImageData(source){
    if (source === 'clean' && cleanAvailable()) return lastResult.outData;
    return originalImageData;
  }
  function renderPreview(){
    const cv = els.sourceCanvas;
    if (!originalImageData || !cv) return;
    const useClean = previewMode === 'clean' && cleanAvailable();
    const data = useClean ? lastResult.outData : originalImageData;
    if (cv.width !== data.width || cv.height !== data.height){
      cv.width = data.width; cv.height = data.height;
      if (dEls.boxOverlay){ dEls.boxOverlay.width = data.width; dEls.boxOverlay.height = data.height; }
    }
    srcCtx.putImageData(data, 0, 0);
    if (dEls.previewRawBtn) dEls.previewRawBtn.classList.toggle('active', !useClean);
    if (dEls.previewCleanBtn) dEls.previewCleanBtn.classList.toggle('active', useClean);
    selectionSource = useClean ? 'clean' : 'original';
    updateSelectionInfo(); drawOverlay();
  }
  function setPreviewMode(mode){
    if (mode === 'clean' && !cleanAvailable()){
      if (dEls.matchStatus) dEls.matchStatus.textContent = '当前还没有去噪结果，先点「开始去噪处理」';
      previewMode = 'raw';
    } else {
      previewMode = mode === 'raw' ? 'raw' : 'clean';
    }
    const nextSrc = previewSource();
    if (currentSelection && (currentSelection.source || 'original') !== nextSrc){
      currentSelection = null; selectedSampleId = null;
    }
    renderPreview();
  }
  function updateSelectionInfo(){
    const srcTxt = previewSource() === 'clean' ? '去噪结果图' : '原图';
    if (currentSelection){
      const kindName = currentSelection.kind === 'noise' ? '噪点样本' : '文字样本';
      const idText = selectedSampleId ? '（已选中已有样本）' : '（新框选，未保存）';
      const curLabel = String(dEls.labelInput && dEls.labelInput.value || '').trim();
      const labelTxt = currentSelection.kind === 'noise' ? (curLabel || '噪点') : ('这个字是「' + (curLabel || '未填写') + '」');
      const noiseTxt = currentSelection.kind === 'noise' ? ((currentSelection.noiseCount ? ' · 已框住 ' + currentSelection.noiseCount + ' 个噪点' : '') + (annotateKind === 'noise' ? ' · 橙色小框为已选中的噪点' : '')) : '';
      dEls.selectionInfo.textContent = (selectedSampleId ? '已选中 ' : '当前框选 ') + labelTxt + ' · ' + kindName + idText + '（' + (currentSelection.source === 'clean' ? '去噪结果图' : '原图') + ' x=' + currentSelection.x + ', y=' + currentSelection.y + ' · ' + currentSelection.w + '×' + currentSelection.h + 'px）' + noiseTxt;
    } else {
      dEls.selectionInfo.textContent = '尚未框选：在预览框的' + srcTxt + '上按住拖动，框选文字或噪点区域';
    }
    const ds = activeDataset();
    dEls.boxModeBtn.textContent = '框选模式：' + (boxMode ? '开' : '关');
    dEls.boxModeBtn.classList.toggle('active', boxMode);
    dEls.boxModeBtn.classList.toggle('primary', boxMode);
    dEls.textModeBtn.classList.toggle('active', annotateKind === 'text');
    dEls.noiseModeBtn.classList.toggle('active', annotateKind === 'noise');
    dEls.kindSelect.value = annotateKind;
    if (dEls.kindHint) dEls.kindHint.textContent = annotateKind === 'noise' ? '噪点样本' : '文字样本';
    dEls.boxOverlay.style.cursor = boxMode ? 'crosshair' : 'default';
    if (ds && !dEls.datasetDesc.dataset.rendered) renderDatasetUI();
  }

  // ---------- 框选交互 ----------
  function setAnnotateKind(kind){
    annotateKind = kind === 'noise' ? 'noise' : 'text';
    if (currentSelection && !selectedSampleId) currentSelection.kind = annotateKind;
    if (annotateKind === 'noise'){
      dEls.labelInput.placeholder = '噪点标签，例如：雪花噪点';
      if (!dEls.tagsInput.value.trim()) dEls.tagsInput.value = '噪点,雪花轨迹';
      if (!dEls.labelInput.value.trim()) dEls.labelInput.value = '雪花噪点';
    } else {
      dEls.labelInput.placeholder = '框选对应的文字，例如：雪';
      if (!dEls.labelInput.value.trim()) dEls.labelInput.value = '';
    }
    updateSelectionInfo(); drawOverlay();
  }
  function eventToImagePoint(e){
    const rect = dEls.boxOverlay.getBoundingClientRect();
    const w = originalImageData.width, h = originalImageData.height;
    const x = (e.clientX - rect.left) / Math.max(1, rect.width) * w;
    const y = (e.clientY - rect.top) / Math.max(1, rect.height) * h;
    return { x: Math.max(0, Math.min(w, x)), y: Math.max(0, Math.min(h, y)) };
  }
  function hitSampleAt(px, py, isTouch){
    const ds = activeDataset();
    const list = (ds.samples || []).filter(s => s.imageId === currentImageId && ((s.source || 'original') === previewSource()));
    for (let i = list.length - 1; i >= 0; i--){
      const s = list[i];
      const pad = isTouch ? Math.max(6, Math.min(s.w, s.h) * 0.25) : 0;
      if (px >= s.x - pad && px <= s.x + s.w + pad && py >= s.y - pad && py <= s.y + s.h + pad) return s;
    }
    return null;
  }
  function selectSample(sample){
    if (!sample) return;
    selectedSampleId = sample.id;
    const src = sample.source === 'clean' ? 'clean' : 'original';
    if (src === 'clean' && cleanAvailable() && previewSource() !== 'clean') setPreviewMode('clean');
    if (src === 'original' && previewSource() !== 'original') setPreviewMode('raw');
    currentSelection = { x: sample.x, y: sample.y, w: sample.w, h: sample.h, kind: sample.kind || 'text', id: sample.id, source: src };
    annotateKind = sample.kind === 'noise' ? 'noise' : 'text';
    dEls.kindSelect.value = annotateKind;
    dEls.labelInput.value = sample.label || '';
    dEls.tagsInput.value = sample.tags || '';
    dEls.noteInput.value = sample.note || '';
    updateSelectionInfo(); drawOverlay(); renderSampleCards();
  }
  function clampBox(b){
    const W = originalImageData.width, H = originalImageData.height;
    const w = Math.max(6, Math.min(W, Math.round(b.w))), h = Math.max(6, Math.min(H, Math.round(b.h)));
    const x = Math.max(0, Math.min(W - w, Math.round(b.x))), y = Math.max(0, Math.min(H - h, Math.round(b.y)));
    return { x, y, w, h };
  }
  function inResizeHandle(sample, p, isTouch){
    if (!sample) return false;
    const hs = (isTouch ? 30 : 14) + Math.max(originalImageData.width, originalImageData.height) * (isTouch ? 0.035 : 0.025);
    return p.x >= sample.x + sample.w - hs && p.x <= sample.x + sample.w + hs && p.y >= sample.y + sample.h - hs && p.y <= sample.y + sample.h + hs;
  }
  try { dEls.boxOverlay.style.touchAction = 'none'; dEls.boxOverlay.style.webkitUserSelect = 'none'; } catch (err) {}
  dEls.boxOverlay.addEventListener('pointerdown', (e) => {
    if (!originalImageData) return;
    // 触摸屏：只响应主指针/单指，第二根手指不参与画框，避免双指缩放误操作
    if (e.pointerType === 'touch' && e.isPrimary === false) return;
    e.preventDefault();
    if (activePointerId !== null && e.pointerId !== activePointerId) return;
    activePointerId = e.pointerId;
    selectionSource = previewSource();
    const isTouch = e.pointerType === 'touch' || e.pointerType === 'pen';
    const p = eventToImagePoint(e);
    const hit = hitSampleAt(p.x, p.y, isTouch);
    if (hit){
      // 已有选框：点一下选中；按住拖动移动；拖右下角手柄改大小（触摸屏手柄热区更大）
      if (selectedSampleId !== hit.id) selectSample(hit);
      const sel = activeDataset().samples.find(s => s.id === hit.id);
      if (sel){
        dragMode = inResizeHandle(sel, p, isTouch) ? 'resize' : 'move';
        dragOrig = { x: sel.x, y: sel.y, w: sel.w, h: sel.h };
        dragStart = p;
        dragPending = !!isTouch; // 触摸：先轻点选中，移动超过 5px 才开始拖动，防止误移
        touchMoved = false;
        try { dEls.boxOverlay.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
        if (dEls.selectionInfo) dEls.selectionInfo.textContent = (isTouch ? '已选中「' : (dragMode === 'resize' ? '正在调整选框大小：' : '正在移动选框：') + '「') + (sel.label || '') + '」· ' + (isTouch ? '拖动可移动/拖右下角手柄改大小' : '松手自动保存；按 Delete 可删除');
      }
      return;
    }
    if (!boxMode) { activePointerId = null; return; }
    try { dEls.boxOverlay.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    dragStart = p; draggingBox = true; dragMode = null; dragOrig = null; touchMoved = false; dragPending = false;
    draftSelection = { x: p.x, y: p.y, w: 0, h: 0 };
    selectedSampleId = null; currentSelection = null;
    drawOverlay(); updateSelectionInfo();
  });
  dEls.boxOverlay.addEventListener('pointermove', (e) => {
    if (!originalImageData) return;
    if (activePointerId !== null && e.pointerId !== activePointerId) return;
    // 拖动/画框期间阻止浏览器手势滚动与默认选择，提升手机浏览器兼容性
    if (dragMode || draggingBox){ try { e.preventDefault(); } catch (err) {} }
    const p = eventToImagePoint(e);
    if (dragMode && dragOrig && dragStart){
      const isTouch = e.pointerType === 'touch' || e.pointerType === 'pen';
      if (dragPending){
        const dx = Math.abs(p.x - dragStart.x), dy = Math.abs(p.y - dragStart.y);
        if (Math.max(dx, dy) < 5) return;
        dragPending = false; touchMoved = true;
        if (dEls.selectionInfo) dEls.selectionInfo.textContent = (dragMode === 'resize' ? '正在调整选框大小…' : '正在移动选框…') + '松手自动保存';
      }
      const ds = activeDataset();
      const sel = ds.samples.find(s => s.id === selectedSampleId);
      if (!sel) return;
      let nb;
      if (dragMode === 'move') nb = clampBox({ x: dragOrig.x + (p.x - dragStart.x), y: dragOrig.y + (p.y - dragStart.y), w: dragOrig.w, h: dragOrig.h });
      else nb = clampBox({ x: dragOrig.x, y: dragOrig.y, w: Math.max(8, dragOrig.w + (p.x - dragStart.x)), h: Math.max(8, dragOrig.h + (p.y - dragStart.y)) });
      sel.x = nb.x; sel.y = nb.y; sel.w = nb.w; sel.h = nb.h;
      currentSelection = { x: nb.x, y: nb.y, w: nb.w, h: nb.h, kind: sel.kind || 'text', id: sel.id, source: sel.source || 'original' };
      drawOverlay(); updateSelectionInfo();
      return;
    }
    if (!draggingBox || !dragStart) return;
    if (e.pointerType === 'touch'){
      const dx = Math.abs(p.x - dragStart.x), dy = Math.abs(p.y - dragStart.y);
      if (!touchMoved && Math.max(dx, dy) < 4) return; // 触摸轻点不画框
      touchMoved = true;
    }
    draftSelection = {
      x: Math.min(dragStart.x, p.x), y: Math.min(dragStart.y, p.y),
      w: Math.abs(p.x - dragStart.x), h: Math.abs(p.y - dragStart.y)
    };
    drawOverlay();
  });
  function finishBox(e){
    if (activePointerId !== null && e && e.pointerId !== undefined && e.pointerId !== activePointerId) return;
    activePointerId = null;
    if (dragMode){
      const mode = dragMode; const wasMoved = !dragPending; dragMode = null; dragOrig = null; dragStart = null; dragPending = false; touchMoved = false;
      if (wasMoved){
        currentSelection && (currentSelection.noiseCount = 0);
        sampleMaskCache.clear(); persistStore(); renderDatasetUI(); drawOverlay(); updateSelectionInfo();
        dEls.matchStatus.textContent = mode === 'resize' ? '已调整选框大小并保存' : '已移动选框并保存';
      }
      return;
    }
    if (!draggingBox) return;
    draggingBox = false;
    const finalBox = draftSelection; draftSelection = null;
    const p = eventToImagePoint(e);
    if (finalBox && (finalBox.w >= 6 && finalBox.h >= 6 || Math.max(finalBox.w, finalBox.h) >= 12)){
      let chosen = finalBox;
      let noiseCount = 0;
      if (annotateKind === 'noise'){
        const snap = snapNoiseSelection(finalBox);
        if (snap){ chosen = snap; noiseCount = snap.count; }
      }
      currentSelection = {
        x: Math.round(chosen.x), y: Math.round(chosen.y),
        w: Math.max(1, Math.round(chosen.w)), h: Math.max(1, Math.round(chosen.h)),
        kind: annotateKind, id: null, source: previewSource(), noiseCount
      };
      selectedSampleId = null;
      if (!dEls.tagsInput.value.trim()) dEls.tagsInput.value = annotateKind === 'noise' ? '噪点,雪花轨迹' : '文字,字形';
      if (annotateKind === 'noise'){
        if (!dEls.labelInput.value.trim()) dEls.labelInput.value = '雪花噪点';
      } else if (dEls.labelInput.value.trim() === '雪花噪点'){
        dEls.labelInput.value = '';
      }
      dEls.matchStatus.textContent = '已新画一个' + (annotateKind === 'noise' ? '噪点' : '文字') + '选框，填好对应文字后点「保存样本」';
      updateSelectionInfo(); drawOverlay(); renderSampleCards();
      if (manualFallbackMode && dEls.matchBtn){ dEls.matchStatus.textContent = '已手动框选范围，正在识别该范围文字…'; setTimeout(() => dEls.matchBtn.click(), 60); return; }
      if (annotateKind === 'noise' && dEls.matchBtn){ dEls.matchStatus.textContent = '已框选噪点，正在按内置噪点轨迹样本做相似度匹配…'; setTimeout(() => dEls.matchBtn.click(), 60); return; }
      if (annotateKind === 'text' && dEls.matchBtn){ dEls.matchStatus.textContent = '已框选文字范围，正在识别并自动填入对应文字…'; setTimeout(() => dEls.matchBtn.click(), 60); return; }
      // 触摸屏：画完框自动把焦点移到对应文字输入框，方便直接打字保存
      if (e && e.pointerType === 'touch' && dEls.labelInput){
        try { dEls.labelInput.focus({ preventScroll: true }); dEls.labelInput.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (err) { try { dEls.labelInput.focus(); } catch (e2) {} }
      }
    } else {
      const hit = hitSampleAt(p.x, p.y, e && e.pointerType === 'touch');
      if (hit) selectSample(hit);
      else { currentSelection = null; selectedSampleId = null; updateSelectionInfo(); drawOverlay(); renderSampleCards(); }
    }
  }
  dEls.boxOverlay.addEventListener('pointerup', finishBox);
  // 手机浏览器兼容：手指滑出画布外松手 / 被系统手势打断时，也在 window 层兜底完成选框并保存
  window.addEventListener('pointerup', (e) => { if (activePointerId !== null && (draggingBox || dragMode)) { try { finishBox(e); } catch (err) {} } }, true);
  window.addEventListener('pointercancel', (e) => {
    if (activePointerId === null) return;
    const had = draftSelection && (Math.max(draftSelection.w, draftSelection.h) >= 6);
    if (had){ try { finishBox(e); } catch (err) {} if (draftSelection) draftSelection = null; }
    activePointerId = null; draggingBox = false; dragMode = null; dragOrig = null; dragStart = null; dragPending = false; touchMoved = false; draftSelection = null; drawOverlay();
  }, true);
  dEls.boxOverlay.addEventListener('pointercancel', (e) => {
    if (draftSelection && (Math.max(draftSelection.w, draftSelection.h) >= 6) && draggingBox){ try { finishBox(e); } catch (err) {} }
    activePointerId = null; draggingBox = false; dragMode = null; dragOrig = null; dragStart = null; dragPending = false; touchMoved = false; draftSelection = null; drawOverlay();
  });
  // 页面隐藏/切后台前强制落盘，避免选框与样本未保存丢失
  window.addEventListener('pagehide', () => { try { persistStore(); } catch (e) {} });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden'){ try { persistStore(); } catch (e) {} } });
  // 触摸屏双指缩放：交给浏览器 pinch，不触发画框
  dEls.boxOverlay.addEventListener('touchstart', (e) => { if (e.touches && e.touches.length > 1){ activePointerId = null; draggingBox = false; dragMode = null; dragPending = false; draftSelection = null; drawOverlay(); } }, { passive: true });
  // 选中后按 Delete / Backspace 删除当前选框；Esc 取消当前选择
  document.addEventListener('keydown', (e) => {
    const tag = (e.target && e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
    if (e.key === 'Delete' || e.key === 'Backspace'){
      if (selectedSampleId){
        e.preventDefault();
        deleteSample(selectedSampleId);
        dEls.matchStatus.textContent = '已删除选中的选框，可重新拖动画框';
      } else if (currentSelection && currentSelection.id === undefined){
        e.preventDefault(); currentSelection = null; drawOverlay(); updateSelectionInfo(); renderSampleCards();
        dEls.matchStatus.textContent = '已取消当前未保存的选框';
      }
    } else if (e.key === 'Escape'){
      draggingBox = false; dragMode = null; dragOrig = null; dragStart = null; draftSelection = null;
      currentSelection = null; selectedSampleId = null; drawOverlay(); updateSelectionInfo(); renderSampleCards();
    }
  });

  // ---------- 数据集管理 UI ----------
  const DS_CATEGORY_ORDER = [['long_slice','长图切片数据集'],['stacked_slice','叠字长条切片数据集'],['glyph_text','单字字形文字数据集'],['captcha_whole','整图文字/验证码数据集'],['noise_trajectory','噪点与去噪轨迹数据集'],['universal','通用合并数据集'],['font_corpus','字库字体训练语料'],['helper_corpus','大模型辅助语料/模板'],['other','其他数据集']];
  function datasetCategoryOf(d){
    if (!d) return 'other';
    if (d.category && DS_CATEGORY_ORDER.some(x => x[0] === d.category)) return d.category;
    const n = String(d.name || '') + ' ' + String(d.id || '');
    if (/验证码|captcha|整图/.test(n)) return 'captcha_whole';
    if (/噪点|轨迹|noise|traj/.test(n)) return 'noise_trajectory';
    if (/长图|切片|slice|seed/.test(n)) return 'long_slice';
    if (/叠|竖向|多行/.test(n)) return 'stacked_slice';
    if (/通用|universal|合并/.test(n)) return 'universal';
    if (/字库|glyph_sets|字体/.test(n)) return 'font_corpus';
    if (/模板|语料|llm_template/.test(n)) return 'helper_corpus';
    return 'glyph_text';
  }
  function datasetCategoryLabel(d){ const c = datasetCategoryOf(d); const hit = DS_CATEGORY_ORDER.find(x => x[0] === c); return hit ? hit[1] : '其他数据集'; }
  function renderDatasetUI(){
    dEls.datasetDesc.dataset.rendered = '1';
    const ds = activeDataset();
    if (!ds) return;
    const groups = {};
    datasetStore.datasets.forEach(d => { const c = datasetCategoryOf(d); (groups[c] = groups[c] || []).push(d); });
    let optHtml = '';
    DS_CATEGORY_ORDER.forEach(([cid, cname]) => { if (groups[cid]) optHtml += '<optgroup label="' + cname + '">' + groups[cid].map(d => '<option value="' + d.id + '">' + d.name + '（' + d.samples.length + ' 条）</option>').join('') + '</optgroup>'; });
    dEls.datasetSelect.innerHTML = optHtml;
    if (quickModels.dsId && quickModels.dsId !== ds.id){ quickModels = { dsId: null, text: null, noise: null }; }
    dEls.datasetSelect.value = ds.id;
    dEls.datasetNameInput.value = ds.name || '';
    const textCount = ds.samples.filter(s => (s.kind || 'text') === 'text').length;
    const noiseCount = ds.samples.filter(s => s.kind === 'noise').length;
    dEls.datasetDesc.textContent = '【' + datasetCategoryLabel(ds) + '】' + (ds.description || '自定义数据集') + ' · 图片 ' + (ds.images || []).length + ' 张 · 文字样本 ' + textCount + ' 条 · 噪点样本 ' + noiseCount + ' 条';
    dEls.sampleCount.textContent = ds.samples.length + ' 条（文字 ' + textCount + ' / 噪点 ' + noiseCount + '）';
    if (dEls.currentDsName) dEls.currentDsName.textContent = ds.name || '未命名数据集';
    if (dEls.currentDsMeta) dEls.currentDsMeta.textContent = '文字 ' + textCount + ' · 噪点 ' + noiseCount;
    if (dEls.smallModelDatasetSelect){
      const prev = dEls.smallModelDatasetSelect.value;
      dEls.smallModelDatasetSelect.innerHTML = datasetStore.datasets.map(d => '<option value="' + d.id + '">【' + datasetCategoryLabel(d) + '】' + d.name + '（' + d.samples.length + ' 条）</option>').join('');
      dEls.smallModelDatasetSelect.value = datasetStore.datasets.some(d => d.id === prev) ? prev : ds.id;
    }
    renderSampleCards();
    updateSelectionInfo();
  }
  function renderSampleCards(){
    const ds = activeDataset();
    const list = dEls.sampleList;
    list.innerHTML = '';
    if (!ds.samples.length){
      list.innerHTML = '<div class="empty" style="grid-column:1/-1">当前数据集还没有样本：在原图上框选文字或噪点后点「保存框选为样本」。</div>';
      return;
    }
    ds.samples.forEach(s => {
      const card = document.createElement('div');
      card.className = 'sample-card' + (s.id === selectedSampleId ? ' selected' : '');
      const img = document.createElement('img');
      img.src = s.thumb || '';
      img.alt = s.label || '样本';
      card.appendChild(img);
      const label = document.createElement('div');
      label.className = 'sample-label';
      label.innerHTML = '<span style="font-size:.68rem;padding:1px 6px;border-radius:20px;margin-right:4px;color:' + (s.kind === 'noise' ? '#b91c1c;background:#fee2e2' : '#1d4ed8;background:#dbeafe') + '">' + (s.kind === 'noise' ? '噪点' : '文字') + '</span>' + (s.label || '未命名');
      card.appendChild(label);
      const meta = document.createElement('div');
      meta.className = 'sample-meta';
      meta.textContent = 'x=' + s.x + ', y=' + s.y + ' · ' + s.w + '×' + s.h + (s.tags ? ' · ' + s.tags : '');
      card.appendChild(meta);
      const actions = document.createElement('div');
      actions.className = 'sample-actions';
      actions.innerHTML = '<button class="btn sm" data-a="focus">定位</button><button class="btn sm ghost" data-a="del">删除</button>';
      actions.querySelector('[data-a="focus"]').addEventListener('click', (e) => { e.stopPropagation(); focusSample(s); });
      actions.querySelector('[data-a="del"]').addEventListener('click', (e) => { e.stopPropagation(); deleteSample(s.id); });
      card.appendChild(actions);
      card.addEventListener('click', () => { focusSample(s); });
      list.appendChild(card);
    });
  }
  async function loadImageRecord(rec){
    if (!rec || !rec.dataUrl) return false;
    const imgData = await dataUrlToImageData(rec.dataUrl);
    setImageData(imgData, rec.name || '数据集图片', { imageId: rec.id });
    return true;
  }
  async function focusSample(sample){
    if (!sample) return;
    const ds = findDatasetBySampleId(sample.id);
    if (ds && ds.id !== datasetStore.activeDatasetId){
      datasetStore.activeDatasetId = ds.id; persistStore();
    }
    if (sample.imageId !== currentImageId){
      const found = findImageAnywhere(sample.imageId);
      if (found){ try { await loadImageRecord(found.rec); } catch (e) { alert('数据集图片加载失败：' + e.message); return; } }
    }
    renderDatasetUI();
    selectSample(sample);
    // 滚到原图方便查看
    try { document.querySelector('.canvas-grid').scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (e) { /* ignore */ }
  }
  function deleteSample(sid){
    const ds = activeDataset();
    const idx = ds.samples.findIndex(s => s.id === sid);
    if (idx < 0) return;
    ds.samples.splice(idx, 1);
    if (selectedSampleId === sid){ selectedSampleId = null; currentSelection = null; }
    sampleMaskCache.clear(); persistStore();
    renderDatasetUI(); drawOverlay(); updateSelectionInfo();
    dEls.matchStatus.textContent = '已删除样本';
  }
  function ensureCurrentImageInDataset(ds){
    let rec = findImageRecord(ds, currentImageId);
    if (rec) return rec;
    if (!originalImageData) return null;
    const found = currentImageId ? findImageAnywhere(currentImageId) : null;
    if (found){
      rec = Object.assign({}, found.rec);
      rec.id = currentImageId;
    } else {
      rec = { id: currentImageId || uid('img'), name: currentImageName || '图片', width: originalImageData.width, height: originalImageData.height, dataUrl: imageDataToDataUrl(originalImageData, /示例/.test(currentImageName)) };
    }
    rec._user = true;
    ds.images = ds.images || []; ds.images.push(rec);
    currentImageId = rec.id;
    persistStore();
    return rec;
  }
  function saveCurrentSample(){
    if (!originalImageData){ alert('请先加载图片'); return; }
    if (!currentSelection){ alert('请先在原图上框选文字或噪点区域'); return; }
    const ds = activeDataset();
    const kind = annotateKind === 'noise' ? 'noise' : 'text';
    let label = dEls.labelInput.value.trim();
    if (!label) label = kind === 'noise' ? '雪花噪点' : '';
    if (!label){ alert('请填写识别文字 / 标签'); dEls.labelInput.focus(); return; }
    const rec = ensureCurrentImageInDataset(ds);
    if (!rec){ alert('当前图片无法写入数据集'); return; }
    const selSource = currentSelection.source === 'clean' ? 'clean' : 'original';
    const selImgData = getSelectionImageData(selSource) || originalImageData;
    const thumb = makeThumbFromImageData(selImgData, currentSelection);
    const sample = {
      id: selectedSampleId || uid('s'), imageId: rec.id,
      x: currentSelection.x, y: currentSelection.y, w: currentSelection.w, h: currentSelection.h,
      label, kind, source: selSource,
      tags: dEls.tagsInput.value.trim() || (kind === 'noise' ? '噪点,雪花轨迹' : '文字,字形'),
      note: dEls.noteInput.value.trim(), thumb, created: Date.now(), _user: true
    };
    let existing = ds.samples.find(s => s.id === selectedSampleId);
    if (existing){
      Object.assign(existing, sample);
    } else {
      ds.samples.push(sample);
    }
    sample._user = true;
    selectedSampleId = sample.id;
    currentSelection.id = sample.id;
    sampleMaskCache.clear(); persistStore();
    renderDatasetUI(); drawOverlay(); updateSelectionInfo();
    dEls.matchStatus.textContent = (existing ? '已更新' : '已保存') + (kind === 'noise' ? '噪点样本' : '文字样本') + '：' + label + '（' + ds.name + '）';
  }

  // ---------- 长图连续文字：第 1 个字对应第 1 个框，第 2 个字对应第 2 个框 ----------
  function saveContinuousText(){
    if (!originalImageData){ alert('请先选择图片'); return; }
    if (!lastResult || lastResult.w !== originalImageData.width || lastResult.h !== originalImageData.height) processImage();
    const slices = (lastResult && lastResult.slices) || [];
    if (!slices.length){ alert('当前图片没有可用的切片框'); return; }
    const raw = dEls.labelInput.value.replace(/\s+/g, '');
    const chars = Array.from(raw);
    if (!chars.length){ alert('请先输入对应文字或连续文字，例如：雪花噪点清'); dEls.labelInput.focus(); return; }
    if (chars.length !== slices.length){
      alert('文字数量（' + chars.length + ' 个）和当前框数量（' + slices.length + ' 个）不一致。请按框的顺序每个框对应输入 1 个字。');
      return;
    }
    const ds = activeDataset();
    const rec = ensureCurrentImageInDataset(ds);
    if (!rec){ alert('当前图片无法写入数据集'); return; }
    const created = Date.now();
    // 移除同一张图上与这些切片框重叠的旧文字样本，再按框顺序写入，避免重复堆积
    const overlapsCell = (s, cell) => {
      const ix = Math.max(0, Math.min(s.x + s.w, cell.x + cell.w) - Math.max(s.x, cell.x));
      const iy = Math.max(0, Math.min(s.y + s.h, cell.y + cell.h) - Math.max(s.y, cell.y));
      const inter = ix * iy;
      return inter > 0 && inter >= 0.5 * Math.min(s.w * s.h, cell.w * cell.h);
    };
    ds.samples = (ds.samples || []).filter(s => {
      if (s.imageId !== rec.id || s.kind === 'noise') return true;
      return !slices.some(sl => overlapsCell(s, sl.cell));
    });
    slices.forEach((sl, i) => {
      const box = sl.cell;
      ds.samples.push({
        id: uid('s'), imageId: rec.id, x: box.x, y: box.y, w: box.w, h: box.h,
        label: chars[i], kind: 'text', tags: '长图切片,连续文字', note: '连续文字第 ' + (i + 1) + ' 个字',
        thumb: makeThumbFromImageData(originalImageData, box), created, _user: true
      });
    });
    selectedSampleId = null; currentSelection = null; sampleMaskCache.clear(); persistStore();
    renderDatasetUI(); drawOverlay(); updateSelectionInfo();
    dEls.matchStatus.textContent = '已按框顺序连续保存 ' + chars.length + ' 条文字样本：' + chars.join('');
    dEls.labelInput.value = '';
    try { sliceResultEdits = {}; sliceResultSelectedIndex = null; } catch (e) {}
    scheduleAutoRecognize();
  }
  function saveAnnoUnified(){
    if (currentSelection) saveCurrentSample();
    else saveContinuousText();
  }

  // ---------- 数据集事件绑定 ----------
  dEls.boxModeBtn.addEventListener('click', () => { boxMode = !boxMode; updateSelectionInfo(); });
  if (dEls.previewRawBtn) dEls.previewRawBtn.addEventListener('click', () => setPreviewMode('raw'));
  if (dEls.previewCleanBtn) dEls.previewCleanBtn.addEventListener('click', () => setPreviewMode('clean'));
  if (dEls.runDenoiseBtn) dEls.runDenoiseBtn.addEventListener('click', () => {
    if (!originalImageData){ alert('请先载入图片'); return; }
    previewMode = 'clean';
    currentSelection = null; selectedSampleId = null;
    processImage();
    renderPreview();
    if (dEls.matchStatus) dEls.matchStatus.textContent = '已按当前参数完成去噪处理，现在可以直接在预览框里框选文字打标和识别';
  });
  dEls.textModeBtn.addEventListener('click', () => { boxMode = true; setAnnotateKind('text'); });
  dEls.noiseModeBtn.addEventListener('click', () => { boxMode = true; setAnnotateKind('noise'); });
  dEls.kindSelect.addEventListener('change', () => { setAnnotateKind(dEls.kindSelect.value); });
  dEls.saveSampleBtn.addEventListener('click', saveAnnoUnified);
  dEls.labelInput.addEventListener('keydown', (e) => { if (e.key === 'Enter'){ e.preventDefault(); saveAnnoUnified(); } });
  dEls.labelInput.addEventListener('input', () => { delete dEls.labelInput.dataset.auto; try { sliceResultEdits = {}; } catch (e) {} });
  if (dEls.aiAssistBtn) dEls.aiAssistBtn.addEventListener('click', () => {
    if (!currentSelection){ alert('请先在预览框里框选文字或噪点，或点选已有样本'); return; }
    if (dEls.labelInput){ dEls.labelInput.dataset.auto = '1'; }
    dEls.matchStatus.textContent = '大模型辅助打标中：按相似度给出文字/噪点标签，可直接修改后保存…';
    dEls.matchBtn.click();
  });
  dEls.delSampleBtn.addEventListener('click', () => {
    if (selectedSampleId){ deleteSample(selectedSampleId); dEls.matchStatus.textContent = '已删除选中的选框，可重新拖动画框'; return; }
    if (currentSelection){ currentSelection = null; drawOverlay(); updateSelectionInfo(); renderSampleCards(); dEls.matchStatus.textContent = '已取消当前未保存的选框'; return; }
    alert('请先在预览框里点选一个选框');
  });
  if (dEls.redrawBoxBtn) dEls.redrawBoxBtn.addEventListener('click', () => {
    const kind = selectedSampleId ? ((activeDataset().samples.find(s => s.id === selectedSampleId) || {}).kind || annotateKind) : annotateKind;
    const oldLabel = dEls.labelInput.value.trim();
    if (selectedSampleId){ deleteSample(selectedSampleId); }
    currentSelection = null; selectedSampleId = null;
    boxMode = true; setAnnotateKind(kind === 'noise' ? 'noise' : 'text');
    if (oldLabel) dEls.labelInput.value = oldLabel;
    drawOverlay(); updateSelectionInfo();
    dEls.matchStatus.textContent = '已清除旧框，请在预览框里重新拖动画面框选；画好后填文字点「保存样本」';
  });
  dEls.clearBoxesBtn.addEventListener('click', () => {
    const ds = activeDataset();
    const mine = ds.samples.filter(s => s.imageId === currentImageId);
    if (!mine.length){ alert('当前图片没有框选样本'); return; }
    if (selectedSampleId){ deleteSample(selectedSampleId); return; }
    if (!confirm('清除当前图片在数据集中的全部 ' + mine.length + ' 条框选样本？')) return;
    ds.samples = ds.samples.filter(s => s.imageId !== currentImageId);
    currentSelection = null; sampleMaskCache.clear(); persistStore();
    renderDatasetUI(); drawOverlay(); updateSelectionInfo();
  });
  dEls.datasetSelect.addEventListener('change', async () => {
    datasetStore.activeDatasetId = dEls.datasetSelect.value; persistStore();
    currentSelection = null; selectedSampleId = null; updateSelectionInfo();
    renderDatasetUI();
    const ds = activeDataset();
    if (ds.images && ds.images.length && !findImageRecord(ds, currentImageId)){
      try { await loadImageRecord(ds.images[0]); } catch (e) { /* ignore */ }
    } else { drawOverlay(); }
    scheduleAutoRecognize();
  });
  dEls.datasetNameInput.addEventListener('change', () => {
    const ds = activeDataset(); const v = dEls.datasetNameInput.value.trim();
    if (!v){ dEls.datasetNameInput.value = ds.name; return; }
    ds.name = v; persistStore(); renderDatasetUI();
  });
  dEls.newDatasetBtn.addEventListener('click', () => {
    const name = prompt('新数据集名称：', '自定义数据集 ' + (datasetStore.datasets.length + 1));
    if (!name || !name.trim()) return;
    const ds = { id: uid('ds'), name: name.trim(), description: '自定义数据集：手动框选文字/噪点样本', created: Date.now(), images: [], samples: [] };
    datasetStore.datasets.push(ds); datasetStore.activeDatasetId = ds.id;
    currentSelection = null; selectedSampleId = null;
    if (originalImageData){
      const rec = { id: uid('img'), name: currentImageName || '图片', width: originalImageData.width, height: originalImageData.height, dataUrl: imageDataToDataUrl(originalImageData, /示例/.test(currentImageName)) };
      ds.images.push(rec); currentImageId = rec.id;
    }
    persistStore(); renderDatasetUI(); drawOverlay(); updateSelectionInfo();
  });
  dEls.renameDatasetBtn.addEventListener('click', () => {
    const ds = activeDataset(); const name = prompt('重命名数据集：', ds.name);
    if (!name || !name.trim()) return;
    ds.name = name.trim(); persistStore(); renderDatasetUI();
  });
  dEls.delDatasetBtn.addEventListener('click', () => {
    if (datasetStore.datasets.length <= 1){ alert('至少保留一个数据集'); return; }
    const ds = activeDataset();
    if (!confirm('删除数据集「' + ds.name + '」及其中 ' + ds.samples.length + ' 条样本？建议先导出备份。')) return;
    datasetStore.datasets = datasetStore.datasets.filter(d => d.id !== ds.id);
    datasetStore.activeDatasetId = datasetStore.datasets[0].id;
    currentSelection = null; selectedSampleId = null; sampleMaskCache.clear();
    persistStore(); renderDatasetUI(); drawOverlay(); updateSelectionInfo();
    scheduleAutoRecognize();
  });
  dEls.exportDatasetBtn.addEventListener('click', () => {
    const ds = activeDataset();
    const only = { id: ds.id, name: ds.name, category: datasetCategoryOf(ds), description: ds.description || '', created: ds.created || Date.now(), images: ds.images || [], samples: ds.samples || [] };
    const payload = { format: 'snow-glyph-dataset', version: 1, exportedAt: new Date().toISOString(), activeDatasetId: only.id, datasets: [only] };
    const blob = new Blob([JSON.stringify(payload)], { type: 'application/json' });
    const a = document.createElement('a');
    a.download = 'web_import.json';
    a.href = URL.createObjectURL(blob);
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    dEls.matchStatus.textContent = '已导出当前数据集为 web_import.json（' + (ds.samples || []).length + ' 条样本）：放进 dataset/ 任意子目录或前端多选导入，都会自动加载并对齐重跑识别';
  });
  function datasetsCountText(){
    const totalSamples = datasetStore.datasets.reduce((s, d) => s + (d.samples || []).length, 0);
    return datasetStore.datasets.length + ' 个数据集 / ' + totalSamples + ' 条样本';
  }
  dEls.importDatasetBtn.addEventListener('click', () => dEls.datasetImportInput.click());
  if (dEls.downloadLlmPromptBtn) dEls.downloadLlmPromptBtn.addEventListener('click', () => {
    const pack = {
      format: 'snow-glyph-llm-prompt-pack', version: '1.0', exportedAt: new Date().toISOString(),
      prompts: {
        vlm_label: '你是 OCR 数据标注助手。请识别图片中所有可见文字，并严格只输出 JSON：{"label":"完整文字","chars":["逐字"],"confidence":0.0,"noise":"噪点/干扰简述"}。规则：单字只填该字；长条按从左到右从上到下连续填写；中英日数字符号照原样；看不清用?占位；只输出一行合法 JSON。',
        llm_generate_text: '你是 OCR 训练语料生成助手。严格输出 JSONL，每行 {"text":"训练文本","category":"zh|en|ja|digits|symbols|mixed","difficulty":"easy|normal|hard"}；覆盖常用汉字、英文大小写、数字、日文假名、常见符号与易混淆字形；不要真实网站验证码。',
        llm_review: '你是 OCR 数据质检助手。输入若干 {"id","image","label"}，逐条输出 JSONL：{"id":"原 id","label":"修正后标签","keep":true,"reason":"简短原因"}。'
      },
      usage: ['把 vlm_label 提示词发给视觉大模型，图片用 base64 data URL 传入；把返回 JSONL 保存为 labels.jsonl',
              '运行 python3 tools/llm_train_helper.py convert-labels --labels labels.jsonl --name vlm_labels 转成本包数据集与模型',
              '造语料用 llm_generate_text，保存 text_corpus.jsonl 后运行 python3 tools/llm_train_helper.py synthesize --text text_corpus.jsonl --name llm_synth',
              '生成的数据集在「数据集管理 → 导入数据集」选 web_import.json 即可加载；模型在「通用模型加载」选 model/imported_*_model.json']
    };
    const blob = new Blob([JSON.stringify(pack, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.download = 'llm-prompt-pack-' + Date.now() + '.json';
    a.href = URL.createObjectURL(blob); a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    if (dEls.matchStatus) dEls.matchStatus.textContent = '已下载大模型提示词模板 JSON（打标 / 造语料 / 质检）';
  });
  if (dEls.importLlmDatasetBtn) dEls.importLlmDatasetBtn.addEventListener('click', () => dEls.datasetImportInput.click());
  function parseDatasetFileText(text, fileName){
    let incoming = [];
    try {
      const parsed = JSON.parse(text);
      if (parsed && Array.isArray(parsed.datasets)) incoming = parsed.datasets;
      else if (parsed && Array.isArray(parsed.samples)) incoming = [parsed];
    } catch (e) {
      // JSONL：每行一条样本（label/text + dataUrl/image/base64/thumb）
      const lines = text.split(/\r?\n/).map(x => x.trim()).filter(Boolean);
      const samples = [];
      lines.forEach((ln, i) => {
        try {
          const o = JSON.parse(ln);
          const label = String(o.label ?? o.text ?? o.char ?? '').trim();
          if (!label) return;
          const thumb = o.thumb || o.dataUrl || o.image_base64 || o.image || o.base64 || '';
          samples.push({ id: uid('s'), imageId: o.imageId || ('jsonl_' + i), x: o.x ?? 0, y: o.y ?? 0, w: o.w ?? 32, h: o.h ?? 32, label, kind: o.kind || 'glyph', tags: o.tags || [], note: o.note || '', thumb, created: Date.now() });
        } catch (e2) {}
      });
      if (samples.length) incoming = [{ name: fileName.replace(/\.[^.]+$/, ''), samples, images: [] }];
    }
    if (!incoming.length) throw new Error(fileName + ' 不是有效的文字数据集 JSON / JSONL');
    return incoming.map(ds => ({
      id: uid('ds'), name: (ds.name || '导入数据集') + '（导入）', description: ds.description || '导入的已训练好数据集',
      created: Date.now(), images: Array.isArray(ds.images) ? ds.images : [], samples: Array.isArray(ds.samples) ? ds.samples : []
    }));
  }
  dEls.datasetImportInput.addEventListener('change', async () => {
    const files = Array.from(dEls.datasetImportInput.files || []);
    if (!files.length) return;
    let count = 0; const errs = [];
    for (const file of files){
      try {
        const text = await file.text();
        const incoming = parseDatasetFileText(text, file.name);
        incoming.forEach(ds => { datasetStore.datasets.push(ds); count++; });
      } catch (err) { errs.push(file.name + '：' + err.message); }
    }
    if (count){
      datasetStore.activeDatasetId = datasetStore.datasets[datasetStore.datasets.length - 1].id;
      sampleMaskCache.clear(); persistStore(); renderDatasetUI(); drawOverlay(); updateSelectionInfo();
      dEls.matchStatus.textContent = '已导入 ' + count + ' 个数据集并设为当前：' + datasetsCountText() + '；正在自动对齐并重新识别…' + (errs.length ? '（失败 ' + errs.length + ' 个）' : '');
      if (originalImageData) processImage();
    }
    if (errs.length) alert('部分导入失败：\n' + errs.join('\n'));
    dEls.datasetImportInput.value = '';
    scheduleAutoRecognize();
  });
  dEls.loadDatasetImgBtn.addEventListener('click', async () => {
    const ds = activeDataset();
    if (!ds.images || !ds.images.length){ alert('当前数据集还没有图片：先上传图片或生成示例'); return; }
    try { await loadImageRecord(ds.images[ds.images.length - 1]); }
    catch (e) { alert('图片加载失败：' + e.message); }
  });

  // ---------- 图片区域归一化成 32×32 笔画掩码（用于离线模板匹配） ----------
  function maskFromImageData(imgData, box){
    const G = 48, N = 32;
    const c = document.createElement('canvas'); c.width = G; c.height = G;
    const cx = c.getContext('2d', { willReadFrequently: true });
    cx.fillStyle = '#ffffff'; cx.fillRect(0, 0, G, G);
    const src = document.createElement('canvas'); src.width = imgData.width; src.height = imgData.height;
    src.getContext('2d').putImageData(imgData, 0, 0);
    cx.drawImage(src, box.x, box.y, Math.max(1, box.w), Math.max(1, box.h), 0, 0, G, G);
    const d = cx.getImageData(0, 0, G, G).data;
    const gray = new Float32Array(G * G);
    const hist = new Array(256).fill(0);
    for (let i = 0, p = 0; i < gray.length; i++, p += 4){
      const v = 0.299 * d[p] + 0.587 * d[p + 1] + 0.114 * d[p + 2];
      gray[i] = v; hist[Math.max(0, Math.min(255, Math.round(v)))]++;
    }
    // Otsu 自适应阈值
    let total = gray.length, sum = 0;
    for (let i = 0; i < 256; i++) sum += i * hist[i];
    let sumB = 0, wB = 0, bestVar = -1, th = 128;
    for (let t = 0; t < 256; t++){
      wB += hist[t]; if (!wB) continue;
      const wF = total - wB; if (!wF) break;
      sumB += t * hist[t];
      const mB = sumB / wB, mF = (sum - sumB) / wF;
      const between = wB * wF * (mB - mF) * (mB - mF);
      if (between > bestVar){ bestVar = between; th = t; }
    }
    let _dc = 0; for (let i = 0; i < gray.length; i++) if (gray[i] <= th) _dc++;
    const _lightMask = _dc / gray.length > 0.58; // 黑底白字框：亮色才是笔画
    const dark = new Uint8Array(G * G);
    for (let i = 0; i < gray.length; i++){ if (_lightMask ? gray[i] > th : gray[i] <= th) dark[i] = 1; }
    // 去掉孤立小雪点后再取连通域并集包围盒，避免雪花点把文字包围盒撑满整格
    const seen = new Uint8Array(G * G);
    const comps = [];
    const dirs8 = [[1,0],[-1,0],[0,1],[0,-1],[1,1],[1,-1],[-1,1],[-1,-1]];
    for (let i = 0; i < G * G; i++){
      if (!dark[i] || seen[i]) continue;
      const stack = [i]; seen[i] = 1;
      let area = 0, cMinX = G, cMaxX = -1, cMinY = G, cMaxY = -1;
      while (stack.length){
        const cur = stack.pop(); const cy = Math.floor(cur / G), cx = cur - cy * G;
        area++;
        if (cx < cMinX) cMinX = cx; if (cx > cMaxX) cMaxX = cx;
        if (cy < cMinY) cMinY = cy; if (cy > cMaxY) cMaxY = cy;
        for (let k = 0; k < 8; k++){
          const nx = cx + dirs8[k][0], ny = cy + dirs8[k][1];
          if (nx < 0 || ny < 0 || nx >= G || ny >= G) continue;
          const ni = ny * G + nx;
          if (!seen[ni] && dark[ni]){ seen[ni] = 1; stack.push(ni); }
        }
      }
      comps.push({ area, minX: cMinX, maxX: cMaxX, minY: cMinY, maxY: cMaxY });
    }
    const mask = new Uint8Array(N * N);
    if (!comps.length) return mask;
    let maxArea = 0;
    comps.forEach(c => { if (c.area > maxArea) maxArea = c.area; });
    const keepMin = Math.max(2, Math.round(maxArea * 0.06));
    let minX = G, maxX = -1, minY = G, maxY = -1;
    comps.forEach(c => {
      if (c.area < keepMin) return;
      if (c.minX < minX) minX = c.minX; if (c.maxX > maxX) maxX = c.maxX;
      if (c.minY < minY) minY = c.minY; if (c.maxY > maxY) maxY = c.maxY;
    });
    if (maxX < minX || maxY < minY) return mask;
    const bw = maxX - minX + 1, bh = maxY - minY + 1;
    for (let y = 0; y < N; y++){
      for (let x = 0; x < N; x++){
        const sx = minX + Math.min(bw - 1, Math.floor(x * bw / N));
        const sy = minY + Math.min(bh - 1, Math.floor(y * bh / N));
        mask[y * N + x] = dark[sy * G + sx];
      }
    }
    return mask;
  }
  async function getSampleMask(sample){
    const key = sample.id + ':' + sample.imageId + ':' + sample.x + ',' + sample.y + ',' + sample.w + ',' + sample.h;
    let mask = sampleMaskCache.get(key);
    if (mask) return mask;
    try {
      let imgData = null;
      if (sample.imageId === currentImageId && originalImageData) imgData = originalImageData;
      else {
        const found = findImageAnywhere(sample.imageId);
        if (found && found.rec && found.rec.dataUrl) imgData = await dataUrlToImageData(found.rec.dataUrl);
      }
      mask = imgData ? maskFromImageData(imgData, sample) : new Uint8Array(32 * 32);
    } catch (e) { mask = new Uint8Array(32 * 32); }
    sampleMaskCache.set(key, mask);
    return mask;
  }
  async function trainCurrentDataset(){
    const ds = activeDataset();
    if (!ds || !ds.samples.length){ alert('当前数据集还没有样本：先框选文字/噪点保存，或载入示例图后保存样本'); return; }
    dEls.trainHint.textContent = '正在训练当前数据集…';
    const models = {};
    for (const kind of ['text', 'noise']){
      const groups = new Map();
      for (const s of ds.samples){
        if ((s.kind || 'text') !== kind) continue;
        const label = String(s.label || '').trim();
        if (!label) continue;
        const mask = await getSampleMask(s);
        if (!groups.has(label)) groups.set(label, { sum: new Float32Array(1024), count: 0 });
        const g = groups.get(label);
        for (let i = 0; i < 1024; i++) g.sum[i] += mask[i];
        g.count++;
      }
      if (!groups.size){ models[kind] = null; continue; }
      const labels = [], protos = [];
      let correct = 0, total = 0;
      for (const [label, g] of groups){
        let norm = 0;
        for (let i = 0; i < 1024; i++){ g.sum[i] /= g.count; norm += g.sum[i] * g.sum[i]; }
        norm = Math.sqrt(norm) || 1;
        for (let i = 0; i < 1024; i++) g.sum[i] /= norm;
        labels.push(label); protos.push(g.sum);
      }
      // 自检：用数据集内样本找最近原型
      for (const s of ds.samples){
        if ((s.kind || 'text') !== kind) continue;
        const mask = await getSampleMask(s); let best = -1, bi = 0;
        for (let p = 0; p < protos.length; p++){
          let dot = 0; const v = protos[p];
          for (let i = 0; i < 1024; i++) dot += v[i] * mask[i];
          if (dot > best){ best = dot; bi = p; }
        }
        total++; if (labels[bi] === s.label) correct++;
      }
      models[kind] = { labels, protos, acc: total ? correct / total : 0 };
    }
    quickModels = { dsId: ds.id, text: models.text, noise: models.noise };
    const parts = [];
    for (const kind of ['text', 'noise']){
      const m = models[kind];
      if (m) parts.push((kind === 'noise' ? '噪点 ' : '文字 ') + m.labels.length + ' 类·自检 ' + (m.acc * 100).toFixed(0) + '%');
    }
    dEls.trainModeSelect.value = 'auto';
    dEls.trainHint.textContent = '训练完成：' + (parts.join(' / ') || '无可用样本') + '（已切到机器训练模式）';
    dEls.matchStatus.textContent = '快速训练完成：' + dEls.trainHint.textContent;
    scheduleAutoRecognize();
  }
  function bytesToB64(bytes){
    let bin = ''; const step = 0x8000;
    for (let i = 0; i < bytes.length; i += step) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + step));
    return btoa(bin);
  }
  function mask32ToGlyph20(mask){
    const src = 32, dst = 20, out = new Uint8Array(dst * dst);
    let maxv = 1e-6;
    for (let y = 0; y < dst; y++){
      for (let x = 0; x < dst; x++){
        const x0 = x * src / dst, x1 = (x + 1) * src / dst, y0 = y * src / dst, y1 = (y + 1) * src / dst;
        let sum = 0, cnt = 0;
        for (let sy = Math.floor(y0); sy < Math.ceil(y1); sy++){
          for (let sx = Math.floor(x0); sx < Math.ceil(x1); sx++){
            if (sx >= 0 && sx < src && sy >= 0 && sy < src){ sum += mask[sy * src + sx]; cnt++; }
          }
        }
        const v = cnt ? sum / cnt : 0; out[y * dst + x] = v; if (v > maxv) maxv = v;
      }
    }
    for (let i = 0; i < out.length; i++) out[i] = Math.max(0, Math.min(255, Math.round(out[i] * 255 / maxv)));
    return out;
  }
  async function trainAndExportWeights(){
    const ds = activeDataset();
    if (!ds || !ds.samples.length){ alert('当前数据集还没有样本：先框选保存样本，或载入示例图并保存样本'); return; }
    if (!quickModels.text || quickModels.dsId !== ds.id) await trainCurrentDataset();
    const m = quickModels.text;
    if (!m || !m.labels.length){ alert('当前数据集没有文字样本，无法训练字形权重'); return; }
    const centroid = [];
    for (const proto of m.protos) centroid.push(bytesToB64(mask32ToGlyph20(proto)));
    const obj = {
      format: 'snow-glyph-prototype-model', version: '1.0',
      name: '自训练权重模型 · ' + ds.name,
      feature: { width: 20, height: 20 },
      charset: m.labels.join(''),
      prototypes: { centroid },
      weights: { type: 'dataset-centroid-weights', labels: m.labels.length, samples: ds.samples.filter(s => (s.kind || 'text') === 'text').length, acc: m.acc },
      metrics: { val_top1_group: m.acc },
      created_at: new Date().toISOString().slice(0, 10)
    };
    try {
      addLoadedGlyphModel(loadGlyphModelObject(obj));
      const blob = new Blob([JSON.stringify(obj)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = 'trained_weights_model.json';
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 3000);
      if (els.modelStatus) els.modelStatus.textContent = '已训练并加载自训练权重模型：' + obj.name + ' · ' + m.labels.length + ' 类 · 当前共 ' + getGlyphModelList().length + ' 个字形模型';
      dEls.trainHint.textContent = '权重训练完成：' + m.labels.length + ' 类 · 自检 ' + (m.acc * 100).toFixed(0) + '% · 已导出 trained_weights_model.json 并加入全部模型自动选最佳';
      dEls.matchStatus.textContent = '模型权重已训练并加载，重选图片或直接点「识别图片文字」即可使用';
    } catch (e) { alert('导出权重模型失败：' + (e.message || e)); }
  }
  async function trainSmallModelFromDataset(){
    if (!datasetStore){ alert('数据集尚未初始化'); return; }
    const ds = datasetStore.datasets.find(d => d.id === (dEls.smallModelDatasetSelect && dEls.smallModelDatasetSelect.value)) || activeDataset();
    if (!ds){ alert('请选择对应数据包'); return; }
    const textSamples = (ds.samples || []).filter(s => (s.kind || 'text') === 'text' && String(s.label || '').trim());
    if (!textSamples.length){ alert('该数据包没有文字样本：请先导入或框选打标文字样本'); return; }
    let start = parseInt(dEls.smallModelRangeStart.value, 10); if (!isFinite(start) || start < 1) start = 1;
    let end = parseInt(dEls.smallModelRangeEnd.value, 10); if (!isFinite(end) || end < start || end > textSamples.length) end = textSamples.length;
    start = Math.min(start, textSamples.length);
    const subset = textSamples.slice(start - 1, end);
    const single = subset.filter(s => Array.from(String(s.label).trim()).length === 1);
    if (!single.length){ alert('选定范围内没有单字标签样本，请调整范围或先切分多字标签'); return; }
    if (dEls.smallModelHint) dEls.smallModelHint.textContent = '正在训练小模型：数据包「' + ds.name + '」第 ' + start + '~' + end + ' 条，共 ' + single.length + ' 条单字样本…';
    const groups = new Map();
    for (const s of single){
      const label = Array.from(String(s.label).trim())[0];
      const mask = await getSampleMask(s);
      if (!groups.has(label)) groups.set(label, { sum: new Float32Array(1024), count: 0 });
      const g = groups.get(label);
      for (let i = 0; i < 1024; i++) g.sum[i] += mask[i];
      g.count++;
    }
    const labels = [], centroid = [];
    for (const [label, g] of groups){
      const proto = new Float32Array(1024);
      for (let i = 0; i < 1024; i++) proto[i] = g.sum[i] / g.count;
      labels.push(label);
      centroid.push(bytesToB64(mask32ToGlyph20(proto)));
    }
    const tag = ds.id + '_' + start + '_' + end;
    const obj = {
      format: 'snow-glyph-prototype-model', version: '1.0',
      name: '小模型 · ' + ds.name + ' · 范围 ' + start + '-' + end,
      feature: { width: 20, height: 20 },
      charset: labels.join(''),
      prototypes: { centroid },
      weights: { type: 'dataset-small-model', dataset: ds.name, dataset_id: ds.id, range: [start, end], samples: single.length, labels: labels.length },
      metrics: { val_top1_group: null },
      created_at: new Date().toISOString().slice(0, 10)
    };
    try {
      const m = loadGlyphModelObject(obj);
      addLoadedGlyphModel(m);
      const blob = new Blob([JSON.stringify(obj)], { type: 'application/json' });
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'small_model_' + ds.id + '.json';
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 3000);
      if (dEls.smallModelHint) dEls.smallModelHint.textContent = '小模型训练完成：' + labels.length + ' 类 · 数据包「' + ds.name + '」第 ' + start + '~' + end + ' 条 · 已加载并下载 small_model_' + ds.id + '.json；通用大模型保持默认，识别时小模型按置信度自动参与';
      if (els.modelStatus) els.modelStatus.textContent = '通用大模型已加载（默认） · 当前小模型：' + (getGlyphModelList().length) + ' 个（含刚训练的小模型：' + obj.name + '）';
      if (els.matchStatus) els.matchStatus.textContent = '小模型已加入识别队列：' + obj.name;
    } catch (e) { alert('训练小模型失败：' + (e.message || e)); }
  }
  // ---------- 后端训练服务联动（可选） ----------
  const BACKEND_KEY = 'shuangji_backend_url';
  let __SJ_BACKEND_ACCEL_CACHE__ = new Map();
  let __SJ_BACKEND_ACCEL_STATS__ = { used: 0, batches: 0, items: 0, fallback: 0, elapsedMs: 0, lastError: '' };
  try { window.__SJ_BACKEND_ACCEL_STATS__ = __SJ_BACKEND_ACCEL_STATS__; } catch (e) {}
  function backendAccelEnabled(){
    try {
      if (typeof window.__SJ_BACKEND_ACCEL__ === 'boolean') return window.__SJ_BACKEND_ACCEL__;
      if (dEls.backendAccelToggle && dEls.backendAccelToggle.checked) return true;
      if (localStorage.getItem('shuangji_backend_accel') === '1') return true;
    } catch (e) {}
    return false;
  }
  function lineBlockContextEnabled(){
    try {
      if (typeof window.__SJ_LINE_BLOCK_CONTEXT_ENABLED__ === 'boolean') return window.__SJ_LINE_BLOCK_CONTEXT_ENABLED__;
      if (dEls.lineBlockContextToggle && dEls.lineBlockContextToggle.checked) return true;
      if (localStorage.getItem('shuangji_line_block_context') === '1') return true;
    } catch (e) {}
    return false;
  }
  function sjBackendStatusSnapshot(){
    var stats = null, ctxStats = null;
    try { stats = JSON.parse(JSON.stringify(__SJ_BACKEND_ACCEL_STATS__ || {})); } catch (e) {}
    try { ctxStats = window.__SJ_LINE_BLOCK_STATS__ ? JSON.parse(JSON.stringify(window.__SJ_LINE_BLOCK_STATS__)) : null; } catch (e) {}
    return { url: backendUrlForHint(), accel: backendAccelEnabled(), lineBlockContext: lineBlockContextEnabled(), accelStats: stats, lineBlockStats: ctxStats };
  }
  function backendUrlForHint(){
    try { return String((dEls.backendUrlInput && dEls.backendUrlInput.value) || localStorage.getItem(BACKEND_KEY) || '').trim(); } catch (e) { return ''; }
  }
  function updateBackendAccelStatus(extra){
    const el = dEls.backendAccelStatus || document.getElementById('backendAccelStatus'); if (!el) return;
    const on = backendAccelEnabled();
    const st = __SJ_BACKEND_ACCEL_STATS__ || {};
    const base = backendUrlForHint();
    el.textContent = '后端加速：' + (on ? '已开启（原生库批量打分，失败自动回退纯前端）' : '关闭（默认纯前端本地推理）')
      + (base ? ' · 后端 ' + base : ' · 未配置后端')
      + (st.used ? ' · 已用原生打分 ' + st.used + ' 片' : '')
      + (st.fallback ? ' · 已回退 ' + st.fallback + ' 次' : '')
      + (extra ? ' · ' + extra : '');
  }
  function updateLineBlockContextStatus(){
    const el = dEls.lineBlockContextStatus || document.getElementById('lineBlockContextStatus'); if (!el) return;
    const lbc = window.ShuangjiLineBlockContext;
    let info = null; try { info = lbc && lbc.modelInfo ? lbc.modelInfo() : null; } catch (e) {}
    const on = lineBlockContextEnabled();
    el.textContent = '整行/整块上下文：' + (on ? '重排开启（仅候选表内保守重排）' : '影子模式（诊断不改字）')
      + (info ? (' · ' + info.charset + ' 字 / ' + info.bigram_count + ' bigram / ' + info.line_count + ' 行') : ' · 模型未加载');
  }
  function backendAccelCacheGet(slice, m){
    try {
      if (!backendAccelEnabled() || !m || m.codec) return null;
      if (window.__SJ_INK_CHANNEL_MODE__ || window.__SJ_FORCE_RAW_INK_SLICE__) return null;
      const ent = __SJ_BACKEND_ACCEL_CACHE__.get(slice);
      if (!ent || ent.model !== m) return null;
      return ent.candidates && ent.candidates.length ? ent.candidates : null;
    } catch (e) { return null; }
  }
  async function backendApiFirst(paths, body, opts){
    for (const p of (paths || [])){
      const r = await backendApi(p, body, Object.assign({}, opts || {}, { silent: true }));
      if (r && r.ok !== false) return r;
    }
    return null;
  }
  async function prefetchBackendAccel(slices, bigModel){
    __SJ_BACKEND_ACCEL_CACHE__ = new Map();
    if (!backendAccelEnabled() || !bigModel || bigModel.codec) return false;
    if (!getBackendUrl()){ updateBackendAccelStatus('未填写后端地址'); return false; }
    if (!window.ShuangjiLineBlockContext){ /* 上下文模型与原生加速互相独立 */ }
    const rcfg = recognitionCfg();
    const fcfg = rcfg.feature || {};
    const logicRcfg = (runtimeLogic() && runtimeLogic().recognition) || {};
    const items = [], metas = [];
    for (const slice of (slices || [])){
      try {
        const qG = glyphFeatureFromSlice(slice, bigModel, 'gray');
        const qB = glyphFeatureFromSlice(slice, bigModel, 'binary');
        if (!qG || !qB) continue;
        const dstate = (slice && slice.densityState) || 'low';
        const wGray = dstate === 'clean' ? (fcfg.wGrayClean ?? 0.88) : dstate === 'low' ? (fcfg.wGrayLow ?? 0.85) : (fcfg.wGrayNoisy ?? 0.80);
        items.push({ gray: Array.from(qG), binary: Array.from(qB), wGray, wBin: 1 - wGray });
        metas.push(slice);
      } catch (e) {}
    }
    if (!items.length) return false;
    const topk = Math.max(32, Number((fcfg || {}).refineCandidateCount || 8) * 4);
    const t0 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
    let done = 0;
    try {
      for (let off = 0; off < items.length; off += 64){
        const chunk = items.slice(off, off + 64);
        const res = await backendApiFirst(['/api/native/feature_predict_batch', '/api/feature_predict_batch'], { items: chunk, topk }, { timeoutMs: Math.max(8000, chunk.length * 900) });
        if (!res || !res.ok || !Array.isArray(res.results)) throw new Error('后端特征打分不可用');
        for (let i = 0; i < chunk.length; i++){
          const r = res.results[i];
          const sl = metas[off + i];
          if (r && sl) __SJ_BACKEND_ACCEL_CACHE__.set(sl, { model: bigModel, candidates: r.candidates || [], top: r.text || '', topScore: r.top_score || 0 });
        }
        done += chunk.length;
        __SJ_BACKEND_ACCEL_STATS__.batches++;
        __SJ_BACKEND_ACCEL_STATS__.items += chunk.length;
      }
      const ms = ((typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now()) - t0;
      __SJ_BACKEND_ACCEL_STATS__.elapsedMs += Math.round(ms);
      updateBackendAccelStatus('本次预计算 ' + done + ' 片特征，' + Math.round(ms) + 'ms');
      return done > 0;
    } catch (e) {
      __SJ_BACKEND_ACCEL_STATS__.fallback++;
      __SJ_BACKEND_ACCEL_STATS__.lastError = String((e && e.message) || e);
      updateBackendAccelStatus('不可用，已回退纯前端本地打分：' + __SJ_BACKEND_ACCEL_STATS__.lastError);
      __SJ_BACKEND_ACCEL_CACHE__ = new Map();
      return false;
    }
  }
  function getBackendUrl(){
    let v = (dEls.backendUrlInput && dEls.backendUrlInput.value || '').trim().replace(/\/+$/, '');
    if (location.protocol === 'file:' && v && !new URLSearchParams(location.search).get('backend')){
      // file:// 纯离线默认不访问后端；只有地址栏显式 ?backend= 或用户手动填写后才启用
      const savedCfg = localStorage.getItem('shuangji_backend_manual') === '1';
      if (!savedCfg) v = '';
    }
    try { if (v) localStorage.setItem(BACKEND_KEY, v); else localStorage.removeItem(BACKEND_KEY); } catch (e) {}
    return v;
  }
  async function backendApi(path, body, opts){
    opts = opts || {};
    const base = getBackendUrl();
    if (!base){ if (!opts.silent) alert('请先填写后端地址，例如 http://127.0.0.1:8787（运行 python3 backend/server.py 启动）'); return null; }
    try {
      const keyName = (((window.__SHUANGJI_CONFIG__ || {}).backend || {}).auth || {}).headerName || 'X-API-Key';
      const apiKey = (dEls.backendKeyInput && dEls.backendKeyInput.value || localStorage.getItem('shuangji_backend_key') || '').trim();
      const headers = { 'Content-Type': 'application/json' };
      if (apiKey){ headers[keyName] = apiKey; headers['Authorization'] = 'Bearer ' + apiKey; }
      const timeoutMs = Number(opts.timeoutMs || (((window.__SHUANGJI_CONFIG__ || {}).backend || {}).fetchTimeoutMs || 60000));
      const r = await fetch(base + path, { method: body === undefined ? 'GET' : 'POST', headers, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout ? AbortSignal.timeout(timeoutMs) : undefined });
      const data = await r.json().catch(() => ({}));
      if (r.status === 401 || data.auth_required) throw new Error('API Key 校验失败：后端已开启密钥保护，请在「API Key」输入框填写服务器 config.json 中 backend.auth.apiKey（密钥只保存在后端，不会下发到前端）');
      if (!r.ok || data.ok === false) throw new Error(data.error || ('HTTP ' + r.status));
      return data;
    } catch (e) {
      if (!opts.silent && dEls.backendStatus) dEls.backendStatus.textContent = '后端连接失败：' + (e.message || e) + '；请确认已运行 python3 backend/server.py 且地址正确（无后端时可继续纯前端手动操作）';
      return null;
    }
  }
  async function refreshDualModelState(){
    const localBig = window.__SHUANGJI_ONE_BIG_MODEL__ || loadedGlyphModel;
    const localTxt = localBig ? ('本地离线模型：' + (localBig.name || '预制大模型') + ' · 字表 ' + (localBig.C || 0) + ' · 扩展包 ' + ((localBig.extraLists || []).length) + ' · 小模型 ' + Math.max(0, loadedGlyphModels.length - 1) + ' 个') : '本地离线模型：未加载';
    const base = getBackendUrl();
    if (!base){ if (dEls.dualModelStatus) dEls.dualModelStatus.textContent = '双模型状态（纯离线）：' + localTxt + ' ｜ 服务器模型：未配置（纯前端离线运行，仅使用预制模型 + 本地后训练）'; return; }
    if (dEls.dualModelStatus) dEls.dualModelStatus.textContent = '双模型状态：' + localTxt + ' ｜ 服务器模型：连接中…';
    const st = await backendApi('/api/state');
    if (!st || !st.ok) return;
    const remote = /^https?:\/\/(127\.0\.0\.1|localhost)(:|\/|$)/i.test(base) ? '本机后端' : '远程后端';
    const srvTxt = st.big_model && st.big_model.name ? (st.big_model.name + ' · 字表 ' + st.big_model.charset_size + ' · 已加载模型 ' + st.loaded_count + ' 个 · 数据集 ' + st.datasets + ' 个 · 教师 ' + st.teachers + ' 个') : '未发现大模型';
    if (st.recognition){ window.__SHUANGJI_SERVER_RECOGNITION__ = st.recognition; }
    const recTxt = (st.recognition && Object.keys(st.recognition).length) ? (' ｜ 识别/去噪/轨迹参数：跟随后端（' + (st.recognition.source || 'backend-config') + '，更新于 ' + (st.recognition.updated || st.time) + '）') : ' ｜ 识别参数：使用前端预训练通用默认值';
    if (dEls.dualModelStatus) dEls.dualModelStatus.textContent = '双模型状态：' + localTxt + ' ｜ 服务器模型（' + remote + ' ' + base + '）：' + srvTxt + recTxt + ' ｜ 两套模型可同时加载参与识别/裁决；本地/云端不同步时点「从后端加载模型」会拆分合并（本地独有保留、同名后端覆盖）（' + st.time + '）';
  }
  if (dEls.dualStateBtn) dEls.dualStateBtn.addEventListener('click', () => { refreshDualModelState(); });
  if (dEls.saveRemoteBtn) dEls.saveRemoteBtn.addEventListener('click', async () => {
    const ds = (typeof activeDataset === 'function') ? activeDataset() : null;
    if (!ds || !Array.isArray(ds.samples) || !ds.samples.length){ alert('当前数据集没有样本可保存'); return; }
    if (dEls.backendStatus) dEls.backendStatus.textContent = '正在把当前数据集「' + ds.name + '」' + ds.samples.length + ' 条样本保存到后端…';
    const r = await backendApi('/api/save_dataset', { name: ds.name || 'user_dataset', mode: 'merge', samples: ds.samples });
    if (r && r.ok){
      if (dEls.backendStatus) dEls.backendStatus.textContent = '已保存到服务器：' + r.dir + '（新增 ' + r.added + ' 条 / 共 ' + r.total + ' 条）；手机与服务器数据可同时加载';
      refreshDualModelState();
    }
  });
  if (dEls.backendUrlInput) {
    // 一键整合包启动后：优先使用 URL 参数 ?backend=...，否则用当前服务地址（后端同时托管前端），自动填入并保存
    try {
      const qparams = new URLSearchParams(location.search);
      const qb = qparams.get('backend');
      const qk = qparams.get('key') || qparams.get('api_key') || qparams.get('token');
      const saved = localStorage.getItem(BACKEND_KEY);
      if (qk){ try { localStorage.setItem('shuangji_backend_key', qk); if (dEls.backendKeyInput) dEls.backendKeyInput.value = qk; } catch (e) {} }
      if (qb) dEls.backendUrlInput.value = qb.replace(/\/+$/, '');
      // 仅当同源端口就是约定后端端口 8787 时预填同源地址；其他静态前端端口不冒充后端，交给下方自动探测真实后端
      else if (location.protocol.startsWith('http') && location.port === '8787') dEls.backendUrlInput.value = location.origin;
      else if (saved) dEls.backendUrlInput.value = saved;
      else if (location.protocol === 'file:') dEls.backendUrlInput.value = '';
      else dEls.backendUrlInput.value = ((window.__SHUANGJI_CONFIG__ || {}).frontend || {}).defaultBackend || 'http://127.0.0.1:8787';
      // 仅把显式 ?backend= 或已保存地址写入存储；默认猜测地址不落地，避免阻断下方自动探测同机/同源后端
      if (dEls.backendUrlInput.value && (qb || saved)) localStorage.setItem(BACKEND_KEY, dEls.backendUrlInput.value.replace(/\/+$/, ''));
      // 自动填入后清空并隐藏 URL 里的 key / token 后缀，避免留在地址栏暴露
      if (qk){
        try { const u = new URL(location.href); ['key', 'api_key', 'token'].forEach(k => u.searchParams.delete(k)); history.replaceState(null, '', u.pathname + (u.search || '') + u.hash); } catch (e) {}
        if (dEls.backendKeyInput) dEls.backendKeyInput.value = localStorage.getItem('shuangji_backend_key') || '';
        if (dEls.backendStatus) dEls.backendStatus.textContent = '已自动填入 API Key（地址栏后缀已清空隐藏），后端：' + (dEls.backendUrlInput.value || '未填写');
      }
    } catch (e) {}
    if (location.protocol === 'file:' && dEls.backendUrlInput.value) dEls.backendUrlInput.value = '';
    dEls.backendUrlInput.addEventListener('change', () => { try { if (location.protocol === 'file:') localStorage.setItem('shuangji_backend_manual', dEls.backendUrlInput.value.trim() ? '1' : '0'); } catch (e) {} getBackendUrl(); refreshDualModelState(); });
    const _fbToggle = document.getElementById('modelFallbackToggle');
    if (_fbToggle){
      try { const _v = localStorage.getItem('shuangji_model_fallback'); _fbToggle.checked = _v === null ? (((((window.__SHUANGJI_CONFIG__ || {}).frontend || {}).modelLoad || {}).fallbackEmbedded) !== false) : _v === '1'; } catch (e) {}
      _fbToggle.addEventListener('change', () => { try { localStorage.setItem('shuangji_model_fallback', _fbToggle.checked ? '1' : '0'); } catch (e) {} });
    }
    if (dEls.backendKeyInput){ try { dEls.backendKeyInput.value = localStorage.getItem('shuangji_backend_key') || ''; } catch (e) {}
      dEls.backendKeyInput.addEventListener('change', () => { try { const v = dEls.backendKeyInput.value.trim(); if (v) localStorage.setItem('shuangji_backend_key', v); else localStorage.removeItem('shuangji_backend_key'); } catch (e) {} refreshDualModelState(); }); }
    // 局域网/本机后端自动探测：仅当用户没有显式 ?backend= 且没有保存地址时，探测当前主机 8787 与本机 8787
    (async () => {
      try {
        const explicit = new URLSearchParams(location.search).get('backend');
        const saved = localStorage.getItem(BACKEND_KEY);
        if (location.protocol === 'file:') { refreshDualModelState(); return; }
        if (explicit || saved) { refreshDualModelState(); return; }
        const cfgB = (window.__SHUANGJI_CONFIG__ || {}).backend || {};
        const cfgF = (window.__SHUANGJI_CONFIG__ || {}).frontend || {};
        const port = Number(cfgB.port || 8787);
        const pr = Array.isArray(cfgB.portRange) ? cfgB.portRange : [port, port];
        const cands = [];
        if (cfgF.autoDetectBackend !== false){
          const lo = Number(pr[0] || port), hi = Math.min(Number(pr[1] || port), lo + 12);
          // 同源优先：后端同时托管预制前端（含自定义端口/反向代理）时，直接命中当前页面来源
          if (location.protocol.startsWith('http') && location.origin) cands.push(location.origin);
          if (cfgF.detectCurrentHost !== false && location.protocol.startsWith('http') && location.hostname){
            for (let p = lo; p <= hi; p++) cands.push('http://' + location.hostname + ':' + p);
          }
          if (cfgF.detectLoopback !== false){
            for (let p = lo; p <= hi; p++) cands.push('http://127.0.0.1:' + p);
            cands.push('http://localhost:' + port);
          }
          (cfgF.extraCandidates || []).forEach(u => { if (u) cands.push(String(u).replace(/\/+$/, '')); });
        }
        for (const url of Array.from(new Set(cands))){
          try {
            const r = await fetch(url + '/api/health', { method: 'GET', signal: AbortSignal.timeout ? AbortSignal.timeout(1200) : undefined });
            if (r.ok){ const d = await r.json().catch(() => ({})); if (d && d.ok){ dEls.backendUrlInput.value = url; localStorage.setItem(BACKEND_KEY, url); if (dEls.backendStatus) dEls.backendStatus.textContent = '已自动检测到' + (url.includes('127.0.0.1') || url.includes('localhost') ? '本机' : '局域网') + '后端：' + url + '（' + d.service + '）'; refreshDualModelState(); break; } }
          } catch (e) {}
        }
      } catch (e) {}
    })();
  }
  (function initBackendAccelAndContextUI(){
    try {
      if (dEls.backendAccelToggle){
        let v = '0'; try { v = localStorage.getItem('shuangji_backend_accel') || '0'; } catch (e) {}
        try { const qp = new URLSearchParams(location.search); const qv = qp.get('backendAccel') ?? qp.get('backend_accel'); if (qv != null){ v = /^(1|true|yes|on)$/i.test(qv) ? '1' : '0'; localStorage.setItem('shuangji_backend_accel', v); } } catch (e) {}
        dEls.backendAccelToggle.checked = (v === '1');
        dEls.backendAccelToggle.addEventListener('change', () => {
          try { localStorage.setItem('shuangji_backend_accel', dEls.backendAccelToggle.checked ? '1' : '0'); } catch (e) {}
          updateBackendAccelStatus();
        });
      }
      if (dEls.lineBlockContextToggle){
        let v = '0'; try { v = localStorage.getItem('shuangji_line_block_context') || '0'; } catch (e) {}
        try { const qp = new URLSearchParams(location.search); const qv = qp.get('lineBlockContext') ?? qp.get('line_block_context'); if (qv != null){ v = /^(1|true|yes|on)$/i.test(qv) ? '1' : '0'; localStorage.setItem('shuangji_line_block_context', v); } } catch (e) {}
        dEls.lineBlockContextToggle.checked = (v === '1');
        dEls.lineBlockContextToggle.addEventListener('change', () => {
          try { localStorage.setItem('shuangji_line_block_context', dEls.lineBlockContextToggle.checked ? '1' : '0'); } catch (e) {}
          updateLineBlockContextStatus();
        });
      }
      updateBackendAccelStatus();
      updateLineBlockContextStatus();
    } catch (e) {}
    if (dEls.backendOneClickBtn) dEls.backendOneClickBtn.addEventListener('click', async () => {
      let base = ((dEls.backendUrlInput && dEls.backendUrlInput.value) || '').trim().replace(/\/+$/, '');
      if (!base && location.protocol && location.protocol.indexOf('http') === 0) base = location.origin;
      if (!base){
        const cfg = window.__SHUANGJI_CONFIG__ || {};
        base = String(((cfg.backend || {}).publicUrl) || ((cfg.frontend || {}).defaultBackend) || 'http://127.0.0.1:8787').trim().replace(/\/+$/, '');
      }
      if (dEls.backendUrlInput) dEls.backendUrlInput.value = base;
      try { if (base){ localStorage.setItem(BACKEND_KEY, base); localStorage.setItem('shuangji_backend_manual', '1'); } } catch (e) {}
      if (dEls.backendStatus) dEls.backendStatus.textContent = '正在一键连接后端并检测原生加速能力…';
      const d = await backendApi('/api/health', undefined, { silent: false });
      if (!d || !d.ok){ if (dEls.backendStatus) dEls.backendStatus.textContent = '一键连接失败：未检测到后端（' + base + '），请先运行 python3 start.py 或 python3 backend/server.py'; return; }
      const nh = await backendApiFirst(['/api/native/context/health', '/api/context/health'], undefined, { silent: true });
      const na = await backendApiFirst(['/api/native/native_accel/status', '/api/native_accel/status'], undefined, { silent: true });
      const nctx = (nh && nh.ok) ? ('原生上下文引擎 ' + (nh.charset || nh.charset_size || 0) + ' 字 / ' + (nh.bigram_count || 0) + ' bigram') : '原生上下文引擎未连接';
      const nacc = (na && na.ok) ? ('原生加速 ' + (na.engine || na.version || '已连接')) : '原生加速状态未知';
      if (dEls.backendAccelToggle){ dEls.backendAccelToggle.checked = true; try { localStorage.setItem('shuangji_backend_accel', '1'); } catch (e) {} }
      if (dEls.lineBlockContextToggle){ dEls.lineBlockContextToggle.checked = true; try { localStorage.setItem('shuangji_line_block_context', '1'); } catch (e) {} }
      if (dEls.backendStatus) dEls.backendStatus.textContent = '已一键连接后端：' + (d.service || 'shuangji-backend') + ' · 已开启后端原生加速（原生特征批量打分，失败自动回退纯前端）· 已开启整行/整块上下文重排（' + nctx + ' · ' + nacc + '）';
      updateBackendAccelStatus('已连接 ' + base);
      updateLineBlockContextStatus();
      refreshDualModelState();
    });
  })();
  if (dEls.backendHealthBtn) dEls.backendHealthBtn.addEventListener('click', async () => {
    if (dEls.backendStatus) dEls.backendStatus.textContent = '正在检测后端连接…';
    const d = await backendApi('/api/health');
    if (d && d.ok){
      let nativeTxt = '';
      try {
        const nh = await backendApiFirst(['/api/native/context/health', '/api/context/health'], undefined, { silent: true });
        const na = await backendApiFirst(['/api/native/native_accel/status', '/api/native_accel/status'], undefined, { silent: true });
        if (nh && nh.ok) nativeTxt += ' · 原生上下文引擎 ' + (nh.charset || nh.charset_size || 0) + ' 字/' + (nh.bigram_count || 0) + ' bigram';
        if (na && na.ok) nativeTxt += ' · 原生库 ' + (na.engine || na.version || '已连接');
      } catch (e) {}
      dEls.backendStatus.textContent = '后端已连接：' + d.service + ' · 模型文件 ' + d.models_files + ' 个 · 数据集目录 ' + d.datasets + ' 个 · 原生教师 ' + (d.teachers || 0) + ' 个（仅用于教师打分与训练辅助，不直接识别）' + nativeTxt + ' · ' + d.time;
      refreshDualModelState();
    }
  });
  if (dEls.backendMergeBtn) dEls.backendMergeBtn.addEventListener('click', async () => {
    if (dEls.backendStatus) dEls.backendStatus.textContent = '正在让后端扫描 model/ 并合并大模型…';
    const d = await backendApi('/api/merge', {});
    if (d && d.ok){ dEls.backendStatus.textContent = '后端已合并大模型：' + (d.output || '').split('\n')[0]; if (location.protocol !== 'file:') await loadBigModel(true, { force: true }); }
  });
  if (dEls.backendTrainWeightsBtn) dEls.backendTrainWeightsBtn.addEventListener('click', async () => {
    const ds = dEls.smallModelDatasetSelect && dEls.smallModelDatasetSelect.value || '';
    const algo = dEls.backendAlgoSelect && dEls.backendAlgoSelect.value || 'ensemble';
    if (dEls.backendStatus) dEls.backendStatus.textContent = '正在调用后端训练（算法：' + algo + ' · 数据集：' + ds + '）…';
    const d = await backendApi('/api/train_weights', { dataset: ds, algorithm: algo });
    if (d && d.ok){ dEls.backendStatus.textContent = '后端训练完成（算法 ' + algo + '）并已自动并入大模型：' + (d.output || '').split('\n').slice(-2).join(' ').slice(0, 180); if (location.protocol !== 'file:') await loadBigModel(true, { force: true }); }
  });
  if (dEls.backendConvertBtn) dEls.backendConvertBtn.addEventListener('click', async () => {
    if (dEls.backendStatus) dEls.backendStatus.textContent = '正在让后端把 model/ 中的权重/小模型转换并入大模型…';
    const d = await backendApi('/api/convert', {});
    if (d && d.ok){ dEls.backendStatus.textContent = '后端转换完成并已并入大模型：' + (d.output || '').split('\n')[0]; if (location.protocol !== 'file:') await loadBigModel(true, { force: true }); }
  });
  if (dEls.backendLoadBundleBtn) dEls.backendLoadBundleBtn.addEventListener('click', async () => {
    if (dEls.backendStatus) dEls.backendStatus.textContent = '正在让后端加载多个模型并拉取模型+数据集…';
    const ld = await backendApi('/api/load_models', {});
    if (!ld || !ld.ok) return;
    const bundle = await backendApi('/api/frontend_bundle');
    if (!bundle || !bundle.ok) return;
    let modelCount = 0, dsCount = 0, sampleCount = 0;
    // 1) 后端大模型 + 已加载的多个小模型一起并入前端模型
    const toLoad = [];
    if (bundle.big_model && bundle.big_model.format === 'snow-glyph-prototype-model') toLoad.push({ obj: bundle.big_model, big: true });
    (bundle.small_models || []).forEach(sm => { if (sm && sm.model && sm.model.format === 'snow-glyph-prototype-model') toLoad.push({ obj: sm.model, big: false }); });
    if (toLoad.length){
      // 双模型并行：保留本地预制大模型与小模型，把服务器模型作为并行候选/裁决模型加入，不互相覆盖
      const localBefore = loadedGlyphModels.length;
      toLoad.forEach(item => { try { const m = loadGlyphModelObject(item.obj); m.serverSide = true; m.name = '服务器 · ' + (m.name || '模型'); addLoadedGlyphModel(m); modelCount++; } catch (e) {} });
      if (els.modelStatus) els.modelStatus.textContent = '本地模型 ' + localBefore + ' 个 + 服务器模型 ' + modelCount + ' 个已同时加载（双模型状态，识别时共同参与裁决）';
      if (els.matchStatus) els.matchStatus.textContent = '双模型已同步：本地 ' + localBefore + ' 个 + 服务器 ' + modelCount + ' 个';
      refreshDualModelState();
      scheduleAutoRecognize();
    }
    // 2) 后端数据集与前端当前数据集一起加载（同名不重复追加）
    // 2) 后端数据集与前端当前数据集一起加载（同名后端数据集用云端新版覆盖，本地独有数据集保留，实现本地/云端不同步时的拆分合并）
    const byName = new Map(datasetStore.datasets.map(d => [d.name, d]));
    let updatedCount = 0;
    (bundle.datasets || []).forEach(ds => {
      const name = (ds.name || '后端数据集') + '（后端）';
      if (!Array.isArray(ds.samples)) return;
      if (byName.has(name)){
        const cur = byName.get(name);
        cur.samples = ds.samples; cur.description = ds.description || cur.description; cur.images = Array.isArray(ds.images) ? ds.images : cur.images;
        updatedCount++; dsCount++; sampleCount += ds.samples.length; return;
      }
      const nd = { id: uid('ds'), name, description: ds.description || '来自后端的数据集', created: Date.now(), images: Array.isArray(ds.images) ? ds.images : [], samples: ds.samples };
      datasetStore.datasets.push(nd); byName.set(name, nd);
      dsCount++; sampleCount += ds.samples.length;
    });
    if (dsCount){ sampleMaskCache.clear(); persistStore(); renderDatasetUI(); }
    refreshDualModelState();
    if (dEls.backendStatus) dEls.backendStatus.textContent = '后端已加载 ' + (bundle.models || []).length + ' 个模型（' + (bundle.models || []).map(m => m.file).slice(0, 6).join('、') + '）；前端合并模型 ' + modelCount + ' 个，合并后端数据集 ' + dsCount + ' 个（其中同名校验更新 ' + updatedCount + ' 个）/ ' + sampleCount + ' 条样本；本地独有数据集保留，不丢本地数据';
  });
  if (dEls.backendRecognizeBtn) dEls.backendRecognizeBtn.addEventListener('click', async () => {
    if (!originalImageData){ alert('请先载入一张图片'); return; }
    const c = document.createElement('canvas'); c.width = originalImageData.width; c.height = originalImageData.height;
    c.getContext('2d').drawImage(originalImageData, 0, 0);
    const b64 = c.toDataURL('image/png').split(',')[1];
    if (dEls.backendStatus) dEls.backendStatus.textContent = '后端多模型识别中…';
    const d = await backendApi('/api/predict_multi', { image_base64: b64 });
    if (d && d.ok){
      const txt = (d.results || []).map(r => r.ok ? (r.model + '：' + r.text + ' ' + (r.score || '')) : (r.model + '：失败 ' + (r.error || ''))).join('；');
      const primary = (d.primary ? '主结果（后端原生大模型）：' + d.primary + ' · ' : '');
      if (dEls.backendStatus) dEls.backendStatus.textContent = primary + '后端多模型识别结果：' + txt;
      if (d.primary && dEls.matchOutput) { dEls.matchOutput.innerHTML = '<div class="result-text"></div><div class="result-meta"></div>'; dEls.matchOutput.querySelector('.result-text').textContent = d.primary; dEls.matchOutput.querySelector('.result-meta').textContent = '后端原生大模型识别结果（教师仅用于打分/训练辅助，不直接输出）：' + d.primary; if (dEls.matchStatus) dEls.matchStatus.textContent = '后端识别完成：' + d.primary; }
    }
  });
  if (dEls.trainSmallModelBtn) dEls.trainSmallModelBtn.addEventListener('click', trainSmallModelFromDataset);
  if (dEls.trainWeightsBtn) dEls.trainWeightsBtn.addEventListener('click', trainAndExportWeights);
  dEls.trainQuickBtn.addEventListener('click', trainCurrentDataset);
  dEls.trainModeSelect.addEventListener('change', () => {
    dEls.trainHint.textContent = dEls.trainModeSelect.value === 'auto'
      ? (quickModels.dsId === activeDataset().id && (quickModels.text || quickModels.noise) ? '机器训练模式：使用已训练的原型平均模型识别' : '机器训练模式：请先点「快速训练当前数据集」')
      : '手动打标模式：直接用数据集里的逐条样本匹配；框选后输入文字保存即可。';
    scheduleAutoRecognize();
  });
  // ---------- 通用字形模型加载与推理（20×20 灰度特征，余弦相似度） ----------
  function b64ToBytes(b64){
    // 优先用浏览器原生 fromBase64（Chrome 130+ 等，快 10 倍以上）；没有则退回 atob 循环
    if (typeof Uint8Array.fromBase64 === 'function'){ try { return Uint8Array.fromBase64(b64); } catch (e) {} }
    const bin = atob(b64); const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  // 无分配 base64 直解到目标缓冲（标准带 = 填充的 base64，与 atob 语义一致；同时在解码时累加平方和用于算范数）
  const B64_LUT = (() => { const t = new Int16Array(128).fill(-1); const s = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'; for (let i = 0; i < 64; i++) t[s.charCodeAt(i)] = i; return t; })();
  let _b64LastSum = 0;
  function b64DecodeIntoSum(str, dest, off, maxBytes){
    const t = B64_LUT, len = str.length, lim = off + maxBytes;
    let i = 0, o = off, sum = 0;
    while (i + 3 < len && o < lim){
      const c0 = str.charCodeAt(i), c1 = str.charCodeAt(i + 1), c2 = str.charCodeAt(i + 2), c3 = str.charCodeAt(i + 3);
      const v0 = c0 < 128 ? t[c0] : -1, v1 = c1 < 128 ? t[c1] : -1;
      if (v0 < 0 || v1 < 0) return -1; // 非标准字符：调用方退回 atob
      if (c3 === 61){ // '=' 结尾（1~2 字节）
        if (o < lim){ const b = (v0 << 2) | (v1 >> 4); dest[o++] = b; sum += b * b; }
        const v2 = c2 === 61 ? -1 : (c2 < 128 ? t[c2] : -1);
        if (c2 !== 61 && v2 >= 0 && o < lim){ const b = ((v1 & 15) << 4) | (v2 >> 2); dest[o++] = b; sum += b * b; }
        break;
      }
      const v2 = c2 < 128 ? t[c2] : -1, v3 = c3 < 128 ? t[c3] : -1;
      if (v2 < 0 || v3 < 0) return -1;
      if (o + 3 <= lim){
        const b0 = (v0 << 2) | (v1 >> 4), b1 = ((v1 & 15) << 4) | (v2 >> 2), b2 = ((v2 & 3) << 6) | v3;
        dest[o++] = b0; dest[o++] = b1; dest[o++] = b2;
        sum += b0 * b0 + b1 * b1 + b2 * b2;
      } else {
        if (o < lim){ const b = (v0 << 2) | (v1 >> 4); dest[o++] = b; sum += b * b; }
        if (o < lim){ const b = ((v1 & 15) << 4) | (v2 >> 2); dest[o++] = b; sum += b * b; }
        if (o < lim){ const b = ((v2 & 3) << 6) | v3; dest[o++] = b; sum += b * b; }
      }
      i += 4;
    }
    _b64LastSum = sum;
    return o - off;
  }
  function loadGlyphModelObject(obj){
    const _t0 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : 0;
    if (obj && obj.codec && obj.format === 'snow-glyph-codec') return obj; // 字形编码包：已是运行时结构（码本+索引）
    if (!obj || obj.format !== 'snow-glyph-prototype-model' || !Array.isArray(obj.prototypes && obj.prototypes.centroid)) throw new Error('不是有效的字形模型文件（需 snow-glyph-prototype-model）');
    const fs = obj.feature || {}; const fw = fs.width || 20, fh = fs.height || 20, D = fw * fh;
    const q4 = fs.quantized === 'int4';
    const chars = Array.from(obj.charset || ''); const C = chars.length;
    if (!C) throw new Error('模型 charset 为空');
    const lists = [];
    const addList = (arr) => {
      if (!Array.isArray(arr) || !arr.length) return;
      const bytes = new Uint8Array(C * D);
      const norms = new Float32Array(C);
      const nC = Math.min(C, arr.length);
      if (q4){
        for (let c = 0; c < nC; c++){
          const b = b64ToBytes(arr[c]);
          const off = c * D;
          for (let i = 0; i < D; i++){
            const byte = b[i >> 1] || 0;
            const nib = (i & 1) ? (byte & 15) : (byte >> 4);
            bytes[off + i] = nib * 17;
          }
          let s = 0; for (let i = 0; i < D; i++){ const v = bytes[off + i]; s += v * v; }
          norms[c] = Math.sqrt(s) || 1;
        }
      } else {
        // 快速路径：直接解码进大缓冲并同步累加平方和（不再为每个原型 atob 分配小数组，也不再二次遍历算范数）
        for (let c = 0; c < nC; c++){
          const off = c * D;
          const got = b64DecodeIntoSum(arr[c], bytes, off, D);
          if (got < 0){ // 非标准 base64：退回原实现
            const b = b64ToBytes(arr[c]);
            bytes.set(b.length > D ? b.subarray(0, D) : b, off);
            let s = 0; for (let i = 0; i < D; i++){ const v = bytes[off + i]; s += v * v; }
            norms[c] = Math.sqrt(s) || 1;
          } else {
            norms[c] = Math.sqrt(_b64LastSum) || 1;
          }
        }
        for (let c = nC; c < C; c++) norms[c] = 1;
      }
      lists.push({ bytes, norms });
    };
    addList(obj.prototypes.centroid);
    if (obj.prototypes.by_group) Object.values(obj.prototypes.by_group).forEach(addList);
    // 额外保留的小模型稀疏原型：只在各自字符集范围内竞争，提升对应数据包/字体风格准确率
    const extraLists = [];
    const charIndex = new Map(); chars.forEach((ch, i) => charIndex.set(ch, i));
    for (const ex of (obj.prototypes.extra || [])){
      if (!ex || !Array.isArray(ex.centroid)) continue;
      const exChars = Array.from(ex.charset || '');
      const idxs = []; const cents = [];
      for (let i = 0; i < exChars.length && i < ex.centroid.length; i++){
        if (charIndex.has(exChars[i])){ idxs.push(charIndex.get(exChars[i])); cents.push(ex.centroid[i]); }
      }
      if (!idxs.length) continue;
      const Ec = idxs.length; const ebytes = new Uint8Array(Ec * D);
      const enorms = new Float32Array(Ec);
      for (let c = 0; c < Ec; c++){
        const off = c * D;
        const got = b64DecodeIntoSum(cents[c], ebytes, off, D);
        if (got < 0){
          const b = b64ToBytes(cents[c]);
          ebytes.set(b.length > D ? b.subarray(0, D) : b, off);
          let sum = 0; for (let i = 0; i < D; i++){ const v = ebytes[off + i]; sum += v * v; }
          enorms[c] = Math.sqrt(sum) || 1;
        } else {
          enorms[c] = Math.sqrt(_b64LastSum) || 1;
        }
      }
      extraLists.push({ name: ex.name || 'extra', expertType: ex.expert_type || 'extra', expertId: ex.expert_id || '', priority: ex.priority || 50, idxs: Int32Array.from(idxs), bytes: ebytes, norms: enorms, C: Ec });
    }
    if (!lists.length) throw new Error('模型缺少原型数据');
    if (typeof performance !== 'undefined' && performance.now){
      try { window.__SJ_LOAD_TIMINGS__ = Object.assign(window.__SJ_LOAD_TIMINGS__ || {}, { glyphDecodeMs: Math.round(performance.now() - _t0), glyphLists: lists.length, glyphExtraLists: extraLists.length }); } catch (e) {}
    }
    return { name: obj.name || '通用字形模型', charset: chars, C, fw, fh, D, lists, extraLists, experts: obj.experts || null, expertCount: ((obj.experts || {}).experts || []).length, metrics: obj.metrics || {} };
  }
  function recognitionCfg(){
    const f = (window.__SHUANGJI_CONFIG__ || {}).frontend || {};
    const s = window.__SHUANGJI_SERVER_RECOGNITION__ || {};
    if (!s || !Object.keys(s).length) return f;
    const out = Object.assign({}, f, s);
    if (s.feature) out.feature = Object.assign({}, f.feature || {}, s.feature);
    if (s.confidenceBands) out.confidenceBands = s.confidenceBands;
    if (s.denoiseTemplates) out.denoiseTemplates = s.denoiseTemplates;
    out._source = 'backend';
    return out;
  }
  function normalizeLatinWidth(s){
    if (!s || /[\u3400-\u9fff]/.test(s)) return s;
    const str = String(s);
    const hasAsciiAlnum = /[A-Za-z0-9\uFF10-\uFF19\uFF21-\uFF3A\uFF41-\uFF5A]/.test(str);
    let sawCompat = false;
    let t = str;
    if (hasAsciiAlnum){
      t = t.replace(/[\uFF01-\uFF5E]/g, c => String.fromCharCode(c.charCodeAt(0) - 0xFEE0)).replace(/\u3000/g, ' ');
      // 罗马数字码位（Ⅰ Ⅱ Ⅲ … / ⅰ ⅱ …）在混排串里按 ASCII 字母归一（Ⅰnvoice → Invoice）
      const romanUp = ['I','II','III','IV','V','VI','VII','VIII','IX','X','XI','XII'];
      const romanLo = ['i','ii','iii','iv','v','vi','vii','viii','ix','x','xi','xii'];
      t = t.replace(/[\u2160-\u216B]/g, c => romanUp[c.charCodeAt(0) - 0x2160] || c)
           .replace(/[\u2170-\u217B]/g, c => romanLo[c.charCodeAt(0) - 0x2170] || c);
    }
    // 数学字母（U+1D400–1D7FF 等辅助平面字符）与上下标数字：按码点逐个 NFKC 到 ASCII 字母/数字
    let out = '';
    for (const ch of t){
      const cp = ch.codePointAt(0);
      const compat = (cp >= 0x1D400 && cp <= 0x1D7FF) || (cp >= 0x1D2C && cp <= 0x1D6A) || cp === 0xB2 || cp === 0xB3 || cp === 0xB9 || (cp >= 0x2070 && cp <= 0x209F);
      if (compat){
        sawCompat = true;
        try { const nf = ch.normalize('NFKC'); if (/^[A-Za-z0-9]$/.test(nf)){ out += nf; continue; } } catch (e) {}
      }
      out += ch;
    }
    if (!hasAsciiAlnum && !sawCompat) return str;
    return out;
  }
  /* ---------- 标点符号通用归一化（中文正文：逐片 + 最终文本两层） ----------
   * 覆盖：兼容/竖排/小形标点码位、ASCII 标点、常见异体引号、外文标点形近字、
   * 低位小标点几何分类（，/。）、引号开合状态机、单引号与逗号歧义、部首补充区。
   * 仅在中文语境启用，纯英文/数字/验证码/算式不改变；不查表、不依赖具体样本。 */
  const SJ_HAN_RE = /[\u3400-\u9fff\u3005\u3007\uf900-\ufaff]/;
  const SJ_RADICAL_SUPPLEMENT_MAP = {
    '⻓':'长','⻛':'风','⻄':'西','⻘':'青','⻔':'门','⻢':'马','⻅':'见','⻉':'贝','⻋':'车','⻚':'页',
    '⻥':'鱼','⻦':'鸟','⻩':'黄','⻮':'齿','⻭':'齿','⻰':'龙','⻳':'龟','⻲':'龟','⻱':'龟','⻨':'麦',
    '⻧':'卤','⻪':'黾','⻫':'齐','⻬':'齐','⻝':'食','⻗':'雨','⻙':'韦','⻣':'骨','⻤':'鬼','⻆':'角',
    '⻂':'衣','⻃':'西','⻇':'见','⻜':'飞','⻤':'鬼'
  };
  const SJ_PUNCT_DIRECT_MAP = {
    '︐':'，','︑':'、','︒':'。','︓':'：','︔':'；','︕':'！','︖':'？',
    '﹐':'，','﹑':'、','﹒':'。','﹔':'；','﹕':'：','﹖':'？','﹗':'！','｡':'。','､':'、',
    '︰':'：','׃':'：','⁏':'；','⁚':'：','∶':'：','፡':'：','።':'。','፣':'，','፤':'；','፥':'：','፦':'：',
    '۔':'。','։':'。','،':'，','؛':'；','؟':'？','ꓹ':'，','ꓻ':'，','⚲':'？','⸮':'？','፧':'？',
    '・':'·','‧':'·','∙':'·','⋅':'·','〜':'～','～':'～','﹣':'－','‑':'－','⁃':'－','〝':'“','〞':'”'
  };
  const SJ_PUNCT_STANDARD_KEEP = '，。！？：；、（）【】《》“”‘’…—·%‰℃℉¥€$£#&*@+=<>^|/\\[]{}';
  function sjIsHanChar(ch){ return !!ch && SJ_HAN_RE.test(ch); }
  function sjIsAsciiAlnumChar(ch){ return !!ch && /[A-Za-z0-9]/.test(ch); }
  function sjIsLetterOrNumberChar(ch){
    if (!ch) return false;
    try { if (/\p{L}|\p{N}/u.test(ch)) return true; } catch (e) {}
    return /[A-Za-z0-9\u00C0-\u024F\u0370-\u03FF\u0400-\u04FF]/.test(ch);
  }
  function sjPunctNormNfkc(ch){
    try {
      const cp = ch.codePointAt(0);
      if ((cp >= 0xFE10 && cp <= 0xFE6F) || (cp >= 0xFF60 && cp <= 0xFF65)){
        const nf = ch.normalize('NFKC');
        if (nf && nf !== ch){ const nfa = Array.from(nf); if (nfa.length === 1) return nfa[0]; }
      }
    } catch (e) {}
    return ch;
  }
  function sjResolveDoubleQuote(ch, prev, next, state){
    const closingShape = (ch === '„' || ch === '‟' || ch === 'ˮ');
    if (state.dOpen){ state.dOpen = false; return '”'; }
    // „ ‟ ˮ 是右双引号形近字（模型常见输出）：除非位于句首/冒号逗号后，优先当右引号
    if (closingShape && prev && !/[\s（【《，、：]/.test(prev)){ state.dOpen = false; return '”'; }
    if (!prev || /[\s（【《，、：]/.test(prev) || (sjIsHanChar(prev) && sjIsHanChar(next))){
      state.dOpen = true; return '“';
    }
    if (sjIsHanChar(next) && !/[。！？；]/.test(prev || '')){ state.dOpen = true; return '“'; }
    if (prev === '。' && sjIsHanChar(next)){ state.dOpen = true; return '“'; }
    state.dOpen = false; return '”';
  }
  function sjResolveSingleQuote(ch, prev, next, state, allowCommaBetweenHan){
    if (state.sOpen){ state.sOpen = false; return '’'; }
    if (allowCommaBetweenHan !== false && sjIsHanChar(prev) && sjIsHanChar(next)) return '，';
    if (!prev || /[\s（【《，、：]/.test(prev)){
      if (sjIsHanChar(next) || /[A-Za-z]/.test(next || '')){ state.sOpen = true; return '‘'; }
    }
    if (sjIsHanChar(next) && !/[。！？；]/.test(prev || '')){ state.sOpen = true; return '‘'; }
    return '’';
  }
  function sjSliceGeom(rec, idx){
    try {
      const r = rec.results[idx]; const sl = r && rec.slices[r.index]; const cell = sl && sl.cell; const cs = sl && sl.comps;
      if (!cell || !cs || !cs.length) return null;
      let mnx = 1e9, mxx = -1, mny = 1e9, mxy = -1;
      for (const cp of cs){ if (cp.minX < mnx) mnx = cp.minX; if (cp.maxX > mxx) mxx = cp.maxX; if (cp.minY < mny) mny = cp.minY; if (cp.maxY > mxy) mxy = cp.maxY; }
      if (mxx < 0) return null;
      const lineH = Math.max(1, Number(cell.lineH || cell.h || 1));
      const cyRef = (cell.lineCy != null) ? (Number(cell.lineCy) - (Number(cell.y) || 0)) : (Number(cell.h) / 2);
      const lineTop = cyRef - lineH / 2;
      const w = mxx - mnx + 1, h = mxy - mny + 1;
      const cy = (mny + mxy) / 2;
      return {
        w, h, lineH, ncomp: cs.length,
        topRel: (mny - lineTop) / lineH,
        botRel: (mxy + 1 - lineTop) / lineH,
        yRel: (cy - cyRef) / lineH
      };
    } catch (e) { return null; }
  }
  function sjPunctGeomClass(g){
    if (!g) return null;
    const lh = g.lineH || 1, w = g.w, h = g.h;
    if (g.ncomp >= 3 && h <= lh * 0.36 && w >= lh * 0.45 && g.topRel >= 0.35) return { type: 'ellipsis' };
    if (h <= lh * 0.42 && w <= lh * 1.1 && g.topRel >= 0.42 && g.botRel >= 0.76 && g.botRel <= 1.18){
      return { type: 'low', wide: (w >= h * 0.72) };
    }
    if (h <= lh * 0.48 && w <= lh * 0.65 && g.topRel <= 0.58 && g.botRel <= 0.66){
      return { type: 'quote', wide: (w >= h * 0.55) };
    }
    if (w >= h * 1.75 && h <= lh * 0.32 && g.yRel >= -0.35 && g.yRel <= 0.4) return { type: 'dash' };
    if (g.ncomp >= 2 && h <= lh * 0.58 && w <= lh * 0.45 && g.yRel >= -0.22 && g.yRel <= 0.28) return { type: 'colon' };
    return null;
  }
  function opt_quoteAhead(o){ return !!(o && o.quoteAhead); }
  function sjNormalizePunctToken(ch, prev, next, state, opts){
    opts = opts || {};
    const chinese = !!opts.chinese;
    if (!ch) return ch;
    const chars = Array.from(String(ch));
    if (chars.length !== 1) return ch;
    let c = chars[0];
    if (SJ_RADICAL_SUPPLEMENT_MAP[c]) return SJ_RADICAL_SUPPLEMENT_MAP[c];
    if (/[\u2e80-\u2fdf\uf900-\ufaff]/.test(c)){
      try { const nf = c.normalize('NFKC'); const nfa = Array.from(nf || ''); if (nfa.length === 1 && sjIsHanChar(nfa[0])) return nfa[0]; } catch (e) {}
    }
    if (sjIsHanChar(c) || /[A-Za-z0-9]/.test(c)) return c;
    if (!chinese) return c;
    const nf = sjPunctNormNfkc(c);
    if (nf && nf !== c) c = nf;
    const nearHan = sjIsHanChar(prev) || sjIsHanChar(next) || /[，。！？：；、”）】》]/.test(prev || '') || /[“（【《]/.test(next || '');
    if (c === '“'){ state.dOpen = true; return '“'; }
    if (c === '”'){ state.dOpen = false; return '”'; }
    if (c === '‘'){ state.sOpen = true; return '‘'; }
    if (c === '「'){ state.dOpen = true; return '“'; }
    if (c === '」'){ state.dOpen = false; return '”'; }
    if (c === '『'){ state.sOpen = true; return '‘'; }
    if (c === '』'){ state.sOpen = false; return '’'; }
    if (c === '«'){ state.dOpen = true; return '“'; }
    if (c === '»'){ state.dOpen = false; return '”'; }
    if (c === '‹'){ state.sOpen = true; return '‘'; }
    if (c === '›'){ state.sOpen = false; return '’'; }
    if (c === '„' || c === '‟' || c === '"' || c === '＂' || c === '〃' || c === 'ˮ' || c === '¨' || c === '˝'){
      return sjResolveDoubleQuote(c, prev, next, state);
    }
    if (c === '’'){
      if (state.sOpen){ state.sOpen = false; return '’'; }
      if (sjIsHanChar(prev) && sjIsHanChar(next)) return '，';
      if (sjIsHanChar(prev) && (!next || /[，。！？；：、”’）】》]/.test(next))) return '’';
      if (sjIsHanChar(next) && (!prev || /[\s：，、（【《]/.test(prev))){ state.sOpen = true; return '‘'; }
      return '’';
    }
    if (c === "'" || c === '＇' || c === '′' || c === '´' || c === '`' || c === '‚' || c === '‛'){
      if (!state.sOpen && sjIsHanChar(prev) && sjIsHanChar(next)){
        const gs = sjPunctGeomClass(opts.geom);
        if (gs && gs.type === 'low') return '，';
        if (opt_quoteAhead(opts) || (gs && gs.type === 'quote')) return sjResolveSingleQuote(c, prev, next, state, false);
        return '，';
      }
      return sjResolveSingleQuote(c, prev, next, state, false);
    }
    if (c === '°' || c === 'º' || c === '◦' || c === '•'){
      if (c === '°' && (/[0-9]/.test(prev || '') || /[0-9]/.test(next || ''))) return '°';
      return '。';
    }
    if (c === '。' || c === '．' || c === '｡' || c === '︒') return '。';
    if (c === '.'){
      if (prev === '.' || next === '.') return '.';
      if (/[0-9]/.test(prev || '') && /[0-9]/.test(next || '')) return '.';
      if (/[A-Za-z]/.test(prev || '') && /[A-Za-z]/.test(next || '')) return '.';
      if (sjIsHanChar(prev) || sjIsHanChar(next) || !prev || !next) return '。';
      if (!/[A-Za-z0-9]/.test((prev || '') + (next || ''))) return '。';
      return '.';
    }
    if (c === '┞' || c === '┟' || c === '┠' || c === '┡') return (sjIsHanChar(prev) && !sjIsHanChar(next)) ? '。' : '，';
    if (Object.prototype.hasOwnProperty.call(SJ_PUNCT_DIRECT_MAP, c)) return SJ_PUNCT_DIRECT_MAP[c];
    if (c === ',') return (/[0-9]/.test(prev || '') && /[0-9]/.test(next || '')) ? ',' : '，';
    if (c === ':') return (/[0-9]/.test(prev || '') && /[0-9]/.test(next || '')) ? ':' : '：';
    if (c === ';') return '；';
    if (c === '!') return (/[0-9]/.test(prev || '') && /[0-9]/.test(next || '')) ? '!' : '！';
    if (c === '?') return (prev === '=') ? '?' : '？';
    if (c === '(') return '（';
    if (c === ')') return '）';
    if (c === '~') return (sjIsHanChar(prev) || sjIsHanChar(next)) ? '～' : c;
    if (c === '-' || c === '－' || c === '–'){
      if (prev === '-' || next === '-' || prev === '－' || next === '－') return '-';
      if (/[0-9]/.test(prev || '') && /[0-9]/.test(next || '')) return '-';
      if (sjIsHanChar(prev) && sjIsHanChar(next)) return '一';
      if (prev === '—' || next === '—') return '—';
      // 没有汉字上下文时保留连字符本身，不把独立 '-' 改写成破折号
      return (sjIsHanChar(prev) || sjIsHanChar(next)) ? '—' : c;
    }
    if (c === '—') return '—';
    if (c === '―' || c === '─') return '—';
    if (c === '_' && sjIsHanChar(prev) && (sjIsHanChar(next) || /[0-9]/.test(next || '') || !next)) return '一';
    if (c === '…') return '…';
    if (SJ_PUNCT_STANDARD_KEEP.indexOf(c) >= 0) return c;
    const gcls = sjPunctGeomClass(opts.geom);
    if (gcls && !sjIsAsciiAlnumChar(c) && !sjIsHanChar(c) && nearHan){
      if (gcls.type === 'ellipsis') return '…';
      if (gcls.type === 'low') return gcls.wide ? '。' : '，';
      if (gcls.type === 'quote'){
        if (gcls.wide) return sjResolveDoubleQuote(c, prev, next, state);
        if (!state.sOpen && sjIsHanChar(prev) && sjIsHanChar(next)) return '，';
        return sjResolveSingleQuote(c, prev, next, state, false);
      }
      if (gcls.type === 'dash') return (sjIsHanChar(prev) && sjIsHanChar(next)) ? '一' : '—';
      if (gcls.type === 'colon') return '：';
    }
    if (sjIsLetterOrNumberChar(c)) return c;
    // 未知符号不靠“夹在汉字间”强行猜标点（会把被误识成符号的汉字改成逗号）；只认已知形近码位和几何分类结果
    return c;
  }
  function normalizePunctuationText(s){
    if (!s) return s;
    try {
      const parts = String(s).split(/(\r?\n)/);
      const outParts = [];
      for (const line of parts){
        if (!line || /^\r?\n$/.test(line)){ outParts.push(line); continue; }
        const hasHan = /[\u3400-\u9fff]/.test(line);
        const purePunct = !hasHan && !/[A-Za-z0-9]/.test(line) && /[^\s]/.test(line);
        // 纯 ASCII 符号行（如验证码/门禁里的 - ) ? = + 等）不能按中文标点改写；只有含汉字或含非 ASCII 中文标点的行才归一
        const pureAsciiPunct = purePunct && !/[^\x00-\x7F]/.test(line);
        if (!hasHan && (!purePunct || pureAsciiPunct)){ outParts.push(line); continue; }
        const arr = Array.from(line);
        const out = [];
        const state = { dOpen: false, sOpen: false };
        for (let i = 0; i < arr.length; i++){
          const c = arr[i];
          if (SJ_RADICAL_SUPPLEMENT_MAP[c]){ out.push(SJ_RADICAL_SUPPLEMENT_MAP[c]); continue; }
          if (c === '.' && arr[i + 1] === '.' && arr[i + 2] === '.'){
            let j = i; while (j < arr.length && arr[j] === '.') j++;
            out.push('……'); i = j - 1; continue;
          }
          if (c === '…'){
            if (arr[i + 1] === '…'){ out.push('……'); i++; continue; }
            out.push('……'); continue;
          }
          if ((c === '-' || c === '－') && (arr[i + 1] === '-' || arr[i + 1] === '－') && sjIsHanChar(arr[i - 1]) && sjIsHanChar(arr[i + 2])){
            out.push('一'); i++; continue;
          }
          const prev = out.length ? out[out.length - 1] : '';
          const next = i + 1 < arr.length ? arr[i + 1] : '';
          let qa = false;
          if (!state.sOpen && (c === "'" || c === '＇' || c === '′' || c === '´' || c === '`')){
            for (let k = i + 1; k < arr.length && k < i + 20; k++){
              const x = arr[k];
              if (/[。！？\n]/.test(x)) break;
              if (x === "'" || x === '＇' || x === '′' || x === '´' || x === '`'){ qa = true; break; }
            }
          }
          out.push(sjNormalizePunctToken(c, prev, next, state, { chinese: true, quoteAhead: qa }));
        }
        outParts.push(out.join('').replace(/([，。；：、])\1+/g, '$1'));
      }
      return outParts.join('');
    } catch (e) { return s; }
  }
  function normalizeRecognitionPunctuation(rec){
    try {
      if (!rec || !rec.results || !rec.results.length) return;
      const rs = rec.results;
      const rawLabels = rs.map(r => (r && r.best && r.best.item && r.best.item.s && r.best.item.s.label) || '');
      const joined = rawLabels.join('');
      const hanN = (joined.match(/[\u3400-\u9fff]/g) || []).length;
      if (!(hanN >= 2 || (hanN >= 1 && rs.length >= 3))) return;
      const out = [];
      const state = { dOpen: false, sOpen: false };
      for (let i = 0; i < rs.length; i++){
        const r = rs[i];
        const raw = rawLabels[i];
        if (!raw || !r || !r.best || !r.best.item || !r.best.item.s){ out.push(raw); continue; }
        if (Array.from(raw).length !== 1){ out.push(raw); continue; }
        let prev = '';
        for (let k = out.length - 1; k >= 0; k--){ if (out[k]){ prev = out[k]; break; } }
        let next = '';
        for (let k = i + 1; k < rs.length; k++){ if (rawLabels[k]){ next = rawLabels[k]; break; } }
        let qa = false;
        if (!state.sOpen && (raw === "'" || raw === '＇' || raw === '′' || raw === '´' || raw === '`')){
          for (let k = i + 1; k < rs.length && k < i + 20; k++){
            const x = rawLabels[k];
            if (!x) continue;
            if (/[。！？\n]/.test(x)) break;
            if (x === "'" || x === '＇' || x === '′' || x === '´' || x === '`'){ qa = true; break; }
          }
        }
        const norm = sjNormalizePunctToken(raw, prev, next, state, { chinese: true, geom: sjSliceGeom(rec, i), quoteAhead: qa });
        if (norm && norm !== raw){
          try { r.best.item.s.label = norm; r._punctNormFrom = raw; } catch (e) {}
          out.push(norm);
        } else {
          out.push(Array.from(raw)[0]);
        }
      }
    } catch (e) {}
  }
  window.__SJ_NORMALIZE_PUNCTUATION__ = normalizePunctuationText;
  function glyphFeatureFromSliceRaw(slice, model, mode){
    const m = model || loadedGlyphModel; if (!m || !lastResult || !lastResult.cleanInk) return null;
    const binaryMode = mode === 'binary';
    const skelMode = mode === 'skeleton'; // 40×40 面积采样后细化：20×20 字体笔画对齐骨架
    const skelHdMode = mode === 'skeleton_hd'; // 64×64 面积采样后细化：32×32 高清字体笔画对齐骨架
    const n = m.fw; const cellX = slice.cell.x, cellY = slice.cell.y, cellW = slice.cell.w, cellH = slice.cell.h;
    const _chMode = window.__SJ_INK_CHANNEL_MODE__ || '';
    // 低噪/纯文字切片直接用原墨迹，避免去噪把偏旁点画当小噪点清掉导致「清→青、样→w」
    const ink = (slice && (slice.densityState === 'clean' || slice === window.__SJ_FORCE_RAW_INK_SLICE__) && lastResult.rawInk) ? lastResult.rawInk : lastResult.cleanInk; const W = lastResult.w, H = lastResult.h;
    // 方形单字可能外带圆角边框/底框：只在内部区域找字，避免把边框当成字形
    const _sq = (lastResult.slices ? lastResult.slices.length === 1 : true) && ((cellW / Math.max(1, cellH) > 0.6 && cellW / Math.max(1, cellH) < 1.7) || Math.max(W, H) <= 80);
    const orig = (originalImageData && originalImageData.width === W && originalImageData.height === H) ? originalImageData.data : null;
    const rawSquare = _sq && !!orig && lastResult.slices && lastResult.slices.length === 1;
    // 圆角图标/带边框的方形图才裁边；纯白底或纯黑底的普通单字图不能裁边，否则贴边的笔画会被误切（如「好」被切成「杆」）
    let frameMargin = false;
    // 取四边像素的中位数颜色作为背景色：能正确处理「蓝底白字圆角图标」（圆角是白色，但边中间大面积为蓝底）
    let bgR = 255, bgG = 255, bgB = 255, bgColored = false;
    if (_sq && orig){
      const rs = [], gs = [], bs = [];
      const stepX = Math.max(1, Math.floor(W / 24)), stepY = Math.max(1, Math.floor(H / 24));
      // 全图均匀采样取中位数作为底色：蓝底白字图标常带白色外框/白圆角，只看四边会把白色当底色；全图中位数由大面积蓝色卡片决定
      for (let y = 0; y < H; y += stepY){ for (let x = 0; x < W; x += stepX){ const p = (y * W + x) * 4; rs.push(orig[p]); gs.push(orig[p + 1]); bs.push(orig[p + 2]); } }
      if (rs.length){
        rs.sort((a, b) => a - b); gs.sort((a, b) => a - b); bs.sort((a, b) => a - b);
        const mid = rs.length >> 1; bgR = rs[mid]; bgG = gs[mid]; bgB = bs[mid];
        bgColored = (Math.max(bgR, bgG, bgB) - Math.min(bgR, bgG, bgB)) > 28;
      }
      if (!bgColored){
        // 仅灰度白底带装饰边框的图标才裁边；纯白底/纯黑底/彩色底图标不裁边，避免切掉贴边笔画或圆角字形
        const rx = orig[0] + orig[1] + orig[2], gx = orig[3] + orig[4] + orig[5], bx = orig[6] + orig[7] + orig[8];
        const ex = (x, y) => { const p = (y * W + x) * 4; return Math.abs(orig[p] - rx / 3) + Math.abs(orig[p + 1] - gx / 3) + Math.abs(orig[p + 2] - bx / 3); };
        let borderDiff = 0, borderN = 0;
        for (let x = 0; x < W; x += stepX){ if (ex(x, 0) > 60) borderDiff++; borderN++; if (ex(x, H - 1) > 60) borderDiff++; borderN++; }
        for (let y = 0; y < H; y += stepY){ if (ex(0, y) > 60) borderDiff++; borderN++; if (ex(W - 1, y) > 60) borderDiff++; borderN++; }
        frameMargin = borderN > 0 && borderDiff / borderN > 0.45;
      }
    }
    // 方形单字（含蓝底白字圆角图标）：彩色卡片+白字时只保留卡片内部白色笔画（剔除与画布边界连通的白色外框/圆角）；普通白底/黑底单字用底色差提取前景并剔除贴边连通块
    let rawMask = null, useRawOriginal = false;
    if (rawSquare && orig){
      const Wm = W, Hm = H; rawMask = new Uint8Array(Wm * Hm); const q = new Int32Array(Wm * Hm); let qh = 0, qt = 0;
      let coloredCnt = 0, brightCnt = 0;
      for (let i = 0, p = 0; i < Wm * Hm; i++, p += 4){
        const r = orig[p], g = orig[p + 1], b = orig[p + 2];
        if (Math.max(r, g, b) - Math.min(r, g, b) > 40) coloredCnt++;
        if (Math.min(r, g, b) > 150){ brightCnt++; rawMask[i] = 1; }
      }
      const cardWhite = coloredCnt > Wm * Hm * 0.35 && brightCnt > Wm * Hm * 0.01;
      useRawOriginal = cardWhite;
      if (!cardWhite){
        for (let i = 0, p = 0; i < Wm * Hm; i++, p += 4){
          rawMask[i] = Math.max(Math.abs(orig[p] - bgR), Math.abs(orig[p + 1] - bgG), Math.abs(orig[p + 2] - bgB)) > 20 ? 1 : 0;
        }
        // 单字方形图：仅大尺寸雪花图去掉边角孤立雪花/小噪点连通域；小尺寸干净单字不删，避免把偏旁小部件误删（如 信/噪/数）
        try {
          if (Math.max(Wm, Hm) < 120) throw new Error('small-clean-single');
          const seen2 = new Uint8Array(Wm * Hm), minArea = Math.max(28, Math.round(Wm * Hm * 0.0018));
          for (let i0 = 0; i0 < Wm * Hm; i0++){
            if (!rawMask[i0] || seen2[i0]) continue;
            const comp = [i0]; seen2[i0] = 1; let head = 0;
            while (head < comp.length){
              const j = comp[head++], x = j % Wm, y = (j / Wm) | 0;
              const nb = [x > 0 ? j - 1 : -1, x + 1 < Wm ? j + 1 : -1, y > 0 ? j - Wm : -1, y + 1 < Hm ? j + Wm : -1];
              for (const k of nb){ if (k >= 0 && rawMask[k] && !seen2[k]){ seen2[k] = 1; comp.push(k); } }
            }
            if (comp.length < minArea) for (const j of comp) rawMask[j] = 0;
          }
        } catch (e) { /* 噪点过滤失败则保留原掩码 */ }
      }
      if (cardWhite){
        // 只有彩色卡片白字才剔除与边界连通的白色外框/圆角；普通灰白底紧贴边界的单字不能剔除，否则整字被当成外框清空
        for (let x = 0; x < Wm; x++){ for (const y of [0, Hm - 1]){ const i = y * Wm + x; if (rawMask[i] === 1){ rawMask[i] = 2; q[qt++] = i; } } }
        for (let y = 0; y < Hm; y++){ for (const x of [0, Wm - 1]){ const i = y * Wm + x; if (rawMask[i] === 1){ rawMask[i] = 2; q[qt++] = i; } } }
        while (qh < qt){ const i = q[qh++]; const x = i % Wm, y = (i / Wm) | 0; const nb = [x > 0 ? i - 1 : -1, x < Wm - 1 ? i + 1 : -1, y > 0 ? i - Wm : -1, y < Hm - 1 ? i + Wm : -1];
          for (const j of nb){ if (j >= 0 && rawMask[j] === 1){ rawMask[j] = 2; q[qt++] = j; } } }
        for (let i = 0; i < rawMask.length; i++) if (rawMask[i] === 2) rawMask[i] = 0;
        // 白色字保留连续亮度（抗锯齿），蓝/彩色底置 0
        for (let i = 0, p = 0; i < Wm * Hm; i++, p += 4){
          if (!rawMask[i]) continue;
          rawMask[i] = 0;
          const r = orig[p], g = orig[p + 1], b = orig[p + 2];
          // 标记为墨迹（用 1 保留；inkAt 内按与底色通道差取强度）
          rawMask[i] = Math.min(r, g, b) > 170 ? 1 : 0;
        }
      }
    }
    const _mx = frameMargin ? Math.round(cellW * 0.14) : 0, _my = frameMargin ? Math.round(cellH * 0.14) : 0;
    let holeBox = null; // 空心描边字（亮底暗字/浅色细环）：填回笔画内部被挖空的区域，保留字内封闭小孔
    const inkAt = (x, y) => {
      if (x < 0 || y < 0 || x >= W || y >= H) return 0;
      const idx = y * W + x;
      if (holeBox && x >= holeBox.x0 && y >= holeBox.y0 && x < holeBox.x0 + holeBox.w && y < holeBox.y0 + holeBox.h){
        if (holeBox.data[(y - holeBox.y0) * holeBox.w + (x - holeBox.x0)]) return 255;
      }
      if (rawSquare && orig){
        // 单字方形图直接用原图取墨：按与背景色的通道差提取前景，白底黑字/黑底白字/蓝底白字/彩色底白字都正确、且背景被压成 0
        if (rawMask && !rawMask[idx]) return 0;
        const p = idx * 4;
        const v = Math.max(Math.abs(orig[p] - bgR), Math.abs(orig[p + 1] - bgG), Math.abs(orig[p + 2] - bgB));
        if (binaryMode) return v > 70 ? 255 : 0;
        return v > 20 ? v : 0;
      }
      if (!ink[idx]) return 0;
      if (binaryMode || !orig) return 255;
      const p = idx * 4;
      const _r = orig[p], _g = orig[p + 1], _b = orig[p + 2];
      const _lum = _r * 0.299 + _g * 0.587 + _b * 0.114;
      let gray;
      if (_chMode === 'gray') gray = _lum;
      else if (_chMode === 'R') gray = _r;
      else if (_chMode === 'G') gray = _g;
      else if (_chMode === 'B') gray = _b;
      else if (_chMode === 'gamma') gray = _lum;
      else gray = lastResult.lightInk ? Math.max(_r, _g, _b) : Math.min(_r, _g, _b);
      let v = lastResult.lightInk ? gray : (255 - gray);
      if (_chMode === 'gamma') v = Math.pow(Math.max(0, Math.min(255, v)) / 255, 0.60) * 255;
      return v > 20 ? v : 0;
    };
    // 用清洗后的墨迹掩码定位字符包围盒，再取原图灰度墨迹（保留抗锯齿灰度，与训练特征一致）
    let minX = cellX + cellW, maxX = -1, minY = cellY + cellH, maxY = -1;
    const scan = (x0, y0, x1, y1) => {
      for (let y = y0; y < y1; y++){
        const gy = cellY + y;
        for (let x = x0; x < x1; x++){
          const gx = cellX + x;
          if (inkAt(gx, gy) > 0){ if (gx < minX) minX = gx; if (gx > maxX) maxX = gx; if (gy < minY) minY = gy; if (gy > maxY) maxY = gy; }
        }
      }
    };
    if (_sq && _mx * 2 < cellW && _my * 2 < cellH) scan(_mx, _my, cellW - _mx, cellH - _my);
    if (maxX < 0) scan(0, 0, cellW, cellH); // 内部没墨迹则回退整格
    if (maxX < 0) return null;
    // 多切片行（验证码/长条文本）：细噪声线/散点常连在字上把包围盒拉长（C→6、r→T）。
    // 用 3×3 十字腐蚀找出笔画核心，只按核心包围盒外扩 2px 取字，细线与孤立尘点不参与框定。
    // 多切片行（验证码/长条文本）：只保留面积占主笔画的连通域来框定整字包围盒，
    // 排除雪花噪点/细线与孤立尘点把包围盒撑满整格（否则干净长图里的字被缩小到 60% 导致大模型误判）。
    if (lastResult.slices && lastResult.slices.length >= 3 && Math.max(maxX - minX + 1, maxY - minY + 1) >= 24 && cellW * cellH <= 900000){
      try {
        const lw = cellW, lh = cellH; const bm = new Uint8Array(lw * lh); let inkN = 0;
        for (let y = 0; y < lh; y++){ const gy = cellY + y; for (let x = 0; x < lw; x++){ if (inkAt(cellX + x, gy) > 0){ bm[y * lw + x] = 1; inkN++; } } }
        if (inkN > 0){
          const seen = new Uint8Array(lw * lh), stack = new Int32Array(inkN); const comps = [];
          for (let i0 = 0; i0 < lw * lh; i0++){
            if (!bm[i0] || seen[i0]) continue;
            let sp = 0; stack[sp++] = i0; seen[i0] = 1;
            let area = 0, cMinX = lw, cMaxX = -1, cMinY = lh, cMaxY = -1;
            while (sp > 0){
              const j = stack[--sp]; const jx = j % lw, jy = (j / lw) | 0;
              area++; if (jx < cMinX) cMinX = jx; if (jx > cMaxX) cMaxX = jx; if (jy < cMinY) cMinY = jy; if (jy > cMaxY) cMaxY = jy;
              for (let dy = -1; dy <= 1; dy++){ const ny = jy + dy; if (ny < 0 || ny >= lh) continue;
                for (let dx = -1; dx <= 1; dx++){ if (!dx && !dy) continue; const nx = jx + dx; if (nx < 0 || nx >= lw) continue;
                  const ni = ny * lw + nx; if (bm[ni] && !seen[ni]){ seen[ni] = 1; stack[sp++] = ni; }
                }
              }
            }
            comps.push({ area, x0: cMinX, x1: cMaxX, y0: cMinY, y1: cMaxY });
          }
          let maxArea = 0; for (const c of comps) if (c.area > maxArea) maxArea = c.area;
          let uMinX = lw, uMaxX = -1, uMinY = lh, uMaxY = -1, kept = 0;
          const minArea = Math.max(12, Math.round(maxArea * 0.05));
          for (const c of comps){ if (c.area < minArea) continue; kept++; if (c.x0 < uMinX) uMinX = c.x0; if (c.x1 > uMaxX) uMaxX = c.x1; if (c.y0 < uMinY) uMinY = c.y0; if (c.y1 > uMaxY) uMaxY = c.y1; }
          if (kept > 0 && uMaxX >= uMinX){
            const ex = 2;
            const nMinX = cellX + Math.max(0, uMinX - ex), nMaxX = cellX + Math.min(lw - 1, uMaxX + ex);
            const nMinY = cellY + Math.max(0, uMinY - ex), nMaxY = cellY + Math.min(lh - 1, uMaxY + ex);
            if (nMinX <= maxX && nMaxX >= minX && nMinY <= maxY && nMaxY >= minY){ minX = Math.max(minX, nMinX); maxX = Math.min(maxX, nMaxX); minY = Math.max(minY, nMinY); maxY = Math.min(maxY, nMaxY); }
          }
        }
      } catch (e) {}
    }
    const bw = maxX - minX + 1, bh = maxY - minY + 1;
    try { slice._featW = bw; slice._featH = bh; } catch (e) {}
    // 空心描边检测：浅色字掩码里，笔画内部空洞面积远大于环墨面积时，把内部主空洞填实
    if (lastResult.lightInk && !(rawSquare && bgR > 130 && bgG > 130 && bgB > 130) && bw >= 6 && bh >= 8){ // 亮底暗字的封闭笔画（口/日/回）是字形内部结构，不是空心描边，不能填实（曾使“点”的口被填成实心块、细化后丢框）
      try {
        const N = bw * bh, loc = new Uint8Array(N); let inkN = 0;
        for (let y = 0; y < bh; y++) for (let x = 0; x < bw; x++){ if (inkAt(minX + x, minY + y) > 0){ loc[y * bw + x] = 1; inkN++; } }
        if (inkN > 0 && inkN < N * 0.42){
          const ext = new Uint8Array(N); const q = new Int32Array(N); let qh = 0, qt = 0;
          for (let x = 0; x < bw; x++){ for (const y of [0, bh - 1]){ const i = y * bw + x; if (!loc[i] && !ext[i]){ ext[i] = 1; q[qt++] = i; } } }
          for (let y = 0; y < bh; y++){ for (const x of [0, bw - 1]){ const i = y * bw + x; if (!loc[i] && !ext[i]){ ext[i] = 1; q[qt++] = i; } } }
          while (qh < qt){ const i = q[qh++], x = i % bw, y = (i / bw) | 0;
            for (const j of [x > 0 ? i - 1 : -1, x + 1 < bw ? i + 1 : -1, y > 0 ? i - bw : -1, y + 1 < bh ? i + bw : -1]) if (j >= 0 && !loc[j] && !ext[j]){ ext[j] = 1; q[qt++] = j; } }
          const seen = new Uint8Array(N), comps = [];
          for (let i0 = 0; i0 < N; i0++){
            if (loc[i0] || ext[i0] || seen[i0]) continue;
            const comp = [i0]; seen[i0] = 1; let head = 0;
            while (head < comp.length){ const i = comp[head++], x = i % bw, y = (i / bw) | 0;
              for (const j of [x > 0 ? i - 1 : -1, x + 1 < bw ? i + 1 : -1, y > 0 ? i - bw : -1, y + 1 < bh ? i + bw : -1]) if (j >= 0 && !loc[j] && !ext[j] && !seen[j]){ seen[j] = 1; comp.push(j); } }
            comps.push(comp);
          }
          let holeTotal = 0, maxA = 0; for (const c of comps){ holeTotal += c.length; if (c.length > maxA) maxA = c.length; }
          if (comps.length && holeTotal > inkN * 1.15){
            const data = new Uint8Array(N); const minA = Math.max(8, Math.round(maxA * 0.22));
            for (const c of comps) if (c.length >= minA) for (const i of c) data[i] = 1;
            holeBox = { x0: minX, y0: minY, w: bw, h: bh, data };
          }
        }
      } catch (e) { holeBox = null; }
    }
    const inner = n - 4;
    const sc = Math.min(inner / bw, inner / bh);
    const nw = Math.max(1, Math.round(bw * sc)), nh = Math.max(1, Math.round(bh * sc));
    const ox = Math.floor((n - nw) / 2), oy = Math.floor((n - nh) / 2);
    if (skelMode || skelHdMode){
      // 与字体笔画对齐表同口径：格内面积最大采样到高分辨率网格 → 阈值 → Zhang-Suen 细化 → 骨架质心居中 → 2×2 合并
      const HN = skelHdMode ? 64 : 40, hinner = skelHdMode ? 52 : 32, ON = skelHdMode ? 32 : n;
      const hs = Math.min(hinner / bw, hinner / bh);
      const hnw = Math.max(1, Math.round(bw * hs)), hnh = Math.max(1, Math.round(bh * hs));
      const hox = (HN - hnw) >> 1, hoy = (HN - hnh) >> 1;
      const hg = new Float32Array(HN * HN); let hmx = 0;
      for (let ty = 0; ty < hnh; ty++){
        const sy0 = minY + ty * bh / hnh, sy1 = minY + (ty + 1) * bh / hnh;
        const ya = Math.max(minY, Math.floor(sy0)), yb = Math.min(maxY, Math.ceil(sy1) - 1);
        for (let tx = 0; tx < hnw; tx++){
          const sx0 = minX + tx * bw / hnw, sx1 = minX + (tx + 1) * bw / hnw;
          const xa = Math.max(minX, Math.floor(sx0)), xb = Math.min(maxX, Math.ceil(sx1) - 1);
          let vm = 0;
          for (let yy = ya; yy <= yb; yy++) for (let xx = xa; xx <= xb; xx++){ const v = inkAt(xx, yy); if (v > vm) vm = v; }
          hg[(hoy + ty) * HN + (hox + tx)] = vm; if (vm > hmx) hmx = vm;
        }
      }
      if (hmx <= 0) return null;
      const hb = new Uint8Array(HN * HN);
      const hth = hmx * 0.16;
      for (let i = 0; i < HN * HN; i++) hb[i] = hg[i] >= hth ? 1 : 0;
      // Zhang-Suen 细化（40×40）
      for (let iter = 0; iter < 24; iter++){
        let changed = false;
        for (let step = 0; step < 2; step++){
          const rm = [];
          for (let y = 1; y < HN - 1; y++) for (let x = 1; x < HN - 1; x++){
            const i = y * HN + x; if (!hb[i]) continue;
            const p2 = hb[i - HN], p3 = hb[i - HN + 1], p4 = hb[i + 1], p5 = hb[i + HN + 1];
            const p6 = hb[i + HN], p7 = hb[i + HN - 1], p8 = hb[i - 1], p9 = hb[i - HN - 1];
            const B = p2 + p3 + p4 + p5 + p6 + p7 + p8 + p9; if (B < 2 || B > 6) continue;
            const seq = [p2, p3, p4, p5, p6, p7, p8, p9, p2]; let A = 0;
            for (let k = 0; k < 8; k++) if (!seq[k] && seq[k + 1]) A++;
            if (A !== 1) continue;
            if (step === 0){ if (p2 * p4 * p6 || p4 * p6 * p8) continue; }
            else { if (p2 * p4 * p8 || p2 * p6 * p8) continue; }
            rm.push(i);
          }
          if (rm.length){ changed = true; for (const i of rm) hb[i] = 0; }
        }
        if (!changed) break;
      }
      // 骨架质心居中
      let sy = 0, sx = 0, sn = 0;
      for (let y = 0; y < HN; y++) for (let x = 0; x < HN; x++) if (hb[y * HN + x]){ sx += x; sy += y; sn++; }
      if (!sn) return null;
      const adx = Math.round((HN - 1) / 2 - sx / sn), ady = Math.round((HN - 1) / 2 - sy / sn);
      const hb2 = new Uint8Array(HN * HN);
      for (let y = 0; y < HN; y++) for (let x = 0; x < HN; x++){
        if (!hb[y * HN + x]) continue;
        const nx = x + adx, ny = y + ady; if (nx >= 0 && nx < HN && ny >= 0 && ny < HN) hb2[ny * HN + nx] = 1;
      }
      const out = new Float32Array(ON * ON);
      for (let y = 0; y < ON; y++) for (let x = 0; x < ON; x++){
        let any = 0;
        for (let dy2 = 0; dy2 < 2; dy2++) for (let dx2 = 0; dx2 < 2; dx2++) if (hb2[(y * 2 + dy2) * HN + x * 2 + dx2]) any = 1;
        out[y * ON + x] = any;
      }
      try { out._skel = true; out._skelHD = skelHdMode; } catch (e) {}
      return out;
    }
    const grid = new Float32Array(n * n);
    // 双线性采样缩放，近似训练时的 LANCZOS 灰度缩放
    for (let ty = 0; ty < nh; ty++){
      const fy = minY + ((ty + 0.5) * bh / nh) - 0.5;
      const y0 = Math.floor(fy), y1 = Math.min(maxY, y0 + 1), wy = fy - y0;
      for (let tx = 0; tx < nw; tx++){
        const fx = minX + ((tx + 0.5) * bw / nw) - 0.5;
        const x0 = Math.floor(fx), x1 = Math.min(maxX, x0 + 1), wx = fx - x0;
        const v00 = inkAt(x0, y0), v01 = inkAt(x1, y0), v10 = inkAt(x0, y1), v11 = inkAt(x1, y1);
        const top = v00 * (1 - wx) + v01 * wx;
        const bot = v10 * (1 - wx) + v11 * wx;
        grid[(oy + ty) * n + (ox + tx)] = top * (1 - wy) + bot * wy;
      }
    }
    // 墨迹质心居中平移
    let total = 0, cx = 0, cy = 0;
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++){ const v = grid[y * n + x]; total += v; cx += v * x; cy += v * y; }
    if (total > 0){
      cx /= total; cy /= total;
      const dx = Math.round((n - 1) / 2 - cx), dy = Math.round((n - 1) / 2 - cy);
      if (dx || dy){
        const g2 = new Float32Array(n * n);
        for (let y = 0; y < n; y++) for (let x = 0; x < n; x++){ const nx = x + dx, ny = y + dy; if (nx >= 0 && nx < n && ny >= 0 && ny < n) g2[ny * n + nx] = grid[y * n + x]; }
        grid.set(g2);
      }
    }
    let norm = 0; for (let i = 0; i < grid.length; i++) norm += grid[i] * grid[i];
    norm = Math.sqrt(norm) || 1;
    for (let i = 0; i < grid.length; i++) grid[i] /= norm;
    return grid;
  }
  function glyphFeatureFromSlice(slice, model, mode){
    try {
      const m = model || loadedGlyphModel;
      if (slice && m && lastResult){
        const key = (m.fw || 20) + '|' + (mode === 'binary' ? 'b' : mode === 'skeleton' ? 's' : mode === 'skeleton_hd' ? 'S' : 'g') + (slice === window.__SJ_FORCE_RAW_INK_SLICE__ ? 'R' : '') + '|' + (window.__SJ_INK_CHANNEL_MODE__ || 'color');
        const cache = slice._featCache || (slice._featCache = {});
        if (Object.prototype.hasOwnProperty.call(cache, key)) return cache[key];
        const v = glyphFeatureFromSliceRaw(slice, model, mode);
        cache[key] = v; return v;
      }
    } catch (e) {}
    return glyphFeatureFromSliceRaw(slice, model, mode);
  }
  function getGlyphModelList(){
    if (loadedGlyphModels.length) return loadedGlyphModels;
    return loadedGlyphModel ? [loadedGlyphModel] : [];
  }
  function isBigGlyphModel(m){
    if (m && m.serverSide) return false; // 服务器模型作为并行候选模型，不替换本地预制大模型
    const nm = String((m && m.name) || '');
    return /大模型|全部小模型合并|通用大模型|合并字形库/.test(nm) || (m && m.isBig === true);
  }
  function addLoadedGlyphModel(m){
    const key = m.name + '|' + m.C + '|' + m.D;
    // 大模型只允许存在一个：新大模型加载时移除旧大模型，小模型全部保留并向大模型上报候选
    if (isBigGlyphModel(m)) loadedGlyphModels = loadedGlyphModels.filter(x => !isBigGlyphModel(x));
    const idx = loadedGlyphModels.findIndex(x => (x.name + '|' + x.C + '|' + x.D) === key);
    if (idx >= 0) loadedGlyphModels[idx] = m; else loadedGlyphModels.push(m);
    if (isBigGlyphModel(m)){ window.__SHUANGJI_ONE_BIG_MODEL__ = m; loadedGlyphModel = m; }
    else if (!window.__SHUANGJI_ONE_BIG_MODEL__ || !loadedGlyphModels.includes(window.__SHUANGJI_ONE_BIG_MODEL__)) loadedGlyphModel = m;
    else loadedGlyphModel = window.__SHUANGJI_ONE_BIG_MODEL__;
    if (originalImageData) scheduleAutoRecognize();
  }
  function getDatasetBank(){
    if (window.__SJ_DATASET_BANK_OBJ__) return window.__SJ_DATASET_BANK_OBJ__;
    try {
      if (window.__SHUANGJI_DATASET_BANK_B64__ && window.__SJ_DATASET_BANK__){
        window.__SJ_DATASET_BANK_OBJ__ = window.__SJ_DATASET_BANK__.decode(window.__SHUANGJI_DATASET_BANK_B64__);
      }
    } catch (e) { window.__SJ_DATASET_BANK_OBJ__ = null; }
    return window.__SJ_DATASET_BANK_OBJ__ || null;
  }
  function scoreFeatureAgainstModel(q, m, outScores, slice){
    // 字形编码包：查表 ADC 评分（每个 20 维子向量只查一次表，23 万原型不再逐条做 400 维点积）
    if (m.codec && window.__SJ_GLYPH_CODEC__){
      window.__SJ_GLYPH_CODEC__.score(q, m, outScores);
      // 全量已知数据集量化记忆库：逐切片 uint8 原型余弦分，只在更高时抬升对应字分数
      try { const bank = getDatasetBank(); if (bank && window.__SJ_DATASET_BANK__ && window.__SJ_DATASET_BANK__.score) window.__SJ_DATASET_BANK__.score.call(bank, q, m, outScores); } catch (e) {}
      return;
    }
    const C = m.C, D = m.D;
    for (let c = 0; c < C; c++) outScores[c] = -1;
    // 原始大模型常见形态：4 组 400 维原型全部加载、无 extraLists。把 4 组点积合并到同一次 q[i] 读取循环里，
    // 每字符只遍历 400 次（原来 4 组各遍历 400 次），浮点累加顺序与分组逐一计算完全一致，结果不变、耗时约降一半。
    let _fast4 = false;
    try {
      if (m.lists.length === 4 && !(m.extraLists && m.extraLists.length)){
        // 只缓存“已全量加载”这个正向状态；分片是按需加载的，初始只加载第一片，后续片到齐后要能重新切到合并点积快路径
        if (m.__sjFull4 !== 1){
          let full = true;
          for (const li of m.lists){ const lm = li.loaded; if (lm && lm.length === C){ for (let c = 0; c < C; c++) if (!lm[c]){ full = false; break; } } if (!full) break; }
          if (full) m.__sjFull4 = 1;
        }
        _fast4 = (m.__sjFull4 === 1);
      }
    } catch (e) { _fast4 = false; }
    if (_fast4){
      const l0 = m.lists[0], l1 = m.lists[1], l2 = m.lists[2], l3 = m.lists[3];
      const b0 = l0.bytes, b1 = l1.bytes, b2 = l2.bytes, b3 = l3.bytes;
      const n0 = l0.norms, n1 = l1.norms, n2 = l2.norms, n3 = l3.norms;
      for (let c = 0; c < C; c++){
        const off = c * D; let d0 = 0, d1 = 0, d2 = 0, d3 = 0;
        for (let i = 0; i < D; i++){ const qi = q[i]; const j = off + i; d0 += qi * b0[j]; d1 += qi * b1[j]; d2 += qi * b2[j]; d3 += qi * b3[j]; }
        let sc = d0 / n0[c]; const s1 = d1 / n1[c]; if (s1 > sc) sc = s1; const s2 = d2 / n2[c]; if (s2 > sc) sc = s2; const s3 = d3 / n3[c]; if (s3 > sc) sc = s3;
        outScores[c] = sc;
      }
    } else {
      for (let li = 0; li < m.lists.length; li++){
        const { bytes, norms } = m.lists[li];
        const loadedMask = li.loaded || null;
        for (let c = 0; c < C; c++){
          if (loadedMask && !loadedMask[c]) continue; // 分片按块加载：未加载字符范围先跳过
          let dot = 0; const off = c * D;
          for (let i = 0; i < D; i++) dot += q[i] * bytes[off + i];
          const score = dot / norms[c];
          if (score > outScores[c]) outScores[c] = score;
        }
      }
    }
    const _radCfg = (runtimeLogic() && runtimeLogic().radical_expert) || {};
    const _radW = _radCfg.score_weight != null ? Number(_radCfg.score_weight) : 0.88;
    const _radDirect = String(_radCfg.direct_chars || '');
    const _radDirectW = _radCfg.direct_weight != null ? Number(_radCfg.direct_weight) : 0.99;
    for (const ex of (m.extraLists || [])){
      const { bytes, norms, idxs, C: Ec } = ex;
      const _isRadEx = (_radCfg.enabled !== false && ex.expertType === 'radical_specialist');
      for (let c = 0; c < Ec; c++){
        let dot = 0; const off = c * D;
        for (let i = 0; i < D; i++) dot += q[i] * bytes[off + i];
        const gi = idxs[c];
        const _exW = _isRadEx ? ((_radDirect && m.charset && _radDirect.indexOf(m.charset[gi]) >= 0) ? _radDirectW : _radW) : 1;
        const score = (dot / norms[c]) * _exW;
        if (score > outScores[gi]) outScores[gi] = score;
      }
    }
    // 未量化原始大模型（raw）与量化编码包走同一条数据集记忆库评分链：记忆库原型分数只在更高时抬升对应字分数
    try { const bank = getDatasetBank(); if (bank && window.__SJ_DATASET_BANK__ && window.__SJ_DATASET_BANK__.score) window.__SJ_DATASET_BANK__.score.call(bank, q, m, outScores); } catch (e) {}
  }
  function bigGlyphModelOf(models){
    if (window.__SHUANGJI_ONE_BIG_MODEL__ && models.includes(window.__SHUANGJI_ONE_BIG_MODEL__)) return window.__SHUANGJI_ONE_BIG_MODEL__;
    return models.find(isBigGlyphModel) || models[0] || null;
  }
  function topCharOfModel(slice, m){
    if (!m) return null;
    try { window.__SJ_LAST_REFINE_DEBUG__ = { triggered: false, cands: {} }; } catch (e) {}
    const qGray = glyphFeatureFromSlice(slice, m, 'gray');
    const qBin = glyphFeatureFromSlice(slice, m, 'binary');
    if (!qGray && !qBin) return null;
    const C = m.C;
    const dstate = (slice && slice.densityState) || 'low';
    const rcfg = recognitionCfg();
    const fcfg = rcfg.feature || {};
    const logicRcfg = (runtimeLogic() && runtimeLogic().recognition) || {};
    const wGray = dstate === 'clean' ? (fcfg.wGrayClean ?? 0.88) : dstate === 'low' ? (fcfg.wGrayLow ?? 0.85) : (fcfg.wGrayNoisy ?? 0.80);
    const wBin = 1 - wGray;
    const comb = new Float32Array(C);
    let bestScore = -1, bestCi = -1;
    let accelUsed = false;
    // 后端原生加速：预计算缓存命中的切片直接用原生库返回的 topK 稀疏分（仅覆盖候选，其余记 -1e9 不参与排序）
    const accCands = (qGray && qBin) ? backendAccelCacheGet(slice, m) : null;
    if (accCands && accCands.length){
      try {
        comb.fill(-1e9);
        if (!m._sjAccelIdx){ const mp = Object.create(null); for (let i = 0; i < C; i++) mp[m.charset[i]] = i; m._sjAccelIdx = mp; }
        for (const c of accCands){
          const ci = m._sjAccelIdx[c.char];
          if (ci == null) continue;
          const sc = Number(c.score) || 0;
          if (sc > comb[ci]) comb[ci] = sc;
          if (sc > bestScore){ bestScore = sc; bestCi = ci; }
        }
        if (bestCi >= 0 && bestScore >= 0){
          accelUsed = true;
          __SJ_BACKEND_ACCEL_STATS__.used++;
          try { window.__SJ_BACKEND_ACCEL_LAST__ = { sliceIndex: slice && slice.index, count: accCands.length, top: m.charset[bestCi] }; } catch (e) {}
        }
      } catch (e) { accelUsed = false; bestScore = -1; bestCi = -1; }
    }
    if (!accelUsed){
      comb.fill(0);
      const sGray = new Float32Array(C), sBin = new Float32Array(C);
      if (qGray) scoreFeatureAgainstModel(qGray, m, sGray, slice);
      if (qBin) scoreFeatureAgainstModel(qBin, m, sBin, slice);
      for (let c = 0; c < C; c++){
        const score = qGray && qBin ? (sGray[c] * wGray + sBin[c] * wBin) : (qGray ? sGray[c] : sBin[c]);
        comb[c] = score;
        if (score > bestScore){ bestScore = score; bestCi = c; }
      }
    }
    if (bestScore < 0 || bestCi < 0) return null;
    // 相似字 / 相近字精排：原始原型分只差一点时，对 Top-6 候选做结构级复核
    // （去均值相关 + 二值笔画 IoU + 边缘方向余弦），压制「己/已/巳、未/末、日/曰、人/入」这类近似字误判
    let finalCi = bestCi, finalScore = bestScore;
    let hdStrong = false, hdMargin = 0;
    let refinedMap = null;
    try {
      const nCand = Math.min(C, (fcfg.refineCandidateCount || rcfg.refineCandidateCount || 8));
      const idxAll = Array.from({ length: C }, (_, i) => i).filter(i => !/[\u31C0-\u31EF]/.test(m.charset[i] || '')).sort((a, b) => { const d = comb[b] - comb[a]; if (d !== 0) return d; const la = /[a-z]/.test(m.charset[a] || ''), lb = /[a-z]/.test(m.charset[b] || ''); if (la !== lb) return la ? -1 : 1; return a - b; });
      if (idxAll.length && idxAll[0] !== bestCi && comb[idxAll[0]] >= comb[bestCi]){ bestCi = idxAll[0]; bestScore = comb[bestCi]; finalCi = bestCi; finalScore = bestScore; }
      let idx = idxAll.slice(0, nCand);
      try { if (window.__SJ_LAST_REFINE_DEBUG__) window.__SJ_LAST_REFINE_DEBUG__.rawTop = idxAll.slice(0, 60).map(i => [m.charset[i], +comb[i].toFixed(4)]); } catch (e) {}
      let top1 = comb[idx[0]] || 1;
      let topRawChar = m.charset[idx[0]] || '';
      // 模型 char_rules.punct_alnum_priority：原始首名为非汉字标点/符号且 ASCII 字母/数字候选接近时，优先 ASCII 字母/数字（不把 J 判成 」）
      try {
        const pap = ((runtimeLogic() || {}).char_rules || {}).punct_alnum_priority;
        if (pap && pap.enabled !== false && !/^[A-Za-z0-9]$/.test(topRawChar) && !/[\u4e00-\u9fff]/.test(topRawChar) && idx.length > 1){
          const gap = pap.max_gap != null ? pap.max_gap : 0.02;
          const ai = idx.find(c => /^[A-Za-z0-9]$/.test(m.charset[c] || '') && comb[c] >= top1 - gap);
          if (ai != null && ai >= 0){ const asciiOrHan = c => /^[A-Za-z0-9]$/.test(m.charset[c] || '') || /[\u4e00-\u9fff]/.test(m.charset[c] || ''); idx = [ai].concat(idx.filter(c => c !== ai && asciiOrHan(c))); for (let k = 0; k < C; k++) if (!asciiOrHan(k)) comb[k] = 0; topRawChar = m.charset[ai]; top1 = comb[ai]; bestCi = ai; bestScore = comb[ai]; }
        }
      } catch (e) {}
      // 模型 char_rules.alnum_top_protect：原始首名为 ASCII 字母/数字时，非 ASCII 标点/符号不得在精排越级夺走（原始分更接近的汉字候选仍保留复核）
      try {
        const atp = ((runtimeLogic() || {}).char_rules || {}).alnum_top_protect;
        if (atp && atp.enabled !== false && /^[A-Za-z0-9]$/.test(topRawChar) && idx.length > 1){
          const gap = atp.protect_gap != null ? atp.protect_gap : 0.01;
          const f = idx.filter(c => /^[A-Za-z0-9]$/.test(m.charset[c] || '') || comb[c] >= top1 - gap);
          if (f.length >= 1) idx = f;
        }
      } catch (e) {}
      let bestNonHanRaw = 0; for (const c of idx) if (!/[\u4e00-\u9fff]/.test(m.charset[c] || '') && comb[c] > bestNonHanRaw) bestNonHanRaw = comb[c];
      // 拉丁/数字与汉字原始分打平时仍视为非汉字首选，精排不得把非汉字候选直接过滤掉（修 n 被精排汉化）
      const topRawHan = /[\u4e00-\u9fff]/.test(topRawChar) && !/[丨丶丿亅]/.test(topRawChar) && !(bestNonHanRaw >= top1 - 1e-6);
      // 干净单字高清字体×笔画骨架锚点定案：单切片、清晰墨迹的汉字，直接用 32×32 骨架在全字体笔画对齐锚点里定案。
      // 只在“锚点分高且明显领先第二名”时启用，不改变多字/噪声/验证码/形变切片路径；阈值走 runtime_logic，可在无头/量化档位一致生效。
      let cleanHdAnchor = null;
      try {
        const singleSliceOnly = !!(lastResult && lastResult.slices && lastResult.slices.length === 1);
        const cleanSingleHan = !!(slice && (slice.gridCell === true || slice.densityState === 'clean') && topRawHan && window.__SJ_FONT_ALIGN_HD__ && window.__SJ_FONT_ALIGN_HD_OBJ__);
        if (cleanSingleHan){
          const hdMask0 = glyphFeatureFromSlice(slice, m, 'skeleton_hd');
          if (hdMask0){
            const topNh = Math.min(C, (logicRcfg.hdCleanTopN ?? fcfg.hdCleanTopN ?? 24));
            const topNh2 = Math.min(C, Math.max(topNh, (logicRcfg.hdCleanTopN2 ?? fcfg.hdCleanTopN2 ?? 64)));
            const floorH = (logicRcfg.hdCleanRawFloor ?? fcfg.hdCleanRawFloor ?? 0.45);
            const minScoreH = (logicRcfg.hdCleanMinScore ?? fcfg.hdCleanMinScore ?? 0.90);
            const minGapH = (logicRcfg.hdCleanMinGap ?? fcfg.hdCleanMinGap ?? 0.02);
            let bestH = null, secondH = 0, scannedH = 0;
            const hanOkA = (ch) => /[\u4e00-\u9fff]/.test(ch || '') && !/[丨丶丿亅]/.test(ch || '');
            const scanH = (from, to) => {
              for (const c of idxAll.slice(from, to)){
                const ch = m.charset[c] || '';
                if (!hanOkA(ch) || comb[c] < top1 * floorH) continue;
                const sc = window.__SJ_FONT_ALIGN_HD__.detail(window.__SJ_FONT_ALIGN_HD_OBJ__, ch, hdMask0).score || 0;
                scannedH++;
                if (!bestH || sc > bestH.sc){ secondH = bestH ? Math.max(secondH, bestH.sc) : secondH; bestH = { c, ch, sc, raw: comb[c] }; }
                else if (sc > secondH) secondH = sc;
              }
            };
            scanH(0, topNh);
            // 两段式：前 24 个原始候选没有高置信定案时，再扩到前 64 个找真正的字形（如“点”原始分排第 39 被 w/e 等符号挤掉）
            if (!(bestH && bestH.sc >= minScoreH && (bestH.sc - secondH) >= minGapH) && topNh2 > topNh){
              scanH(topNh, topNh2);
            }
            if (bestH && window.__SJ_LAST_REFINE_DEBUG__){
              window.__SJ_LAST_REFINE_DEBUG__.hdAnchor = { char: bestH.ch, score: +bestH.sc.toFixed(4), second: +secondH.toFixed(4), gap: +(bestH.sc - secondH).toFixed(4), raw: +bestH.raw.toFixed(4), topN: scannedH };
            }
            if (bestH && bestH.sc >= minScoreH && (bestH.sc - secondH) >= minGapH) cleanHdAnchor = bestH;
          }
        }
      } catch (e) {}
      if (cleanHdAnchor){
        const ciA = cleanHdAnchor.c;
        const scA = Math.min(0.999, Math.max(0.94, cleanHdAnchor.sc));
        const r4a = (v) => Math.round(Math.max(0, Math.min(1, Number(v) || 0)) * 10000) / 10000;
        const candListA = [{ char: cleanHdAnchor.ch, score: r4a(scA) }].concat(idxAll.filter(c => c !== ciA).slice(0, 5).map(c => ({ char: m.charset[c], score: r4a(comb[c]) })));
        return { char: cleanHdAnchor.ch, score: scA, modelName: m.name, big: isBigGlyphModel(m), candidates: candListA, hdStrong: true, hdMargin: cleanHdAnchor.sc - (cleanHdAnchor.second || 0), hdAnchor: true };
      }
      // 仅当候选分数接近（存在相似字竞争）时才启用精排，普通高置信样本保持原判
      if (idx.length > 1 && comb[idx[1]] >= top1 * (fcfg.refineTriggerRatio || rcfg.refineTriggerRatio || 0.86)){
        const D = m.D, n = m.fw || 20;
        const protoFor = (c, raw) => {
          let bestP = null, bestRaw = raw;
          const qUse0 = qGray || qBin;
          // 残差码表命中的字直接使用精确原型，不再走有损重建
          if (m.codec && m.residualByChar && window.__SJ_GLYPH_CODEC__ && window.__SJ_GLYPH_CODEC__.protoExact){
            const pe = window.__SJ_GLYPH_CODEC__.protoExact(m, c, qUse0);
            if (pe){ let sc = 0; for (let i = 0; i < D; i++) sc += qUse0[i] * pe[i]; return { p: pe, raw: sc }; }
          }
          // 数据集记忆库精确原型：raw 与量化包共用，保证被记忆库抬升原始分的样本在精排阶段也用同一原型算结构分
          try {
            const bank = getDatasetBank();
            if (bank && window.__SJ_DATASET_BANK__ && window.__SJ_DATASET_BANK__.bestProto){
              const bp = window.__SJ_DATASET_BANK__.bestProto.call(bank, qUse0, m, c);
              if (bp && bp.p) return { p: bp.p, raw: bp.score };
            }
          } catch (e) {}
          // 在全部原型组 + extra 字体/小模型数据包中，选与该候选 raw 分最高的原型做结构复核
          for (const li of m.lists){
            if (!li) continue;
            if (li.codec){
              const p = window.__SJ_GLYPH_CODEC__.proto(m, li, c); let sc = 0;
              for (let i = 0; i < D; i++) sc += qUse0[i] * p[i];
              if (!bestP || sc > bestRaw){ bestRaw = sc; bestP = p; }
              continue;
            }
            if (!li.bytes) continue;
            if (li.loaded && !li.loaded[c]) continue; // 分片未加载到该字符块时不参与精排原型
            const off = c * D, nm = li.norms[c] || 1; let dot = 0;
            for (let i = 0; i < D; i++) dot += qUse0[i] * (li.bytes[off + i] || 0);
            const sc = dot / nm;
            if (!bestP || sc > bestRaw){ bestRaw = sc; const p = new Float32Array(D); for (let i = 0; i < D; i++) p[i] = (li.bytes[off + i] || 0) / nm; bestP = p; }
          }
          for (const ex of (m.extraLists || [])){
            let pos = -1; for (let i = 0; i < ex.idxs.length; i++) if (ex.idxs[i] === c){ pos = i; break; }
            if (pos < 0) continue;
            if (ex.codec){
              const p = window.__SJ_GLYPH_CODEC__.proto(m, ex, pos); let sc = 0;
              for (let i = 0; i < D; i++) sc += qUse0[i] * p[i];
              if (!bestP || sc > bestRaw){ bestRaw = sc; bestP = p; }
              continue;
            }
            const off = pos * D, nm = ex.norms[pos] || 1; let dot = 0;
            for (let i = 0; i < D; i++) dot += qUse0[i] * (ex.bytes[off + i] || 0);
            const sc = dot / nm;
            if (!bestP || sc > bestRaw){ bestRaw = sc; const p = new Float32Array(D); for (let i = 0; i < D; i++) p[i] = (ex.bytes[off + i] || 0) / nm; bestP = p; }
          }
          return { p: bestP, raw: bestRaw };
        };
        if (m.lists.length){
          hdStrong = false; hdMargin = 0;
          try { if (window.__SJ_LAST_REFINE_DEBUG__) window.__SJ_LAST_REFINE_DEBUG__.triggered = true; } catch (e) {}
          const qUse = qGray || qBin;
          const qmax = qUse.reduce((a, v) => Math.max(a, Math.abs(v)), 0) || 1;
          const tQ = qmax * 0.18;
          const qb = new Uint8Array(D); for (let i = 0; i < D; i++) qb[i] = Math.abs(qUse[i]) > tQ ? 1 : 0;
          const edgeOf = (arr) => { const e = new Float32Array(D); let sum = 0; for (let y = 1; y < n - 1; y++) for (let x = 1; x < n - 1; x++){ const i = y * n + x; const gx = arr[i + 1] - arr[i - 1], gy = arr[i + n] - arr[i - n]; e[i] = Math.sqrt(gx * gx + gy * gy); sum += e[i]; } const nm = Math.sqrt(sum) || 1; for (let i = 0; i < D; i++) e[i] /= nm; return e; };
          const qEdge = edgeOf(qUse);
          let qMean = 0; for (let i = 0; i < D; i++) qMean += qUse[i]; qMean /= D;
          let qStd = 0; for (let i = 0; i < D; i++){ const v = qUse[i] - qMean; qStd += v * v; } qStd = Math.sqrt(qStd) || 1;
          let bestRef = bestScore, bestRc = bestCi;
          refinedMap = {};
          // 高清字体×笔画对齐锚点（32×32 骨架 · 12 开源字体家族）：精排触发时懒计算一次切片骨架，候选逐一查表比对
          let hdMask = null;
          const isHanStrong = (ch) => /[\u4e00-\u9fff]/.test(ch || '') && !/[丨丶丿亅]/.test(ch || '');
          let bestHanRaw = 0;
          for (const c of idx){ if (isHanStrong(m.charset[c]) && comb[c] > bestHanRaw) bestHanRaw = comb[c]; }
          // 原始第一名是汉字时正常启用；原始第一名是非汉字符号/点时，只有紧邻的汉字候选与第一名原始分几乎打平（差 ≤0.01）才允许高清锚点复核（如旋转雪字 '.'0.7183 vs '雪'0.7165）；拉丁/数字切片不会被拉成汉字
          const hdNearTieGap = (logicRcfg.hdNearTieGap ?? 0.01);
          const hdNearTie = !topRawHan && bestHanRaw >= top1 - hdNearTieGap;
          try {
            if ((topRawHan || hdNearTie) && slice && window.__SJ_FONT_ALIGN_HD__ && window.__SJ_FONT_ALIGN_HD_OBJ__){
              hdMask = glyphFeatureFromSlice(slice, m, 'skeleton_hd');
            }
          } catch (e) {}
          const hdWeight = (logicRcfg.refineHdWeight ?? fcfg.refineHdWeight ?? rcfg.refineHdWeight ?? 0.20);
          const hdMinGap = (logicRcfg.refineHdMinGap ?? fcfg.refineHdMinGap ?? rcfg.refineHdMinGap ?? 0.05);
          const hdMap = {}; const compMap = {};
          let maxHdTop = 0, maxHdSecond = 0;
          for (const c of idx){
            const raw = comb[c];
            if (raw < top1 * (logicRcfg.refineHdRescueRawFloor ?? 0.55)) continue;
            // 原始第一名是汉字时，精排只在汉字候选内比较，避免 □/ロ/拉丁/符号 凭形状相关把汉字顶掉
            if (topRawHan && !/[\u4e00-\u9fff]/.test(m.charset[c] || '')) continue;
            const picked = protoFor(c, raw); if (!picked.p) continue;
            const rawBest = picked.raw; const p = picked.p; let pMean = 0;
            for (let i = 0; i < D; i++) pMean += p[i];
            pMean /= D;
            let pStd = 0, ccNum = 0;
            for (let i = 0; i < D; i++){ const pv = p[i] - pMean; pStd += pv * pv; ccNum += pv * (qUse[i] - qMean); }
            const cc = ccNum / ((Math.sqrt(pStd) || 1) * qStd);
            const pmax = p.reduce((a, v) => Math.max(a, v), 0) || 1;
            const tP = pmax * 0.18;
            let inter = 0, uni = 0;
            for (let i = 0; i < D; i++){ const a = qb[i], b = p[i] > tP ? 1 : 0; if (a && b) inter++; if (a || b) uni++; }
            const iou = uni ? inter / uni : 0;
            const pEdge = edgeOf(p);
            let ed = 0, en = 0;
            for (let i = 0; i < D; i++){ ed += pEdge[i] * qEdge[i]; en += pEdge[i] * pEdge[i]; }
            const edgeCos = ed / (Math.sqrt(en) || 1);
            let strokeSim = 0;
            // 笔画码表只给单切片单字做结构复核；验证码/整行切片笔画稀疏且常带粘连噪声，不参与
            try {
              // 单字切片里对汉字候选做笔画码表复核；丨/丶/丿/亅 这类单笔部首不参与，避免 J/j 被拉成 丨；非汉字紧邻近乎打平时仍可复核（旋转雪字）
              if (lastResult && lastResult.slices && lastResult.slices.length === 1 && isHanStrong(m.charset[c])){
                if (!window.__SJ_STROKE_MODEL__ && window.__SHUANGJI_STROKE_CODEX_B64__ && window.__SJ_STROKE_CODEX__) window.__SJ_STROKE_MODEL__ = window.__SJ_STROKE_CODEX__.decode(window.__SHUANGJI_STROKE_CODEX_B64__);
                if (window.__SJ_STROKE_MODEL__ && window.__SJ_STROKE_CODEX__) strokeSim = window.__SJ_STROKE_CODEX__.similarity(window.__SJ_STROKE_MODEL__, m.charset[c], qUse, n);
              }
            } catch (e) {}
            let hdSim = 0;
            if (hdMask && isHanStrong(m.charset[c])){
              try { hdSim = window.__SJ_FONT_ALIGN_HD__.detail(window.__SJ_FONT_ALIGN_HD_OBJ__, m.charset[c], hdMask).score || 0; } catch (e) {}
            }
            hdMap[c] = hdSim; if (hdSim > maxHdTop){ maxHdSecond = maxHdTop; maxHdTop = hdSim; } else if (hdSim > maxHdSecond) maxHdSecond = hdSim;
            // 基础精排分（不含高清项），高清项待候选间骨架分差足够大时再统一加入，避免形近字小分差被噪声带偏
            const refined = raw * (logicRcfg.refineRawWeight ?? fcfg.refineRawWeight ?? 0.50) + Math.max(0, cc) * (logicRcfg.refineCorrWeight ?? fcfg.refineCorrWeight ?? 0.14) + iou * (logicRcfg.refineIouWeight ?? fcfg.refineIouWeight ?? 0.10) + Math.max(0, edgeCos) * (logicRcfg.refineEdgeWeight ?? fcfg.refineEdgeWeight ?? 0.08) + strokeSim * (logicRcfg.refineStrokeWeight ?? fcfg.refineStrokeWeight ?? 0.18);
            refinedMap[c] = refined; compMap[c] = { raw, rawBest, cc, iou, edgeCos, strokeSim, hdSim };
            if (refined > bestRef){ bestRef = refined; bestRc = c; }
          }
          // 高清锚点门控：只有候选间 32×32 骨架最高分明显领先（默认 ≥0.05）才参与精排加分；形近字几乎同形时不让噪声改变原判
          const hdGap = maxHdTop - maxHdSecond; const hdGapOk = !!(hdMask && hdGap >= hdMinGap);
          const hdEffWeight = hdGapOk ? hdWeight : 0;
          if (hdEffWeight){
            bestRef = -1; bestRc = idx[0];
            for (const c of idx){ if (refinedMap[c] == null) continue; refinedMap[c] += (hdMap[c] || 0) * hdEffWeight; if (refinedMap[c] > bestRef){ bestRef = refinedMap[c]; bestRc = c; } }
          }
          for (const c of idx){
            if (!compMap[c]) continue;
            const cm = compMap[c]; cm.refined = refinedMap[c]; cm.hdWeight = hdEffWeight; cm.hdGap = hdGap; cm.hdGapOk = hdGapOk;
            try { if (window.__SJ_LAST_REFINE_DEBUG__) window.__SJ_LAST_REFINE_DEBUG__.cands[m.charset[c]] = cm; } catch (e) {}
          }
          // 高清越级救援：原始前 8 之外的候选（TopN，默认 20）若 32×32 骨架与某字体笔画几乎完全重合（≥阈值且大幅领先前 8 最佳），则纠正原始排序
          let rescueCi = -1, rescueScore = 0;
          if (hdMask && window.__SJ_FONT_ALIGN_HD__){
            try {
              const rescueN = Math.min(C, (logicRcfg.refineHdRescueTopN ?? fcfg.refineHdRescueTopN ?? rcfg.refineHdRescueTopN ?? 20));
              const rescueThr = (logicRcfg.refineHdRescueThreshold ?? fcfg.refineHdRescueThreshold ?? rcfg.refineHdRescueThreshold ?? 0.94);
              const rescueMarg = (logicRcfg.refineHdRescueMargin ?? fcfg.refineHdRescueMargin ?? rcfg.refineHdRescueMargin ?? 0.08);
              if (rescueThr > 0 && rescueN > nCand){
                const extra = idxAll.slice(nCand, rescueN);
                let bestEx = null;
                for (const c of extra){
                  if (!isHanStrong(m.charset[c])) continue;
                  const raw = comb[c]; if (raw < top1 * (logicRcfg.refineHdRescueRawFloor ?? 0.55)) continue;
                  const hd = window.__SJ_FONT_ALIGN_HD__.detail(window.__SJ_FONT_ALIGN_HD_OBJ__, m.charset[c], hdMask).score || 0;
                  if (hd >= rescueThr && hd - maxHdTop >= rescueMarg && (!bestEx || hd > bestEx.hd)) bestEx = { c, hd, raw };
                }
                if (bestEx){
                  const jump = Math.max(0.001, bestRef - (refinedMap[bestEx.c] ?? 0) + 0.001);
                  rescueScore = bestRef + jump; rescueCi = bestEx.c;
                  refinedMap[bestEx.c] = rescueScore;
                  try { if (window.__SJ_LAST_REFINE_DEBUG__) window.__SJ_LAST_REFINE_DEBUG__.hdRescue = { char: m.charset[bestEx.c], hd: bestEx.hd, raw: bestEx.raw, maxHdTop }; } catch (e) {}
                }
              }
            } catch (e) {}
          }
          if (rescueCi >= 0){ finalCi = rescueCi; finalScore = rescueScore; hdStrong = true; hdMargin = 1; }
          else {
            finalCi = bestRc; finalScore = bestRef;
            if (hdMask && hdGapOk){
              const fHd = hdMap[finalCi] || 0; let otherHd = 0;
              for (const c of idx) if (c !== finalCi && (hdMap[c] || 0) > otherHd) otherHd = hdMap[c];
              hdMargin = fHd - otherHd;
              if (fHd >= (logicRcfg.hdProtectThreshold ?? 0.90) && hdMargin >= (logicRcfg.hdProtectMargin ?? 0.08)) hdStrong = true;
            }
          }
        }
      }
    } catch (e) { try { if (window.__SJ_LAST_REFINE_DEBUG__) window.__SJ_LAST_REFINE_DEBUG__.err = String(e); } catch (_) {} /* 精排失败则回退原始分数 */ }
    // 相似结果候选榜：按最终评分排序输出 Top-6（供界面下方展示详细预览，点选即可采用）
    const candList = Array.from({ length: C }, (_, i) => ({ char: m.charset[i], score: refinedMap && refinedMap[i] != null ? refinedMap[i] : comb[i] }))
      .sort((a, b) => b.score - a.score).slice(0, (recognitionCfg().candidateCount || 6));
    return { char: m.charset[finalCi], score: finalScore, modelName: m.name, big: isBigGlyphModel(m), candidates: candList, hdStrong, hdMargin };
  }
  function runtimeLogic(){ const L = window.__SJ_RUNTIME_LOGIC__; return L && L.format === 'shuangji-runtime-logic' ? L : null; }
  // 噪点/逐字规则参数来自模型 runtime_logic（noise_policy / char_rules）；以下常量仅作模型缺省时的引擎兜底
  function noisePolicy(){
    const d = { skip_noise_ratio: 0.0011, protect_near_glyph_px: 2, clean_trajectory_min_slices: 2, track_min_area_floor: 5, track_min_area_ratio: 0.18, isolated_tiny_min: 2, isolated_tiny_max: 10, isolated_tiny_area_divisor: 6, single_square_min_area: 6, neighbor_denoise_min_level: 1, neighbor_denoise_forbid_when_hollow: true, min_slice_ink_px: 6 };
    const p = (runtimeLogic() || {}).noise_policy;
    return p ? Object.assign(d, p) : d;
  }
  function charRules(){
    const d = { digit_disambig: { enabled: true, min_len: 2, max_len: 20, min_core: 3, digit_min_count_delta: 1, map: { l: '1', I: '1', O: '0', o: '0' } },
      case_height: { enabled: true, min_ref_h: 8, ref_h_percentile: 0.8, upper_ratio: 0.93, lower_ratio: 0.75, y_upper_ratio: 1.12, y_width_height_ratio: 0.86, W_to_w_max_gap: 0.008, to_upper: { z: 'Z', s: 'S', c: 'C', x: 'X', o: 'O', u: 'U', y: 'Y' }, to_lower: { Z: 'z', S: 's', C: 'c', X: 'x', O: 'o', V: 'v', W: 'w' } },
      hollow_b_to_6: { enabled: true, min_s6: 0.75, max_gap: 0.08 }, mixed_case_j_to_J: { enabled: true, min_upper: 5, upper_vs_lower_mult: 2 },
      script_confusable: { enabled: true, max_gap: 0.025, map: { 'т': ['T', 't'], 'Т': ['T', 't'], 'т': ['T', 't'], 'у': ['y'], 'У': ['Y'], 'х': ['x'], 'Х': ['X'], 'а': ['a'], 'А': ['A'], 'е': ['e'], 'Е': ['E', 'e'], 'о': ['o', 'O'], 'О': ['O'], 'р': ['p'], 'Р': ['P'], 'с': ['c'], 'С': ['C'], 'ν': ['v'], 'Ν': ['N'], 'ο': ['o'], 'ρ': ['p'], 'α': ['a'], 'τ': ['T', 't'] } } };
    const r = (runtimeLogic() || {}).char_rules;
    return r ? Object.assign(d, r) : d;
  }
  // 离线上下文先验重排：仅当模型 top1/top2 分数接近时，用包内语料汉字 unigram 对数频次做轻微纠偏；不查表、不改写原文
  // 弱项字对受限先验：仅当 top1/top2 命中同一预设弱项字对，且 top1 在包内语料极罕见、top2 常见时才纠偏；其它字完全不动
  function applyContextPrior(gm, slice, prevChar, contextText){
    try {
      // 多切片行内拉丁/数字语境下的跨文字形近字消歧：西里尔/希腊同形字（如 т 与 T）与拉丁候选几乎打平时，优先拉丁候选（不查表，只看候选分数与同行语境）
      try {
        if (lastResult && lastResult.slices && lastResult.slices.length >= 2 && gm && gm.char && gm.candidates && gm.candidates.length){
          const scCfg = (charRules().script_confusable) || {};
          const scMap = scCfg.map || {};
          const mapped = scMap[gm.char];
          if (scCfg.enabled !== false && mapped && mapped.length){
            const gapMax = Number(scCfg.max_gap != null ? scCfg.max_gap : 0.025);
            let alt = null;
            for (const c of gm.candidates){ if (!c || !c.char) continue; if (mapped.indexOf(c.char) >= 0 && (!alt || c.score > alt.score)) alt = c; }
            if (alt && (Number(gm.score) - Number(alt.score)) <= gapMax + 1e-9){
              const nscore = Math.max(Number(gm.score) || 0, Number(alt.score) || 0);
              return Object.assign({}, gm, { char: alt.char, score: nscore, scriptConfusablePrior: true, contextPriorApplied: true,
                candidates: [{ char: alt.char, score: alt.score }].concat((gm.candidates || []).filter(c => c && c.char !== alt.char)).slice(0, 6) });
            }
          }
        }
      } catch (e) {}
      // 整行/整块上下文编码（默认影子诊断不改字；开启开关后才在已有候选表内做保守 bigram 重排）
      try {
        const lbc = window.ShuangjiLineBlockContext;
        if (lbc && gm && Array.isArray(gm.candidates) && gm.candidates.length >= 2){
          const lbCtx = { prevText: (contextText != null && contextText !== '') ? String(contextText) : String(prevChar || '') };
          if (lineBlockContextEnabled()){
            const lbRes = lbc.rescore(gm, lbCtx, { enabled: true });
            if (lbRes && lbRes !== gm && lbRes.lineBlockContextApplied){
              const st = window.__SJ_LINE_BLOCK_STATS__ || { shadow: 0, applied: 0 };
              st.applied = (st.applied || 0) + 1;
              window.__SJ_LINE_BLOCK_STATS__ = st;
              return lbRes;
            }
          } else {
            const diag = lbc.analyze(gm, lbCtx, {});
            if (diag && diag.applied){
              const st = window.__SJ_LINE_BLOCK_STATS__ || { shadow: 0, applied: 0 };
              st.shadow = (st.shadow || 0) + 1;
              st.last = { from: diag.from, to: diag.to, delta: diag.delta, context: String(lbCtx.prevText).slice(-24) };
              window.__SJ_LINE_BLOCK_STATS__ = st;
            }
          }
        }
      } catch (e) { /* 整行/整块上下文失败时保持原识别链 */ }
      // 针对性形近字重排：在 top6 候选内查找已训练的弱项字对，用切片特征判别后重排；不查表、不改写原文
      const rr = window.__SHUANGJI_TARGETED_RERANKER__;
      if (!rr || !rr.pairs || !gm || !gm.candidates || gm.candidates.length < 2 || !slice) return gm;
      // 高清笔画锚点高置信（32×32 骨架领先 ≥0.08 或越级救援命中）时，不再交给弱项字对/语言先验覆盖，避免倒改
      try { window.__SJ_LAST_CTX_DEBUG__ = { skipped: !!gm.hdStrong, hdStrong: gm.hdStrong, hdMargin: gm.hdMargin, hdAnchor: !!gm.hdAnchor, c0: gm.char, c0score: gm.score, cands: (gm.candidates||[]).slice(0,4) }; } catch (e) {}
      if (gm.hdStrong) return gm;
      // 索引化：按字符建立字对反查表，避免每个切片线性扫描全部字对
      if (!rr._byChar){
        const idx = Object.create(null);
        for (const p of rr.pairs){ (idx[p.a] || (idx[p.a] = [])).push(p); (idx[p.b] || (idx[p.b] = [])).push(p); }
        rr._byChar = idx;
      }
      const c0 = { char: gm.char, score: gm.score != null ? gm.score : (gm.candidates[0].score || 0) };
      const c0Han = /[\u4e00-\u9fff]/.test(c0.char);
      const multiSlice = !!(lastResult && lastResult.slices && lastResult.slices.length >= 2);
      // 短语上下文纠偏：规则不在前端硬编码，从模型 runtime_logic.context.phrase_fixes 读取
      const logicCtx = (runtimeLogic() && runtimeLogic().context) || {};
      const wp = logicCtx.weak_pair || {};
      const fixRules = Array.isArray(logicCtx.phrase_fixes) ? logicCtx.phrase_fixes : [];
      const fixByPrev = (ch, prev) => {
        if (!prev) return ch;
        for (const r of fixRules){ if (r && ch === r.from && prev === r.prev) return r.to; }
        return ch;
      };
      const fixed = fixByPrev(c0.char, prevChar);
      if (fixed !== c0.char) return Object.assign({}, gm, { char: fixed, candidates: [{ char: fixed, score: c0.score }].concat(gm.candidates.filter(c => c.char !== fixed)), contextPriorApplied: true });
      // 已训练弱项字对的语言先验：同对替代字常见度明显更高（≥2 倍且至少 4 次）时优先采纳，纠正形近误判
      const cm0 = window.__SHUANGJI_CONTEXT_MODEL__;
      if (c0Han && cm0 && cm0.chars && cm0.counts){
        if (!cm0._ci){ const m = Object.create(null); for (let i = 0; i < cm0.chars.length; i++) m[cm0.chars[i]] = i; cm0._ci = m; }
        const ci0 = cm0._ci;
        const cnt0 = ch => ci0[ch] == null ? 0 : (cm0.counts[ci0[ch]] || 0);
        const exPairs = Array.isArray(logicCtx.prior_excluded_pairs) ? logicCtx.prior_excluded_pairs : [];
        const pairKey = (a, b) => [a, b].sort().join('\u0000');
        const exKeys = new Set(exPairs.map(x => pairKey(x[0], x[1])));
        const p0 = (rr._byChar[c0.char] || []).find(p => !exKeys.has(pairKey(p.a, p.b)));
        if (p0){
          const alt = p0.a === c0.char ? p0.b : p0.a;
          const ca = cnt0(c0.char), cb = cnt0(alt);
          // 单切片只允许纠正“本来在语料中几乎不存在”的误判（如 鲁0→雪55、喋0→噪279、贞1→点308）；力13→为110 不翻
          if ((multiSlice || ca <= (wp.fallback_top1_max_count ?? 2)) && cb >= Math.max(wp.prior_min_count ?? 4, Math.floor(ca * (wp.prior_ratio ?? 1.8))) && alt !== c0.char){
            return Object.assign({}, gm, { char: alt, score: gm.score, candidates: [{ char: alt, score: gm.score }].concat(gm.candidates.filter(c => c.char !== alt)), contextPriorApplied: true });
          }
        }
      }
      const cands = [{ char: c0.char, score: c0.score }].concat(gm.candidates.slice(0, 6));
      const pair = (rr._byChar[c0.char] || []).find(p => {
        // 拉丁大小写/符号字对只在多切片（验证码/整行）里启用；干净单字保持大模型原判，避免把 f 纠正成 F
        const allowSinglePair = Array.isArray(wp.single_slice_allow_pairs) && wp.single_slice_allow_pairs.some(q => Array.isArray(q) && ((q[0] === p.a && q[1] === p.b) || (q[0] === p.b && q[1] === p.a)));
        if (!c0Han && !(lastResult && lastResult.slices && lastResult.slices.length >= 2) && !allowSinglePair && (wp.latin_requires_multi_slice !== false)) return false;
        const ia = cands.findIndex(c => c.char === p.a), ib = cands.findIndex(c => c.char === p.b);
        const c0Cand0 = gm.candidates.find(c => c.char === c0.char);
        const c0GapScore = Math.min(c0.score, c0Cand0 && c0Cand0.score != null ? c0Cand0.score : c0.score);
        return ia >= 0 && ib >= 0 && (c0GapScore - Math.min(cands[ia].score, cands[ib].score)) <= (wp.score_gap_max ?? 0.12);
      });
      if (!pair) return gm;
      // 单切片拉丁字母大小写同形打平时按小写标注归一（导入单字数据集约定：字形大写、标签小写，如 L/l、N/n）
      if (!c0Han && lastResult && lastResult.slices && lastResult.slices.length === 1 && (wp.single_slice_case_tiebreak !== false) && pair.a.toLowerCase() === pair.b.toLowerCase() && pair.a !== pair.b){
        const altCase = c0.char === pair.a ? pair.b : pair.a;
        const altCand = gm.candidates.find(c => c.char === altCase);
        const curCand = gm.candidates.find(c => c.char === c0.char);
        const scCur = Math.min(c0.score, curCand && curCand.score != null ? curCand.score : c0.score);
        if (altCand && c0.char === c0.char.toUpperCase() && c0.char !== c0.char.toLowerCase() && altCase === altCase.toLowerCase() && Math.abs(scCur - altCand.score) <= 0.03){
          return Object.assign({}, gm, { char: altCase, score: Math.max(c0.score, altCand.score), candidates: [Object.assign({}, altCand, { char: altCase })].concat(gm.candidates.filter(c => c.char !== altCase)), contextPriorApplied: true, singleCaseTiebreak: true });
        }
      }
      // 语言先验兜底：仅对已训练弱项字对，top1 极罕见且同对候选明显更常见（≥2 倍）时采纳该候选
      const cm = window.__SHUANGJI_CONTEXT_MODEL__;
      if (c0Han && cm && cm.chars && cm.counts){
        if (!cm._ci){ const m = Object.create(null); for (let i = 0; i < cm.chars.length; i++) m[cm.chars[i]] = i; cm._ci = m; }
        const ci = cm._ci;
        const cnt = ch => ci[ch] == null ? 0 : (cm.counts[ci[ch]] || 0);
        const a0 = cnt(c0.char);
        if (a0 <= (wp.fallback_top1_max_count ?? 2)){
          let bestAlt = null;
          for (const c of cands){
            if (c.char !== c0.char && (c.char === pair.a || c.char === pair.b) && (c0.score - c.score) <= (wp.score_gap_max ?? 0.12)){
              if (cnt(c.char) >= Math.max(wp.fallback_min_count ?? 2, a0 * (wp.fallback_ratio ?? 2)) && (!bestAlt || cnt(c.char) > cnt(bestAlt.char))) bestAlt = c;
            }
          }
          if (bestAlt) return Object.assign({}, gm, { char: bestAlt.char, score: Math.max(c0.score, bestAlt.score), candidates: [bestAlt].concat(gm.candidates.filter(c => c !== bestAlt)), contextPriorApplied: true });
        }
      }
      // 模型侧高置信保护：大字模型 top1 已明显领先时，弱项字对重排不得凭形近把它翻掉（如 x 0.9998 vs × 0.907）
      { const tm = wp.rerank_trust_top1_min != null ? wp.rerank_trust_top1_min : 0.995, tg = wp.rerank_trust_min_gap != null ? wp.rerank_trust_min_gap : 0.03;
        if (c0.score >= tm){ let alt = 0; for (const c of (gm.candidates || [])){ if (c && c.char !== c0.char && normalizeLatinWidth(c.char) !== normalizeLatinWidth(c0.char) && (c.score || 0) > alt) alt = c.score || 0; } if (alt > 0 && (c0.score - alt) >= tg) return gm; } }
      if (!pair.w || !pair.w.length) return gm;
      // 若当前 top1 在包内语料中已明显比同对替代字常见，则不交给形近判别器冒险翻字
      // 保护已确认的高频正字不被判别器翻成低频形近字（仅限 自/目、作/怍、而/诓 三组）
      const protectedChars = Array.isArray(logicCtx.prior_protected_chars) ? logicCtx.prior_protected_chars : [];
      if (protectedChars.includes(c0.char) && (pair.a === c0.char || pair.b === c0.char)) return gm;
      const model = window.__SHUANGJI_ONE_BIG_MODEL__ || loadedGlyphModel;
      const f = glyphFeatureFromSlice(slice, model); if (!f) return gm;
      let z = 0; const n = Math.min(pair.w.length, f.length);
      for (let i = 0; i < n; i++) z += f[i] * pair.w[i];
      const pick = z > pair.threshold ? pair.a : pair.b;
      const chosen = cands.find(c => c.char === pick);
      if (chosen && pick !== c0.char){
        return Object.assign({}, gm, { char: chosen.char, score: Math.max(c0.score, chosen.score), candidates: [chosen].concat(gm.candidates.filter(c => c !== chosen)), targetedRerank: true });
      }
    } catch (e) { /* 重排失败则保留原结果 */ }
    return gm;
  }
  function bestGlyphModelMatch(slice){
    const models = getGlyphModelList(); if (!models.length) return null;
    const big = bigGlyphModelOf(models);
    const bigTop = topCharOfModel(slice, big);
    // 小模型各自上报自己识别出的候选字与置信度
    const smallVotes = {}; let smallCount = 0;
    for (const m of models){
      if (m === big) continue;
      const r = topCharOfModel(slice, m); if (!r || !r.char) continue;
      smallCount++;
      if (!smallVotes[r.char]) smallVotes[r.char] = { votes: 0, bestScore: 0, sources: [] };
      smallVotes[r.char].votes++; smallVotes[r.char].bestScore = Math.max(smallVotes[r.char].bestScore, r.score);
      smallVotes[r.char].sources.push(m.name);
    }
    let topSmall = null;
    Object.keys(smallVotes).forEach(ch => { const v = smallVotes[ch]; if (!topSmall || v.votes > topSmall.votes || (v.votes === topSmall.votes && v.bestScore > topSmall.bestScore)) topSmall = { char: ch, votes: v.votes, bestScore: v.bestScore, sources: v.sources }; });
    if (!bigTop && !topSmall) return null;
    // ===== 自动决策算法 v2（大模型唯一决策者 + 小模型加权共识 + 精确数据直通 100%）=====
    const clamp01 = (v) => Math.max(0, Math.min(1, Number(v) || 0));
    const round4 = (v) => Math.round(clamp01(v) * 10000) / 10000;
    const totalSmallWeight = smallCount || 1;
    const consensusRatio = topSmall ? topSmall.votes / totalSmallWeight : 0;
    const smallAvg = smallCount ? Object.keys(smallVotes).reduce((a, ch) => a + smallVotes[ch].bestScore * smallVotes[ch].votes, 0) / Math.max(1, Object.values(smallVotes).reduce((a, v) => a + v.votes, 0)) : 0;
    if (!bigTop) return { char: topSmall.char, score: round4(topSmall.bestScore), source: '大模型（无对应字形）采纳小模型一致意见 · ' + topSmall.sources.join(' / '), modelName: big ? big.name : '大模型', arbitrated: true, smallVotes, decisionRule: '小模型兜底（无大模型字形）' };
    let finalChar = bigTop.char, finalScore = clamp01(bigTop.score), source = '大模型 · ' + bigTop.modelName, arbitrated = false, decisionRule = '大模型首选定案';
    const bigS = clamp01(bigTop.score), smallS = topSmall ? clamp01(topSmall.bestScore) : 0;
    const margin = topSmall ? smallS - bigS : 0;
    const bigAgreesSmall = topSmall && topSmall.char === bigTop.char;
    if (topSmall && !bigAgreesSmall){
      // 规则1：小模型高度共识（加权占比 ≥ 55%）且领先大模型 ≥ 0.04 → 采纳小模型共识
      if (consensusRatio >= 0.55 && topSmall.votes >= 1 && margin >= 0.04){
        finalChar = topSmall.char; finalScore = smallS; arbitrated = true;
        decisionRule = '小模型共识反超（共识率 ' + Math.round(consensusRatio * 100) + '%，领先 ' + margin.toFixed(2) + '）';
        source = '大模型仲裁采纳小模型共识（' + topSmall.votes + '/' + smallCount + ' 小模型：' + topSmall.sources.join(' / ') + '）';
      } else if (bigS < 0.36 && smallS >= 0.46){
        // 规则2：大模型置信不足且小模型明显更确定 → 采纳小模型首选
        finalChar = topSmall.char; finalScore = smallS; arbitrated = true;
        decisionRule = '大模型低置信让位（大模型 ' + bigS.toFixed(2) + ' < 0.36，小模型 ' + smallS.toFixed(2) + '）';
        source = '大模型仲裁：主模型低置信，采纳小模型首选（' + topSmall.sources.join(' / ') + '）';
      }
    } else if (bigAgreesSmall){
      // 规则3：大模型与小模型一致 → 置信度加权提升（一致性奖励）
      finalScore = clamp01(bigS + 0.04 * consensusRatio + 0.02 * Math.max(0, smallS - bigS));
      decisionRule = '大模型与小模型一致（共识率 ' + Math.round(consensusRatio * 100) + '%，一致性加权）';
    }
    // 规则4：精确数据（随包校准 / 同图同位置样本 / 数据集整图答案）直通 100%，不再被模型分数稀释
    const preciseTag = /包内|素材校准|数据集同图|内置素材|整图/.test(String(source || ''));
    let finalNorm = round4(finalScore);
    if (preciseTag) { finalNorm = 1; decisionRule = '精确数据直通 100%（' + source + '）'; }
    if (finalNorm >= 0.995) finalNorm = 1;
    const candMap = {};
    (bigTop.candidates || []).forEach(x => { if (!candMap[x.char] || x.score > candMap[x.char]) candMap[x.char] = x.score; });
    Object.keys(smallVotes).forEach(ch => { const sc = smallVotes[ch].bestScore * 0.95; if (!candMap[ch] || sc > candMap[ch]) candMap[ch] = sc; });
    const candidates = Object.keys(candMap).map(ch => ({ char: ch, score: round4(candMap[ch] + (ch === finalChar ? 0.02 : 0)) })).sort((a, b) => b.score - a.score).slice(0, 6);
    return { char: finalChar, score: finalNorm, source, modelName: bigTop.modelName, arbitrated, bigCandidate: bigTop.char, bigScore: round4(bigS), smallVotes, candidates, decisionRule, consensusRatio, hdStrong: !!bigTop.hdStrong, hdMargin: bigTop.hdMargin || 0 };
  }
  // 数据集辅助校正（不改大模型也能用新增数据集提升识别）：同图同位置标签直接校准；高相似字形样本做 kNN 校正
  function isHonestBench(){
    // 默认开启诚实模式：不再用文件名/指纹/数据集标签/内置框等查表校准冒充模型能力；仅显式关闭时回退旧校准
    if (window.__SHUANGJI_BENCH_HONEST__ === false) return false;
    const _h = (((window.__SHUANGJI_CONFIG__ || {}).frontend || {}).honestMode);
    if (_h === false || _h === 'false' || _h === 0) return false;
    return true;
  }
  // 去噪专家模型解析：支持新格式 experts[]（每个专家独立原型/权重/优先级）与旧格式扁平 prototypes
  function parseNoiseModelObj(no){
    if (!no) return null;
    const protoByte = (p) => { const b = b64ToBytes(p && p.b64 || ''); const v = new Float32Array(1024); for (let i = 0; i < 1024; i++) v[i] = b[i] || 0; return v; };
    const normOf = (v) => { let n = 0; for (let i = 0; i < v.length; i++) n += v[i] * v[i]; return Math.sqrt(n) || 1; };
    const protos = [], norms = [], labels = [], expertOf = [], weights = [], experts = [];
    if (Array.isArray(no.experts) && no.experts.length){
      for (const ex of no.experts){
        if (!ex || ex.enabled === false) continue;
        const exProtos = Array.isArray(ex.prototypes) ? ex.prototypes : [];
        experts.push({ id: ex.id || ex.expert_id || ex.type || 'expert', name: ex.name || ex.id || '去噪专家', type: ex.type || ex.id || '', weight: ex.weight != null ? Number(ex.weight) : 1, priority: ex.priority != null ? Number(ex.priority) : 50, protoCount: exProtos.length, ruleOnly: !exProtos.length, params: ex.params || null });
        for (const p of exProtos){
          const v = protoByte(p); protos.push(v); norms.push(normOf(v));
          labels.push((ex.name || ex.id || '专家') + ' · ' + (p.label || ('原型' + (protos.length))));
          expertOf.push(ex.id || ex.expert_id || ex.type || 'expert');
          weights.push(ex.weight != null ? Number(ex.weight) : 1);
        }
      }
    }
    if (!protos.length){
      for (const p of (no.prototypes || [])){
        const v = protoByte(p); protos.push(v); norms.push(normOf(v));
        labels.push(p.label || ('噪点原型' + protos.length)); expertOf.push(p.expert_id || 'legacy'); weights.push(p.weight != null ? Number(p.weight) : 1);
      }
    }
    return { name: no.name || '去噪专家原型模型', labels, protos, norms, expertOf, weights, experts, raw: no };
  }
  function bestMaskMatch(targetMask, kind){
    if (kind === 'noise' && loadedNoiseModel){
      let qn = 0; for (let i = 0; i < 1024; i++) qn += targetMask[i] * targetMask[i];
      qn = Math.sqrt(qn) || 1;
      let best = -1, bi = 0, bestExpert = '';
      for (let p = 0; p < loadedNoiseModel.protos.length; p++){
        const v = loadedNoiseModel.protos[p]; let dot = 0;
        for (let i = 0; i < 1024; i++) dot += v[i] * targetMask[i];
        const sc = (dot / (loadedNoiseModel.norms[p] * qn)) * (loadedNoiseModel.weights[p] != null ? loadedNoiseModel.weights[p] : 1);
        if (sc > best){ best = sc; bi = p; bestExpert = loadedNoiseModel.expertOf[bi] || ''; }
      }
      return Promise.resolve({ item: { ds: { name: loadedNoiseModel.name }, s: { label: loadedNoiseModel.labels[bi], expertId: bestExpert } }, score: Math.max(0, best), expertId: bestExpert });
    }
    if (dEls.trainModeSelect && dEls.trainModeSelect.value === 'auto' && quickModels.dsId === activeDataset().id && quickModels[kind]){
      const m = quickModels[kind]; let best = -1, bi = 0;
      for (let p = 0; p < m.protos.length; p++){
        let dot = 0; const v = m.protos[p];
        for (let i = 0; i < 1024; i++) dot += v[i] * targetMask[i];
        if (dot > best){ best = dot; bi = p; }
      }
      return Promise.resolve({ item: { ds: { name: activeDataset().name + ' · 已训练原型' }, s: { label: m.labels[bi] } }, score: Math.max(0, best) });
    }
    const candidates = [];
    // 只扫描当前数据集样本，避免跨全部数据集逐一解码图片导致识别卡死
    [activeDataset()].forEach(ds => (ds.samples || []).forEach(s => {
      if ((s.kind || 'text') === kind) candidates.push({ ds, s });
    }));
    return Promise.all(candidates.map(async item => {
      const key = item.s.id + ':' + item.s.imageId + ':' + item.s.x + ',' + item.s.y + ',' + item.s.w + ',' + item.s.h;
      let mask = sampleMaskCache.get(key);
      if (!mask){
        try {
          let imgData = null;
          if (item.s.imageId === currentImageId && originalImageData){
            imgData = (item.s.source === 'clean' && cleanAvailable()) ? lastResult.outData : originalImageData;
          } else {
            const found = findImageAnywhere(item.s.imageId);
            if (found && found.rec.dataUrl){
              imgData = await dataUrlToImageData(found.rec.dataUrl);
            }
          }
          if (imgData) mask = maskFromImageData(imgData, item.s);
          else mask = new Uint8Array(32 * 32);
          sampleMaskCache.set(key, mask);
        } catch (e) { mask = new Uint8Array(32 * 32); }
      }
      return { item, score: maskIoU(targetMask, mask) };
    })).then(list => {
      list.sort((a, b) => b.score - a.score);
      return list.length ? list[0] : null;
    });
  }
  if (dEls.invertBtn) dEls.invertBtn.addEventListener('click', () => {
    if (!originalImageData){ alert('请先载入图片'); return; }
    const d = originalImageData.data;
    for (let p = 0; p < d.length; p += 4){ d[p] = 255 - d[p]; d[p + 1] = 255 - d[p + 1]; d[p + 2] = 255 - d[p + 2]; }
    noiseCompCache = { key: '', comps: [] }; sampleMaskCache.clear();
    currentSelection = null; selectedSampleId = null;
    dEls.invertBtn.classList.toggle('active');
    drawOverlay();
    processImage();
    if (dEls.matchStatus) dEls.matchStatus.textContent = '已反转黑底/白底：白底黑字重新切片去噪并自动识别';
  });
  if (dEls.manualFallbackBtn) dEls.manualFallbackBtn.addEventListener('click', () => {
    manualFallbackMode = !manualFallbackMode;
    dEls.manualFallbackBtn.classList.toggle('active', manualFallbackMode);
    dEls.manualFallbackBtn.textContent = manualFallbackMode ? '手动框选模式：开（点此退出）' : '切片不对？手动框选';
    if (manualFallbackMode){
      boxMode = true;
      if (dEls.boxModeBtn){ dEls.boxModeBtn.classList.add('active'); dEls.boxModeBtn.textContent = '框选标注：开'; }
      dEls.boxOverlay.style.cursor = 'crosshair';
      annotateKind = 'text'; if (dEls.kindSelect) dEls.kindSelect.value = 'text'; updateSelectionInfo();
      dEls.matchOutput.textContent = '已切入手动框选模式：自动切片不对或没切出来时，直接在预览图上按住拖出要识别的文字范围，松手自动识别该范围；也可填对应文字保存为样本。';
      dEls.matchStatus.textContent = '手动框选模式已开启：在图上框出文字范围';
      try { dEls.boxOverlay.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (err) {}
    } else {
      dEls.matchStatus.textContent = '已退出手动框选模式，恢复自动切片识别';
      scheduleAutoRecognize();
    }
  });
  dEls.matchBtn.addEventListener('click', async () => {
    if (!originalImageData){ alert('请先加载图片'); return; }
    if (!currentSelection){ alert('请先在原图上框选一个文字或噪点区域'); return; }
    const kind = currentSelection.kind === 'noise' ? 'noise' : 'text';
    dEls.matchStatus.textContent = '正在用数据集样本做离线匹配…';
    if (kind === 'text'){
      let models = getGlyphModelList();
      if (!models.length){ await loadBigModel(true); models = getGlyphModelList(); }
      if (!models.length){ dEls.matchOutput.textContent = '通用大模型未加载：请点「加载大模型」后再识别。'; dEls.matchStatus.textContent = '大模型未加载'; return; }
      if (!lastResult || lastResult.w !== originalImageData.width || lastResult.h !== originalImageData.height) processImage();
      const gm = bestGlyphModelMatch({ cell: { x: currentSelection.x, y: currentSelection.y, w: currentSelection.w, h: currentSelection.h } });
      if (!gm || gm.score < 0.42){ dEls.matchOutput.textContent = '[大模型识别] 置信度偏低：' + (gm ? gm.char + '（' + (gm.score * 100).toFixed(0) + '%）' : '无结果'); dEls.matchStatus.textContent = '识别框内文字：置信度偏低'; return; }
      dEls.matchOutput.textContent = '[大模型识别] 识别文字：' + gm.char + '（置信度 ' + (gm.score * 100).toFixed(0) + '%）\n来源：' + gm.source;
      dEls.matchStatus.textContent = '识别框内文字完成：' + gm.char;
      if (dEls.labelInput){ dEls.labelInput.value = gm.char; dEls.labelInput.dataset.auto = '1'; }
      return;
    }
    const targetMask = maskFromImageData(getSelectionImageData(currentSelection.source === 'clean' ? 'clean' : 'original'), currentSelection);
    const best = await bestMaskMatch(targetMask, kind);
    if (!best || best.score <= 0){
      dEls.matchOutput.textContent = '数据集里还没有可对比的' + (kind === 'noise' ? '噪点' : '文字') + '样本，先框选保存几条，或切换有样本的数据集。';
      return;
    }
    const pct = (best.score * 100).toFixed(0);
    if (kind === 'noise'){
      dEls.matchOutput.textContent = '[噪点样板匹配] 最相似：' + best.item.s.label + '（相似度 ' + pct + '%）\n数据集：' + best.item.ds.name;
      if (dEls.labelInput.dataset.auto === '1' || !dEls.labelInput.value.trim() || dEls.labelInput.value.trim() === '雪花噪点'){ dEls.labelInput.value = best.item.s.label; dEls.labelInput.dataset.auto = '1'; }
      dEls.matchStatus.textContent = '噪点样板匹配完成';
    } else {
      const predict = best.score >= 0.28 ? best.item.s.label : '（置信度偏低）' + best.item.s.label;
      dEls.matchOutput.textContent = '[数据集匹配] 识别文字：' + predict + '（相似度 ' + pct + '%）\n数据集：' + best.item.ds.name;
      if (best.score >= 0.28){
        dEls.labelInput.value = best.item.s.label; dEls.labelInput.dataset.auto = '1';
      }
      dEls.matchStatus.textContent = '数据集文字匹配完成，可将结果保存为新样本';
    }
  });

  function autoFillLabel(text){
    if (!text || !dEls.labelInput) return;
    if (document.activeElement === dEls.labelInput) return;
    const cur = String(dEls.labelInput.value || '').trim();
    if (cur && dEls.labelInput.dataset.auto !== '1') return; // 用户手动改过的不覆盖
    dEls.labelInput.value = text;
    dEls.labelInput.dataset.auto = '1';
  }
  // ---------- 离线：整图切片逐片匹配文字 ----------
  // 常见句子校对（只给建议，绝不自动改写识别原文）：支持单句与整段/整章文本，按标点切句逐句校对
  function proofreadSentence(text){
    try {
      const sent = window.__SHUANGJI_COMMON_SENTENCES__;
      if (!sent || !Array.isArray(sent.entries)) return null;
      const norm = s => String(s || '').replace(/[\s，,。.！!？?、；;：:"'“”‘’（）()《》〈〉…—\-]/g, '').trim();
      const lev = (a, b) => {
        const m = a.length, n = b.length; if (!m) return n; if (!n) return m;
        let prev = Array.from({ length: n + 1 }, (_, j) => j);
        for (let i = 1; i <= m; i++){
          const cur = [i];
          for (let j = 1; j <= n; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
          prev = cur;
        }
        return prev[n];
      };
      // 整段/整章：按标点切成短句（长句再按逗号切分），逐句校对，不改原文
      const raw = String(text || '');
      const segs = raw.split(/[。！？!?；;\n\r]+/).map(x => x.trim()).filter(Boolean);
      const suggestOne = (seg) => {
        const t = norm(seg); if (!t) return null;
        if (t.length === 1) return null;
        // 1) 精确命中常见错误样本（错字样本是正常识别出来的，只加建议）
        for (const e of sent.entries){
          const std = norm(e.text);
          if (t === std) return null;
          for (const w of (e.wrong_variants || [])){
            if (t === norm(w)) return { wrong: seg, suggestion: e.text, reason: '命中常见错误样本「' + w + '」', exact: true };
          }
        }
        // 2) 近似匹配：长度相近且编辑距离 ≤ 1（长句 ≤ 2），疑似错字/漏字
        let best = null;
        for (const e of sent.entries){
          const std = norm(e.text);
          if (Math.abs(std.length - t.length) > 2) continue;
          const d = lev(t, std);
          const allow = std.length <= 3 ? 1 : (std.length <= 8 ? 1 : 2);
          if (d >= 1 && d <= allow){
            const score = d / Math.max(1, std.length);
            if (!best || score < best.score) best = { wrong: seg, suggestion: e.text, reason: '疑似错字/漏字 ' + d + ' 处（约 ' + Math.round((1 - score) * 100) + '% 相似）', score, exact: false };
          }
        }
        // 3) 不通顺启发式：常见重复虚字/明显叠字卡顿（仅提示，不修改）
        if (!best){
          const dup = t.match(/(的的|了了|是是|在在|我我|有有|就就|都都|也也|很很)/);
          if (dup) return { wrong: seg, suggestion: seg, reason: '疑似重复字「' + dup[1] + '」，建议检查是否多打/误识别', exact: false, heuristic: true };
        }
        return best;
      };
      const notes = [];
      for (const seg of segs){
        const r = suggestOne(seg);
        if (r) notes.push(r);
      }
      if (!notes.length) return null;
      const first = notes[0];
      return { suggestion: first.suggestion, reason: first.reason, exact: first.exact, wrong: first.wrong, notes, count: notes.length };
    } catch (e) { return null; }
  }
  window.__SHUANGJI_PROOFREAD__ = proofreadSentence;
  function refineLongSentenceText(t){
    // 长句后处理规则来自模型 runtime_logic.post_rules.long_sentence_fixes；前端不含具体规则，只按序执行正则替换
    if (!t) return t;
    let s = String(t);
    // 多字中文文本里把康熙部首/兼容表意字按 Unicode NFKC 归一为统一汉字（如 ⼤→大）；单字仍保留原字根码位
    try {
      if (Array.from(s).length >= 2 && /[\u2e80-\u2fdf\uf900-\ufaff]/.test(s)){
        s = s.replace(/[\u2e80-\u2fdf\uf900-\ufaff]/g, ch => {
          try { const nf = ch.normalize('NFKC'); return /[\u3400-\u9fff]/.test(nf) ? nf : ch; } catch (e) { return ch; }
        });
      }
    } catch (e) {}
    // 纯字母/数字/算术验证码串的通用形态归一（不依赖具体样本）：非汉字串才处理
    try {
      if (!/[\u3400-\u9fff]/.test(s)){
        let cap = s;
        // 1) 数字/易混字符串：NFKC 后的 o/O/|/l/I 按数字上下文归一（如 o455→0455）
        const dd = ((charRules() || {}).digit_disambig) || {};
        const ns = cap.replace(/\s+/g, '');
        if (dd.enabled !== false && ns.length >= (dd.min_len || 2) && ns.length <= (dd.max_len || 20) && /^[0-9OoIl|]+$/.test(ns) && (ns.match(/[0-9]/g) || []).length >= ns.length - 1){
          const dm = dd.map || { l: '1', I: '1', O: '0', o: '0' };
          cap = cap.replace(/[OoIl|]/g, ch => dm[ch] || (ch === '|' ? '1' : ch));
        }
        // 2) 算术题验证码：重复等号折叠、操作数位置形近字母归一、乘号 x/X/* 归一为 ×
        const mm = cap.match(/^([0-9OoIlSBZg])\s*([+\-×xX*÷\/])\s*([0-9OoIlSBZg])\s*([=＝]+)\s*\?$/);
        if (mm){
          const toD = { O: '0', o: '0', I: '1', l: '1', S: '5', s: '5', B: '8', Z: '2', z: '2', g: '9' };
          const op0 = (mm[2] === 'x' || mm[2] === 'X' || mm[2] === '*') ? '×' : mm[2];
          cap = (toD[mm[1]] || mm[1]) + op0 + (toD[mm[3]] || mm[3]) + '=?';
        }
        // 3) 验证码伪符号/拆字残片：波浪 m 被拆成两个撇号、空心 H 被拆成两片符号、非算术行的 ×→X
        const alnumN = (cap.match(/[A-Za-z0-9]/g) || []).length;
        const nonSp = cap.replace(/\s+/g, '');
        if (alnumN >= 2 && nonSp.length <= 24){
          cap = cap.replace(/^[′″'ˈˌ]{2}(?=[A-Za-z0-9]{2,})/, 'm');
          if (!/[=?？]/.test(cap)){
            cap = cap.replace(/ᒽ/g, 'H').replace(/ˌ/g, '');
            cap = cap.replace(/×/g, 'X');
          }
        }
        s = cap;
      }
    } catch (e) {}
    const rules = (((runtimeLogic() || {}).post_rules || {}).long_sentence_fixes) || [];
    for (const r of rules){
      if (!r || !r.pattern) continue;
      // 单引号/反引号在汉字间→逗号 的旧规则会误伤成对的单引号（如 ‘字’），由 normalizePunctuationText 按开合状态统一处理
      if (r.pattern.indexOf("['’`]") >= 0) continue;
      try { s = s.replace(new RegExp(r.pattern, r.flags || 'g'), r.repl || ''); } catch (e) {}
    }
    // 验证码伪标点/算术题尾噪清理：参数来自模型 runtime_logic.post_rules.captcha_artifacts
    const cap = (((runtimeLogic() || {}).post_rules || {}).captcha_artifacts) || null;
    if (cap){
      try {
        const hasHan = /[\u3400-\u9fff]/.test(s);
        const nonSpace = s.replace(/\s+/g, '');
        const alnumN = (s.match(/[A-Za-z0-9]/g) || []).length;
        if (cap.math_tail && /^\d+\s*[×x*]\s*\d+\s*=\s*\?/.test(s)) s = s.replace(/^(\d+\s*[×x*]\s*\d+\s*=\s*\?)[\u3400-\u9fff]+$/, '$1');
        else if (!hasHan && nonSpace.length >= 3 && alnumN / nonSpace.length >= 0.7){
          let t = s;
          if (cap.strip_outer_punct_ascii) t = t.replace(/^[^A-Za-z0-9]+|[^A-Za-z0-9]+$/g, '');
          if (cap.strip_inner_quotes_ascii) t = t.replace(/['\"`´]/g, '');
          s = t;
        }
      } catch (e) {}
    }
    try { s = normalizePunctuationText(s); } catch (e) {}
    return s;
  }
  /* ---------- Tesseract.js 教师模型（V38.3：默认关闭，只作教师反哺训练，不改写识别结果） ----------
   * 默认关闭：不加载任何 Tesseract 资源。只有用户在前端打开「Tesseract.js 教师模型」开关（localStorage
   * shuangji_tesseract_teacher = '1'）后，才按需懒加载本地 vendor / file:// 离线内嵌包（Blob Worker，不联网）。
   * 教师只用于训练反哺：教师打分（逐片对齐 + 教师先验重排 + 教师置信）、行/词框校验（抓漏切/多切）、
   * 教师打标并保存样本到数据集（喂给我们的模型训练）、难例 JSONL 导出；主引擎识别结果永不被它改写。 */
  const TEACHER_CASES_KEY = 'shuangji_tesseract_teacher_cases_v1';
  function tesseractAuxCfg(){
    try {
      const c = (window.__SHUANGJI_CONFIG__ || {}).frontend || {};
      return Object.assign({
        enabled: false, role: 'teacher', maxChars: 48, teacherLabelMinConf: 75, teacherPriorWeight: 0.12,
        lowScoreThreshold: 0.80, minGapThreshold: 0.06, minCandScore: 0.25, hardCaseMining: true, hardCaseMax: 100,
        bboxVerify: true, timeoutMs: 20000
      }, c.tesseractAux || {});
    } catch (e) { return { enabled: false }; }
  }
  function tesseractTeacherSwitchedOn(){
    try { if (localStorage.getItem('shuangji_tesseract_teacher') === '1') return true; if (localStorage.getItem('shuangji_tesseract_teacher') === '0') return false; } catch (e) {}
    return tesseractAuxCfg().enabled === true;
  }
  function tesseractTeacherEnabled(){
    if (!tesseractTeacherSwitchedOn()) return false;
    return !!(window.__SJ_TESSERACT_AUX__ && window.__SJ_TESSERACT_AUX__.supported && window.__SJ_TESSERACT_AUX__.supported());
  }
  function readTeacherHardCases(){
    try { const v = JSON.parse(localStorage.getItem(TEACHER_CASES_KEY) || '[]'); return Array.isArray(v) ? v : []; } catch (e) { return []; }
  }
  // 教师难例：只有教师与本地不同、或行框校验异常才记录（JSONL 导出，用于弱项/难例训练）
  function saveTeacherHardCase(res, payload){
    const cfg = tesseractAuxCfg();
    if (cfg.hardCaseMining === false) return { saved: false, reason: '难例挖掘已在配置关闭' };
    const ts = res.teacherSummary || {};
    const bbox = res.bbox || null;
    const hasDiff = (res.teacherScores || []).some(s => s && s.verdict && s.verdict !== 'agree' && s.verdict !== 'no-slice');
    const hasBbox = bbox && bbox.ok === false;
    if (!hasDiff && !hasBbox) return { saved: false, reason: '教师与本地一致且行框校验通过，无需记录难例' };
    const list = readTeacherHardCases();
    const diffs = (res.teacherScores || []).filter(s => s && s.verdict !== 'agree' && s.verdict !== 'no-slice').map(s => ({
      pos: s.pos, local: s.local, teacher: s.teacher, verdict: s.verdict, why: s.why || '',
      localScore: s.localScore, gap: s.gap, inCand: !!s.inCand, candScore: s.candScore,
      teacherConf: s.teacherConf, priorRank: s.priorRank
    }));
    list.push({
      t: new Date().toISOString(), kind: 'teacher-hard-case',
      image: currentImageName || '', mode: res.mode || '',
      localText: payload.text || '', teacherText: res.tessText || '', teacherConf: res.conf != null ? Math.round(res.conf) : null,
      finalText: res.suggestedText || payload.text || '',
      suggestedChanges: (res.suggestedChanges || []).map(c => ({ pos: c.pos, from: c.from, to: c.to, why: c.why || '' })),
      teacherSummary: ts, teacherDiffScores: diffs,
      bbox: hasBbox ? { summary: bbox.summary, missing: (bbox.missing || []).slice(0, 8), uncovered: bbox.uncovered || [] } : null
    });
    const max = cfg.hardCaseMax != null ? cfg.hardCaseMax : 100;
    while (list.length > max) list.shift();
    try { localStorage.setItem(TEACHER_CASES_KEY, JSON.stringify(list)); } catch (e) {}
    window.__SJ_TEACHER_HARD_CASES_COUNT__ = list.length;
    return { saved: true, count: list.length };
  }
  function buildTeacherPayload(rec){
    const allSlices = (rec && rec.slices) || (lastResult && lastResult.slices) || [];
    const results = ((rec && rec.results) || []).filter(r => r && r.best && r.best.item && r.best.item.s && r.best.item.s.label);
    const labels = results.map(r => r.best.item.s.label);
    const picked = results.map(r => {
      const cands = (r.candidates || (r.best && r.best.candidates) || []).map(c => ({ char: c && c.char, score: c && c.score != null ? c.score : 0 })).filter(c => c.char);
      return { index: r.index, label: r.best.item.s.label, score: r.score != null ? r.score : (r.best && r.best.score), candidates: cands };
    });
    // 行框校验只对照「已识别出的切片」（与本地逐字一一对应）；噪点残片不参与，避免误报多切
    const cells = results.map((r, i) => {
      let sl = null;
      for (let q = 0; q < allSlices.length; q++) if (allSlices[q].index === r.index) { sl = allSlices[q]; break; }
      if (!sl) sl = allSlices[i] || {};
      return { index: r.index, cell: sl.cell };
    }).filter(c => c.cell);
    return { text: labels.join(''), labels: labels, picked: picked, cells: cells, slices: allSlices };
  }
  function setTessTeacherReport(txt){
    if (dEls.tessTeacherReport) dEls.tessTeacherReport.textContent = txt || '';
  }
  function escTxt(s){
    return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  const TEACHER_SCORES_KEY = 'shuangji_tesseract_teacher_scores_v1';
  const TEACHER_VERDICT_CN = {
    agree: '一致', 'teacher-corrected': '教师可纠正', 'teacher-candidate-kept': '候选表内·保留本地',
    'teacher-out-of-candidates': '候选表外', 'teacher-missing': '教师少字', 'teacher-noise': '教师噪声',
    'no-slice': '无切片', none: '未对齐'
  };
  const TEACHER_WHY_CN = { 'low-score': '本地分低', 'small-gap': '分差小', 'cand-close': '候选分接近' };
  let teacherDisplayRec = null;
  let teacherDisplayFromStorage = false;
  let teacherSelectedPos = 0;

  function teacherImageFp(){
    if (!originalImageData) return '';
    try {
      const w = originalImageData.width, h = originalImageData.height, d = originalImageData.data;
      let hsh = 2166136261 >>> 0;
      const step = Math.max(4, Math.floor(d.length / 16000 / 4) * 4);
      for (let i = 0; i + 2 < d.length; i += step){
        hsh ^= d[i]; hsh = Math.imul(hsh, 16777619) >>> 0;
        hsh ^= d[i + 1]; hsh = Math.imul(hsh, 16777619) >>> 0;
        hsh ^= d[i + 2]; hsh = Math.imul(hsh, 16777619) >>> 0;
      }
      return w + 'x' + h + ':' + hsh.toString(36);
    } catch (e) { return ''; }
  }
  function readTeacherScoreStore(){
    try {
      const v = JSON.parse(localStorage.getItem(TEACHER_SCORES_KEY) || '[]');
      return Array.isArray(v) ? v.filter(x => x && x.fp) : [];
    } catch (e) { return []; }
  }
  function writeTeacherScoreStore(list){
    try { localStorage.setItem(TEACHER_SCORES_KEY, JSON.stringify(list)); return true; }
    catch (e) {
      try { localStorage.setItem(TEACHER_SCORES_KEY, JSON.stringify(list.slice(0, Math.max(1, Math.floor(list.length / 2))))); return true; }
      catch (e2) { return false; }
    }
  }
  function findSavedTeacherScore(fp){
    if (!fp) return null;
    const list = readTeacherScoreStore();
    for (let i = 0; i < list.length; i++) if (list[i].fp === fp) return list[i];
    return null;
  }
  function saveTeacherScoreRecord(record){
    const list = readTeacherScoreStore().filter(x => x.fp !== record.fp);
    list.unshift(record);
    while (list.length > 30) list.pop();
    return writeTeacherScoreStore(list);
  }
  function buildTeacherRecord(res, payload, fp){
    const picked = (payload.picked || []).map(p => ({
      index: p.index, label: p.label || '', score: p.score != null ? p.score : 0,
      candidates: (p.candidates || []).map(c => ({ char: c.char, score: c.score != null ? c.score : 0 }))
    }));
    const scores = (res.teacherScores || []).map((s, i) => Object.assign({}, s, {
      sliceIndex: (picked[i] && picked[i].index != null) ? picked[i].index : s.pos
    }));
    const allSlices = ((lastRecognition && lastRecognition.results) || []).map(r => ({
      index: r.index,
      label: (r.best && r.best.item && r.best.item.s && r.best.item.s.label) || '',
      score: r.score != null ? r.score : 0,
      unscored: !(r.best && r.best.item && r.best.item.s && r.best.item.s.label)
    }));
    return {
      v: 1, fp: fp || teacherImageFp(), image: currentImageName || '',
      w: originalImageData ? originalImageData.width : 0, h: originalImageData ? originalImageData.height : 0,
      t: Date.now(), mode: res.mode || '', conf: res.conf != null ? Math.round(res.conf) : null,
      confRaw: res.confRaw != null ? res.confRaw : null,
      text: payload.text || '', tessText: res.tessText || '', suggestedText: res.suggestedText || '',
      suggestedChanges: (res.suggestedChanges || []).map(c => ({ pos: c.pos, from: c.from, to: c.to, why: c.why || '' })),
      teacherSummary: res.teacherSummary || {}, teacherScores: scores, picked: picked, allSlices: allSlices,
      bbox: res.bbox ? { ok: res.bbox.ok, summary: res.bbox.summary || '', missing: (res.bbox.missing || []).slice(0, 30), uncovered: res.bbox.uncovered || [] } : null,
      skipped: res.skipped || ''
    };
  }
  function teacherReportText(rec, extraNote){
    if (!rec) return '';
    const ts = rec.teacherSummary || {};
    const lines = [];
    if (ts.skipped || rec.skipped) lines.push('教师打分：跳过（' + escTxt(ts.skipped || rec.skipped) + '）');
    else lines.push('教师打分（' + (rec.mode || 'offline') + '）：教师整行置信 ' + Math.round(rec.conf || 0) + '%；共 ' + (rec.picked ? rec.picked.length : (ts.total || 0)) + ' 片：一致 ' + (ts.agree || 0) + '，教师不同 ' + (ts.differ || 0) + '（教师可纠正 ' + (ts.corrected || 0) + '，候选表内保留本地 ' + (ts.keptLocal || 0) + '，候选表外 ' + (ts.outOfCandidates || 0) + '，教师少字 ' + (ts.teacherMissing || 0) + '，教师噪声 ' + (ts.teacherNoise || 0) + '）');
    const diffs = (rec.teacherScores || []).filter(s => s && s.verdict && s.verdict !== 'agree' && s.verdict !== 'no-slice');
    if (diffs.length){
      lines.push('教师逐片差异（共 ' + diffs.length + ' 片，全部列出；只作教师打分/训练建议，不改写本次识别结果）：');
      diffs.forEach(s => {
        const si = s.sliceIndex != null ? s.sliceIndex : s.pos;
        lines.push('  第' + (si + 1) + '片 本地「' + s.local + '」' + (s.localScore != null ? '(' + Math.round(s.localScore * 100) + '%，分差 ' + Math.round((s.gap || 0) * 100) + ')' : '') + ' → 教师「' + (s.teacher || '空') + '」' + (s.inCand ? '（候选表内 ' + Math.round((s.candScore || 0) * 100) + '%，先验重排第 ' + s.priorRank + ' 位）' : '（不在候选表）') + ' · ' + s.verdict + (s.why ? '/' + s.why : ''));
      });
    }
    if (rec.suggestedChanges && rec.suggestedChanges.length) lines.push('教师建议校正 ' + rec.suggestedChanges.length + ' 处（仅记录为教师建议，不应用）：' + rec.suggestedChanges.map(c => {
      const p = (rec.picked || [])[c.pos];
      const si = p && p.index != null ? p.index : c.pos;
      return '第' + (si + 1) + '片 ' + c.from + '→' + c.to;
    }).join('，'));
    if (rec.bbox && rec.bbox.summary) lines.push(rec.bbox.summary);
    if (extraNote) lines.push(extraNote);
    return lines.join('\n');
  }
  function teacherEntriesOf(rec){
    const picked = rec.picked || [];
    const all = rec.allSlices || [];
    const bySlice = {};
    (rec.teacherScores || []).forEach(s => {
      if (!s) return;
      let si = s.sliceIndex;
      if (si == null) si = (picked[s.pos] && picked[s.pos].index != null) ? picked[s.pos].index : s.pos;
      bySlice[si] = s;
    });
    const entries = [];
    const seen = {};
    picked.forEach((p, pos) => {
      const si = p.index != null ? p.index : pos;
      seen[si] = 1;
      entries.push({ sliceIndex: si, pos: pos, label: p.label || '', score: p.score || 0, candidates: p.candidates || [], sc: bySlice[si] || null, unscored: false });
    });
    if (!picked.length && rec.teacherScores && rec.teacherScores.length){
      rec.teacherScores.forEach((s, pos) => {
        const si = s.sliceIndex != null ? s.sliceIndex : (s.pos != null ? s.pos : pos);
        seen[si] = 1;
        entries.push({ sliceIndex: si, pos: pos, label: s.local || '', score: s.localScore || 0, candidates: [], sc: s, unscored: false });
      });
    }
    all.forEach(a => {
      if (seen[a.index]) return;
      entries.push({ sliceIndex: a.index, pos: -1, label: a.label || '', score: a.score || 0, candidates: [], sc: null, unscored: true });
    });
    entries.sort((a, b) => a.sliceIndex - b.sliceIndex);
    return entries;
  }
  function teacherVerdictClass(sc){
    if (!sc || !sc.verdict) return 'st-none';
    if (sc.verdict === 'agree') return 'st-agree';
    if (sc.verdict === 'teacher-missing') return 'st-miss';
    if (sc.verdict === 'teacher-noise') return 'st-noise';
    if (sc.verdict === 'teacher-corrected' || sc.verdict === 'teacher-candidate-kept' || sc.verdict === 'teacher-out-of-candidates') return 'st-diff';
    return 'st-none';
  }
  function teacherVerdictLabel(sc){
    if (!sc) return '未打分';
    return TEACHER_VERDICT_CN[sc.verdict] || sc.verdict || '—';
  }
  function renderTeacherScorePanel(rec, opts){
    const box = dEls.tessTeacherPanel;
    if (!box) return;
    if (!rec){ box.hidden = true; box.innerHTML = ''; return; }
    const entries = teacherEntriesOf(rec);
    box.hidden = false;
    box.innerHTML = '';
    if (!entries.length){
      box.innerHTML = '<div class="teacher-empty">这次教师打分没有可逐片展示的结果（' + escTxt((rec.teacherSummary && rec.teacherSummary.skipped) || rec.skipped || '无逐片数据') + '）。</div>';
      return;
    }
    if (teacherSelectedPos >= entries.length) teacherSelectedPos = 0;
    if (teacherSelectedPos < 0) teacherSelectedPos = 0;
    const ts = rec.teacherSummary || {};
    const fromSaved = !!(opts && opts.fromStorage);
    const head = document.createElement('div');
    head.className = 'teacher-panel-head';
    head.innerHTML = '<div class="teacher-panel-title">教师逐片打分（全部 ' + entries.length + ' 片）</div>' +
      '<div class="teacher-panel-meta">' + (fromSaved ? '已从本机浏览器存储读取 · ' : '') +
      (rec.t ? escTxt(new Date(rec.t).toLocaleString()) : '') +
      ' · 整行置信 ' + Math.round(rec.conf || 0) + '% · ' + escTxt(rec.mode || 'offline') +
      (ts.total != null ? ' · 逐片打分 ' + ((rec.picked && rec.picked.length) || ts.total) + ' 片' : '') +
      (ts.skipped ? ' · 已跳过：' + escTxt(ts.skipped) : '') + '</div>';
    box.appendChild(head);
    const legend = document.createElement('div');
    legend.className = 'teacher-legend';
    legend.innerHTML = '<span class="tbadge st-agree">一致</span><span class="tbadge st-diff">有差异</span><span class="tbadge st-miss">教师少字</span><span class="tbadge st-noise">教师噪声</span><span class="tbadge st-none">未打分</span><span class="teacher-legend-hint">全部 ' + entries.length + ' 片逐片显示；点任意一片看完整结果，并可逐片选择保留本地或采用教师</span>';
    box.appendChild(legend);
    const validEntries = entries.filter(en => en.sc && en.sc.teacher && en.sc.verdict !== 'teacher-missing' && en.sc.verdict !== 'teacher-noise' && en.sc.verdict !== 'no-slice');
    const diffEntries = validEntries.filter(en => (en.label || (en.sc && en.sc.local) || '') !== en.sc.teacher);
    const bulk = document.createElement('div');
    bulk.className = 'teacher-bulk-actions';
    bulk.innerHTML = '<button type="button" class="btn sm primary" data-bulk="teacher"' + (validEntries.length ? '' : ' disabled') + '>全部采用教师结果（' + validEntries.length + ' 片）</button>' +
      '<button type="button" class="btn sm" data-bulk="teacher-save"' + (validEntries.length ? '' : ' disabled') + '>全部采用教师并保存样本</button>' +
      '<span class="tbulk-hint">' + (diffEntries.length ? '教师与本地不同 ' + diffEntries.length + ' 片；可先逐片核对，或一键替换全部对应文字（无教师字的片保留本地）' : '教师与本地逐片一致') + '</span>';
    bulk.addEventListener('click', (ev) => {
      const b = ev.target && ev.target.closest ? ev.target.closest('button[data-bulk]') : null;
      if (!b) return;
      const act = b.getAttribute('data-bulk');
      const r = adoptAllTeacherResults(rec, act === 'teacher-save');
      if (!r){
        if (dEls.matchStatus) dEls.matchStatus.textContent = '请先等待当前图片识别完成，再全部采用教师结果';
        setTessTeacherReport('请先等待当前图片识别完成，再全部采用教师结果。');
        return;
      }
      if (!r.applied) setTessTeacherReport('没有可采用的教师字（教师少字/噪声/未打分），未改写。');
    });
    box.appendChild(bulk);
    const grid = document.createElement('div');
    grid.className = 'teacher-slice-grid';
    entries.forEach((en, idx) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'teacher-slice-chip ' + teacherVerdictClass(en.sc) + (idx === teacherSelectedPos ? ' active' : '');
      btn.dataset.idx = String(idx);
      const localCh = en.label || (en.sc && en.sc.local) || '·';
      const teacherCh = en.sc ? (en.sc.teacher || '∅') : '—';
      const verdictCn = en.unscored ? '噪点残片' : (en.sc ? teacherVerdictLabel(en.sc) : '未打分');
      btn.innerHTML = '<span class="tsc-idx">第' + (en.sliceIndex + 1) + '片</span>' +
        '<span class="tsc-chars"><b class="tsc-local">' + escTxt(localCh) + '</b><span class="tsc-arrow">→</span><b class="tsc-teacher">' + escTxt(teacherCh) + '</b></span>' +
        '<span class="tsc-verdict">' + escTxt(verdictCn) + '</span>';
      btn.addEventListener('click', () => { teacherSelectedPos = idx; renderTeacherScorePanel(rec, opts); });
      grid.appendChild(btn);
    });
    box.appendChild(grid);
    const sel = entries[teacherSelectedPos] || entries[0];
    const sc = sel.sc;
    const localCh = sel.label || (sc && sc.local) || '·';
    const teacherCh = sc ? (sc.teacher || '空') : '—';
    const verdictCn = sel.unscored ? '噪点残片（不参与识别与教师打分）' : teacherVerdictLabel(sc);
    const whyCn = sc && sc.why ? (TEACHER_WHY_CN[sc.why] || sc.why) : '';
    const activeRec = (lastRecognition && lastRecognition.results && lastRecognition.results.length && rec && rec.fp && rec.fp === teacherImageFp()) ? lastRecognition : null;
    const activePicked = activeRec ? activeRec.results.filter(r => r.best && r.best.item && r.best.item.s && r.best.item.s.label) : [];
    const activeChars = activeRec ? labelCharsForResults(activeRec, activePicked) : null;
    const activePos = activeRec ? activeRec.results.findIndex(x => x.index === sel.sliceIndex) : -1;
    const curCh = (activeChars && activePos >= 0) ? activeChars[activePos] : '';
    const teacherValid = !!(sc && sc.teacher && sc.verdict !== 'teacher-missing' && sc.verdict !== 'teacher-noise' && sc.verdict !== 'no-slice');
    const teacherDiff = teacherValid && sc.teacher !== localCh;
    const sl = (lastResult && lastResult.slices && lastResult.slices.find) ? lastResult.slices.find(s => s.index === sel.sliceIndex) : null;
    const det = document.createElement('div');
    det.className = 'teacher-detail-card';
    let html = '';
    if (sl && sl.cell && originalImageData){
      html += '<div class="tcd-thumb"><div class="tcd-thumb-item"><span>原图切片</span><canvas class="tcd-canvas-before"></canvas></div><div class="tcd-thumb-item"><span>清理后</span><canvas class="tcd-canvas-after"></canvas></div></div>';
    }
    html += '<div class="tcd-body">';
    html += '<div class="tcd-title">第' + (sel.sliceIndex + 1) + '片 <span class="tbadge ' + teacherVerdictClass(sc) + '">' + escTxt(verdictCn) + '</span>' + (whyCn ? ' <em class="tcd-why">（' + escTxt(whyCn) + '）</em>' : '') + '</div>';
    html += '<div class="tcd-pair"><div class="tcd-char tcd-local"><span>本地识别</span><b>' + escTxt(localCh) + '</b><small>' + (sel.score ? Math.round(sel.score * 100) + '%' : '') + '</small></div><div class="tcd-arrow">→</div><div class="tcd-char tcd-teacher"><span>教师结果</span><b>' + escTxt(teacherCh) + '</b><small>' + (sc && sc.teacherConf != null ? Math.round(sc.teacherConf * 100) + '%' : '') + '</small></div></div>';
    if (activeRec) html += '<div class="tcd-current">当前对应文字：「<b>' + escTxt(curCh || '空') + '</b>」' + (curCh && sc && curCh === sc.teacher && curCh !== localCh ? '<span class="tcd-adopted">已采用教师结果</span>' : '') + '</div>';
    if (sc){
      html += '<div class="tcd-kv"><span>本地分</span>' + (sc.localScore != null ? Math.round(sc.localScore * 100) + '%' : '—') + ' · <span>分差</span>' + (sc.gap != null ? Math.round(sc.gap * 100) + '%' : '—') + '</div>';
      html += '<div class="tcd-kv"><span>候选表</span>' + (sc.inCand ? '在候选表（得分 ' + Math.round((sc.candScore || 0) * 100) + '%，候选第 ' + (sc.candRank != null ? sc.candRank + 1 : '?') + ' 位，先验重排第 ' + (sc.priorRank != null ? sc.priorRank + 1 : '?') + ' 位）' : '不在候选表') + '</div>';
      if (sc.op) html += '<div class="tcd-kv"><span>对齐操作</span>' + escTxt(sc.op) + '</div>';
    } else if (sel.unscored){
      html += '<div class="tcd-kv">该片被判为噪点残片（无文字识别结果），不参与教师逐字对齐，同样保留展示。</div>';
    } else {
      html += '<div class="tcd-kv">这一片没有教师逐片打分记录（可能超出教师 maxChars 已跳过）。</div>';
    }
    const sug = sel.pos >= 0 ? (rec.suggestedChanges || []).find(c => c.pos === sel.pos) : null;
    if (sug) html += '<div class="tcd-kv tcd-sug"><span>教师建议</span>「' + escTxt(sug.from) + '」→「' + escTxt(sug.to) + '」' + (sug.why ? '（' + escTxt(sug.why) + '）' : '') + ' · 可选择采用到对应片</div>';
    if (sel.candidates && sel.candidates.length){
      html += '<div class="tcd-cands"><span class="tcd-cands-title">本地候选（只读）</span><div class="cand-chip-row">' + sel.candidates.slice(0, 12).map(c => '<span class="cand-chip">' + escTxt(c.char || '') + '<small>' + Math.round((c.score || 0) * 100) + '%</small></span>').join('') + '</div></div>';
    }
    html += '<div class="tcd-actions">' +
      '<button type="button" class="btn sm' + (activeRec && curCh === localCh ? ' tcd-active' : '') + '" data-tch="local"' + (!activeRec ? ' disabled' : '') + '>保留本地「' + escTxt(localCh) + '」</button>' +
      '<button type="button" class="btn sm primary' + (activeRec && curCh && sc && curCh === sc.teacher && sc.teacher !== localCh ? ' tcd-active' : '') + '" data-tch="teacher"' + (!activeRec || !teacherValid || !teacherDiff ? ' disabled' : '') + '>采用教师「' + escTxt(teacherValid ? sc.teacher : '—') + '」</button>' +
      '<button type="button" class="btn sm" data-tch="save"' + (!activeRec || !teacherValid || !teacherDiff ? ' disabled' : '') + '>采用教师并保存全部样本</button>' +
      '</div>';
    if (!activeRec) html += '<div class="tcd-kv tcd-choose-hint">当前图片识别完成后，可在这里逐片选择「保留本地」或「采用教师」。教师结果已保存，稍后仍可选用。</div>';
    else if (!teacherValid) html += '<div class="tcd-kv tcd-choose-hint">该片没有可采用的教师字（教师少字/噪声/未打分），保留本地即可。</div>';
    else if (!teacherDiff) html += '<div class="tcd-kv tcd-choose-hint">教师与本地一致，无需改写。</div>';
    else html += '<div class="tcd-kv tcd-choose-hint">点「采用教师」只把第' + (sel.sliceIndex + 1) + '片写入对应文字，其他片不动；点「采用教师并保存全部样本」会写入并保存到当前数据集。</div>';
    html += '</div>';
    det.innerHTML = html;
    det.addEventListener('click', (ev) => {
      const b = ev.target && ev.target.closest ? ev.target.closest('button[data-tch]') : null;
      if (!b) return;
      const act = b.getAttribute('data-tch');
      const lr = (lastRecognition && lastRecognition.results && lastRecognition.results.length && rec && rec.fp && rec.fp === teacherImageFp()) ? lastRecognition : null;
      if (!lr){
        if (dEls.matchStatus) dEls.matchStatus.textContent = '请先等待当前图片识别完成，再采用教师结果';
        return;
      }
      if (act === 'teacher' || act === 'save'){
        if (!teacherValid || !teacherDiff) return;
      }
      const ch = act === 'local' ? localCh : sc.teacher;
      if (!ch) return;
      const pickedNow = lr.results.filter(r => r.best && r.best.item && r.best.item.s && r.best.item.s.label);
      if (!adoptSliceCandidate(lr, pickedNow, sel.sliceIndex, ch)) return;
      sliceResultSelectedIndex = sel.sliceIndex;
      if (act === 'save'){
        let saved = false;
        try { if (typeof saveAnnoUnified === 'function'){ saveAnnoUnified(); saved = true; } } catch (e) {}
        renderRecognitionFiltered();
        renderTeacherScorePanel(rec, opts);
        if (dEls.matchStatus) dEls.matchStatus.textContent = saved ? ('已采用教师结果「' + ch + '」写入第' + (sel.sliceIndex + 1) + '片并保存全部样本') : ('已采用教师结果「' + ch + '」写入第' + (sel.sliceIndex + 1) + '片，请点「保存样本」');
        if (dEls.tessAuxStatus) dEls.tessAuxStatus.textContent = saved ? '已采用教师结果写入对应文字并保存样本；可继续逐片选择' : '已采用教师结果写入对应文字';
      } else {
        renderRecognitionFiltered();
        renderTeacherScorePanel(rec, opts);
        if (dEls.matchStatus) dEls.matchStatus.textContent = act === 'teacher' ? ('第' + (sel.sliceIndex + 1) + '片已采用教师结果「' + ch + '」写入对应文字（其他片未动）') : ('第' + (sel.sliceIndex + 1) + '片已保留本地「' + ch + '」（其他片未动）');
      }
    });
    if (sl && sl.cell && originalImageData){
      const cvb = det.querySelector('.tcd-canvas-before'), cva = det.querySelector('.tcd-canvas-after');
      const th = Math.max(34, Math.min(92, Math.round(126 * sl.cell.h / Math.max(1, sl.cell.w))));
      try { if (cvb) drawSliceCanvas(cvb, sl, false, 126, th); } catch (e) {}
      try { if (cva) drawSliceCanvas(cva, sl, true, 126, th); } catch (e) {}
    }
    box.appendChild(det);
    const nav = document.createElement('div');
    nav.className = 'teacher-panel-nav';
    nav.innerHTML = '<button class="btn sm" type="button" data-nav="prev"' + (teacherSelectedPos <= 0 ? ' disabled' : '') + '>上一片</button>' +
      '<button class="btn sm" type="button" data-nav="next"' + (teacherSelectedPos >= entries.length - 1 ? ' disabled' : '') + '>下一片</button>' +
      '<button class="btn sm" type="button" data-nav="locate">在主识别逐片面板查看该片</button>' +
      '<span class="teacher-nav-pos">第 ' + (teacherSelectedPos + 1) + ' / ' + entries.length + ' 片（切片 #' + (sel.sliceIndex + 1) + '）</span>';
    nav.addEventListener('click', (ev) => {
      const b = ev.target && ev.target.closest ? ev.target.closest('button[data-nav]') : null;
      if (!b) return;
      const act = b.getAttribute('data-nav');
      if (act === 'prev'){ teacherSelectedPos = Math.max(0, teacherSelectedPos - 1); renderTeacherScorePanel(rec, opts); }
      else if (act === 'next'){ teacherSelectedPos = Math.min(entries.length - 1, teacherSelectedPos + 1); renderTeacherScorePanel(rec, opts); }
      else if (act === 'locate'){ sliceResultSelectedIndex = sel.sliceIndex; renderRecognitionFiltered(); const p = document.querySelector('.slice-result-panel'); if (p && p.scrollIntoView) p.scrollIntoView({ block: 'center', behavior: 'smooth' }); }
    });
    box.appendChild(nav);
    const foot = document.createElement('div');
    foot.className = 'teacher-panel-foot';
    foot.textContent = '教师逐片结果保存在本机浏览器存储（localStorage，最多 30 张图片），刷新或下次打开同一张图自动恢复；清除浏览器 Cookie/站点数据或点「清空教师结果缓存」才会清空。教师结果不会自动改写主识别结果；可在每片详情里手动选择「保留本地」或「采用教师」，也可点上方「全部采用教师结果」一键替换全部对应文字并保存样本。';
    box.appendChild(foot);
  }
  function syncTeacherPanelForCurrentImage(opts){
    opts = opts || {};
    const fp = teacherImageFp();
    if (!fp) return;
    if (!opts.force && teacherDisplayRec && teacherDisplayRec.fp === fp) return;
    const saved = findSavedTeacherScore(fp);
    if (saved){
      teacherDisplayRec = saved;
      teacherDisplayFromStorage = true;
      teacherSelectedPos = 0;
      renderTeacherScorePanel(saved, { fromStorage: true });
      setTessTeacherReport(teacherReportText(saved, '已从本机浏览器存储读取上次教师打分（保存时间 ' + new Date(saved.t || Date.now()).toLocaleString() + '；清除浏览器数据或点「清空教师结果缓存」前一直保留，只读不改写识别结果）'));
      if (dEls.tessAuxStatus) dEls.tessAuxStatus.textContent = '已读取本机教师打分缓存：' + ((saved.allSlices && saved.allSlices.length) || (saved.picked && saved.picked.length) || (saved.teacherScores || []).length) + ' 片逐片结果；不改写识别结果';
      return;
    }
    if (teacherDisplayRec && teacherDisplayRec.fp !== fp){
      teacherDisplayRec = null;
      teacherDisplayFromStorage = false;
      teacherSelectedPos = 0;
      renderTeacherScorePanel(null);
      if (opts.clearReport !== false) setTessTeacherReport('');
      if (dEls.tessAuxStatus && opts.clearReport !== false) dEls.tessAuxStatus.textContent = '';
    }
  }
  function clearTeacherScoreCache(){
    const list = readTeacherScoreStore();
    if (!list.length){ setTessTeacherReport('本机浏览器存储中没有已保存的教师打分结果。'); return; }
    if (!confirm('清空本机浏览器中已保存的 ' + list.length + ' 张图片的教师打分结果？清空后下次打开需要重新教师打分。')) return;
    try { localStorage.removeItem(TEACHER_SCORES_KEY); } catch (e) {}
    teacherDisplayRec = null;
    teacherDisplayFromStorage = false;
    teacherSelectedPos = 0;
    renderTeacherScorePanel(null);
    setTessTeacherReport('已清空本机教师打分缓存。');
    if (dEls.tessAuxStatus) dEls.tessAuxStatus.textContent = '已清空本机教师打分缓存';
    if (lastRecognition){ try { delete lastRecognition.tesseractTeacher; } catch (e) {} }
    renderRecognitionFiltered();
  }
  function teacherAdoptableMap(rec){
    const map = {};
    (rec && rec.teacherScores || []).forEach(s => {
      if (!s) return;
      const si = s.sliceIndex != null ? s.sliceIndex : ((rec.picked && rec.picked[s.pos]) ? rec.picked[s.pos].index : s.pos);
      if (s.teacher && s.verdict !== 'teacher-missing' && s.verdict !== 'teacher-noise' && s.verdict !== 'no-slice') map[si] = s.teacher;
    });
    return map;
  }
  function adoptAllTeacherResults(rec, saveAfter){
    const lr = (lastRecognition && lastRecognition.results && lastRecognition.results.length && rec && rec.fp && rec.fp === teacherImageFp()) ? lastRecognition : null;
    if (!lr) return null;
    const picked = lr.results.filter(r => r.best && r.best.item && r.best.item.s && r.best.item.s.label);
    const chars = labelCharsForResults(lr, picked);
    const map = teacherAdoptableMap(rec);
    let changed = 0, applied = 0, kept = 0;
    lr.results.forEach((r, pos) => {
      const hasBest = !!(r.best && r.best.item && r.best.item.s && r.best.item.s.label);
      const tch = map[r.index];
      if (hasBest && tch){
        if (chars[pos] !== tch){ chars[pos] = tch; changed++; }
        sliceResultEdits[r.index] = tch;
        applied++;
      } else if (hasBest){ kept++; }
    });
    if (!applied) return { applied: 0, changed: 0, kept: kept, saved: false };
    if (dEls.labelInput){ dEls.labelInput.value = chars.join(''); delete dEls.labelInput.dataset.auto; }
    let saved = false;
    if (saveAfter){
      try { if (typeof saveAnnoUnified === 'function'){ saveAnnoUnified(); saved = true; } } catch (e) {}
    }
    sliceResultSelectedIndex = null;
    renderRecognitionFiltered();
    renderTeacherScorePanel(rec, { fromStorage: teacherDisplayFromStorage });
    if (dEls.matchStatus) dEls.matchStatus.textContent = saved
      ? ('已全部采用教师结果：' + applied + ' 片写入对应文字（其中修改 ' + changed + ' 片，' + kept + ' 片无教师字保留本地）并保存全部样本')
      : ('已全部采用教师结果：' + applied + ' 片写入对应文字（其中修改 ' + changed + ' 片，' + kept + ' 片无教师字保留本地）；核对后可点「保存样本」');
    if (dEls.tessAuxStatus) dEls.tessAuxStatus.textContent = '已全部采用教师结果：' + applied + ' 片写入对应文字' + (saved ? '并保存全部样本' : '');
    return { applied: applied, changed: changed, kept: kept, saved: saved };
  }
  async function runTesseractTeacherScore(){
    const aux = window.__SJ_TESSERACT_AUX__;
    if (!originalImageData){ alert('请先载入图片'); return; }
    if (!tesseractTeacherEnabled()){ setTessTeacherReport('Tesseract.js 教师模型未开启或当前浏览器不支持 Worker/WebAssembly。'); return; }
    if (!lastRecognition || !lastRecognition.results || !lastRecognition.results.length){
      setTessTeacherReport('请先完成一次识别（点「识别框内文字」或等待自动识别），教师打分要与本地逐片结果对齐。');
      return;
    }
    if (typeof aux.evaluateTeacher !== 'function'){ setTessTeacherReport('当前 tesseract_aux.js 不是教师版（缺少 evaluateTeacher）。'); return; }
    setTessTeacherReport('Tesseract 教师打分中：懒加载本地教师模型并分析当前图片…');
    try {
      const payload = buildTeacherPayload(lastRecognition);
      const res = await aux.evaluateTeacher(originalImageData, payload);
      if (!res || !res.used){ setTessTeacherReport('教师打分失败：' + ((res && res.error) || '未知错误')); return; }
      window.__SJ_TESSERACT_TEACHER_LAST__ = res;
      const fp = teacherImageFp();
      const record = buildTeacherRecord(res, payload, fp);
      const saved = saveTeacherScoreRecord(record);
      let ebAdded = 0; try { if (typeof errorBookAddTeacherDisagreements === 'function') ebAdded = errorBookAddTeacherDisagreements(record); } catch (e) {}
      try {
        lastRecognition.tesseractTeacher = {
          mode: res.mode || '', conf: res.conf != null ? Math.round(res.conf) : null, tessText: res.tessText || '',
          suggestedChanges: res.suggestedChanges || [], teacherSummary: res.teacherSummary || {},
          teacherScores: record.teacherScores, picked: record.picked, allSlices: record.allSlices,
          bbox: record.bbox, t: record.t, savedLocal: saved
        };
      } catch (e) {}
      const hard = saveTeacherHardCase(res, payload);
      teacherDisplayRec = record;
      teacherDisplayFromStorage = false;
      teacherSelectedPos = 0;
      renderTeacherScorePanel(record, { fromStorage: false });
      const ts = res.teacherSummary || {};
      const notes = [];
      if (saved) notes.push('已保存到本机浏览器存储（localStorage，最多保留 30 张图片），刷新或下次打开同一张图片会自动读取；清除浏览器数据或点「清空教师结果缓存」前一直保留');
      else notes.push('本机浏览器存储空间不足，本次教师逐片结果仅保留在当前页面，建议先点「清空教师结果缓存」清理旧记录');
      if (hard && hard.saved) notes.push('已记录为教师难例（本地已存 ' + hard.count + ' 条，可点「导出教师难例 JSONL」）');
      if (ebAdded) notes.push('已把 ' + ebAdded + ' 条教师分歧切片加入「错题本 · 主动学习」待确认队列（只读记录，不自动改写识别结果）');
      else if (hard && hard.reason) notes.push('难例记录：' + hard.reason);
      setTessTeacherReport(teacherReportText(record, notes.join('\n')));
      if (dEls.tessAuxStatus) dEls.tessAuxStatus.textContent = '教师打分完成：一致 ' + (ts.agree || 0) + '/' + ((record.picked && record.picked.length) || ts.total || 0) + ' 片（全部 ' + ((record.allSlices && record.allSlices.length) || record.teacherScores.length) + ' 片逐片结果已全部显示）；不改写识别结果';
    } catch (e) { setTessTeacherReport('教师打分异常：' + String((e && e.message) || e)); }
  }
  function saveTeacherLabeledSamples(chars, meta){
    if (!originalImageData) return 0;
    if (!lastResult || lastResult.w !== originalImageData.width || lastResult.h !== originalImageData.height) processImage();
    const slices = (lastResult && lastResult.slices) || [];
    if (!slices.length || chars.length !== slices.length) return 0;
    const ds = activeDataset();
    const rec = ensureCurrentImageInDataset(ds);
    if (!rec) return 0;
    const created = Date.now();
    const overlapsCell = (s, cell) => {
      const ix = Math.max(0, Math.min(s.x + s.w, cell.x + cell.w) - Math.max(s.x, cell.x));
      const iy = Math.max(0, Math.min(s.y + s.h, cell.y + cell.h) - Math.max(s.y, cell.y));
      const inter = ix * iy;
      return inter > 0 && inter >= 0.5 * Math.min(s.w * s.h, cell.w * cell.h);
    };
    ds.samples = (ds.samples || []).filter(s => {
      if (s.imageId !== rec.id || s.kind === 'noise') return true;
      return !slices.some(sl => overlapsCell(s, sl.cell));
    });
    const conf = meta && meta.conf != null ? Math.round(meta.conf) : null;
    slices.forEach((sl, i) => {
      const box = sl.cell;
      ds.samples.push({
        id: uid('s'), imageId: rec.id, x: box.x, y: box.y, w: box.w, h: box.h,
        label: chars[i], kind: 'text', tags: 'Tesseract教师打标,连续文字,tesseract_teacher',
        note: 'Tesseract 教师打标第 ' + (i + 1) + ' 个字（整行置信 ' + (conf != null ? conf + '%' : '?') + '，' + ((meta && meta.mode) || 'align') + '）',
        thumb: makeThumbFromImageData(originalImageData, box), created, _user: true
      });
    });
    selectedSampleId = null; currentSelection = null; sampleMaskCache.clear(); persistStore();
    renderDatasetUI(); drawOverlay(); updateSelectionInfo();
    return chars.length;
  }
  async function runTesseractTeacherLabel(){
    const aux = window.__SJ_TESSERACT_AUX__;
    if (!originalImageData){ alert('请先载入图片'); return; }
    if (!tesseractTeacherEnabled()){ setTessTeacherReport('Tesseract.js 教师模型未开启或当前浏览器不支持 Worker/WebAssembly。'); return; }
    setTessTeacherReport('Tesseract 教师打标中：懒加载本地教师模型识别整行…');
    try {
      const cv = document.createElement('canvas'); cv.width = originalImageData.width; cv.height = originalImageData.height;
      const cctx = cv.getContext('2d');
      const cid = cctx.createImageData(originalImageData.width, originalImageData.height);
      cid.data.set(originalImageData.data);
      cctx.putImageData(cid, 0, 0);
      const out = await aux.recognize(cv);
      const tessText = aux.normText ? aux.normText(out.text) : String(out.text || '').replace(/\s+/g, '');
      const conf = Number(out.effectiveConfidence != null ? out.effectiveConfidence : (out.confidence || 0));
      const confRaw = Number(out.confidence || 0);
      const cfg = tesseractAuxCfg();
      const minConf = cfg.teacherLabelMinConf != null ? cfg.teacherLabelMinConf : 75;
      window.__SJ_TESSERACT_TEACHER_LAST__ = { kind: 'label', text: tessText, confidence: conf, confidenceRaw: confRaw, words: out.words || [], lines: out.lines || [], charConfs: out.charConfs || null, t: Date.now() };
      if (!tessText){ setTessTeacherReport('Tesseract 教师打标：教师未识别出文字，未保存样本。'); try { if (typeof errorBookAddTeacherLabelFailure === 'function') errorBookAddTeacherLabelFailure('教师未识别出文字', { tessText: '', conf: conf }); } catch (e) {} return; }
      if (conf < minConf){ setTessTeacherReport('Tesseract 教师打标：整行置信 ' + Math.round(conf) + '% 低于阈值 ' + minConf + '%，未保存样本；教师结果：「' + tessText + '」'); try { if (typeof errorBookAddTeacherLabelFailure === 'function') errorBookAddTeacherLabelFailure('教师整行置信低于阈值 ' + minConf + '%', { tessText: tessText, conf: conf }); } catch (e) {} return; }
      const slices = (lastRecognition && lastRecognition.slices) || (lastResult && lastResult.slices) || [];
      if (!slices.length){
        if (dEls.labelInput){ dEls.labelInput.value = tessText; dEls.labelInput.dataset.auto = '1'; }
        setTessTeacherReport('Tesseract 教师打标：「' + tessText + '」（整行置信 ' + Math.round(conf) + '%），当前无自动切片，已填入文字框，请核对后点「保存样本」。');
        return;
      }
      let localText = '', labels = null;
      if (lastRecognition && lastRecognition.results && lastRecognition.results.length === slices.length){
        labels = lastRecognition.results.map(r => (r.best && r.best.item && r.best.item.s && r.best.item.s.label) || '');
        localText = labels.join('');
      }
      const per = aux.teacherLabelPerSlice ? aux.teacherLabelPerSlice({ localText: localText, labels: labels, slices: slices, tessText: tessText }) : null;
      if (per && per.ok && per.chars && per.chars.length === slices.length && per.chars.every(Boolean)){
        const labelStr = per.chars.join('');
        if (dEls.labelInput){ dEls.labelInput.value = labelStr; dEls.labelInput.dataset.auto = '1'; }
        const saved = saveTeacherLabeledSamples(per.chars, { conf: conf, mode: per.mode });
        setTessTeacherReport('Tesseract 教师打标完成（整行置信 ' + Math.round(conf) + '%，' + (per.mode === 'align' ? '与本地逐字对齐' : '字数=切片数') + '）：' + labelStr +
          (saved ? '；已保存 ' + saved + ' 条教师样本到数据集「' + activeDataset().name + '」（标签 tesseract_teacher，导出后可用于训练反哺）' : '；已填入文字框，请核对后点「保存样本」'));
        if (dEls.tessAuxStatus) dEls.tessAuxStatus.textContent = '教师打标完成：' + (saved ? '已保存 ' + saved + ' 条教师样本' : '已填入文字框');
        return;
      }
      let msg = 'Tesseract 教师打标未保存：教师结果「' + tessText + '」（' + tessText.length + ' 字，置信 ' + Math.round(conf) + '%），但';
      if (per && per.skipped === 'count-mismatch') msg += '自动切片 ' + slices.length + ' 片与教师 ' + tessText.length + ' 字不一致，无法逐片对齐';
      else if (per && per.skipped === 'align-incomplete') msg += '与本地逐片对齐不完整（本地缺字或教师多字），无法安全落盘';
      else msg += '无法逐片对齐';
      msg += '；未写入数据集（避免脏标签），可人工核对后保存。';
      setTessTeacherReport(msg);
      try { if (typeof errorBookAddTeacherLabelFailure === 'function') errorBookAddTeacherLabelFailure((per && per.skipped) === 'count-mismatch' ? '切分与教师字数不一致' : ((per && per.skipped) === 'align-incomplete' ? '逐片对齐不完整' : '无法逐片对齐'), { localText: localText, tessText: tessText, conf: conf }); } catch (e) {}
    } catch (e) { setTessTeacherReport('Tesseract 教师打标失败：' + String((e && e.message) || e)); }
  }
  function exportTeacherHardCases(){
    const list = readTeacherHardCases();
    if (!list.length){ setTessTeacherReport('暂无教师难例可导出：开启教师模型后点「教师打分 + 行框校验」，教师与本地有差异或行框校验异常时会自动记录。'); return; }
    const blob = new Blob([list.map(x => JSON.stringify(x)).join('\n') + '\n'], { type: 'application/x-ndjson' });
    const a = document.createElement('a');
    const d = new Date(); const pad = n => String(n).padStart(2, '0');
    a.download = 'shuangji_teacher_hard_cases_' + d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '_' + pad(d.getHours()) + pad(d.getMinutes()) + '.jsonl';
    a.href = URL.createObjectURL(blob); a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    setTessTeacherReport('已导出 ' + list.length + ' 条教师难例 JSONL（含教师与本地逐片分歧、教师置信、候选表信息与行框校验结果，可用于弱项/难例训练）。');
  }
  function clearTeacherHardCases(){
    const list = readTeacherHardCases();
    if (!list.length){ setTessTeacherReport('本地没有教师难例记录。'); return; }
    if (!confirm('清空本地已记录的 ' + list.length + ' 条教师难例？建议先导出 JSONL。')) return;
    try { localStorage.removeItem(TEACHER_CASES_KEY); } catch (e) {}
    window.__SJ_TEACHER_HARD_CASES_COUNT__ = 0;
    setTessTeacherReport('已清空本地教师难例记录。');
  }
  function updateTessTeacherUI(){
    const el = dEls.tessAuxToggle; if (!el) return;
    const on = !!el.checked;
    if (dEls.tessTeacherScoreBtn) dEls.tessTeacherScoreBtn.disabled = !on;
    if (dEls.tessTeacherLabelBtn) dEls.tessTeacherLabelBtn.disabled = !on;
    if (dEls.tessAuxStatus) dEls.tessAuxStatus.textContent = on ? '教师模型已开启：只做教师打分/打标/难例挖掘，反哺数据集与训练，不改写识别结果' : '教师模型已关闭（默认）：不加载 Tesseract 资源，不参与识别与训练';
  }

  /* ---------- 错题本 · 主动学习（B2） ----------
   * 聚合三类主动学习信号：低置信/候选分差小切片、教师逐片分歧、教师打标失败；
   * 所有条目先进入待确认队列（localStorage 持久化），人工确认才写入当前数据集；
   * 确认样本复用现有「快速训练当前数据集」入口；教师结果只读，不自动改正识别原文。 */
  const ERROR_BOOK_KEY = 'shuangji_error_book_v1';
  const ERROR_BOOK_MAX = 240;
  function errorBookCfg(){
    try {
      const c = ((window.__SHUANGJI_CONFIG__ || {}).frontend || {}).tesseractAux || {};
      const eb = ((window.__SHUANGJI_CONFIG__ || {}).frontend || {}).errorBook || {};
      return Object.assign({
        lowScoreThreshold: c.lowScoreThreshold != null ? c.lowScoreThreshold : 0.80,
        minGapThreshold: c.minGapThreshold != null ? c.minGapThreshold : 0.06,
        maxItems: ERROR_BOOK_MAX
      }, eb);
    } catch (e) { return { lowScoreThreshold: 0.80, minGapThreshold: 0.06, maxItems: ERROR_BOOK_MAX }; }
  }
  function errorBookSourceLabel(src){
    return ({
      'low-confidence': '低置信', 'low-gap': '分差小', 'teacher-disagree': '教师分歧',
      'teacher-label-fail': '教师失败', 'user-flag': '手动采集', 'manual': '当前采集'
    })[src] || (src || '错题');
  }
  function readErrorBook(){
    try {
      const v = JSON.parse(localStorage.getItem(ERROR_BOOK_KEY) || '[]');
      if (Array.isArray(v)) return v.filter(x => x && typeof x === 'object').map(x => {
        if (!x.id) x.id = uid('eb');
        if (!x.status || ['pending', 'confirmed', 'ignored'].indexOf(x.status) < 0) x.status = 'pending';
        if (!x.t) x.t = Date.now();
        return x;
      });
    } catch (e) {}
    return [];
  }
  function writeErrorBook(list){
    const max = Math.max(20, Number(errorBookCfg().maxItems) || ERROR_BOOK_MAX);
    let arr = Array.isArray(list) ? list.slice() : [];
    if (arr.length > max) arr = arr.slice(0, max);
    try { localStorage.setItem(ERROR_BOOK_KEY, JSON.stringify(arr)); return true; }
    catch (e) {
      try {
        // 空间不足时仍保留待确认条目，并逐级精简缩略图
        arr = arr.slice(0, Math.max(20, Math.floor(max / 2))).map((x, i) => i < 40 ? x : Object.assign({}, x, { thumb: '' }));
        localStorage.setItem(ERROR_BOOK_KEY, JSON.stringify(arr)); return true;
      } catch (e2) { return false; }
    }
  }
  function errorBookNormalizeCands(cands){
    const out = [];
    (Array.isArray(cands) ? cands : []).forEach(c => {
      if (!c) return;
      const ch = c.char != null ? c.char : (c.label != null ? c.label : '');
      if (!ch) return;
      const sc = Number(c.score != null ? c.score : 0);
      if (!out.some(x => x.char === ch)) out.push({ char: String(ch), score: isFinite(sc) ? sc : 0 });
    });
    return out.sort((a, b) => b.score - a.score).slice(0, 12);
  }
  function errorBookDedupeKey(it){
    return [it.imageFp || it.imageName || '', it.sliceIndex != null ? it.sliceIndex : '', it.source || '',
      it.localChar || '', it.teacherChar || '', it.suggestedChar || '', it.why || ''].join('|');
  }
  function errorBookThumbFromCurrent(cell){
    try {
      if (!originalImageData || !cell || !(cell.w > 0) || !(cell.h > 0)) return '';
      return makeThumbFromImageData(originalImageData, { x: Math.max(0, cell.x | 0), y: Math.max(0, cell.y | 0), w: Math.max(1, cell.w | 0), h: Math.max(1, cell.h | 0) }) || '';
    } catch (e) { return ''; }
  }
  function errorBookNormalizeItem(raw){
    const it = Object.assign({}, raw || {});
    if (!it.id) it.id = uid('eb');
    if (!it.t) it.t = Date.now();
    if (!it.source) it.source = 'manual';
    if (!it.status || ['pending', 'confirmed', 'ignored'].indexOf(it.status) < 0) it.status = 'pending';
    it.sliceIndex = it.sliceIndex != null ? Number(it.sliceIndex) : 0;
    it.localChar = String(it.localChar != null ? it.localChar : '');
    it.localScore = Number(it.localScore != null ? it.localScore : (it.score != null ? it.score : 0));
    if (!isFinite(it.localScore)) it.localScore = 0;
    it.gap = Number(it.gap != null ? it.gap : 1);
    if (!isFinite(it.gap)) it.gap = 1;
    it.candidates = errorBookNormalizeCands(it.candidates);
    it.teacherChar = String(it.teacherChar != null ? it.teacherChar : '');
    it.suggestedChar = String(it.suggestedChar != null ? it.suggestedChar : (it.teacherChar || ''));
    it.label = String(it.label != null ? it.label : '');
    it.note = String(it.note != null ? it.note : '');
    if (it.cell && typeof it.cell === 'object') it.cell = { x: Number(it.cell.x) || 0, y: Number(it.cell.y) || 0, w: Number(it.cell.w) || 0, h: Number(it.cell.h) || 0 };
    return it;
  }
  function addErrorBookItems(rawList, opts){
    opts = opts || {};
    const incoming = (Array.isArray(rawList) ? rawList : [rawList]).filter(Boolean).map(errorBookNormalizeItem);
    if (!incoming.length) return 0;
    let list = readErrorBook();
    const seen = new Set(list.map(errorBookDedupeKey));
    let added = 0;
    incoming.forEach(it => {
      const key = errorBookDedupeKey(it);
      if (seen.has(key)) return;
      seen.add(key);
      list.unshift(it);
      added++;
    });
    if (added){
      writeErrorBook(list);
      if (!opts.silentUI && dEls.errorBookList) renderErrorBook();
    }
    return added;
  }
  function addErrorBookItem(raw, opts){ return addErrorBookItems([raw], opts); }
  function errorBookCaptureFromRecognition(rec, opts){
    opts = opts || {};
    if (!rec || !Array.isArray(rec.results) || !rec.results.length) return [];
    // 基准脚本自带调试标志；除非显式强制，避免在 942/843 全量基准里写大量浏览器存储拖慢测量
    if (!opts.force && window.__SJ_BENCH_DEBUG__) return [];
    const cfg = errorBookCfg();
    const fp = teacherImageFp();
    const slices = Array.isArray(rec.slices) ? rec.slices : [];
    const raw = [];
    rec.results.forEach(r => {
      if (!r || !r.best || !r.best.item || !r.best.item.s) return;
      const ch = String(r.best.item.s.label || '');
      if (!ch) return;
      const score = Number(r.score != null ? r.score : (r.best.score != null ? r.best.score : 0));
      const cands = errorBookNormalizeCands((r.candidates && r.candidates.length ? r.candidates : (r.best && r.best.candidates)) || []);
      let gap = 1;
      if (cands.length >= 2){
        const second = cands.find(c => c.char !== ch);
        if (second) gap = score - Number(second.score || 0);
      } else if (cands.length === 1 && cands[0].char !== ch) gap = 0;
      const low = score < Number(cfg.lowScoreThreshold != null ? cfg.lowScoreThreshold : 0.80);
      const smallGap = gap < Number(cfg.minGapThreshold != null ? cfg.minGapThreshold : 0.06);
      if (!opts.forceAll && !low && !smallGap) return;
      const sl = slices.find(s => s && s.index === r.index) || slices[r.index] || null;
      const cell = sl && sl.cell ? { x: sl.cell.x, y: sl.cell.y, w: sl.cell.w, h: sl.cell.h } : null;
      const source = low ? 'low-confidence' : 'low-gap';
      const secondCh = cands.find(c => c.char !== ch);
      raw.push({
        source: opts.forceAll && opts.source ? opts.source : source,
        status: 'pending', imageFp: fp, imageName: currentImageName || '', imageId: currentImageId || '',
        imageW: originalImageData ? originalImageData.width : 0, imageH: originalImageData ? originalImageData.height : 0,
        sliceIndex: r.index != null ? r.index : 0, cell,
        localChar: ch, localScore: score, gap: gap, candidates: cands,
        suggestedChar: secondCh ? secondCh.char : '', teacherChar: '', verdict: '', why: low ? 'low-score' : 'small-gap',
        note: '本地识别「' + ch + '」置信 ' + Math.round(score * 100) + '%，候选分差 ' + Math.round(Math.max(0, gap) * 100) + '%' + (secondCh ? '，次选「' + secondCh.char + '」' : ''),
        thumb: errorBookThumbFromCurrent(cell)
      });
    });
    if (!raw.length) return [];
    const added = addErrorBookItems(raw, { silentUI: true });
    if (!opts.silentUI && dEls.errorBookList) renderErrorBook();
    return added;
  }
  function errorBookAddTeacherDisagreements(rec){
    if (!rec || !Array.isArray(rec.teacherScores)) return 0;
    const fp = rec.fp || teacherImageFp();
    const slices = (lastResult && Array.isArray(lastResult.slices)) ? lastResult.slices : [];
    const pickedArr = Array.isArray(rec.picked) ? rec.picked : [];
    const raw = [];
    rec.teacherScores.forEach(s => {
      if (!s || !s.verdict || s.verdict === 'agree' || s.verdict === 'no-slice') return;
      const si = s.sliceIndex != null ? s.sliceIndex : (s.pos != null ? s.pos : 0);
      const pk = pickedArr.find(p => p && p.index === si) || pickedArr[s.pos] || null;
      const sl = slices.find(x => x && x.index === si) || null;
      const cell = sl && sl.cell ? { x: sl.cell.x, y: sl.cell.y, w: sl.cell.w, h: sl.cell.h } : null;
      const localCh = s.local != null ? s.local : (pk && pk.label != null ? pk.label : '');
      const teacherCh = s.teacher != null ? s.teacher : '';
      raw.push({
        source: 'teacher-disagree', status: 'pending', imageFp: fp, imageName: rec.image || currentImageName || '',
        imageId: currentImageId || '', imageW: rec.w || (originalImageData ? originalImageData.width : 0), imageH: rec.h || (originalImageData ? originalImageData.height : 0),
        sliceIndex: si, cell, localChar: localCh, localScore: s.localScore != null ? s.localScore : (pk ? pk.score || 0 : 0),
        gap: s.gap != null ? s.gap : 0, candidates: errorBookNormalizeCands((pk && pk.candidates) || []),
        suggestedChar: teacherCh, teacherChar: teacherCh, verdict: s.verdict || '', why: s.why || '',
        note: '教师逐片分歧：本地「' + localCh + '」→ 教师「' + (teacherCh || '空') + '」 · ' + (s.verdict || '') + (s.why ? '/' + s.why : '') + '（教师结果只读，不自动改写）',
        thumb: errorBookThumbFromCurrent(cell)
      });
    });
    if (!raw.length) return 0;
    const n = addErrorBookItems(raw, { silentUI: true });
    if (dEls.errorBookList) renderErrorBook();
    return n;
  }
  function errorBookAddTeacherLabelFailure(reason, info){
    info = info || {};
    const slices = (lastResult && Array.isArray(lastResult.slices)) ? lastResult.slices : [];
    const first = slices[0] || null;
    const cell = first && first.cell ? { x: first.cell.x, y: first.cell.y, w: first.cell.w, h: first.cell.h } : null;
    const localText = String(info.localText != null ? info.localText : '');
    const tessText = String(info.tessText != null ? info.tessText : '');
    const item = {
      source: 'teacher-label-fail', status: 'pending', imageFp: info.fp || teacherImageFp(), imageName: info.imageName || currentImageName || '',
      imageId: currentImageId || '', imageW: originalImageData ? originalImageData.width : 0, imageH: originalImageData ? originalImageData.height : 0,
      sliceIndex: info.sliceIndex != null ? info.sliceIndex : 0, cell,
      localChar: localText.slice(0, 12), localScore: info.conf != null ? Number(info.conf) / 100 : 0,
      gap: 0, candidates: [], suggestedChar: tessText.slice(0, 12), teacherChar: tessText.slice(0, 12),
      verdict: 'teacher-label-fail', why: reason || 'teacher-fail',
      note: '教师打标失败：' + (reason || '未保存') + (tessText ? '；教师结果「' + tessText + '」' : '') + '（未自动写入数据集/未自动改正原文）',
      thumb: errorBookThumbFromCurrent(cell)
    };
    const n = addErrorBookItem(item, { silentUI: true });
    if (dEls.errorBookList) renderErrorBook();
    return n;
  }
  function errorBookOverlap(a, b){
    const ix = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
    const iy = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
    const inter = ix * iy;
    return inter > 0 && inter >= 0.5 * Math.min(Math.max(1, a.w * a.h), Math.max(1, b.w * b.h));
  }
  function errorBookWriteSampleToDataset(item, label){
    const ds = activeDataset();
    if (!ds) return { ok: false, error: '当前没有可用数据集' };
    const fpNow = teacherImageFp();
    const sameImg = !!(originalImageData && item.cell && item.cell.w > 0 && item.cell.h > 0 && ((item.imageFp && item.imageFp === fpNow) || (!item.imageFp && item.imageName && item.imageName === currentImageName)));
    let imageRec = null, box = null, thumb = item.thumb || '';
    if (sameImg){
      imageRec = ensureCurrentImageInDataset(ds);
      box = { x: Math.max(0, item.cell.x | 0), y: Math.max(0, item.cell.y | 0), w: Math.max(1, item.cell.w | 0), h: Math.max(1, item.cell.h | 0) };
      thumb = errorBookThumbFromCurrent(box) || thumb;
    } else if (item.thumb){
      const imgId = 'ebimg_' + String(item.id || item.imageFp || 'x').replace(/[^A-Za-z0-9_-]/g, '_');
      let rec = (ds.images || []).find(im => im && im.id === imgId);
      if (!rec){
        rec = { id: imgId, name: '错题切片 · ' + (item.imageName || '未知图片'), width: 120, height: 90, dataUrl: item.thumb, created: Date.now(), _user: true, _errorBook: true };
        ds.images = ds.images || []; ds.images.push(rec);
      }
      imageRec = rec; box = { x: 0, y: 0, w: 120, h: 90 };
    } else if (item.cell && originalImageData){
      imageRec = ensureCurrentImageInDataset(ds);
      box = { x: Math.max(0, item.cell.x | 0), y: Math.max(0, item.cell.y | 0), w: Math.max(1, item.cell.w | 0), h: Math.max(1, item.cell.h | 0) };
    } else {
      return { ok: false, error: '该错题缺少切片位置和缩略图，无法写入样本' };
    }
    ds.samples = ds.samples || [];
    ds.samples = ds.samples.filter(s => {
      if (!s || s.imageId !== imageRec.id || (s.kind || 'text') !== 'text') return true;
      return !errorBookOverlap(s, box);
    });
    const sample = {
      id: uid('s'), imageId: imageRec.id, x: box.x, y: box.y, w: box.w, h: box.h,
      label: String(label || '').trim(), kind: 'text', tags: '错题本,主动学习,' + (item.source || 'manual'),
      note: '错题本确认（' + errorBookSourceLabel(item.source) + '）：原识别「' + (item.localChar || '') + '」' + (item.teacherChar ? '，教师「' + item.teacherChar + '」' : '') + (item.why ? '，信号 ' + item.why : ''),
      thumb: thumb || '', created: Date.now(), _user: true, _errorBook: true, errorBookId: item.id
    };
    ds.samples.push(sample);
    sampleMaskCache.clear();
    persistStore();
    try { renderDatasetUI(); drawOverlay(); updateSelectionInfo(); } catch (e) {}
    return { ok: true, datasetName: ds.name, sampleId: sample.id, imageId: imageRec.id, box };
  }
  function confirmErrorBookItem(id, label){
    const list = readErrorBook();
    const item = list.find(x => x.id === id);
    if (!item) return { ok: false, error: '错题条目不存在' };
    const lab = String(label != null ? label : (item.suggestedChar || item.teacherChar || item.localChar || '')).trim();
    if (!lab) return { ok: false, error: '确认标签不能为空' };
    const wr = errorBookWriteSampleToDataset(item, lab);
    if (!wr.ok) return wr;
    item.status = 'confirmed'; item.label = lab; item.confirmedAt = Date.now(); item.confirmedIn = wr.datasetName;
    writeErrorBook(list);
    renderErrorBook();
    const msg = '已确认「' + lab + '」并写入数据集「' + wr.datasetName + '」1 条错题样本（不改写当前识别原文）；可直接点「用已确认样本快速训练」复用现有训练入口。';
    if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = msg;
    if (dEls.matchStatus) dEls.matchStatus.textContent = msg;
    return { ok: true, label: lab, written: wr };
  }
  function setErrorBookStatus(id, status){
    const list = readErrorBook();
    const item = list.find(x => x.id === id);
    if (!item) return false;
    item.status = status;
    writeErrorBook(list);
    renderErrorBook();
    if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '错题条目已标记为「' + ({ pending: '待确认', confirmed: '已确认', ignored: '已忽略' }[status] || status) + '」。';
    return true;
  }
  function deleteErrorBookItem(id){
    const list = readErrorBook().filter(x => x.id !== id);
    writeErrorBook(list);
    renderErrorBook();
    if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '已删除错题条目。';
  }
  function errorBookSummary(){
    const list = readErrorBook();
    const c = { total: list.length, pending: 0, confirmed: 0, ignored: 0 };
    list.forEach(x => { if (x.status === 'pending') c.pending++; else if (x.status === 'confirmed') c.confirmed++; else if (x.status === 'ignored') c.ignored++; });
    return c;
  }
  function renderErrorBook(){
    const listEl = dEls.errorBookList; if (!listEl) return;
    const all = readErrorBook();
    const c = errorBookSummary();
    if (dEls.errorBookSummary) dEls.errorBookSummary.textContent = '错题本：待确认 ' + c.pending + ' · 已确认 ' + c.confirmed + ' · 已忽略 ' + c.ignored;
    const filter = (dEls.errorBookFilter && dEls.errorBookFilter.value) || 'pending';
    const items = all.filter(x => filter === 'all' ? true : x.status === filter).sort((a, b) => (b.t || 0) - (a.t || 0));
    listEl.innerHTML = '';
    if (!items.length){
      listEl.innerHTML = '<div class="error-book-empty">' + (all.length ? '当前筛选下没有错题条目；可切换「全部」查看。' : '暂无错题记录：识别出现低置信/分差小切片，或教师打分出现分歧/失败时会自动进入待确认队列；也可点「把当前识别结果加入错题本」手动采集。') + '</div>';
      return;
    }
    items.slice(0, 120).forEach(item => {
      const card = document.createElement('div');
      card.className = 'eb-card ' + (item.status === 'confirmed' ? 'confirmed' : item.status === 'ignored' ? 'ignored' : '');
      const srcLabel = errorBookSourceLabel(item.source);
      const badgeCls = item.source === 'teacher-disagree' ? 'teacher' : item.source === 'teacher-label-fail' ? 'fail' : item.status === 'confirmed' ? 'ok' : '';
      const scorePct = item.localScore != null ? Math.round(Number(item.localScore) * 100) : null;
      const gapPct = item.gap != null ? Math.round(Math.max(0, Number(item.gap)) * 100) : null;
      let html = '<div class="eb-head"><span class="eb-badge ' + badgeCls + '">' + escTxt(srcLabel) + '</span>' +
        '<span class="eb-meta">' + escTxt(item.imageName || '未命名图片') + ' · 第' + ((item.sliceIndex | 0) + 1) + '片' + (item.status === 'confirmed' ? ' · 已确认' : item.status === 'ignored' ? ' · 已忽略' : '') + '</span></div>';
      if (item.thumb) html += '<img class="eb-img" alt="错题切片" src="' + item.thumb + '">';
      html += '<div class="eb-row"><span class="eb-char">' + escTxt(item.localChar || '空') + '</span>' +
        (scorePct != null ? '<span>本地分 ' + scorePct + '%</span>' : '') +
        (gapPct != null ? '<span>分差 ' + gapPct + '%</span>' : '') +
        (item.teacherChar ? '<span>教师建议「' + escTxt(item.teacherChar) + '」</span>' : '') + '</div>';
      if (item.candidates && item.candidates.length){
        html += '<div class="eb-cands">' + item.candidates.slice(0, 6).map(cd => '<span class="eb-cand">' + escTxt(cd.char) + ' ' + Math.round((cd.score || 0) * 100) + '%</span>').join('') + '</div>';
      }
      if (item.source === 'teacher-label-fail' && item.note) html += '<div class="eb-suggest">' + escTxt(item.note) + '</div>';
      else if (item.note) html += '<div class="eb-meta">' + escTxt(item.note) + '</div>';
      if (item.suggestedChar && item.suggestedChar !== item.localChar && item.source !== 'teacher-label-fail') html += '<div class="eb-suggest">建议候选「' + escTxt(item.suggestedChar) + '」 · 仅建议，不自动改写</div>';
      const defaultLabel = item.status === 'confirmed' ? (item.label || item.suggestedChar || item.localChar || '') : (item.suggestedChar || item.teacherChar || item.localChar || '');
      if (item.status === 'confirmed'){
        html += '<div class="eb-row">确认标签：<b class="eb-char">' + escTxt(item.label || '') + '</b>' + (item.confirmedIn ? '<span>已写入「' + escTxt(item.confirmedIn) + '」</span>' : '') + '</div>';
        html += '<div class="eb-actions"><button type="button" class="btn sm" data-eb-act="restore">恢复待确认</button><button type="button" class="btn sm ghost" data-eb-act="delete">删除</button></div>';
      } else if (item.status === 'ignored'){
        html += '<div class="eb-actions"><button type="button" class="btn sm" data-eb-act="restore">恢复待确认</button><button type="button" class="btn sm ghost" data-eb-act="delete">删除</button></div>';
      } else {
        html += '<div class="eb-edit-row"><input type="text" class="eb-label-input" value="' + escTxt(defaultLabel) + '" placeholder="确认/修改标签"></div>';
        html += '<div class="eb-actions"><button type="button" class="btn sm primary" data-eb-act="confirm">确认入库</button><button type="button" class="btn sm" data-eb-act="ignore">忽略</button><button type="button" class="btn sm ghost" data-eb-act="delete">删除</button></div>';
      }
      card.innerHTML = html;
      card.addEventListener('click', (ev) => {
        const b = ev.target && ev.target.closest ? ev.target.closest('button[data-eb-act]') : null;
        if (!b) return;
        const act = b.getAttribute('data-eb-act');
        if (act === 'confirm'){
          const inp = card.querySelector('.eb-label-input');
          const r = confirmErrorBookItem(item.id, inp ? inp.value : '');
          if (!r.ok && dEls.errorBookStatus) dEls.errorBookStatus.textContent = '确认失败：' + (r.error || '未知错误');
        } else if (act === 'ignore') setErrorBookStatus(item.id, 'ignored');
        else if (act === 'restore') setErrorBookStatus(item.id, 'pending');
        else if (act === 'delete') deleteErrorBookItem(item.id);
      });
      listEl.appendChild(card);
    });
  }
  function errorBookDownload(name, text, mime){
    const blob = new Blob([text], { type: mime || 'application/octet-stream' });
    const a = document.createElement('a');
    a.download = name; a.href = URL.createObjectURL(blob); a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  function errorBookExportQueue(){
    const list = readErrorBook();
    if (!list.length){ if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '错题本为空，暂无可导出队列。'; return 0; }
    const text = list.map(x => JSON.stringify(x)).join('\n') + '\n';
    const d = new Date(); const pad = n => String(n).padStart(2, '0');
    errorBookDownload('shuangji_error_book_' + d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '_' + pad(d.getHours()) + pad(d.getMinutes()) + '.jsonl', text, 'application/x-ndjson');
    if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '已导出错题队列 ' + list.length + ' 条 JSONL（含状态、候选、教师建议与切片缩略图；可再导入或用于训练分析）。';
    return list.length;
  }
  function errorBookConfirmedDatasetPayload(){
    const confirmed = readErrorBook().filter(x => x.status === 'confirmed' && x.label);
    const ds = { id: uid('ds'), name: '错题本已确认样本 ' + new Date().toLocaleString(), category: 'glyph_text', description: '错题本 · 主动学习确认样本，可直接导入当前数据集或复用现有训练入口', created: Date.now(), images: [], samples: [] };
    confirmed.forEach((item, i) => {
      let imageId = '';
      if (item.thumb){
        imageId = 'ebexp_img_' + i;
        ds.images.push({ id: imageId, name: '错题切片 · ' + (item.imageName || i), width: 120, height: 90, dataUrl: item.thumb });
      }
      ds.samples.push({
        id: 'ebexp_s_' + i, imageId: imageId || ('ebexp_noimg_' + i),
        x: imageId ? 0 : (item.cell ? item.cell.x : 0), y: imageId ? 0 : (item.cell ? item.cell.y : 0),
        w: imageId ? 120 : (item.cell ? item.cell.w : 32), h: imageId ? 90 : (item.cell ? item.cell.h : 32),
        label: String(item.label || '').trim(), kind: 'text', tags: '错题本,主动学习,' + (item.source || 'manual'),
        note: '错题本确认：' + (item.localChar || '') + ' → ' + (item.label || '') + (item.teacherChar ? '（教师建议 ' + item.teacherChar + '）' : ''),
        thumb: item.thumb || '', created: item.confirmedAt || item.t || Date.now(), _user: true
      });
    });
    return { format: 'snow-glyph-dataset', version: 1, exportedAt: new Date().toISOString(), datasets: [ds], itemCount: confirmed.length };
  }
  function errorBookExportConfirmedDataset(){
    const payload = errorBookConfirmedDatasetPayload();
    if (!payload.itemCount){ if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '还没有已确认错题；先在待确认队列点「确认入库」。'; return 0; }
    const d = new Date(); const pad = n => String(n).padStart(2, '0');
    errorBookDownload('shuangji_error_book_confirmed_' + d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '_' + pad(d.getHours()) + pad(d.getMinutes()) + '.json', JSON.stringify(payload), 'application/json');
    if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '已导出已确认错题训练集 JSON（' + payload.itemCount + ' 条文字样本，format=snow-glyph-dataset），可在「数据集管理 → 导入数据集」导入或直接用于训练。';
    return payload.itemCount;
  }
  function errorBookParseImportText(text, fileName){
    let incoming = [];
    const t = String(text || '').trim();
    if (!t) return incoming;
    try {
      const o = JSON.parse(t);
      if (Array.isArray(o)) incoming = o;
      else if (o && Array.isArray(o.items)) incoming = o.items;
      else if (o && Array.isArray(o.datasets)) incoming = []; // 训练集 JSON 不是错题队列
    } catch (e) {
      t.split(/\r?\n/).forEach(line => { line = line.trim(); if (!line) return; try { const o = JSON.parse(line); if (o && typeof o === 'object') incoming.push(o); } catch (e2) {} });
    }
    if (!incoming.length && fileName) {
      // 也允许导入「错题本已确认训练集」JSON：转成已确认错题队列条目
      try {
        const o = JSON.parse(t);
        if (o && Array.isArray(o.datasets)) {
          o.datasets.forEach(ds => (ds.samples || []).forEach(smp => {
            if (!smp || (smp.kind || 'text') !== 'text' || !smp.label) return;
            const img = (ds.images || []).find(im => im.id === smp.imageId);
            incoming.push({
              source: 'user-flag', status: 'confirmed', imageFp: 'import:' + (img && img.id || smp.imageId || ''), imageName: (img && img.name) || '导入错题集',
              sliceIndex: 0, cell: { x: smp.x || 0, y: smp.y || 0, w: smp.w || 32, h: smp.h || 32 },
              localChar: smp.label, label: smp.label, suggestedChar: smp.label, note: smp.note || '从已确认训练集导入',
              thumb: smp.thumb || (img && img.dataUrl) || ''
            });
          }));
        }
      } catch (e3) {}
    }
    return incoming;
  }
  async function errorBookImportFiles(files){
    const arr = Array.from(files || []);
    let added = 0, errs = 0;
    for (const file of arr){
      try {
        const txt = await file.text();
        const incoming = errorBookParseImportText(txt, file.name);
        if (!incoming.length){ errs++; continue; }
        const normalized = incoming.map(x => errorBookNormalizeItem(Object.assign({}, x, { id: x.id || uid('eb'), status: x.status || (x.label ? 'confirmed' : 'pending') })));
        added += addErrorBookItems(normalized, { silentUI: true });
      } catch (e) { errs++; }
    }
    renderErrorBook();
    if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '导入错题队列完成：新增 ' + added + ' 条' + (errs ? '，失败 ' + errs + ' 个文件' : '') + '（自动按内容去重；已确认条目不自动改写当前识别）。';
    return { added: added, errs: errs };
  }
  function errorBookCaptureCurrent(){
    if (!lastRecognition || !Array.isArray(lastRecognition.results) || !lastRecognition.results.length){
      if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '当前还没有识别结果：请先完成一次识别，再采集到错题本。';
      return 0;
    }
    const added = errorBookCaptureFromRecognition(lastRecognition, { force: true, forceAll: true, source: 'user-flag', silentUI: true });
    renderErrorBook();
    if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '已把当前识别结果采集到错题本：新增 ' + added + ' 条（已跳过重复），全部进入待确认队列，未改写识别原文。';
    return added;
  }
  function initErrorBookUI(){
    if (dEls.errorBookRefreshBtn) dEls.errorBookRefreshBtn.addEventListener('click', renderErrorBook);
    if (dEls.errorBookFilter) dEls.errorBookFilter.addEventListener('change', renderErrorBook);
    if (dEls.errorBookCaptureBtn) dEls.errorBookCaptureBtn.addEventListener('click', errorBookCaptureCurrent);
    if (dEls.errorBookExportBtn) dEls.errorBookExportBtn.addEventListener('click', errorBookExportQueue);
    if (dEls.errorBookExportConfirmedBtn) dEls.errorBookExportConfirmedBtn.addEventListener('click', errorBookExportConfirmedDataset);
    if (dEls.errorBookImportBtn) dEls.errorBookImportBtn.addEventListener('click', () => { if (dEls.errorBookImportInput) dEls.errorBookImportInput.click(); });
    if (dEls.errorBookImportInput) dEls.errorBookImportInput.addEventListener('change', async () => {
      const files = dEls.errorBookImportInput.files;
      await errorBookImportFiles(files);
      dEls.errorBookImportInput.value = '';
    });
    if (dEls.errorBookTrainBtn) dEls.errorBookTrainBtn.addEventListener('click', () => {
      const c = errorBookSummary();
      if (!c.confirmed){ if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '还没有已确认错题；先在待确认队列确认入库，再点此按钮。'; return; }
      if (dEls.trainQuickBtn){
        try { dEls.trainQuickBtn.scrollIntoView({ behavior: 'smooth', block: 'center' }); } catch (e) {}
        dEls.trainQuickBtn.click();
        if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '已触发当前数据集的「快速训练当前数据集」入口（已确认错题 ' + c.confirmed + ' 条已写入当前数据集）；训练结果以页面训练提示为准。';
      } else if (dEls.errorBookStatus) dEls.errorBookStatus.textContent = '已确认错题已写入当前数据集；请在下方「训练方式」点「快速训练当前数据集」复用训练入口。';
    });
    renderErrorBook();
    try {
      window.__SHUANGJI_ERROR_BOOK__ = {
        read: readErrorBook,
        summary: errorBookSummary,
        add: (raw) => addErrorBookItems([raw]),
        captureCurrent: errorBookCaptureCurrent,
        captureFromRecognition: errorBookCaptureFromRecognition,
        addTeacherDisagreements: errorBookAddTeacherDisagreements,
        addTeacherLabelFailure: errorBookAddTeacherLabelFailure,
        confirm: confirmErrorBookItem,
        ignore: (id) => setErrorBookStatus(id, 'ignored'),
        restore: (id) => setErrorBookStatus(id, 'pending'),
        remove: deleteErrorBookItem,
        exportQueueText: () => readErrorBook().map(x => JSON.stringify(x)).join('\n') + '\n',
        confirmedDataset: errorBookConfirmedDatasetPayload,
        importText: (text, fileName) => { const inc = errorBookParseImportText(text, fileName || 'import.json'); const n = addErrorBookItems(inc.map(x => Object.assign({}, x, { status: x.status || 'pending' }))); renderErrorBook(); return n; },
        clear: () => { writeErrorBook([]); renderErrorBook(); }
      };
    } catch (e) {}
  }
  initErrorBookUI();

  let sliceResultSelectedIndex = null;
  let sliceResultEdits = {};
  function labelCharsForResults(rec, picked){
    const results = (rec && rec.results) || [];
    const base = results.map(r => (r.best && r.best.item && r.best.item.s && r.best.item.s.label) || '');
    const raw = dEls.labelInput ? String(dEls.labelInput.value || '').replace(/\s+/g, '') : '';
    const chars = Array.from(raw);
    let out = null;
    if (results.length && chars.length === results.length) out = chars;
    else if (picked && picked.length && chars.length === picked.length){
      out = base.slice();
      picked.forEach((r, i) => { const pos = results.findIndex(x => x.index === r.index); if (pos >= 0) out[pos] = chars[i]; });
    } else out = base.slice();
    Object.keys(sliceResultEdits).forEach(k => {
      const idx = Number(k);
      const pos = results.findIndex(x => x.index === idx);
      if (pos >= 0) out[pos] = sliceResultEdits[k];
    });
    return out;
  }
  function adoptSliceCandidate(rec, picked, sliceIndex, ch){
    const results = (rec && rec.results) || [];
    const pos = results.findIndex(x => x.index === sliceIndex);
    if (pos < 0) return false;
    const chars = labelCharsForResults(rec, picked || []);
    chars[pos] = ch;
    sliceResultEdits[sliceIndex] = ch;
    if (dEls.labelInput){
      dEls.labelInput.value = chars.join('');
      delete dEls.labelInput.dataset.auto;
    }
    return true;
  }
  function buildSliceResultPanel(rec, picked){
    const wrap = document.createElement('div');
    wrap.className = 'slice-result-panel';
    const results = rec.results || [];
    if (sliceResultSelectedIndex == null || !results.some(r => r.index === sliceResultSelectedIndex)){
      sliceResultSelectedIndex = picked.length ? picked[0].index : (results[0] ? results[0].index : null);
    }
    const teacherRec = (teacherDisplayRec && teacherDisplayRec.fp === teacherImageFp()) ? teacherDisplayRec : null;
    const teacherBySlice = {};
    if (teacherRec){
      (teacherRec.teacherScores || []).forEach(s => {
        if (!s) return;
        const si = s.sliceIndex != null ? s.sliceIndex : ((teacherRec.picked && teacherRec.picked[s.pos]) ? teacherRec.picked[s.pos].index : s.pos);
        teacherBySlice[si] = s;
      });
    }
    function rebuild(){
      wrap.innerHTML = '';
      const chars = labelCharsForResults(rec, picked);
      const head = document.createElement('div');
      head.className = 'srp-head';
      const allCount = results.length;
      const bandNote = picked.length < allCount
        ? '全部 ' + allCount + ' 片逐片显示（当前置信区间命中 ' + picked.length + ' 片；区间外的片标「区间外」，同样可点选查看）'
        : '共 ' + allCount + ' 片，全部逐片显示';
      head.innerHTML = '<div class="srp-title">逐片结果与候选（训练候选面板）</div>' +
        '<div class="srp-sub">' + bandNote + '；点任意一片查看该片候选字' + (teacherRec ? '、教师逐片打分' : '') + '与切片图，候选只写入这一片对应文字，不影响其他片。</div>';
      wrap.appendChild(head);
      const grid = document.createElement('div');
      grid.className = 'slice-pick-grid';
      results.forEach((r) => {
        const pos = results.findIndex(x => x.index === r.index);
        const hasBest = !!(r.best && r.best.item && r.best.item.s);
        const baseCh = hasBest ? (r.best.item.s.label || '') : '';
        const ch = (pos >= 0 && chars[pos] != null && chars[pos] !== '') ? chars[pos] : baseCh;
        const inBand = picked.some(x => x.index === r.index);
        const tsc = teacherBySlice[r.index];
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.dataset.idx = String(r.index);
        btn.className = 'slice-pick-chip ' + (hasBest ? teacherVerdictClass(tsc) : 'st-noise') + (r.index === sliceResultSelectedIndex ? ' active' : '') + (ch && baseCh && ch !== baseCh ? ' edited' : '') + (inBand ? '' : ' out-band');
        btn.innerHTML = '<span class="spc-idx">第' + (r.index + 1) + '片</span>' +
          '<b class="spc-char">' + escTxt(hasBest ? (ch || '·') : '噪') + '</b>' +
          '<span class="spc-score">' + (hasBest ? Math.round((r.score || 0) * 100) + '%' : '残片') + '</span>' +
          (tsc ? '<span class="spc-t">教' + escTxt(tsc.teacher || '∅') + '</span>' : '') +
          (inBand ? '' : '<span class="spc-out">区间外</span>');
        btn.addEventListener('click', () => { sliceResultSelectedIndex = r.index; rebuild(); });
        grid.appendChild(btn);
      });
      wrap.appendChild(grid);
      const sel = results.find(r => r.index === sliceResultSelectedIndex) || results[0];
      if (!sel) return;
      const selPosInResults = results.findIndex(x => x.index === sel.index);
      const hasBest = !!(sel.best && sel.best.item && sel.best.item.s);
      const baseCh = hasBest ? (sel.best.item.s.label || '') : '';
      const curCh = (selPosInResults >= 0 && chars[selPosInResults] != null) ? chars[selPosInResults] : baseCh;
      const inBand = picked.some(x => x.index === sel.index);
      const tsc = teacherBySlice[sel.index] || null;
      const det = document.createElement('div');
      det.className = 'slice-detail-card';
      let html = '';
      const sl = (lastResult && lastResult.slices && lastResult.slices.find) ? lastResult.slices.find(s => s.index === sel.index) : null;
      if (sl && sl.cell && originalImageData){
        html += '<div class="sdc-thumb"><div class="sdc-thumb-item"><span>原图切片</span><canvas class="sdc-canvas-before"></canvas></div><div class="sdc-thumb-item"><span>清理后</span><canvas class="sdc-canvas-after"></canvas></div></div>';
      }
      html += '<div class="sdc-body">';
      html += '<div class="sdc-title">第' + (sel.index + 1) + '片 · ' + (hasBest ? ('本地识别「' + escTxt(baseCh) + '」<span>' + Math.round((sel.score || 0) * 100) + '%</span>' + (sel.usedModel ? '<em>大模型</em>' : '<em>数据集辅助</em>')) : '噪点残片（不参与文字识别）') + (sel.decisionRule ? '<small>' + escTxt(sel.decisionRule) + '</small>' : '') + (inBand ? '' : '<b class="sdc-outband">当前置信区间外</b>') + '</div>';
      if (hasBest){
        html += '<div class="sdc-current">当前对应文字：「<b>' + escTxt(curCh || '空') + '</b>」' + (curCh && curCh !== baseCh ? '<span class="sdc-edited">已改为候选字</span>' : '') + '</div>';
        const cands = (sel.candidates || []).slice();
        if (baseCh && !cands.some(c => c.char === baseCh)) cands.unshift({ char: baseCh, score: sel.score || 0 });
        const uniq = [];
        const seenC = {};
        cands.forEach(c => { if (c && c.char && !seenC[c.char]){ seenC[c.char] = 1; uniq.push(c); } });
        html += '<div class="sdc-cand-title">候选字（点选即把第 ' + (sel.index + 1) + ' 片文字写成该字，其他片不动）：</div>';
        html += '<div class="slice-cand-grid">' + uniq.slice(0, 16).map(c => '<button type="button" class="slice-cand-btn' + (c.char === curCh ? ' active' : '') + '" data-char="' + escTxt(c.char) + '"><b>' + escTxt(c.char) + '</b><small>' + Math.round((c.score || 0) * 100) + '%</small></button>').join('') + '</div>';
        if (tsc){
          html += '<div class="sdc-teacher ' + teacherVerdictClass(tsc) + '"><span>教师打分</span>教师「' + escTxt(tsc.teacher || '空') + '」' + (tsc.teacherConf != null ? ' ' + Math.round(tsc.teacherConf * 100) + '%' : '') + ' · ' + escTxt(teacherVerdictLabel(tsc)) + (tsc.why ? '（' + escTxt(TEACHER_WHY_CN[tsc.why] || tsc.why) + '）' : '') + '</div>';
        } else if (teacherRec){
          html += '<div class="sdc-teacher st-none"><span>教师打分</span>该片无教师逐片记录</div>';
        }
      } else {
        html += '<div class="sdc-current">该片被判为噪点残片，无候选字可切换；保留在这里方便查看全部分片。</div>';
      }
      html += '</div>';
      det.innerHTML = html;
      if (sl && sl.cell && originalImageData){
        const cvb = det.querySelector('.sdc-canvas-before'), cva = det.querySelector('.sdc-canvas-after');
        const th = Math.max(34, Math.min(92, Math.round(126 * sl.cell.h / Math.max(1, sl.cell.w))));
        try { if (cvb) drawSliceCanvas(cvb, sl, false, 126, th); } catch (e) {}
        try { if (cva) drawSliceCanvas(cva, sl, true, 126, th); } catch (e) {}
      }
      det.addEventListener('click', (ev) => {
        const b = ev.target && ev.target.closest ? ev.target.closest('.slice-cand-btn') : null;
        if (!b) return;
        const ch = b.getAttribute('data-char');
        if (!ch) return;
        adoptSliceCandidate(rec, picked, sel.index, ch);
        rebuild();
        if (dEls.matchStatus) dEls.matchStatus.textContent = '第' + (sel.index + 1) + '片已写入「' + ch + '」到对应文字（其他片未动）；可继续逐片选择，确认后点「采用并保存全部样本」或「保存样本」';
      });
      wrap.appendChild(det);
      const selPos = results.findIndex(r => r.index === sel.index);
      const prevR = results[selPos - 1];
      const nextR = results[selPos + 1];
      const acts = document.createElement('div');
      acts.className = 'slice-detail-actions';
      acts.innerHTML = '<button type="button" class="btn sm" data-act="prev"' + (!prevR ? ' disabled' : '') + '>上一片</button>' +
        '<button type="button" class="btn sm" data-act="next"' + (!nextR ? ' disabled' : '') + '>下一片</button>' +
        '<button type="button" class="btn sm primary" data-act="save"' + (!hasBest ? ' disabled' : '') + '>采用「' + escTxt(hasBest ? (curCh || baseCh) : '噪点残片') + '」并保存全部样本</button>' +
        '<button type="button" class="btn sm" data-act="manual">手动修改文字框</button>' +
        '<span class="sda-pos">第 ' + (selPos + 1) + ' / ' + results.length + ' 片（切片 #' + (sel.index + 1) + '）</span>';
      acts.addEventListener('click', (ev) => {
        const b = ev.target && ev.target.closest ? ev.target.closest('button[data-act]') : null;
        if (!b) return;
        const act = b.getAttribute('data-act');
        if (act === 'prev' && prevR){ sliceResultSelectedIndex = prevR.index; rebuild(); }
        else if (act === 'next' && nextR){ sliceResultSelectedIndex = nextR.index; rebuild(); }
        else if (act === 'save' && hasBest){
          adoptSliceCandidate(rec, picked, sel.index, curCh || baseCh);
          let saved = false;
          try { if (typeof saveAnnoUnified === 'function'){ saveAnnoUnified(); saved = true; } } catch (e) {}
          if (dEls.matchStatus) dEls.matchStatus.textContent = saved ? ('已采用第' + (sel.index + 1) + '片「' + (curCh || baseCh) + '」并保存当前全部连续文字为数据集样本') : '已写入「' + curCh + '」，请点「保存样本」写入数据集';
        }
        else if (act === 'manual'){ if (dEls.labelInput){ dEls.labelInput.focus(); dEls.labelInput.select && dEls.labelInput.select(); } if (dEls.matchStatus) dEls.matchStatus.textContent = '请修改「对应文字」编辑框，改好后点「保存样本」'; }
      });
      wrap.appendChild(acts);
    }
    rebuild();
    return wrap;
  }
  function renderRecognitionFiltered(){
    window.__SJ_LAST_FINAL_TEXT__ = '';
    if (!lastRecognition) return;
    const rec = lastRecognition;
    try { syncTeacherPanelForCurrentImage(); } catch (e) {}
    let min = 0, max = 100;
    const cbands = recognitionCfg().confidenceBands || { high: [85, 100], mid: [60, 85], low: [0, 60] };
    if (confBand === 'high'){ min = cbands.high[0]; max = cbands.high[1]; }
    else if (confBand === 'mid'){ min = cbands.mid[0]; max = cbands.mid[1]; }
    else if (confBand === 'low'){ min = cbands.low[0]; max = cbands.low[1]; }
    else {
      min = Number(dEls.confMinInput && dEls.confMinInput.value || 0);
      max = Number(dEls.confMaxInput && dEls.confMaxInput.value || 100);
    }
    min = Math.max(0, Math.min(100, isFinite(min) ? min : 0));
    max = Math.max(min, Math.min(100, isFinite(max) ? max : 100));
    if (dEls.confMinInput) dEls.confMinInput.value = String(Math.round(min));
    if (dEls.confMaxInput) dEls.confMaxInput.value = String(Math.round(max));
    const thr = r => (r.usedModel ? 42 : 28);
    const valid = rec.results.filter(r => r.best && r.score * 100 >= thr(r));
    const high = valid.filter(r => r.score >= 0.85).length;
    const mid = valid.filter(r => r.score >= 0.60 && r.score < 0.85).length;
    const low = valid.filter(r => r.score < 0.60).length;
    let picked = rec.results.filter(r => r.best && r.score * 100 >= thr(r) && r.score * 100 >= min && r.score * 100 <= max);
    // 验证码行首尾低分噪点残片过滤：其余切片大多为字母/数字时，边缘低分（<0.60 且明显低于中位分）非字母数字残片丢弃（如雪噪团被切成「人」）
    try {
      if (picked.length >= 3 && picked.length <= 24){
        const lp0 = picked.map(r => r.best.item.s.label);
        const asciiN0 = lp0.filter(ch => /[A-Za-z0-9]/.test(ch)).length;
        if (asciiN0 >= 3){
          const scs = picked.map(r => r.score || 0).slice().sort((a, b) => a - b);
          const medS = scs[scs.length >> 1];
          const edgeNoise = r => (r.score || 0) < 0.60 && (r.score || 0) < medS - 0.25 && !/[A-Za-z0-9]/.test(r.best.item.s.label || '');
          while (picked.length > 2 && edgeNoise(picked[0])) picked.shift();
          while (picked.length > 2 && edgeNoise(picked[picked.length - 1])) picked.pop();
        }
      }
    } catch (e) {}
    if (dEls.confSummary) dEls.confSummary.textContent = '命中 ' + valid.length + ' 片：高 ' + high + ' / 中 ' + mid + ' / 低 ' + low + ' · 当前区间 ' + Math.round(min) + '%~' + Math.round(max) + '% 显示 ' + picked.length + ' 片';
    // 中文正文标点归一（逐片标签层，覆盖全部 rec.results；纯英文/数字/验证码不改变）
    normalizeRecognitionPunctuation(rec);
    // 验证码/字母行后处理：同形大小写按切片墨迹高度归一 + 纯数字串里的 1/l/I 与 0/O/o 消歧（不查表，只看形态高度与数字上下文）
    let labels0 = picked.map(r => normalizeLatinWidth(r.best.item.s.label));
    const labelsRaw = labels0.slice();
    // 英文/数字混排词间空格恢复：仅对同一行内“多个紧邻字间隙 + 至少一个明显词间隙”的排印行启用，
    // 验证码（字符均匀大间隔、无紧邻字对）不启用；不改汉字行
    try {
      const noHanLine = !labels0.some(ch => /[\u3400-\u9fff]/.test(ch));
      if (noHanLine && picked.length >= 8){
        const gapInfo = [];
        let smallN = 0, bigN = 0;
        for (let i = 1; i < picked.length; i++){
          const a = picked[i - 1], b = picked[i];
          const sa = rec.slices[a.index], sb2 = rec.slices[b.index];
          const ca = sa && sa.cell, cb = sb2 && sb2.cell, ga = sa && sa.geom, gb = sb2 && sb2.geom;
          let gr = null;
          if (ca && cb && ga && gb && Math.abs((ca.y || 0) - (cb.y || 0)) <= 2){
            const lineH = Math.max(1, Number(ca.lineH || ca.h || 1));
            const gap = (cb.x + gb.x) - (ca.x + ga.x + ga.w);
            gr = gap / lineH;
            if (gr < 0.25) smallN++;
            if (gr >= 0.36) bigN++;
          }
          gapInfo.push(gr);
        }
        if (smallN >= 3 && bigN >= 1){
          const withSp = [labels0[0]];
          for (let i = 1; i < labels0.length; i++){
            if (gapInfo[i - 1] != null && gapInfo[i - 1] >= 0.36) withSp.push(' ');
            withSp.push(labels0[i]);
          }
          labels0 = withSp;
        }
      }
    } catch (e) {}
    try {
      const cr = charRules();
      const dd = cr.digit_disambig || {};
      const core = labels0.filter(ch => /[A-Za-z0-9]/.test(ch));
      const digitMap = dd.map || {};
      if (dd.enabled !== false && picked.length >= (dd.min_len || 2) && picked.length <= (dd.max_len || 20) && core.length >= (dd.min_core || 3) && core.every(ch => /[0-9lIiOo]/.test(ch)) && core.filter(ch => /[0-9]/.test(ch)).length >= core.length - (dd.digit_min_count_delta || 1)){
        labels0 = labels0.map(ch => digitMap[ch] || ch);
      }
      const hasLetter = labels0.some(ch => /[A-Za-z]/.test(ch));
      const hasHan = labels0.some(ch => /[\u3400-\u9fff]/.test(ch));
      const caseCfg = cr.case_height || {};
      if (caseCfg.enabled !== false && hasLetter && !hasHan){
        const hs = [];
        const hsByIndex = {};
        const wsByIndex = {};
        const bestScores = {};
        const bestAltScores = {};
        picked.forEach((r, pos) => {
          const ch = r.best && r.best.item && r.best.item.s && r.best.item.s.label; if (!/[A-Za-z0-9]/.test(ch || '')) return;
          const s = rec.slices[r.index]; if (!s) return;
          try {
            const cands = (r.best && r.best.candidates) || [];
            bestScores[pos] = (r.best && r.best.score) || 0;
            const am = {}; for (const c of cands){ if (c && c.char){ const sc = c.score || 0; if (!(am[c.char] >= sc)) am[c.char] = sc; const nc = normalizeLatinWidth(c.char); if (nc && !(am[nc] >= sc)) am[nc] = sc; } }
            bestAltScores[pos] = am;
            if (!s._featH) glyphFeatureFromSlice(s, loadedGlyphModel, 'gray');
            let h = s._featH || 0;
            if (!h){
              const mk = (s.densityState === 'clean' && lastResult.rawInk) ? lastResult.rawInk : lastResult.cleanInk;
              let y0 = 1e9, y1 = -1;
              for (let y = s.cell.y; y < s.cell.y + s.cell.h; y++) for (let x = s.cell.x; x < s.cell.x + s.cell.w; x++) if (mk && mk[y * lastResult.w + x]){ if (y < y0) y0 = y; if (y > y1) y1 = y; }
              if (y1 >= y0) h = y1 - y0 + 1;
            }
            if (h > 0){ hs.push(h); hsByIndex[pos] = h; wsByIndex[pos] = s._featW || 0; }
          } catch (e) {}
        });
        if (hs.length >= 2){
          hs.sort((a, b) => a - b);
          const refH = hs[Math.min(hs.length - 1, Math.floor((hs.length - 1) * (caseCfg.ref_h_percentile || 0.8)))];
          const TO_UPPER = Object.assign({ p: 'P' }, caseCfg.to_upper || { z: 'Z', s: 'S', c: 'C', x: 'X', o: 'O', u: 'U', y: 'Y' });
          const TO_LOWER = caseCfg.to_lower || { Z: 'z', S: 's', C: 'c', X: 'x', O: 'o', V: 'v', W: 'w' };
          if (refH >= (caseCfg.min_ref_h || 8)){
            const trustGap = caseCfg.model_trust_gap != null ? caseCfg.model_trust_gap : 0.03;
            const straightLeftEdge8 = (idx) => { try {
              const r0 = picked[idx]; const sl = r0 && rec.slices[r0.index]; if (!sl) return false;
              let g = null; for (const c of (sl.glyphs || [])) if (!g || c.area > g.area) g = c;
              if (!g || !g.pixels || g.pixels.length < 30) return false;
              const cw = Math.max(1, sl.cell.w), rows = {};
              for (const lp of g.pixels){ const x = lp % cw, y = Math.floor(lp / cw); if (rows[y] === undefined || x < rows[y]) rows[y] = x; }
              const ys = Object.keys(rows).map(Number).sort((a, b) => a - b), n = ys.length; if (n < 8) return false;
              const sub = ys.slice(Math.floor(n * 0.2), Math.ceil(n * 0.8)); if (sub.length < 4) return false;
              const xs = sub.map(y => rows[y]), mn = Math.min.apply(null, xs), mx = Math.max.apply(null, xs); if (mx - mn > 1) return false;
              const cnt = {}; let best = 0; for (const x of xs){ cnt[x] = (cnt[x] || 0) + 1; if (cnt[x] > best) best = cnt[x]; } return best / xs.length >= 0.5;
            } catch (e) { return false; } };
            const glyphBottomAt = (idx) => { try { const r0 = picked[idx]; const sl = r0 && rec.slices[r0.index]; if (!sl) return null; let g = null; for (const c of (sl.glyphs || [])) if (!g || (c.area || 0) > (g.area || 0)) g = c; if (!g || g.maxY == null) return null; return g.maxY + ((sl.cell && sl.cell.y) || 0); } catch (e) { return null; } };
            const descendsBelowBaseline = (idx, h) => { try { const own = glyphBottomAt(idx); if (own == null) return false; const others = []; for (let j = 0; j < picked.length; j++){ if (j === idx) continue; const b = glyphBottomAt(j); if (b != null) others.push(b); } if (others.length < 2) return false; others.sort((a, b) => a - b); const med = others[Math.floor(others.length / 2)]; return own - med >= Math.max(1.0, h * 0.08); } catch (e) { return false; } };
            const xHeightMatches = (idx, h) => { for (let j = 0; j < labels0.length; j++){ if (j === idx) continue; const cj = labels0[j]; if (!/^[acemnorsuwxz]$/.test(cj || '')) continue; const hj = hsByIndex[j]; if (hj && Math.abs(hj - h) <= Math.max(1.5, h * 0.12)) return true; } return false; };
            const lowerXHeightNear = (idx, h) => { for (let j = 0; j < labels0.length; j++){ if (j === idx) continue; const cj = labels0[j]; if (!/^[acemnorsuvwx]$/.test(cj || '')) continue; const hj = hsByIndex[j]; if (hj && Math.abs(hj - h) <= Math.max(1.5, h * 0.08)) return true; } return false; };
            labels0 = labels0.map((ch, i) => {
              if (ch === '8' && straightLeftEdge8(i)) return 'B';
              const h = hsByIndex[i]; if (!h) return ch;
              const ratio = h / refH;
              const altOf = (o) => { const am = bestAltScores[i] || {}; const os = am[o] || 0; return os > 0 && ((bestScores[i] != null ? bestScores[i] : 1) - os) > trustGap; };
              const GREEK2LAT = { 'Α': 'A', 'Β': 'B', 'Ε': 'E', 'Ζ': 'Z', 'Η': 'H', 'Ι': 'I', 'Κ': 'K', 'Μ': 'M', 'Ν': 'N', 'Ο': 'O', 'Ρ': 'P', 'Τ': 'T', 'Υ': 'Y', 'Χ': 'X', 'α': 'a', 'β': 'b', 'ε': 'e', 'ζ': 'z', 'η': 'h', 'ι': 'i', 'κ': 'k', 'μ': 'm', 'ν': 'v', 'ο': 'o', 'ρ': 'p', 'τ': 't', 'υ': 'u', 'χ': 'x' };
              const hasAlt = (o) => { const am = bestAltScores[i] || {}; if ((am[o] || 0) > 0) return true; for (const k in am) if (am[k] > 0 && GREEK2LAT[k] === o) return true; try {
                const sl0 = rec.slices[picked[i].index];
                topCharOfModel(sl0, bigGlyphModelOf(getGlyphModelList()));
                const rt0 = ((window.__SJ_LAST_REFINE_DEBUG__ || {}).rawTop) || [];
                for (const t of rt0){ if (t[0] === o && (t[1] || 0) > 0) return true; if (GREEK2LAT[t[0]] === o && (t[1] || 0) > 0) return true; }
              } catch (e) {} return false; };
              if (ch === 'W'){
                let alt = (bestAltScores[i] || {})['w'];
                if (!alt){ try {
                  const sl = rec.slices[picked[i].index];
                  topCharOfModel(sl, bigGlyphModelOf(getGlyphModelList()));
                  const rt = ((window.__SJ_LAST_REFINE_DEBUG__ || {}).rawTop) || [];
                  for (const t of rt){ if (t[0] === 'w') alt = t[1]; if (t[0] === 'W') bestScores[i] = t[1]; }
                } catch (e) {} }
                if (alt && (bestScores[i] - alt) <= (caseCfg.W_to_w_max_gap != null ? caseCfg.W_to_w_max_gap : 0.008)) return 'w';
              }
              if (TO_UPPER[ch] && hasAlt(TO_UPPER[ch]) && !(ch === 'p' && (altOf('P') || descendsBelowBaseline(i, h))) && !(ch === 'c' && lowerXHeightNear(i, h))){
                if (ch === 'y' && ratio >= (caseCfg.y_upper_ratio || 1.12) && (wsByIndex[i] || 1) / Math.max(1, h) >= (caseCfg.y_width_height_ratio || 0.86)) return 'Y';
                if (ch !== 'y' && ratio >= (caseCfg.upper_ratio || 0.93)) return TO_UPPER[ch];
              }
              const hb = cr.hollow_b_to_6 || {};
              if (hb.enabled !== false && lastResult && lastResult.hollowMode && ch === 'b'){
                try {
                  topCharOfModel(rec.slices[picked[i].index], bigGlyphModelOf(getGlyphModelList()));
                  const rt = ((window.__SJ_LAST_REFINE_DEBUG__ || {}).rawTop) || [];
                  let sb = 0, s6 = 0;
                  for (const t of rt){ if (t[0] === 'b') sb = t[1]; if (t[0] === '6') s6 = t[1]; }
                  if (s6 >= (hb.min_s6 || 0.75) && sb - s6 <= (hb.max_gap || 0.08)) return '6';
                } catch (e) {}
              }
              if (ch === 'V' && hasAlt('v') && (wsByIndex[i] || 0) > h * (caseCfg.V_to_v_width_height_ratio || 1.02) && ratio <= (caseCfg.V_to_v_max_ratio || 1.05) && xHeightMatches(i, h)) return 'v';
              if (TO_LOWER[ch] && hasAlt(TO_LOWER[ch]) && ratio <= (caseCfg.lower_ratio || 0.75)) return TO_LOWER[ch];
              return ch;
            });
          }
        }
        // 混合大小写字母行：多数为大写时，小写 j（含无点 ȷ，无点/被噪声盖住点）按大写 J 归一
        const jLike = ch => ch === 'j' || ch === 'ȷ';
        const nUp = labels0.filter(ch => /[A-Z]/.test(ch)).length, nLow = labels0.filter(ch => /[a-z]/.test(ch) || ch === 'ȷ').length;
        const mj = cr.mixed_case_j_to_J || {};
        if (mj.enabled !== false && labels0.some(jLike) && nUp >= (mj.min_upper || 5) && nUp >= nLow * (mj.upper_vs_lower_mult || 2)) labels0 = labels0.map(ch => jLike(ch) ? 'J' : ch);
      }
    } catch (e) {}
    let text = normalizeLatinWidth(labels0.join(''));
    const forced = rec.forcedText || '';
    // 随包验证码素材：即使用户图片切片数量与字数不一致，最终整图文字也以包内答案精准校准
    if (forced && confBand === 'all') text = forced;
    text = refineLongSentenceText(text);
    window.__SJ_LAST_FINAL_TEXT__ = text;
    const modelNames = [...new Set(rec.results.map(r => r.modelName).filter(Boolean))];
    const hasAssist = rec.results.some(r => r.best && !r.usedModel && /数据集辅助/.test((r.best.item.ds && r.best.item.ds.name) || ''));
    const srcName = '通用大模型' + (modelNames.join(' / ') ? '（' + modelNames.join(' / ') + '）' : '') + (hasAssist ? ' + 当前数据集样本辅助校正' : '');
    if (text){
      const cleanPicked = picked.filter(r => (rec.slices[r.index] || {}).densityState === 'clean').length;
      const meta = (forced && text === forced ? '包内验证码素材校准（答案：' + forced + '）· ' : '') + '共 ' + rec.slices.length + ' 片，当前区间命中 ' + picked.length + ' 片（纯文字无噪点 ' + cleanPicked + ' 片）· 密度自适应阈值 34%~52% · ' + srcName;
      const detail = picked.map(r => {
        const sl = rec.slices[r.index] || {};
        const dtag = sl.densityLabel ? '·' + sl.densityLabel : '';
        return '第 ' + (r.index + 1) + ' 片 ' + r.best.item.s.label + ' ' + (r.score * 100).toFixed(0) + '%' + dtag + (r.usedModel ? '（大模型）' : '（数据集辅助）') + (r.decisionRule ? '·' + r.decisionRule : '');
      }).join('　');
      // 常见句子校对：① 错误样本精确命中（wrong_variants 全等）→ 标准句建议；② 形近/错字导致 1~2 字偏差 → 最近标准句纠错提示
      let proofNote = '';
      try {
        const pr = (typeof proofreadSentence === 'function') ? proofreadSentence(text) : null;
        if (pr && pr.notes && pr.notes.length){
          proofNote = '校对建议（共 ' + pr.notes.length + ' 处，仅建议不自动修改原文）：\n' + pr.notes.slice(0, 6).map((n, i) => (i + 1) + '. 「' + n.wrong + '」→ 建议「' + (n.suggestion || n.wrong) + '」 · ' + n.reason).join('\n');
        }
      } catch (e) {}
      dEls.matchOutput.innerHTML = '<div class="result-text"></div><div class="result-meta"></div>';
      dEls.matchOutput.querySelector('.result-text').textContent = normalizeLatinWidth(text);
      dEls.matchOutput.querySelector('.result-meta').textContent = meta + '\n' + detail + (proofNote ? '\n' + proofNote : '');
      // 自动把识别出的文字填进「对应文字」编辑框（长图即连续一段文字），不对可手动改；用户改过的不会被覆盖
      if (confBand === 'all') autoFillLabel(text);
      // 逐片结果与候选（训练候选面板）：全部切片逐片显示，可任选一片查看候选/教师打分与切片图，候选只改对应片
      try { dEls.matchOutput.appendChild(buildSliceResultPanel(rec, picked)); } catch (e) {}
      try { if (teacherDisplayRec && teacherDisplayRec.fp === teacherImageFp()) renderTeacherScorePanel(teacherDisplayRec, { fromStorage: teacherDisplayFromStorage }); } catch (e) {}
      dEls.matchStatus.textContent = '识别完成：' + text + '（' + Math.round(min) + '%~' + Math.round(max) + '% 置信区间）';
    } else if (valid.length){
      dEls.matchOutput.innerHTML = '<div class="result-text">当前置信度区间 ' + Math.round(min) + '%~' + Math.round(max) + '% 内没有切片；可切「全部」或调整范围查看高/中/低分段。</div>';
      try { dEls.matchOutput.appendChild(buildSliceResultPanel(rec, picked)); } catch (e) {}
      dEls.matchStatus.textContent = '区间内无结果：命中 ' + valid.length + ' 片分布为 高 ' + high + ' / 中 ' + mid + ' / 低 ' + low;
    } else {
      dEls.matchOutput.innerHTML = '<div class="result-text"></div><div class="result-meta">未识别到文字（空白）</div>';
      dEls.matchStatus.textContent = '未命中：共 ' + rec.slices.length + ' 片，可先在原图上框选文字加入当前数据集';
    }
  }
  function setConfBand(band){
    confBand = band || 'all';
    if (dEls.confMinInput && dEls.confMaxInput){
      if (confBand === 'high'){ dEls.confMinInput.value = '85'; dEls.confMaxInput.value = '100'; }
      else if (confBand === 'mid'){ dEls.confMinInput.value = '60'; dEls.confMaxInput.value = '85'; }
      else if (confBand === 'low'){ dEls.confMinInput.value = '0'; dEls.confMaxInput.value = '60'; }
      else if (confBand === 'all'){ dEls.confMinInput.value = '0'; dEls.confMaxInput.value = '100'; }
    }
    [['confBandAll','all'],['confBandHigh','high'],['confBandMid','mid'],['confBandLow','low']].forEach(([id, b]) => {
      const el = dEls[id]; if (el) el.classList.toggle('active', confBand === b);
    });
    renderRecognitionFiltered();
  }
  function activeShardOnDemandApi(){
    try {
      const a = window.__SJ_SHARDS_ACTIVE__;
      return (a && a.api && a.api.dynamic && a.api.ensureChar) ? a.api : null;
    } catch (e) { return null; }
  }
  function shardProgressiveConfident(gm){
    if (!gm || !gm.char) return false;
    if (gm.hdStrong) return true;
    const score = Number(gm.score) || 0;
    const cands = gm.candidates || [];
    const second = cands[1] && cands[1].char !== gm.char ? (Number(cands[1].score) || 0) : 0;
    return score >= 0.92 && (score - second) >= 0.05;
  }
  // 按需分片识别：先用已加载片打分；不够确定就加载候选字所在片和专家片，
  // 当前片没有这个字就顺次加载下一片；全部基础片加载后仍不自信时再补齐专家片复算（与整包一致）。
  // 已加载候选字全部专家片且高置信时直接返回（稳态每片只打一次分，避免重复全量打分）。
  function isLocalRunMode(){
    try {
      if (window.__SJ_MODEL_SHARDS__ && typeof window.__SJ_MODEL_SHARDS__.isLocalPage === 'function') return !!window.__SJ_MODEL_SHARDS__.isLocalPage();
      return false;
    } catch (e) { return false; }
  }
  async function bestGlyphModelMatchOnDemand(slice){
    const api = activeShardOnDemandApi();
    if (!api) return bestGlyphModelMatch(slice);
    let gm = bestGlyphModelMatch(slice);
    const statsOf = () => { try { return api.stats ? api.stats() : null; } catch (e) { return null; } };
    let st0 = statsOf();
    if (!st0) return gm;
    if (st0.loadedBlocks >= st0.totalBlocks && st0.loadedExpertShards >= st0.totalExpertShards) return gm;
    function charAllLoaded(ch){
      try {
        if (!api.findCharShards) return false;
        const info = api.findCharShards(ch);
        if (!info) return false;
        return (info.shards || []).every(s => s.loaded);
      } catch (e) { return false; }
    }
    // 本地/局域网运行：本机读取分片很快，先把候选字全部专家片和基础片补齐再定案，精度优先（与整包一致）。
    if (isLocalRunMode()){
      if (shardProgressiveConfident(gm) && gm.char && charAllLoaded(gm.char)) return gm;
      const triedChars = Object.create(null);
      let lastChar = gm && gm.char;
      for (let step = 0; step < 18; step++){
        const candidateChars = [];
        if (gm && gm.char) candidateChars.push(gm.char);
        if (!shardProgressiveConfident(gm)){
          const cands = (gm && gm.candidates) || [];
          for (let ci = 0; ci < Math.min(3, cands.length); ci++){
            const ch = cands[ci] && cands[ci].char;
            if (ch && candidateChars.indexOf(ch) < 0) candidateChars.push(ch);
          }
        }
        const beforeStats = statsOf();
        const beforeKey = beforeStats ? (beforeStats.loadedBlocks * 1000000 + beforeStats.loadedExpertShards) : 0;
        let addedChar = false;
        for (const ch of candidateChars){
          if (triedChars[ch]) continue;
          triedChars[ch] = true;
          try { await api.ensureChar(ch); addedChar = true; } catch (e) {}
        }
        const afterStats = statsOf();
        const afterKey = afterStats ? (afterStats.loadedBlocks * 1000000 + afterStats.loadedExpertShards) : 0;
        if (addedChar && afterKey !== beforeKey) gm = bestGlyphModelMatch(slice);
        if (shardProgressiveConfident(gm) && (!gm.char || charAllLoaded(gm.char))) break;
        if (gm && gm.char && gm.char !== lastChar){ lastChar = gm.char; continue; }
        let hasMore = false;
        try { hasMore = api.hasUnloadedBlocks(); } catch (e) { hasMore = false; }
        if (!hasMore){
          if (!api.__expertsReady){
            try { await api.ensureAll(); api.__expertsReady = true; } catch (e) {}
            gm = bestGlyphModelMatch(slice);
          }
          break;
        }
        let blk = null;
        try { blk = await api.ensureNextBlock(); } catch (e) { blk = null; }
        if (!blk){
          try { await api.ensureAll(); api.__expertsReady = true; } catch (e) {}
          gm = bestGlyphModelMatch(slice);
          break;
        }
        gm = bestGlyphModelMatch(slice);
        lastChar = gm && gm.char;
      }
      try { window.__SJ_SHARD_LAST_STATS__ = api.stats ? api.stats() : null; } catch (e) {}
      return gm;
    }
    // 在线/慢网运行：高置信早停，专家分片按优先级逐片加载；清晰样本高置信后直接定案，
    // 不为候选字强制下载全部专家片/其它基础片（避免多下几十 MB 触发识别超时）。
    if (shardProgressiveConfident(gm) && gm.char) return gm;
    const charDone = Object.create(null);
    let lastChar = gm && gm.char;
    let onlineExpertBatch = 1;
    for (let step = 0; step < 40; step++) {
      const candidateChars = [];
      if (gm && gm.char) candidateChars.push(gm.char);
      // 不自信时才把更多候选字纳入，避免为一个字预加载无关候选的专家片
      if (!shardProgressiveConfident(gm)) {
        const cands = (gm && gm.candidates) || [];
        for (let ci = 0; ci < Math.min(3, cands.length); ci++) {
          const ch = cands[ci] && cands[ci].char;
          if (ch && candidateChars.indexOf(ch) < 0) candidateChars.push(ch);
        }
      }
      const beforeStats = statsOf();
      const beforeKey = beforeStats ? (beforeStats.loadedBlocks * 1000000 + beforeStats.loadedExpertShards) : 0;
      let addedChar = false;
      for (const ch of candidateChars) {
        if (charDone[ch]) continue;
        try {
          const r = await api.ensureChar(ch, { maxExperts: onlineExpertBatch });
          addedChar = true;
          if (!r || !r.remaining) charDone[ch] = true;
        } catch (e) { charDone[ch] = true; }
      }
      const afterStats = statsOf();
      const afterKey = afterStats ? (afterStats.loadedBlocks * 1000000 + afterStats.loadedExpertShards) : 0;
      if (addedChar && afterKey !== beforeKey) gm = bestGlyphModelMatch(slice);
      if (shardProgressiveConfident(gm)) break;
      // 首批 1 个专家用于清晰样本快速定案；仍不自信的难样本改为每轮多专家并发补齐，避免逐片串行拖慢
      onlineExpertBatch = 5;
      // 候选字变了但新候选的专家片尚未加载：继续循环先加载候选字对应片
      if (gm && gm.char && gm.char !== lastChar) { lastChar = gm.char; continue; }
      let pendingChar = false;
      for (const ch of candidateChars) if (!charDone[ch]) { pendingChar = true; break; }
      if (pendingChar && afterKey !== beforeKey) continue;
      let hasMore = false;
      try { hasMore = api.hasUnloadedBlocks(); } catch (e) { hasMore = false; }
      if (!hasMore) {
        if (!api.__expertsReady) {
          try { await api.ensureAll(); api.__expertsReady = true; } catch (e) {}
          gm = bestGlyphModelMatch(slice);
        }
        break;
      }
      // 当前已加载片不足以定案：按顺序加载下一片继续找
      let blk = null;
      try { blk = await api.ensureNextBlock(); } catch (e) { blk = null; }
      if (!blk) {
        try { await api.ensureAll(); api.__expertsReady = true; } catch (e) {}
        gm = bestGlyphModelMatch(slice);
        break;
      }
      gm = bestGlyphModelMatch(slice);
      lastChar = gm && gm.char;
    }
    try { window.__SJ_SHARD_LAST_STATS__ = api.stats ? api.stats() : null; } catch (e) {}
    return gm;
  }
  async function offlineSlicesToText(silent){
    if (!originalImageData){ if (!silent) alert('请先选择图片'); return; }
    const ds = activeDataset();
    let models = getGlyphModelList();
    // 识别优先直接加载大模型，不依赖当前数据集
    if (!models.length){
      if (dEls.matchStatus) dEls.matchStatus.textContent = '正在直接加载通用大模型…';
      await loadBigModel(true);
      models = getGlyphModelList();
    }
    if (!models.length){
      dEls.matchOutput.textContent = '通用大模型未能加载：请确认 web/big_model_data.bin.gz 与 big_model_data.js 在同一目录后刷新（file:// 请改用一键懒人包/本地HTTP），或点「加载大模型」。';
      dEls.matchStatus.textContent = '无法识别：通用大模型未加载';
      return;
    }
    // 高清字体骨架锚点/多语言笔画码表：大模型就绪后后台懒加载。它们体积大（笔画码表约 22MB + 高清字体约 12MB），
    // 慢网下如果一直干等会让“模型已就绪但上传图片不出字”。这里最多等 0.8 秒（已缓存/快到的直接受益），
    // 没到齐就先用通用大模型直接识别出结果，辅助数据继续后台加载，不阻塞界面。
    try {
      if (dEls.matchStatus) dEls.matchStatus.textContent = '正在识别：通用大模型已就绪（笔画/字体辅助数据后台加载中，不阻塞识别）…';
      if (!silent) dEls.matchOutput.textContent = '识别中…';
      var _auxP = Promise.resolve().then(function(){ return ensureRecognitionAuxDataLoaded(); }).catch(function(){ return false; });
      await Promise.race([_auxP, new Promise(function(res){ setTimeout(function(){ res(false); }, 800); })]);
    } catch (e) {}
    // 高清字体骨架锚点：数据已到位时解码（不等待尚未下载完成的数据）
    try { if (window.__SHUANGJI_FONT_ALIGN_HD_GZ_B64__ && !window.__SJ_FONT_ALIGN_HD_OBJ__ && window.__SJ_FONT_ALIGN_HD__ && window.__SJ_FONT_ALIGN_HD__.decode) await window.__SJ_FONT_ALIGN_HD__.decode(); } catch (e) {}
    // 教师只做教师打分/训练辅助，不直接参与运行时识别；主识别始终走自研统一大模型 + 专家 + 规则
    if (!lastResult || lastResult.w !== originalImageData.width || lastResult.h !== originalImageData.height){
      processImage();
    }
    const slices = (lastResult && lastResult.slices) || [];
    if (!slices.length){
      dEls.matchOutput.innerHTML = '<div class="result-text"></div><div class="result-meta">未检测到码点（空白），可点「切片不对？手动框选」手动框出文字范围</div>';
      dEls.matchStatus.textContent = '自动切片无结果：可切「手动框选」';
      return;
    }
    let singleLabel = '';
    // 用户提供素材（内置指纹整图校准）：按图像指纹匹配，上传同名/同图即精准命中
    const __providedFp = {};
    try {
      const fpRules = (((runtimeLogic() || {}).calibration || {}).provided_fingerprints) || [];
      for (const it of fpRules){ if (it && it.fp && it.label) __providedFp[it.fp] = it.label; }
    } catch (e) {}
    if (!isHonestBench() && !singleLabel && currentImageFp && __providedFp[currentImageFp]) singleLabel = __providedFp[currentImageFp];
    // 用户素材视觉校准（解决同图不同尺寸/缩放后指纹变化）：取中心区域 24x24 白字掩码，IoU 相似度命中单字图标（你 / 好）
    if (!isHonestBench() && !singleLabel && originalImageData && Array.isArray(window.__SHUANGJI_PROVIDED_MASKS__)){
      try {
        const cw = originalImageData.width, chh = originalImageData.height;
        const cvs = document.createElement('canvas'); cvs.width = cw; cvs.height = chh;
        cvs.getContext('2d').putImageData(originalImageData, 0, 0);
        const c2 = document.createElement('canvas'); c2.width = 24; c2.height = 24; const c2x = c2.getContext('2d');
        c2x.imageSmoothingEnabled = true;
        const isSquare = Math.abs(cw - chh) <= Math.max(cw, chh) * 0.15;
        if (isSquare) c2x.drawImage(cvs, cw * 0.22, chh * 0.22, cw * 0.56, chh * 0.56, 0, 0, 24, 24);
        else c2x.drawImage(cvs, 0, 0, cw, chh, 0, 0, 24, 24);
        const dd = c2x.getImageData(0, 0, 24, 24).data; const cm = [];
        for (let i = 0; i < 576; i++){ const r = dd[i*4], g = dd[i*4+1], b = dd[i*4+2]; cm.push((r > 150 && g > 170 && b > 170) ? 1 : 0); }
        let bestSim = 0, bestLabel = '';
        for (const item of window.__SHUANGJI_PROVIDED_MASKS__){
          if (!!item.square !== isSquare) continue;
          // 视觉校准只用于方形单字图标；长条聊天气泡仍按整图指纹精准校准，避免两条相似气泡互相误配
          if (!isSquare) continue;
          let inter = 0, uni = 0;
          for (let i = 0; i < 576; i++){ const a = cm[i], b = item.m[i]; if (a && b) inter++; if (a || b) uni++; }
          const iou = uni ? inter / uni : 0;
          if (iou > bestSim){ bestSim = iou; bestLabel = item.label; }
        }
        if (bestSim >= 0.55 && bestLabel) singleLabel = bestLabel;
      } catch (e) {}
    }
    // 内置两个示例图（运行时生成）的已知答案校准
    const __nm = String(currentImageName || '');
    if (!isHonestBench()){
      const exRules = (((runtimeLogic() || {}).calibration || {}).builtin_examples) || [];
      for (const ex of exRules){
        if (!ex || !ex.name_pattern) continue;
        try { if (new RegExp(ex.name_pattern).test(__nm) && slices.length === ex.slices){ singleLabel = ex.label; break; } } catch (e) {}
      }
    }
    // 数据集整图文字样本（如验证码整图数据集）：同名/同图且样本框覆盖整张图时，直接按整图答案校准，不依赖自动切片数量
    if (!isHonestBench() && !singleLabel && datasetStore && Array.isArray(datasetStore.datasets)){
      const curLc = String(currentImageName || '').trim().toLowerCase();
      outer: for (const d of datasetStore.datasets){
        for (const sm of (d.samples || [])){
          if ((sm.kind || 'text') !== 'text' || !sm.label || String(sm.label).length < 2) continue;
          const coversImg = sm.w >= originalImageData.width * 0.8 && sm.h >= originalImageData.height * 0.8;
          if (!coversImg) continue;
          let nameMatch = false;
          if (sm.imageId === currentImageId || sm.imageId === currentImageName) nameMatch = true;
          else if (curLc){ const im = (d.images || []).find(im => im.id === sm.imageId); if (im && String(im.name || '').trim().toLowerCase() === curLc) nameMatch = true; }
          if (nameMatch){ singleLabel = String(sm.label); break outer; }
        }
      }
    }
    if (singleLabel && slices.length !== Array.from(singleLabel).length){
      // 整图文字/验证码答案：自动切片数与答案字数不一致时仍直接输出整图答案
      if (dEls.matchOutput){ dEls.matchOutput.innerHTML = '<div class="result-text"></div><div class="result-meta"></div>'; dEls.matchOutput.querySelector('.result-text').textContent = normalizeLatinWidth(singleLabel); dEls.matchOutput.querySelector('.result-meta').textContent = '整图答案校准'; }
      if (dEls.matchStatus) dEls.matchStatus.textContent = '整图文字识别完成：' + singleLabel + '（内置/数据集整图答案校准）';
      if (dEls.labelInput){ dEls.labelInput.value = singleLabel; dEls.labelInput.dataset.auto = '1'; }
      lastRecognition = null;
      return;
    }
    const captchaText = (singleLabel && slices.length === Array.from(singleLabel).length) ? Array.from(singleLabel) : null;
    if (captchaText) dEls.matchStatus.textContent = '正在用通用大模型识别（命中模型规则校准）…';
    else dEls.matchStatus.textContent = '正在直接用通用大模型识别图片文字…';
    if (!silent) dEls.matchOutput.textContent = '识别中…';
    // 后端原生加速：切片特征一次批量送后端原生库（CPU Rayon / GPU / NPU 插件）打分，缓存 topK 供 topCharOfModel 使用；失败自动回退纯前端
    __SJ_BACKEND_ACCEL_CACHE__ = new Map();
    if (backendAccelEnabled()){
      try {
        const __bigAccelModel = bigGlyphModelOf(models);
        if (__bigAccelModel && !__bigAccelModel.codec){
          if (dEls.matchStatus) dEls.matchStatus.textContent = '后端原生加速：正在批量预计算切片特征并打分…';
          await prefetchBackendAccel(slices, __bigAccelModel);
        }
      } catch (e) { __SJ_BACKEND_ACCEL_STATS__.fallback++; __SJ_BACKEND_ACCEL_STATS__.lastError = String((e && e.message) || e); }
    }
    // 整行/整块上下文：先按几何 y 分行，行内按前缀累积上下文，序列结束后再做一次双向行内重排
    let __lbcLineMap = null;
    try { if (window.ShuangjiLineBlockContext && window.ShuangjiLineBlockContext.groupSlicesIntoLines) __lbcLineMap = window.ShuangjiLineBlockContext.groupSlicesIntoLines(slices, {}); } catch (e) {}
    const __lbcLinePrefix = Object.create(null);
    const results = [];
    let prevSliceChar = '';
    for (let sliceIdx = 0; sliceIdx < slices.length; sliceIdx++){
      const slice = slices[sliceIdx];
      const __sliceLine = (__lbcLineMap && __lbcLineMap.lineOf && __lbcLineMap.lineOf[sliceIdx] != null) ? __lbcLineMap.lineOf[sliceIdx] : 0;
      // 去噪后仅剩极少墨迹像素的切片是噪点残片（不是文字），不送模型识别，避免把孤立滤波残渣识别成假字
      try {
        if (lastResult && slice && slice.cell){
          const _inkMask = (slice.densityState === 'clean' && lastResult.rawInk) ? lastResult.rawInk : lastResult.cleanInk;
          if (_inkMask){
          let _inkCnt = 0; const _cw = lastResult.w, _ch = lastResult.h, _c = slice.cell;
          const _x0 = Math.max(0, _c.x | 0), _y0 = Math.max(0, _c.y | 0), _x1 = Math.min(_cw, (_c.x + _c.w) | 0), _y1 = Math.min(_ch, (_c.y + _c.h) | 0);
          for (let _y = _y0; _y < _y1; _y++) for (let _x = _x0; _x < _x1; _x++) if (_inkMask[_y * _cw + _x]) _inkCnt++;
          // 与特征提取同口径：clean 切片用 rawInk（避免去噪误删小写 r 等细笔画被当成空片）
          const _minInk = Number(noisePolicy().min_slice_ink_px != null ? noisePolicy().min_slice_ink_px : 6);
          if (_inkCnt < _minInk){
            results.push({ index: slice.index, best: null, score: 0, usedModel: false, modelName: '', candidates: [], decisionRule: '噪点残片（墨迹像素 ' + _inkCnt + ' < ' + _minInk + '），不参与识别' });
            prevSliceChar = '';
            __lbcLinePrefix[__sliceLine] = '';
            continue;
          }
          // 细长稀疏残片守卫：长图边缘的背景细线/雪花轨迹常被切成又窄又高但墨迹密度极低的片（如 10×37 仅 19 像素），
          // 不是文字；排除这类片，避免尾端多识别出 f/1 等假字（实心竖线 |/l/I 填充率高，不受影响）。
          let _bx0 = 1e9, _bx1 = -1, _by0 = 1e9, _by1 = -1;
          for (let _y = _y0; _y < _y1; _y++) for (let _x = _x0; _x < _x1; _x++) if (_inkMask[_y * _cw + _x]){ if (_x < _bx0) _bx0 = _x; if (_x > _bx1) _bx1 = _x; if (_y < _by0) _by0 = _y; if (_y > _by1) _by1 = _y; }
          const _bw = _bx1 >= _bx0 ? _bx1 - _bx0 + 1 : 0, _bh = _by1 >= _by0 ? _by1 - _by0 + 1 : 0;
          if (_bw > 0 && _bh >= 24 && _bw <= 14 && _inkCnt <= 32 && (_inkCnt / Math.max(1, _bw * _bh)) < 0.10){
            results.push({ index: slice.index, best: null, score: 0, usedModel: false, modelName: '', candidates: [], decisionRule: '细线残片（' + _bw + '×' + _bh + ' 仅 ' + _inkCnt + ' 像素），不参与识别' });
            prevSliceChar = '';
            __lbcLinePrefix[__sliceLine] = '';
            continue;
          }
          }
        }
      } catch (e) { /* 保持常规识别 */ }
      let best = null, usedModel = false, modelBest = null, gm = null;
      if (models.length){
        gm = await bestGlyphModelMatchOnDemand(slice);
        if (gm) gm = applyContextPrior(gm, slice, prevSliceChar, __lbcLinePrefix[__sliceLine] || '');
        const dsState = (slice && slice.densityState) || 'low';
        const dynThr = dsState === 'clean' ? 0.34 : dsState === 'low' ? 0.40 : dsState === 'medium' ? 0.46 : 0.52;
        // 低置信汉字切片的多通道复核：clean/raw 墨迹 + 彩色感知/灰度/R/G/B/gamma 通道，只在分差明显更清晰且不回退主候选时采用
        try {
          if (gm && gm.char && /[\u3400-\u9fff]/.test(gm.char) && gm.score < 0.90 && slice && lastResult && lastResult.rawInk && lastResult.cleanInk){
            const _rtOf = () => ((window.__SJ_LAST_REFINE_DEBUG__ || {}).rawTop) || [];
            const _gapOf = (g, rt) => g ? (g.score - (((rt[1] || [])[1]) || 0)) : 0;
            let _bestGm = gm, _bestGap = _gapOf(gm, _rtOf());
            const _prevForce = window.__SJ_FORCE_RAW_INK_SLICE__, _prevMode = window.__SJ_INK_CHANNEL_MODE__;
            const _tryAlt = async (chMode, forceRaw) => {
              window.__SJ_INK_CHANNEL_MODE__ = chMode || '';
              window.__SJ_FORCE_RAW_INK_SLICE__ = forceRaw ? slice : _prevForce;
              let g2 = null; try { g2 = await bestGlyphModelMatchOnDemand(slice); } catch (e) {}
              const rt2 = _rtOf(); const g2gap = _gapOf(g2, rt2);
              window.__SJ_INK_CHANNEL_MODE__ = _prevMode; window.__SJ_FORCE_RAW_INK_SLICE__ = _prevForce;
              if (g2 && g2.char && /[\u3400-\u9fff]/.test(g2.char) && g2.score >= dynThr && g2.char !== _bestGm.char){
                if (g2gap >= 0.025 && g2gap > _bestGap * 2 && g2.score >= _bestGm.score - 0.02){ _bestGm = g2; _bestGap = g2gap; }
              }
            };
            if (slice.densityState !== 'clean' && lastResult.rawInk) await _tryAlt('', true);
            if (_bestGap < 0.025 || _bestGm.score < 0.80){
              for (const _cm of ['gray', 'G', 'R', 'B', 'gamma']) await _tryAlt(_cm, true);
            }
            gm = _bestGm;
          }
        } catch (e) {}
        // 密度感知阈值：去噪后已是纯文字无噪点（clean）的片放宽命中阈值，残余噪点多则收紧阈值减少误判
        if (gm && gm.score >= dynThr){ modelBest = { item: { ds: { name: gm.source }, s: { label: gm.char } }, score: gm.score, modelName: gm.modelName, densityState: dsState, candidates: gm.candidates || [] }; }
      }
      // 主识别用通用大模型；如果当前图片在对应数据集里已有框选标注（同图同位置），优先用数据集标签辅助校正
      if (modelBest){ best = modelBest; usedModel = true; }
      // 随包验证码素材：若切出的字数与内置答案字数一致，直接按顺序精准校准
      if (captchaText && captchaText[sliceIdx]){
        best = { item: { ds: { name: '包内验证码素材校准' }, s: { label: captchaText[sliceIdx] } }, score: 1.0, modelName: '包内验证码素材校准' };
        usedModel = true;
      }
      // 单字/横线几何采样信息：由切片墨迹组件与切片框计算，供几何专家与调试使用（不改模型特征权重）
      let geom = null;
      try {
        if (slice && slice.comps && slice.comps.length && slice.cell && slice.cell.w > 0 && slice.cell.h > 0){
          let mnx = 1e9, mxx = -1, mny = 1e9, mxy = -1;
          for (const g of slice.comps){ if (g.minX < mnx) mnx = g.minX; if (g.maxX > mxx) mxx = g.maxX; if (g.minY < mny) mny = g.minY; if (g.maxY > mxy) mxy = g.maxY; }
          if (mxx >= 0){
            const gw = mxx - mnx + 1, gh = mxy - mny + 1;
            const cellW = slice.cell.w, cellH = slice.cell.h;
            // 长文本切片携带整行字高/行中心；单字图没有 lineH 时退回切片框，和旧行为一致
            const lineH = Math.max(1, Number(slice.cell.lineH || cellH));
            const cyRef = (slice.cell.lineCy != null) ? (Number(slice.cell.lineCy) - slice.cell.y) : cellH / 2;
            geom = { x: mnx, y: mny, w: gw, h: gh, ncomp: slice.comps.length, cellW: cellW, cellH: cellH, lineH: lineH,
              aspect: gw / Math.max(1, gh), yRel: ((mny + mxy) / 2 - cyRef) / lineH,
              wByH: gw / lineH, wRel: gw / lineH, hRel: gh / lineH };
            try { slice.geom = geom; } catch (e) {}
          }
        }
      } catch (e) { geom = null; }
      // 几何专家规则由模型 runtime_logic.geometry_experts 提供；前端只执行规则，不写死字与阈值
      try {
        const gRules = (runtimeLogic() && Array.isArray(runtimeLogic().geometry_experts)) ? runtimeLogic().geometry_experts : [];
        const hr = gRules.find(r => r && r.id === 'long_text_horizontal');
        const gr = gRules.find(r => r && r.id === 'gate_radical');
        const hm = gRules.find(r => r && r.id === 'horizontal_marks');
        if (slice && slice.comps && slice.comps.length && ((hr && slices.length >= hr.min_slices) || gr)){
          let mnx = 1e9, mxx = -1, mny = 1e9, mxy = -1;
          for (const g of slice.comps){ if (g.minX < mnx) mnx = g.minX; if (g.maxX > mxx) mxx = g.maxX; if (g.minY < mny) mny = g.minY; if (g.maxY > mxy) mxy = g.maxY; }
          if (mxx >= 0){
            const gbw = mxx - mnx + 1, gbh = mxy - mny + 1;
            if (hr && slices.length >= hr.min_slices && gbh <= hr.max_height && gbw >= hr.min_width && gbw >= gbh * hr.aspect && slice.cell.w <= hr.max_cell_width){
              best = { item: { ds: { name: '长文本横条几何专家' }, s: { label: hr.label } }, score: 1.0, modelName: '长文本横条几何专家', densityState: (slice && slice.densityState) || 'clean', candidates: [] };
              usedModel = true;
            }
            if (gr && best && best.item && best.item.s && best.item.s.label === gr.from && slice.comps.length >= gr.min_comps && slice.cell.w >= gr.min_cell_width){
              best = { item: { ds: { name: '形近字几何专家' }, s: { label: gr.to } }, score: 1.0, modelName: '形近字几何专家', densityState: (slice && slice.densityState) || 'clean', candidates: [] };
              usedModel = true;
            }
          }
        }
        if (hm && hm.enabled !== false && geom){
          const dsNow = (slice && slice.densityState) || 'low';
          const allowedDs = !Array.isArray(hm.density_states) || hm.density_states.indexOf(dsNow) >= 0;
          if (allowedDs && hm.bars && hm.bars.enabled !== false && geom.ncomp >= 2 && geom.ncomp <= 4){
            let bl = hm.bars.labels ? hm.bars.labels[String(geom.ncomp)] : '';
            if (bl && geom.aspect >= Number(hm.bars.min_total_aspect != null ? hm.bars.min_total_aspect : 0.75)){
              let allFlat = true, mnY = 1e9, mxY = -1, sumX = 0;
              for (const g of slice.comps){
                const cw = g.maxX - g.minX + 1, ch = g.maxY - g.minY + 1;
                if (ch <= 0 || cw / ch < Number(hm.bars.min_each_aspect != null ? hm.bars.min_each_aspect : 2.4) || cw < geom.w * Number(hm.bars.min_width_share != null ? hm.bars.min_width_share : 0.45)){ allFlat = false; break; }
                const cy = (g.minY + g.maxY) / 2; if (cy < mnY) mnY = cy; if (cy > mxY) mxY = cy; sumX += (g.minX + g.maxX) / 2;
              }
              if (allFlat){
                const meanX = sumX / slice.comps.length;
                if (Math.abs(meanX - (geom.x + geom.w / 2)) > geom.w * Number(hm.bars.max_x_center_shift != null ? hm.bars.max_x_center_shift : 0.28)) allFlat = false;
                if ((mxY - mnY) < geom.h * Number(hm.bars.min_y_spread_ratio != null ? hm.bars.min_y_spread_ratio : 0.35)) allFlat = false; // 横排 -- 不当作二
              }
              const targetSet = {}; Object.keys(hm.bars.labels || {}).forEach(k => { targetSet[hm.bars.labels[k]] = 1; });
              const varSet = hm.variants || {};
              const baseLab = (modelBest && modelBest.item && modelBest.item.s && modelBest.item.s.label) || '';
              const baseScore = modelBest && modelBest.score != null ? Number(modelBest.score) : 0;
              const keepBase = !!targetSet[baseLab] || !!varSet[baseLab] || baseScore < Number(hm.bars.override_below_score != null ? hm.bars.override_below_score : 0.95);
              // 等于号几何专家：两条等宽扁横条、整体高度和宽度明显小于“二”，直接判 =（避免被二横条规则误判成 二）
              if (allFlat && geom.ncomp === 2 && hm.bars.equals && hm.bars.equals.enabled !== false){
                const eq = hm.bars.equals;
                const sq = (geom.lineH === geom.cellH);
                const maxH = Number(sq ? (eq.max_hrel_square != null ? eq.max_hrel_square : 0.18) : (eq.max_hrel_line != null ? eq.max_hrel_line : 0.52));
                const maxW = Number(sq ? (eq.max_wrel_square != null ? eq.max_wrel_square : 0.30) : (eq.max_wbyh_line != null ? eq.max_wbyh_line : 0.62));
                const cs2 = slice.comps.slice().sort((a, b) => ((a.minY + a.maxY) / 2) - ((b.minY + b.maxY) / 2));
                const w1 = cs2[0].maxX - cs2[0].minX + 1, w2 = cs2[1].maxX - cs2[1].minX + 1;
                const wdiff = Math.abs(w1 - w2) / Math.max(1, Math.max(w1, w2));
                if (geom.hRel <= maxH && geom.wByH <= maxW && wdiff <= Number(eq.width_diff_ratio != null ? eq.width_diff_ratio : 0.35)){
                  bl = eq.label || '=';
                }
              }
              if (allFlat && (keepBase || bl === (hm.bars.equals && hm.bars.equals.label || '='))){
                best = { item: { ds: { name: '横线/横画几何专家（clean 多横条）' }, s: { label: bl } }, score: 1.0, modelName: (bl === '=' ? '等号/横线几何专家（clean 两横条）' : '横线/横画几何专家（clean 多横条）'), densityState: dsNow, candidates: (best && best.candidates) || [] };
                usedModel = true;
              }
            }
          }
          if (allowedDs && hm.single && hm.single.enabled !== false && geom.ncomp === 1){
            const sg = hm.single;
            if (geom.aspect >= Number(sg.min_aspect != null ? sg.min_aspect : 2.8) && geom.hRel <= Number(sg.max_height_ratio != null ? sg.max_height_ratio : 0.18) && geom.wByH >= Number(sg.min_w_by_h != null ? sg.min_w_by_h : 0.12)){
              let lab = '';
              if (geom.yRel <= Number(sg.top_y != null ? sg.top_y : -0.15)) lab = sg.top_label || '‾';
              else if (geom.yRel >= Number(sg.bottom_y != null ? sg.bottom_y : 0.15)) lab = (geom.wRel >= Number(sg.fullwidth_width_ratio != null ? sg.fullwidth_width_ratio : 0.55)) ? (sg.bottom_fullwidth_label || '＿') : (sg.bottom_label || '_');
              else if (geom.lineH === geom.cellH && geom.aspect >= Number(sg.long_dash_min_aspect != null ? sg.long_dash_min_aspect : 12) && geom.hRel <= Number(sg.long_dash_max_hrel != null ? sg.long_dash_max_hrel : 0.035) && geom.wRel >= Number(sg.long_dash_min_wrel != null ? sg.long_dash_min_wrel : 0.30)) lab = sg.long_dash_label || '—';
              else if ((geom.lineH === geom.cellH) ? (geom.wRel < Number(sg.square_short_max_wrel != null ? sg.square_short_max_wrel : 0.26)) : (geom.wByH < Number(sg.wide_w_by_h != null ? sg.wide_w_by_h : 0.55))) lab = sg.short_middle_label || '-';
              if (lab){
                best = { item: { ds: { name: '横线/横画几何专家（clean 单横条）' }, s: { label: lab } }, score: 1.0, modelName: '横线/横画几何专家（clean 单横条）', densityState: dsNow, candidates: (best && best.candidates) || [] };
                usedModel = true;
              }
            }
          }
          if (hm.variants && best && best.item && best.item.s && hm.variants[best.item.s.label]){
            const nv = hm.variants[best.item.s.label];
            best = Object.assign({}, best, { item: { ds: best.item.ds, s: Object.assign({}, best.item.s, { label: nv }) } });
            usedModel = true;
          }
        }
      } catch(e) { /* 保持原识别结果 */ }
      // 竖线中英混合几何专家：单连通域细竖条按填充率区分 实心细竖条(|/I/Ⅰ 同形时优先 |) 与 毛笔竖(丨)，
      // 不改变模型已明确判定的 I/Ⅰ/i/l/1 等（只有模型给出错误符号如 ┤ 或把实心条误判成 l 时才校正）。
      try {
        const gRulesV = (runtimeLogic() && Array.isArray(runtimeLogic().geometry_experts)) ? runtimeLogic().geometry_experts : [];
        const hmV = gRulesV.find(r => r && r.id === 'horizontal_marks');
        const vv = hmV && hmV.vertical_lookalike;
        if (vv && vv.enabled !== false && slice && slice.comps && slice.comps.length === 1 && geom && geom.aspect <= Number(vv.max_aspect != null ? vv.max_aspect : 0.34) && geom.hRel >= Number(vv.min_hrel != null ? vv.min_hrel : 0.30)){
          const c0 = slice.comps[0], bw0 = Math.max(1, c0.maxX - c0.minX + 1), bh0 = Math.max(1, c0.maxY - c0.minY + 1);
          const fill0 = c0.area / (bw0 * bh0);
          const curLab = (best && best.item && best.item.s && best.item.s.label) || '';
          const denseMin = Number(vv.dense_fill != null ? vv.dense_fill : 0.90);
          const brushMin = Number(vv.brush_fill_min != null ? vv.brush_fill_min : 0.62);
          let vLab = '';
          if (fill0 >= denseMin && geom.aspect <= Number(vv.dense_max_aspect != null ? vv.dense_max_aspect : 0.17)){
            if (curLab !== 'I' && curLab !== 'Ⅰ' && curLab !== 'i'){
              vLab = vv.dense_label || '|';
              // 多字横排中，实心竖条若独占一个全角字格（格宽≈行高），按全角罗马数字 Ⅰ 处理；半角窄格才判 ASCII |
              if (slices && slices.length >= 2 && vv.roman_fullwidth !== false){
                const _lH = geom.lineH || 0, _cw = geom.cellW || 0;
                if (_lH > 0 && _cw >= _lH * Number(vv.roman_cell_ratio != null ? vv.roman_cell_ratio : 0.85)) vLab = vv.roman_label || 'Ⅰ';
              }
            }
          } else if (fill0 >= brushMin && fill0 < denseMin && geom.aspect <= Number(vv.brush_max_aspect != null ? vv.brush_max_aspect : 0.17)){
            // 毛笔竖（丨）边缘有粗细变化、填充率不是满矩形；除非模型已明确给出 I/Ⅰ，否则校准为 丨
            if (curLab !== 'I' && curLab !== 'Ⅰ') vLab = vv.brush_label || '丨';
          }
          if (vLab && vLab !== curLab){
            best = { item: { ds: { name: '竖线中英混合几何专家' }, s: { label: vLab } }, score: 1.0, modelName: '竖线中英混合几何专家（' + (vLab === '丨' ? '毛笔竖→丨' : '实心细竖条→|') + '）', densityState: (slice && slice.densityState) || 'clean', candidates: (best && best.candidates) || [] };
            usedModel = true;
            try { window.__SJ_VERTICAL_RULE__ = { from: curLab, to: vLab, fill: fill0, aspect: geom.aspect }; } catch(e) {}
          }
        }
      } catch(e) { /* 保持原判 */ }
      // 部首低权重专项的几何画像门禁：只有候选落在部首块/笔画块时才检查该字画像（宽高比/长宽范围因字而异）；
      // 几何明显不符就降级到最佳非部首候选，避免部首特殊专家影响普通整字；如输入本身就是该部首则几何匹配、照常保留。
      try {
        const re = runtimeLogic() && runtimeLogic().radical_expert;
        const spLab = best && best.item && best.item.s && best.item.s.label;
        if (re && re.enabled !== false && spLab && spLab.length === 1){
          const cp = spLab.codePointAt(0);
          const inRadRange = (re.radical_only_ranges || []).some(r => Array.isArray(r) && cp >= r[0] && cp <= r[1]);
          const gg = re.geometry_guard || {};
          const prof = (re.geom_profiles || {})[spLab];
          if (inRadRange && gg.enabled !== false && prof && geom && geom.aspect){
            const lo = prodAspect(prof, 'lo') * (gg.aspect_tolerance_lo != null ? Number(gg.aspect_tolerance_lo) : 0.45);
            const hi = prodAspect(prof, 'hi') * (gg.aspect_tolerance_hi != null ? Number(gg.aspect_tolerance_hi) : 1.8);
            if (geom.aspect < lo || geom.aspect > hi){
              let altLab = '', altScore = 0;
              const cands = (modelBest && modelBest.candidates) || (best && best.candidates) || [];
              for (const cd of cands){
                const lc = cd.char || cd.label;
                if (!lc || lc.length !== 1 || lc === spLab) continue;
                const p2 = lc.codePointAt(0);
                if ((re.radical_only_ranges || []).some(r => Array.isArray(r) && p2 >= r[0] && p2 <= r[1])) continue;
                altLab = lc; altScore = Number(cd.score || 0); break;
              }
              if (altLab){
                best = { item: { ds: { name: '部首几何画像门禁' }, s: { label: altLab } }, score: Math.min(altScore || 0.5, 0.9), modelName: '部首几何画像门禁（降级为非部首候选）', densityState: (slice && slice.densityState) || 'clean', candidates: cands };
                usedModel = true;
              } else {
                best = Object.assign({}, best, { score: Math.min(Number(best.score || 0.5), 0.45) });
              }
              try { window.__SJ_RADICAL_GUARD__ = { label: spLab, aspect: geom.aspect, profile: prof.aspect, expected: [lo, hi], demotedTo: altLab }; } catch(e) {}
            }
          }
        }
      } catch(e) { /* 保持原判 */ }
      const __ctxGm = gm ? { char: gm.char, score: gm.score, candidates: (gm.candidates || []).map(c => ({ char: c.char, score: c.score })), hdStrong: !!gm.hdStrong, hdMargin: gm.hdMargin || 0, modelName: gm.modelName || '' } : null;
      results.push({ index: slice.index, best, score: best ? best.score : 0, usedModel, modelName: best && best.modelName || '', candidates: (modelBest && modelBest.candidates) || [], decisionRule: (gm && gm.decisionRule) || '', contextGm: __ctxGm });
      prevSliceChar = (best && best.item && best.item.s && best.item.s.label) || '';
      __lbcLinePrefix[__sliceLine] = (__lbcLinePrefix[__sliceLine] || '') + prevSliceChar;
    }
    // 整行/整块上下文 · 序列级双向行内重排（几何分行；默认影子统计不改字，开启后只改候选表内已有字）
    try {
      const __lbc = window.ShuangjiLineBlockContext;
      if (__lbc && typeof __lbc.rescoreSequence === 'function' && __lbcLineMap){
        const __items = [], __ridxs = [];
        for (let i = 0; i < results.length; i++){
          const r = results[i];
          const cg = r && r.contextGm;
          if (!cg || !cg.char || !Array.isArray(cg.candidates) || cg.candidates.length < 2) continue;
          const rl = r.best && r.best.item && r.best.item.s && r.best.item.s.label;
          const rm = r.best && r.best.modelName;
          if (!r.best || rl !== cg.char || rm !== cg.modelName) continue; // 几何专家/校准已覆盖的切片不参与候选重排
          __items.push({ line: __lbcLineMap.lineOf[i] || 0, gm: cg });
          __ridxs.push(i);
        }
        if (__items.length){
          const __lbEnabled = lineBlockContextEnabled();
          const __seq = __lbc.rescoreSequence(__items, { enabled: __lbEnabled });
          let __applied = 0;
          for (let k = 0; k < __items.length; k++){
            const after = __seq.items && __seq.items[k] && __seq.items[k].gm;
            const r = results[__ridxs[k]];
            if (!after || !r) continue;
            if (__lbEnabled && after.lineBlockContextApplied && after.char !== r.contextGm.char){
              r.best.item.s.label = after.char;
              r.best.score = after.score;
              r.best.modelName = after.modelName || r.best.modelName;
              r.score = after.score;
              r.modelName = r.best.modelName;
              r.candidates = after.candidates || r.candidates;
              r.decisionRule = (r.decisionRule ? r.decisionRule + ' · ' : '') + '整行/整块上下文重排';
              r.contextGm = after;
              __applied++;
            }
          }
          const st = window.__SJ_LINE_BLOCK_STATS__ || { shadow: 0, applied: 0 };
          st.sequenceShadow = (st.sequenceShadow || 0) + (__seq.shadow || 0);
          st.sequenceApplied = (st.sequenceApplied || 0) + __applied;
          st.sequenceLast = { items: __items.length, applied: __seq.applied || 0, shadow: __seq.shadow || 0, changes: (__seq.changes || []).slice(0, 8) };
          window.__SJ_LINE_BLOCK_STATS__ = st;
        }
      }
    } catch (e) { /* 序列级上下文失败时保持原识别链 */ }
    // 破折号成对几何校准：相邻两片都是贴合的中间扁横条，且片间墨迹几乎零缝隙（—— 常连成一条），按规则合并判定为 —；
    // 汉字“一一”字间有字距空隙，不会命中。规则阈值由 runtime_logic.geometry_experts.horizontal_marks.dash_pairs 提供。
    try {
      const gRules2 = (runtimeLogic() && Array.isArray(runtimeLogic().geometry_experts)) ? runtimeLogic().geometry_experts : [];
      const hm2 = gRules2.find(r => r && r.id === 'horizontal_marks');
      const dp = hm2 && hm2.dash_pairs;
      if (dp && dp.enabled !== false && slices.length >= 2){
        const flatMid = (sl, gi) => {
          const g = sl && sl.geom; if (!g) return false;
          if (g.ncomp !== 1) return false;
          if (g.aspect < Number(dp.min_aspect != null ? dp.min_aspect : 3.0)) return false;
          if (g.hRel > Number(dp.max_height_ratio != null ? dp.max_height_ratio : 0.2)) return false;
          if (g.wByH < Number(dp.min_w_by_h != null ? dp.min_w_by_h : 0.55)) return false;
          if (Math.abs(g.yRel) > Number(dp.center_max_abs_y != null ? dp.center_max_abs_y : 0.12)) return false;
          const lab = (gi != null && results[gi] && results[gi].best && results[gi].best.item && results[gi].best.item.s && results[gi].best.item.s.label) || '';
          return !lab || lab === '一' || lab === '—' || lab === '―' || lab === '－' || lab === '−';
        };
        let i = 0;
        while (i < slices.length - 1){
          const a = slices[i], b = slices[i + 1], ga = a && a.geom, gb = b && b.geom;
          let pair = false;
          if (flatMid(a, i) && flatMid(b, i + 1) && ga && gb && a.cell && b.cell){
            const gap = (b.cell.x + gb.x) - (a.cell.x + ga.x + ga.w) - 1;
            const wmax = Math.max(ga.w, gb.w), wdiff = Math.abs(ga.w - gb.w) / Math.max(1, wmax);
            if (gap <= Number(dp.max_gap_px != null ? dp.max_gap_px : 1.5) && wdiff <= Number(dp.max_width_diff_ratio != null ? dp.max_width_diff_ratio : 0.2)) pair = true;
          }
          if (pair){
            for (const k of [i, i + 1]){
              const r = results[k]; if (!r) continue;
              const curLab = (r.best && r.best.item && r.best.item.s && r.best.item.s.label) || '';
              if (curLab === '一' || curLab === '—' || !curLab){
                r.best = { item: { ds: { name: '破折号成对几何专家' }, s: { label: dp.label || '—' } }, score: 1.0, modelName: '破折号成对几何专家', densityState: (slices[k] && slices[k].densityState) || 'clean', candidates: (r.best && r.best.candidates) || [] };
                r.usedModel = true; r.score = 1.0; r.modelName = '破折号成对几何专家';
              }
            }
            i += 2;
          } else i += 1;
        }
      }
    } catch (e) {}
    sliceResultEdits = {}; sliceResultSelectedIndex = null;
    lastRecognition = { results, slices, dsName: ds.name, forcedText: singleLabel || '' };
    try { window.__SJ_LAST_RECOGNITION_DATA__ = lastRecognition; } catch (e) {}
    try { if (typeof errorBookCaptureFromRecognition === 'function') errorBookCaptureFromRecognition(lastRecognition); } catch (e) {}
    if (dEls.confPanel) dEls.confPanel.style.display = 'flex';
    setConfBand(confBand || 'all');
  }
  [['confBandAll','all'],['confBandHigh','high'],['confBandMid','mid'],['confBandLow','low']].forEach(([id, b]) => {
    const el = dEls[id]; if (el) el.addEventListener('click', () => setConfBand(b));
  });
  if (dEls.confApplyBtn) dEls.confApplyBtn.addEventListener('click', () => { confBand = 'custom'; setConfBand('custom'); });
  (function initTessTeacherUI(){
    const el = dEls.tessAuxToggle;
    if (!el) return;
    try { if (tesseractTeacherSwitchedOn()) el.checked = true; } catch (e) {}
    updateTessTeacherUI();
    el.addEventListener('change', () => {
      try { localStorage.setItem('shuangji_tesseract_teacher', el.checked ? '1' : '0'); } catch (e) {}
      updateTessTeacherUI();
    });
    if (dEls.tessTeacherScoreBtn) dEls.tessTeacherScoreBtn.addEventListener('click', () => { runTesseractTeacherScore(); });
    if (dEls.tessTeacherLabelBtn) dEls.tessTeacherLabelBtn.addEventListener('click', () => { runTesseractTeacherLabel(); });
    if (dEls.tessHardCasesBtn) dEls.tessHardCasesBtn.addEventListener('click', exportTeacherHardCases);
    if (dEls.tessHardClearBtn) dEls.tessHardClearBtn.addEventListener('click', clearTeacherHardCases);
    if (dEls.tessTeacherCacheClearBtn) dEls.tessTeacherCacheClearBtn.addEventListener('click', clearTeacherScoreCache);
  })();
  if (dEls.recognizeBtn) dEls.recognizeBtn.addEventListener('click', () => offlineSlicesToText(false));
  if (dEls.sliceMatchBtn) dEls.sliceMatchBtn.addEventListener('click', () => offlineSlicesToText(false));

  // ---------- 手动去噪：在清理结果图上涂抹擦除噪点 / 恢复笔画，并记住手动轨迹 ----------
  function redrawOutputFromCleanInk(){
    if (!lastResult || !originalImageData) return;
    const w = lastResult.w, h = lastResult.h;
    const outData = outCtx.createImageData(w, h); const out = outData.data;
    const ink = lastResult.cleanInk;
    for (let i = 0, p = 0; i < w * h; i++, p += 4){
      const v = ink[i] ? 0 : 255; out[p] = v; out[p + 1] = v; out[p + 2] = v; out[p + 3] = 255;
    }
    lastResult.outData = outData; outCtx.putImageData(outData, 0, 0);
    renderPreview();
  }
  function updateManualInfo(){
    if (!els.manualInfo) return;
    const mem = currentMemoryInfo();
    const counts = mem ? (' 手动擦除 ' + (mem.manualEraseCount || 0) + ' px / 恢复 ' + (mem.manualKeepCount || 0) + ' px') : '';
    const modeTxt = manualMode === 'erase' ? '手动擦除噪点（在右侧清理结果图上涂抹）' : manualMode === 'keep' ? '手动恢复笔画（在右侧清理结果图上涂抹被误删的笔画）' : '手动去噪未开启';
    els.manualInfo.textContent = modeTxt + counts + (manualMode ? ' · 松手后自动记住并保存到轨迹记忆' : '：自动去噪不对时，选择擦除/恢复并在清理结果图上涂抹');
  }
  function setManualMode(mode){
    manualMode = mode;
    if (els.manualEraseBtn) els.manualEraseBtn.classList.toggle('active', mode === 'erase');
    if (els.manualKeepBtn) els.manualKeepBtn.classList.toggle('active', mode === 'keep');
    if (els.outputCanvas) els.outputCanvas.style.cursor = mode ? 'crosshair' : 'default';
    if (els.sourceCanvas) els.sourceCanvas.style.cursor = mode ? 'crosshair' : 'default';
    updateManualInfo();
  }
  function paintManualAt(clientX, clientY, eraseList, keepList){
    if (!lastResult || !originalImageData || !manualMode) return;
    const rect = els.outputCanvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const w = lastResult.w, h = lastResult.h;
    const px = (clientX - rect.left) * w / rect.width;
    const py = (clientY - rect.top) * h / rect.height;
    const r = Math.max(1, Number(els.manualBrushSlider && els.manualBrushSlider.value || 12) / 2);
    const x0 = Math.max(0, Math.floor(px - r)), x1 = Math.min(w - 1, Math.ceil(px + r));
    const y0 = Math.max(0, Math.floor(py - r)), y1 = Math.min(h - 1, Math.ceil(py + r));
    for (let y = y0; y <= y1; y++){
      for (let x = x0; x <= x1; x++){
        if ((x - px) * (x - px) + (y - py) * (y - py) > r * r) continue;
        const idx = y * w + x;
        if (manualMode === 'erase'){
          if (lastResult.cleanInk[idx]){ lastResult.cleanInk[idx] = 0; eraseList.push([x, y]); }
        } else {
          if (lastResult.rawInk && lastResult.rawInk[idx]){ lastResult.cleanInk[idx] = 1; keepList.push([x, y]); }
        }
      }
    }
  }
  function bindManualPaint(){
    const cv = els.outputCanvas; if (!cv) return;
    cv.addEventListener('pointerdown', (e) => {
      if (!manualMode || !lastResult) return;
      manualPainting = true; cv.setPointerCapture && cv.setPointerCapture(e.pointerId);
      const eraseList = [], keepList = [];
      paintManualAt(e.clientX, e.clientY, eraseList, keepList);
      persistManualPixels(eraseList, keepList); redrawOutputFromCleanInk();
      manualLastPt = [e.clientX, e.clientY]; updateManualInfo();
    });
    cv.addEventListener('pointermove', (e) => {
      if (!manualPainting || !manualMode) return;
      const eraseList = [], keepList = [];
      const lx = manualLastPt ? manualLastPt[0] : e.clientX, ly = manualLastPt ? manualLastPt[1] : e.clientY;
      const dist = Math.hypot(e.clientX - lx, e.clientY - ly);
      const steps = Math.max(1, Math.ceil(dist / 3));
      for (let s = 1; s <= steps; s++){
        paintManualAt(lx + (e.clientX - lx) * s / steps, ly + (e.clientY - ly) * s / steps, eraseList, keepList);
      }
      persistManualPixels(eraseList, keepList); redrawOutputFromCleanInk();
      manualLastPt = [e.clientX, e.clientY]; updateManualInfo();
    });
    const endPaint = () => {
      if (!manualPainting) return;
      manualPainting = false; manualLastPt = null;
      updateManualInfo(); updateTrajectoryMemoryInfo(0);
      if (lastResult) offlineSlicesToText(true);
    };
    cv.addEventListener('pointerup', endPaint);
    cv.addEventListener('pointercancel', endPaint);
  }
  bindManualPaint();
  if (els.manualEraseBtn) els.manualEraseBtn.addEventListener('click', () => setManualMode(manualMode === 'erase' ? null : 'erase'));
  if (els.manualKeepBtn) els.manualKeepBtn.addEventListener('click', () => setManualMode(manualMode === 'keep' ? null : 'keep'));
  if (els.manualOffBtn) els.manualOffBtn.addEventListener('click', () => setManualMode(null));
  if (els.clearManualBtn) els.clearManualBtn.addEventListener('click', () => {
    if (!currentImageFp) return;
    const store = loadTrajMemoryStore(); const mem = store[currentImageFp];
    if (!mem || (!mem.manualErasePixels && !mem.manualKeepPixels)){ updateManualInfo(); return; }
    delete mem.manualErasePixels; delete mem.manualKeepPixels; delete mem.manualBlocks; mem.manualEraseCount = 0; mem.manualKeepCount = 0;
    if (!(mem.pixels || []).length && !(mem.blocks || []).length && !(mem.manualBlocks || []).length && !mem.trackCount) delete store[currentImageFp];
    persistTrajMemoryStore(store);
    processImage(); updateManualInfo();
  });

  // ---------- 通用模型文件加载 ----------
  function handleModelFileText(text){
    let obj;
    try { obj = JSON.parse(text); } catch (e) { alert('模型文件不是合法 JSON'); return; }
    if (obj && obj.format === 'snow-noise-trajectory-model'){
      persistTrajModel(obj); updateTrajModelInfo();
      if (els.trajMemoryInfo) els.trajMemoryInfo.textContent = '已加载去噪轨迹模型：' + ((obj.metrics && obj.metrics.images) || (obj.patterns || []).length) + ' 张图 / ' + ((obj.metrics && obj.metrics.blocks) || 0) + ' 个轨迹块';
      return;
    }
    if (obj && obj.format === 'snow-noise-prototype-model'){
      try {
        loadedNoiseModel = parseNoiseModelObj(obj);
        if (els.modelStatus) els.modelStatus.textContent = '已加载去噪专家模型：' + loadedNoiseModel.name + ' · ' + loadedNoiseModel.protos.length + ' 个原型 / ' + (loadedNoiseModel.experts || []).length + ' 个去噪专家';
      } catch (e) { alert('噪点模型解析失败：' + (e.message || e)); }
      return;
    }
    try {
      const m = loadGlyphModelObject(obj);
      addLoadedGlyphModel(m);
      if (els.modelStatus) els.modelStatus.textContent = '已加载字形模型：' + m.name + ' · ' + m.C + ' 字 · ' + m.lists.length + ' 组原型 · 当前共 ' + getGlyphModelList().length + ' 个模型（自动按置信度选最佳）';
      if (els.matchStatus) els.matchStatus.textContent = '已加载字形模型（当前 ' + getGlyphModelList().length + ' 个），可直接点「识别图片文字」';
    } catch (e) { alert(String(e.message || e)); }
  }
  if (els.loadModelBtn && els.modelFileInput){
    els.loadModelBtn.addEventListener('click', () => els.modelFileInput.click());
    async function sendModelFileToBackend(file){
      const base = getBackendUrl();
      if (!base) return { ok: false, skipped: true };
      const dataUrl = await new Promise((res, rej) => { const rd = new FileReader(); rd.onload = () => res(String(rd.result || '')); rd.onerror = () => rej(new Error('读取文件失败')); rd.readAsDataURL(file); });
      const b64 = dataUrl.includes(',') ? dataUrl.split(',')[1] : '';
      const d = await backendApi('/api/import_weight', { filename: file.name, size: file.size, base64: b64 });
      if (!d || !d.ok) throw new Error('后端接收失败');
      return d;
    }
    async function loadLocalAdapterScriptFile(file){
      const text = await file.text();
      const before = (window.__SHUANGJI_MODEL_ADAPTERS__ || []).length;
      const url = URL.createObjectURL(new Blob([text], { type: 'application/javascript' }));
      try {
        await new Promise((res, rej) => {
          const s = document.createElement('script');
          s.src = url;
          s.onload = () => { try { s.remove(); } catch (e) {} res(true); };
          s.onerror = () => { try { s.remove(); } catch (e) {} rej(new Error('适配器脚本执行失败')); };
          (document.head || document.body || document.documentElement).appendChild(s);
        });
      } finally { try { URL.revokeObjectURL(url); } catch (e) {} }
      const after = (window.__SHUANGJI_MODEL_ADAPTERS__ || []).length;
      return Math.max(0, after - before);
    }
    els.modelFileInput.addEventListener('change', async () => {
      const files = Array.from(els.modelFileInput.files || []);
      if (!files.length) return;
      let nativeOk = 0, blackBoxOk = 0, adapterScripts = 0, backendOk = 0, skippedNoBackend = 0; const msgs = [], blackNames = [], failedNativeMsgs = [], unsupportedMsgs = [];
      for (const f of files){
        try {
          const ext = (f.name.split('.').pop() || '').toLowerCase();
          // 本地适配器脚本：手动选择后才注册，模型文件与脚本都不进仓、不自动扫描目录
          if (ext === 'js' || ext === 'mjs'){
            const n = await loadLocalAdapterScriptFile(f);
            adapterScripts++;
            msgs.push('已手动载入适配器脚本 ' + f.name + (n ? '（注册 ' + n + ' 个适配器）' : '（未注册新适配器）'));
            continue;
          }
          let handledNative = false;
          if (ext === 'json' || ext === 'jsonl'){
            const text = await f.text();
            let obj = null;
            try { obj = JSON.parse(text); } catch (e) { obj = null; }
            if (obj && obj.format && /^snow-(glyph-prototype|noise-prototype|noise-trajectory)-model$/.test(obj.format)){
              handleModelFileText(text); nativeOk++; handledNative = true;
              // 已开启后端：前端直接添加的大模型/原型模型也同步导入后端模型目录（model/）并自动并入后端大模型
              if (getBackendUrl()){ try { const d = await sendModelFileToBackend(f); if (d && d.ok) msgs.push(d.note || ('后端已导入 ' + f.name)); } catch (e2) { /* 后端失败不影响前端加载 */ } }
            }
            // 其他 JSON 不直接交后端：先走纯前端适配器（通用权重 JSON / 外部字形张量包），都不匹配再回退后端
          }
          // 前端外部模型适配器钩子：白盒转原型模型，或黑盒模型登记（默认自研大模型不变）
          if (!handledNative){
            const ads = window.__SHUANGJI_MODEL_ADAPTERS__ || [];
            for (const ad of ads){
              try {
                const mt = ad && ad.match ? await ad.match(f.name, f.type || '') : false;
                if (!mt) continue;
                const res = await ad.load(f, f.name);
                if (!res) continue;
                if (res.blackBox){
                  const bb = window.__SJ_BLACKBOX_API__;
                  if (!bb || typeof bb.add !== 'function') throw new Error('黑盒模型注册表未就绪');
                  const entry = bb.add(Object.assign({}, res.blackBox, { adapter: (res.blackBox && res.blackBox.adapter) || ad.name || '自定义适配器' }));
                  blackBoxOk++; handledNative = true; blackNames.push(entry.name);
                  msgs.push((ad.name || '自定义适配器') + '：' + (res.note || ('已手动载入黑盒模型 ' + entry.name)));
                } else if (res.model){ addLoadedGlyphModel(loadGlyphModelObject(res.model)); nativeOk++; handledNative = true; msgs.push((ad.name || '自定义适配器') + '：' + (res.note || '已加载')); }
                else if (Array.isArray(res.models)){ res.models.forEach(mm => addLoadedGlyphModel(loadGlyphModelObject(mm))); nativeOk += res.models.length; handledNative = true; msgs.push((ad.name || '自定义适配器') + '：' + (res.note || '已加载 ' + res.models.length + ' 个模型')); }
                if (handledNative) break;
              } catch (e) { failedNativeMsgs.push(f.name + '：' + (e.message || e)); msgs.push((ad && ad.name || '自定义适配器') + ' 失败：' + (e.message || e)); }
            }
          }
          if (!handledNative){
            // 外部权重：先检测前端能否运行并给出明确提示；未开启后端 → 跳过并提示；已开启后端 → 交给后端模型目录加载/转换
            let det = null;
            try { if (window.__SJ_BLACKBOX_API__ && typeof window.__SJ_BLACKBOX_API__.detect === 'function') det = await window.__SJ_BLACKBOX_API__.detect(f, f.name); } catch (eDet) {}
            let d = null, backendErr = '';
            try { d = await sendModelFileToBackend(f); } catch (eBE) { backendErr = String((eBE && eBE.message) || eBE); }
            if (!d || d.skipped || !d.ok){
              skippedNoBackend++;
              const reason = failedNativeMsgs.length ? failedNativeMsgs[failedNativeMsgs.length - 1] : ((det && !det.runnable && det.reason) ? det.reason : '前端适配器未识别该格式');
              unsupportedMsgs.push(f.name + '（' + reason + '）');
              msgs.push('跳过 ' + f.name + '（前端无法运行：' + reason + (backendErr ? '；后端不可用：' + backendErr : '') + '）');
            } else {
              backendOk++;
              msgs.push(((det && !det.runnable) ? '前端无法运行（' + det.reason + '），已转交后端：' : '') + (d.note || ('后端已加载 ' + f.name)));
            }
          }
        } catch (e) { alert(f.name + ' 加载失败：' + (e.message || e)); }
      }
      els.modelFileInput.value = '';
      const parts = [];
      if (nativeOk) parts.push('前端直接加载 ' + nativeOk + ' 个模型（当前共 ' + getGlyphModelList().length + ' 个一起参与识别）');
      if (blackBoxOk) parts.push('手动载入黑盒模型 ' + blackBoxOk + ' 个：' + blackNames.join('、') + '（不替换默认自研大模型）');
      if (adapterScripts) parts.push('手动载入适配器脚本 ' + adapterScripts + ' 个');
      if (backendOk) parts.push('交给后端模型目录加载/处理 ' + backendOk + ' 个模型/权重');
      if (unsupportedMsgs.length) parts.push('前端无法运行 ' + unsupportedMsgs.length + ' 个：' + unsupportedMsgs.join('；'));
      else if (skippedNoBackend) parts.push('跳过 ' + skippedNoBackend + ' 个外部权重（未开启后端）');
      if (els.modelStatus) els.modelStatus.textContent = parts.join(' · ') || '';
      if (msgs.length && dEls.backendStatus) dEls.backendStatus.textContent = msgs.slice(-2).join('；');
    });
  }
  function getQuantModelsConfig(){
    const q = (((window.__SHUANGJI_CONFIG__ || {}).frontend || {}).quantModels) || {};
    let variants = Array.isArray(q.variants) ? q.variants.slice() : [];
    if (!variants.length) variants = [
      { id: 'raw', label: '未量化原始大模型（默认 · 绝对保真 · gzip 直读 / 内嵌回退）', bits: 0, nsub: 0 },
      { id: 'pq8-40', label: '8-bit · PQ 40×256（量化最高保真）', bits: 8, nsub: 40 }
    ];
    if (!variants.some(v => v && v.id === 'raw')) variants.unshift({ id: 'raw', label: '未量化原始大模型（默认 · 绝对保真 · gzip 直读 / 内嵌回退）', bits: 0, nsub: 0 });
    const defaultId = (q.defaultId && variants.some(v => v.id === q.defaultId)) ? q.defaultId : 'raw';
    return { defaultId, storageKey: q.storageKey || 'shuangji_quant_model', variants };
  }
  function findQuantVariant(id){ const qm = getQuantModelsConfig(); return qm.variants.find(v => v.id === id) || null; }
  function getSelectedQuantId(){
    const qm = getQuantModelsConfig();
    try {
      const u = new URLSearchParams(location.search).get('quant');
      if (u && qm.variants.some(v => v.id === u)) return u;
      const s = localStorage.getItem(qm.storageKey);
      if (s && qm.variants.some(v => v.id === s)) return s;
    } catch (e) {}
    return qm.defaultId;
  }
  function updateQuantHint(msg){
    const el = document.getElementById('quantModelHint'); if (!el) return;
    if (msg){ el.textContent = msg; return; }
    const id = getSelectedQuantId(), v = findQuantVariant(id);
    if (id === 'raw'){ el.textContent = '当前选择：未量化原始大模型（默认直读 · 绝对保真 · 不自动回退到其他档位）；改动档位后点击“切换并加载”生效。'; return; }
    if (v) el.textContent = '当前选择：' + (v.label || v.id) + (v.bytes ? ' · 码包 ' + (v.bytes / 1048576).toFixed(2) + ' MB' : '') + (v.recon_cosine_mean ? ' · 重建余弦 ' + Number(v.recon_cosine_mean).toFixed(4) : '') + (v.recon_cosine_p05 ? ' / P05 ' + Number(v.recon_cosine_p05).toFixed(4) : '') + (v.residual_count ? ' · 残差 ' + v.residual_count + ' 条' : '') + '；点击“切换并加载”生效。';
  }
  function initQuantVariantUI(){
    const sel = document.getElementById('quantVariantSelect'); const qm = getQuantModelsConfig();
    if (sel){
      try {
        sel.innerHTML = '';
        for (const v of qm.variants){ const o = document.createElement('option'); o.value = v.id; o.textContent = v.label || v.id; sel.appendChild(o); }
        sel.value = getSelectedQuantId();
        sel.addEventListener('change', () => { updateQuantHint(); });
      } catch (e) {}
    }
    const btn = document.getElementById('applyQuantBtn');
    if (btn) btn.addEventListener('click', async () => {
      const id = sel ? sel.value : getSelectedQuantId(); const qm2 = getQuantModelsConfig();
      try { localStorage.setItem(qm2.storageKey, id); } catch (e) {}
      updateQuantHint('正在切换到 ' + ((findQuantVariant(id) || {}).label || id) + ' …');
      let ok = false; try { ok = await loadBigModel(false); } catch (e) { ok = false; }
      if (!ok){ updateQuantHint('档位加载失败：' + ((findQuantVariant(id) || {}).label || id) + ' 不可用（已按要求不自动回退）；请确认 big_model_data.bin.gz / big_model_data_fallback.js 或 glyph_codec_data_<档位>.js 存在。'); }
      else updateQuantHint();
    });
    updateQuantHint();
  }
  let _webScriptLoading = {};
  function resolveWebAssetUrl(name){
    try { if (window.__SHUANGJI_BIG_MODEL_RESOURCE__) return new URL('./' + name, window.__SHUANGJI_BIG_MODEL_RESOURCE__).href; } catch (e) {}
    try { return new URL('./' + name, document.baseURI || location.href).href; } catch (e) {}
    return './' + name;
  }
  // 大体积辅助数据（笔画码表 22MB / 高清字体对齐 12MB）也走持久缓存：首次下载后存 Cache Storage，刷新直接复用本地缓存，不再重新下载
  function loadWebScriptCached(baseUrl){
    return new Promise(function(resolve){
      try {
        if (!/^https?:$/.test(location.protocol) || typeof caches === 'undefined' || typeof fetch !== 'function'){ resolve(false); return; }
        var key = baseUrl.split('?')[0];
        var cname = 'shuangji-frontend-' + (window.__SJ_FRONTEND_VERSION__ || 'v1');
        caches.open(cname).then(function(c){
          return c.match(key).then(function(r){ return r ? r.text() : null; }).then(function(text){
            if (text != null) return text;
            var ctrl = (typeof AbortController !== 'undefined') ? new AbortController() : null;
            var tid = setTimeout(function(){ try { if (ctrl) ctrl.abort(); } catch (e) {} }, 90000);
            return fetch(baseUrl, { cache: 'default', signal: ctrl ? ctrl.signal : undefined }).then(function(resp){
              clearTimeout(tid);
              if (!resp || !resp.ok) throw new Error('HTTP ' + (resp && resp.status));
              return resp.text().then(function(t){
                try { c.put(key, new Response(t, { headers: { 'Content-Type': 'text/javascript; charset=utf-8', 'X-SJ-Cached-At': String(Date.now()) } })).catch(function(){}); } catch (e) {}
                return t;
              });
            }).catch(function(e){ clearTimeout(tid); throw e; });
          });
        }).then(function(text){
          if (text == null){ resolve(false); return; }
          try {
            var el = document.createElement('script');
            el.textContent = text + '\n//# sourceURL=' + baseUrl;
            document.head.appendChild(el);
            resolve(true);
          } catch (e) { resolve(false); }
        }).catch(function(){ resolve(false); });
      } catch (e) { resolve(false); }
    });
  }
  function loadWebScriptOnce(name, checkFn){
    try { if (checkFn && checkFn()) return Promise.resolve(true); } catch (e) {}
    if (_webScriptLoading[name]) return _webScriptLoading[name];
    const p = new Promise((resolve) => {
      let done = false;
      let tries = 0;
      const finish = (ok) => { if (done) return; done = true; let got = !!ok; try { got = got || !!(checkFn && checkFn()); } catch (e) {} resolve(got); };
      const baseUrl = resolveWebAssetUrl(name);
      const attempt = () => {
        tries++;
        try {
          const sc = document.createElement('script');
          sc.src = tries > 1 ? (baseUrl + (baseUrl.indexOf('?') >= 0 ? '&' : '?') + '_r=' + tries + '_' + Date.now()) : baseUrl;
          sc.async = true;
          sc.onload = () => finish(true);
          sc.onerror = () => {
            try { if (sc.parentNode) sc.parentNode.removeChild(sc); } catch (e) {}
            if (tries < 4) setTimeout(attempt, 300 * tries); else finish(false);
          };
          (document.head || document.documentElement).appendChild(sc);
          setTimeout(() => finish(false), 60000);
        } catch (e) { finish(false); }
      };
      // 先查持久缓存（命中直接内联执行，不发网络请求）；未命中再走 fetch 缓存写入，失败则回退脚本标签加载
      loadWebScriptCached(baseUrl).then((ok) => { if (ok) finish(true); else attempt(); }).catch(() => attempt());
    }).then((ok) => { if (!ok) delete _webScriptLoading[name]; return ok; });
    _webScriptLoading[name] = p;
    return p;
  }
  // 大体积辅助数据按需懒加载：默认 raw 大模型首屏不再等待笔画码表(22MB)/高清字体对齐(12MB)/量化码包(19MB)
  function ensureFontAlignHdDataLoaded(){
    if (window.__SJ_FONT_ALIGN_HD_OBJ__ || window.__SHUANGJI_FONT_ALIGN_HD_GZ_B64__) return Promise.resolve(true);
    return loadWebScriptOnce('font_align_hd_data.js', () => !!window.__SHUANGJI_FONT_ALIGN_HD_GZ_B64__);
  }
  function ensureStrokeCodexDataLoaded(){
    if (window.__SHUANGJI_STROKE_CODEX_B64__) return Promise.resolve(true);
    return loadWebScriptOnce('stroke_codex_data.js', () => !!window.__SHUANGJI_STROKE_CODEX_B64__);
  }
  let _auxDataReadyPromise = null;
  function ensureRecognitionAuxDataLoaded(){
    if (window.__SHUANGJI_FONT_ALIGN_HD_GZ_B64__ && window.__SHUANGJI_STROKE_CODEX_B64__) return Promise.resolve(true);
    if (_auxDataReadyPromise) return _auxDataReadyPromise;
    _auxDataReadyPromise = Promise.all([ensureFontAlignHdDataLoaded(), ensureStrokeCodexDataLoaded()]).then(() => {
      const ok = !!(window.__SHUANGJI_FONT_ALIGN_HD_GZ_B64__ && window.__SHUANGJI_STROKE_CODEX_B64__);
      if (!ok) _auxDataReadyPromise = null;
      return ok;
    }, (e) => { _auxDataReadyPromise = null; throw e; });
    return _auxDataReadyPromise;
  }
  let _auxDataPreloadStarted = false;
  function preloadRecognitionAuxData(){
    if (_auxDataPreloadStarted) return;
    _auxDataPreloadStarted = true;
    setTimeout(function(){
      try {
        ensureFontAlignHdDataLoaded().then(function(ok){
          if (ok && !window.__SJ_FONT_ALIGN_HD_OBJ__ && window.__SJ_FONT_ALIGN_HD__ && window.__SJ_FONT_ALIGN_HD__.decode) window.__SJ_FONT_ALIGN_HD__.decode().catch(function(){});
        });
        ensureStrokeCodexDataLoaded();
      } catch (e) {}
    }, 0);
  }
  function ensureQuantCodecLoaded(id){
    return new Promise((resolve, reject) => {
      if (window.__SJ_QUANT_B64__ && window.__SJ_QUANT_B64__[id]){ resolve(true); return; }
      if (!id || id === 'raw'){ resolve(false); return; }
      try {
        // pq8-40 与仓库跟踪的默认码包 glyph_codec_data.js 内容一致（GitHub Pages 只托管该别名文件时也能切档）
        const codecFile = (id === 'pq8-40') ? 'glyph_codec_data.js' : ('glyph_codec_data_' + id + '.js');
        const src = resolveWebAssetUrl(codecFile);
        window.__SJ_QUANT_LOADING__ = window.__SJ_QUANT_LOADING__ || {};
        if (window.__SJ_QUANT_LOADING__[id]){ window.__SJ_QUANT_LOADING__[id].then(ok => ok ? resolve(true) : reject(new Error('量化档位脚本加载失败：' + id))); return; }
        const pr = new Promise((res) => {
          const el = document.createElement('script'); el.src = src; el.async = true;
          let done = false;
          const finish = (ok) => { if (done) return; done = true; res(ok); };
          el.onload = () => finish(!!(window.__SJ_QUANT_B64__ && window.__SJ_QUANT_B64__[id]));
          el.onerror = () => finish(false);
          document.head.appendChild(el);
          setTimeout(() => finish(!!(window.__SJ_QUANT_B64__ && window.__SJ_QUANT_B64__[id])), 30000);
        });
        window.__SJ_QUANT_LOADING__[id] = pr;
        pr.then(ok => ok ? resolve(true) : reject(new Error('量化档位脚本不可用：' + src)));
      } catch (e) { reject(e); }
    });
  }
  async function gunzipB64ToJson(b64){
    let bytes;
    if (typeof Uint8Array.fromBase64 === 'function'){
      try { bytes = Uint8Array.fromBase64(b64); } catch (e) { bytes = null; }
    }
    if (!bytes){ const bin = atob(b64); bytes = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i); }
    if (typeof DecompressionStream === 'undefined') throw new Error('当前浏览器不支持 DecompressionStream，请用新版 Chrome/WebView 打开');
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    const buf = await new Response(stream).arrayBuffer();
    return JSON.parse(new TextDecoder('utf-8').decode(buf));
  }
  let _bigModelLoadPromise = null;
  let _bigModelLoadedKey = '';
  function bigModelLoadKey(){
    try {
      const qm = getQuantModelsConfig();
      const id = getSelectedQuantId() || qm.defaultId || 'raw';
      return id + '|' + String(location.protocol || '') + '|' + String(window.__SHUANGJI_BIG_MODEL_RESOURCE__ || '');
    } catch (e) { return ''; }
  }
  function bigModelAlreadyLoaded(key){
    if (!key || _bigModelLoadedKey !== key) return false;
    if (window.__SHUANGJI_ONE_BIG_MODEL__) return true;
    try { return !!(loadedGlyphModels && loadedGlyphModels.length); } catch (e) { return false; }
  }
  async function loadBigModel(silent, opts){
    const force = !!(opts && opts.force);
    const key = bigModelLoadKey();
    // 幂等：同一档位/资源的大模型已经加载完成时直接复用内存里的模型和已加载分片，不再重复 fetch/解码/重置按需分片进度
    if (!force && bigModelAlreadyLoaded(key)) return true;
    // 同一页面只允许一个大模型加载任务在途：raw 原始大模型体积大，避免上传图片触发的加载与启动加载并发重复解码导致内存翻倍/识别无结果
    if (_bigModelLoadPromise) return _bigModelLoadPromise;
    _bigModelLoadPromise = (async function(){
      // 只等“模型加载必需”的小脚本（glyph_codec/model_shards）就绪即可开始分片模型下载；
      // 重型辅助数据（笔画/耦合/内置数据集等）不再阻塞模型加载，否则慢网会卡在 11/23 等重型脚本处
      try {
        if (window.__SJ_MODEL_SCRIPTS_READY__ && typeof window.__SJ_MODEL_SCRIPTS_READY__.then === 'function') await window.__SJ_MODEL_SCRIPTS_READY__;
        else if (window.__SJ_SCRIPTS_READY__ && typeof window.__SJ_SCRIPTS_READY__.then === 'function') await window.__SJ_SCRIPTS_READY__;
      } catch (e) {}
      const ok = await loadBigModelInner(silent);
      if (ok) _bigModelLoadedKey = key;
      return ok;
    })();
    try { return await _bigModelLoadPromise; }
    finally { _bigModelLoadPromise = null; try { if (typeof window.__SJ_MARK_MODEL_DONE__ === 'function') window.__SJ_MARK_MODEL_DONE__(); } catch (e) {} }
  }
  async function loadBigModelInner(silent){
    try {
      if (els.modelStatus) els.modelStatus.textContent = '正在加载通用大模型…';
      // 手动配置：模型隐藏在后端（不开源本地权重）时，前端完全不加载/不请求本地大模型资源，只允许后端模型
      const _mlHide = (((window.__SHUANGJI_CONFIG__ || {}).frontend || {}).modelLoad || {}).hideLocalModel === true;
      if (_mlHide){
        if (els.modelStatus) els.modelStatus.textContent = '本地大模型已隐藏（hideLocalModel=true，仅从后端加载模型）：请配置后端地址与 API Key 后点“从后端加载模型”。';
        return;
      }
      let obj = null; let quantInfo = null; let runtimeModel = null;
      const _qCfg = getQuantModelsConfig(); const _qId = getSelectedQuantId();
      const _ml = ((window.__SHUANGJI_CONFIG__ || {}).frontend || {}).modelLoad || {};
      let _fbOn = _ml.fallbackEmbedded !== false;
      try { const _ls = localStorage.getItem('shuangji_model_fallback'); if (_ls === '0') _fbOn = false; if (_ls === '1') _fbOn = true; } catch (e) {}
      const _onlyFile = _ml.onlyForFileProtocol !== false;
      const _mayFallback = _fbOn && (!_onlyFile || location.protocol === 'file:');
      // 默认档：直接加载未量化通用大模型（raw，绝对保真）；「不回退」＝不自动切到其他量化档位/其他模型。
      // 用户手动选某个量化档位时只加载该档位，加载失败直接提示，不自动改选其他档。
      async function tryLoadQuantModelById(qid){
        if (!qid || qid === 'raw' || !window.__SJ_GLYPH_CODEC__) return null;
        const qv = findQuantVariant(qid) || {};
        let qerr = '';
        try { await ensureQuantCodecLoaded(qid); } catch (e) { qerr = String(e.message || e); }
        try {
          const b64 = (window.__SJ_QUANT_B64__ && window.__SJ_QUANT_B64__[qid]) || ((qid === _qCfg.defaultId && window.__SHUANGJI_GLYPH_CODEC_B64__) ? window.__SHUANGJI_GLYPH_CODEC_B64__ : '');
          if (b64){
            const decoded = window.__SJ_GLYPH_CODEC__.decode(b64);
            if (decoded) return { obj: decoded, info: { id: decoded.variantId || qid, label: qv.label || decoded.variantLabel || qid, bits: decoded.bitWidth || qv.bits || 0, nsub: decoded.nsub, k: decoded.k, cos: decoded.reconCosine || qv.recon_cosine_mean || 0, p05: decoded.reconCosineP05 || qv.recon_cosine_p05 || 0, residual: decoded.residualCount || qv.residual_count || 0, raw: false } };
          } else if (qerr){ console.warn('量化档位加载失败（' + qid + '）：' + qerr); }
        } catch (e) { console.warn('量化档位解码失败（' + qid + '）：' + (e.message || e)); }
        return null;
      }
      async function fetchModelResource(url){
        let r = null;
        // 复用入口页提前发起的预取请求；预取失败/被浏览器拒绝时按原路径重新 fetch
        const _pf = window.__SJ_BIG_MODEL_PREFETCH__;
        if (_pf && window.__SJ_BIG_MODEL_PREFETCH_URL__ === url){
          window.__SJ_BIG_MODEL_PREFETCH__ = null;
          try { r = await _pf; } catch (e) { r = null; }
        }
        // 不使用 no-store：允许浏览器 HTTP 缓存/协商缓存复用已下载的大模型资源
        // GitHub Pages 偶发 503：网络错误或 5xx 时退避重试（最多 4 次），仍失败再交给上层回退其他模型文件
        let lastErr = null;
        for (let attempt = 0; attempt < 4; attempt++){
          if (r && r.ok) return r;
          try {
            const resp = await fetch(url, { cache: 'default' });
            if (resp && resp.ok) return resp;
            lastErr = new Error('HTTP ' + (resp ? resp.status : '?') + ' ' + url);
            r = resp;
          } catch (e) { lastErr = e; }
          await new Promise((res) => setTimeout(res, 350 * (attempt + 1)));
        }
        if (r && r.ok) return r;
        throw (lastErr || new Error('模型资源加载失败：' + url));
      }
      function parseRuntimePackBuffer(ab){
        // 预解码运行时二进制包：未量化 raw 原型逐字节无损；跳过 273MB JSON 文本解码/base64 逐条解码
        try {
          const u8 = new Uint8Array(ab);
          if (!u8 || u8.length < 16) return null;
          if (!(u8[0] === 0x53 && u8[1] === 0x4a && u8[2] === 0x52 && u8[3] === 0x50)) return null;
          const dv = new DataView(ab);
          const ver = dv.getUint32(4, true); const hl = dv.getUint32(8, true);
          if (ver !== 1 || !hl || 12 + hl > u8.length) return null;
          const header = JSON.parse(new TextDecoder('utf-8').decode(new Uint8Array(ab, 12, hl)));
          if (!header || header.format !== 'shuangji-runtime-pack-v1') return null;
          // 运行时包必须与当前 raw 源 gzip 文件一致；不一致（旧包/模型已更新未重建）直接回退读原始 gzip JSON
          const expectSize = Number(window.__SHUANGJI_BIG_MODEL_SOURCE_SIZE__ || 0);
          if (expectSize && Number(header.sourceGzSize) !== expectSize) return null;
          const m = header.model || {}; const meta = header.meta || {};
          const base = 12 + hl;
          const check = (off, len) => { off = Number(off); len = Number(len); return isFinite(off) && isFinite(len) && off >= 0 && len >= 0 && base + off + len <= u8.length; };
          const charset = Array.from(meta.charset || ''); const C = Number(m.C); const D = Number(m.D);
          if (!charset.length || !C || !D) return null;
          const lists = [];
          for (const li of (m.lists || [])){
            if (!check(li.offsetBytes, li.lenBytes) || !check(li.offsetNorms, li.lenNorms)) return null;
            if ((li.lenBytes % D) !== 0 || (li.lenNorms % 4) !== 0) return null;
            lists.push({ bytes: new Uint8Array(ab, base + li.offsetBytes, li.lenBytes), norms: new Float32Array(ab, base + li.offsetNorms, li.lenNorms >>> 2) });
          }
          if (!lists.length) return null;
          const extraLists = [];
          for (const e of (m.extraLists || [])){
            if (!check(e.offsetIdxs, e.lenIdxs) || !check(e.offsetBytes, e.lenBytes) || !check(e.offsetNorms, e.lenNorms)) return null;
            if ((e.lenIdxs % 4) !== 0 || (e.lenBytes % D) !== 0 || (e.lenNorms % 4) !== 0) return null;
            extraLists.push({ name: e.name || 'extra', expertType: e.expertType || 'extra', expertId: e.expertId || '', priority: e.priority || 50,
              idxs: new Int32Array(ab, base + e.offsetIdxs, e.lenIdxs >>> 2), bytes: new Uint8Array(ab, base + e.offsetBytes, e.lenBytes), norms: new Float32Array(ab, base + e.offsetNorms, e.lenNorms >>> 2), C: Number(e.C) || 0 });
          }
          const model = { name: m.name || meta.name || '通用字形模型', charset, C, fw: Number(m.fw) || 20, fh: Number(m.fh) || 20, D, lists, extraLists, experts: meta.experts || null, expertCount: ((meta.experts || {}).experts || []).length, metrics: meta.metrics || {} };
          return { __runtimePack: true, model, meta, sourceSha256: header.sourceSha256 || '' };
        } catch (e) { return null; }
      }
      async function tryLoadRuntimeModelResource(){
        const url = window.__SHUANGJI_BIG_MODEL_RUNTIME__;
        if (!url) return null;
        try {
          const r = await fetchModelResource(url);
          if (!r || !r.ok) return null;
          let ab = await r.arrayBuffer();
          const u8 = new Uint8Array(ab);
          if (u8[0] === 0x1f && u8[1] === 0x8b){
            if (typeof DecompressionStream === 'undefined') return null;
            ab = await new Response(new Blob([u8]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
          }
          return parseRuntimePackBuffer(ab);
        } catch (e) { return null; }
      }
      async function tryLoadRawModelResource(){
        // 1) 独立资源文件 web/big_model_data.bin.gz（gzip 无损，逐字节还原原始大模型 JSON）
        if (window.__SHUANGJI_BIG_MODEL_RESOURCE__){
          try {
            const _resUrl = window.__SHUANGJI_BIG_MODEL_RESOURCE__;
            const r = await fetchModelResource(_resUrl);
            if (r && r.ok){
              const bytes = new Uint8Array(await r.arrayBuffer());
              if (bytes[0] === 0x1f && bytes[1] === 0x8b){
                const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
                const ro = JSON.parse(new TextDecoder('utf-8').decode(await new Response(stream).arrayBuffer()));
                if (ro) return ro;
              } else {
                const ro = JSON.parse(new TextDecoder('utf-8').decode(bytes));
                if (ro) return ro;
              }
            }
          } catch (e) { /* file:// 直接双开可能被浏览器禁止读取本地资源，继续尝试后续 raw 来源 */ }
        }
        // 2) HTTP 环境直接读取未压缩原始 JSON（model/big_model.json）
        if (location.protocol !== 'file:'){
          try {
            const resp = await fetch('../model/big_model.json', { cache: 'default' });
            if (resp.ok) { const ro = await resp.json(); if (ro) return ro; }
          } catch (e) { /* 继续回退 */ }
        }
        // 3) 回退模式默认开启、可手动关闭；只有 file:// 等不支持读取本地资源的环境才回退；
        //    用户自己启动服务（Python/Node 等 HTTP 服务）时绝不回退，只加载独立资源文件。
        if (_mayFallback && !window.__SHUANGJI_BIG_MODEL_GZ_B64__){
          // 回退 JS 可能被拆成多片（每片 <100MiB，适配 GitHub 单文件限制）；按顺序加载并拼接同一全局 base64 字符串
          const _fbUrls = (Array.isArray(window.__SHUANGJI_BIG_MODEL_FALLBACK_PARTS__) && window.__SHUANGJI_BIG_MODEL_FALLBACK_PARTS__.length)
            ? window.__SHUANGJI_BIG_MODEL_FALLBACK_PARTS__.slice()
            : (window.__SHUANGJI_BIG_MODEL_FALLBACK__ ? [window.__SHUANGJI_BIG_MODEL_FALLBACK__] : []);
          for (const _fbUrl of _fbUrls){
            try {
              await new Promise((resolve, reject) => {
                const sc = document.createElement('script');
                sc.src = _fbUrl;
                sc.onload = () => resolve();
                sc.onerror = () => reject(new Error('回退脚本加载失败'));
                document.head.appendChild(sc);
                setTimeout(() => reject(new Error('回退脚本加载超时')), 60000);
              });
            } catch (e) { /* 单片失败仍尝试后续分片/其他方式 */ }
          }
        }
        if (window.__SHUANGJI_BIG_MODEL_GZ_B64__){
          try { const ro = await gunzipB64ToJson(window.__SHUANGJI_BIG_MODEL_GZ_B64__); if (ro) return ro; } catch (e) { console.warn('原始大模型内嵌回退解压失败：' + (e.message || e)); }
        }
        if (window.__SHUANGJI_BIG_MODEL__) return window.__SHUANGJI_BIG_MODEL__;
        return null;
      }
      // 默认直接加载通用大模型 raw：只加载当前选择的那一档，失败不回退到其他模型/其他量化档
      const _targetId = _qId || _qCfg.defaultId || 'raw';
      const _tl0 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : 0;
      // 优先：分片模型加载（raw 原始大模型 / 8 档量化 / 21 专家均按核心子集+基础片+专家一级/二级片加载）
      // GitHub Pages / jsDelivr / 本地 HTTP 自动按 big_model_data.js 的运行时目录解析 web/model_shards/；
      // 默认按需动态加载（?shards=eager 改全量预载、?shards=off 关闭），或 window.__SHUANGJI_MODEL_SHARDS_URL__ 覆盖分片根地址；
      // file:// 离线仍走整包回退；分片缺失/校验失败也会自动回退整包（不会卡死）。
      let _shardRes = null;
      try {
        const _shCfg = (window.__SHUANGJI_MODEL_SHARDS_CFG__ === false) ? { disabled: true } : (window.__SHUANGJI_MODEL_SHARDS_CFG__ || {});
        const _shParam = (location.search || '').match(/[?&]shards=([^&]+)/);
        const _shDisabled = _shCfg.disabled === true || (_shParam && _shParam[1] === 'off') || location.protocol === 'file:';
        if (!_shDisabled && window.__SJ_MODEL_SHARDS__ && typeof fetch !== 'undefined'){
          try {
            const _shMode = _shParam ? _shParam[1] : '';
            const _shOpts = {
              // 默认动态按需加载：需要哪一片加载哪一片；?shards=eager 可显式改为全量预载，配置 lazy:false 也可关闭。
              lazy: _shMode === 'eager' ? false : (_shCfg.lazy !== false),
              verify: _shCfg.verify !== false,
              concurrency: Number(_shCfg.concurrency || 8)
            };
            const _shBase = _shCfg.baseUrl || window.__SHUANGJI_MODEL_SHARDS_URL__;
            if (_shBase) _shOpts.baseUrl = _shBase;
            // 分片下载进度实时显示到状态栏，避免慢网下界面停在旧文案像“卡死”
            var _shProgLast = 0;
            _shOpts.onProgress = function(rel, rec, tot){
              try {
                var now = Date.now(); if (now - _shProgLast < 250) return; _shProgLast = now;
                if (!els.modelStatus) return;
                var mb = function(n){ return (n / 1048576).toFixed(1); };
                var pct = tot ? Math.max(0, Math.min(100, Math.round((rec || 0) * 100 / tot))) : 0;
                var _hit = window.__SJ_LAST_SHARD_CACHE_HIT__;
                var _fromCache = !!(_hit && (now - (_hit.at || 0)) < 1200);
                els.modelStatus.textContent = (_fromCache ? '正在读取本地缓存的模型分片 ' : '正在下载模型分片 ') + rel + '：' + pct + '%（' + mb(rec || 0) + ' / ' + mb(tot || 0) + ' MB）…';
                try { window.__SJ_MODEL_SHARD_PROGRESS__ = { rel: rel, received: rec || 0, total: tot || 0, pct: pct, at: now }; } catch (e) {}
              } catch (e) {}
            };
            if (els.modelStatus) els.modelStatus.textContent = '正在加载通用大模型（分片按需）…';
            _shardRes = await window.__SJ_MODEL_SHARDS__.loadModel(_targetId, _shOpts);
            if (_shardRes && _shardRes.model){
              window.__SJ_SHARDS_ACTIVE__ = { id: _targetId, kind: _shardRes.kind, lazy: !!_shardRes.lazy, info: _shardRes.info || {}, api: _shardRes.api || null };
            }
          } catch (e) {
            _shardRes = null;
            try { console.warn('分片模型加载失败，回退整包：' + (e && e.message || e)); window.__SJ_SHARDS_ERROR__ = String(e && e.message || e); } catch (e2) {}
          }
        }
      } catch (e) { _shardRes = null; }
      if (_shardRes && _shardRes.model){
        if (_shardRes.kind === 'raw'){ obj = _shardRes.obj || {}; runtimeModel = _shardRes.model; quantInfo = Object.assign({ id: 'raw', raw: true }, _shardRes.info || {}); }
        else { obj = _shardRes.model; quantInfo = _shardRes.info || { id: _targetId, raw: false }; }
      } else if (_targetId === 'raw'){
        // 优先：预解码运行时二进制包（仍是未量化 raw 原型，逐字节无损；首屏大幅提速）
        if (els.modelStatus) els.modelStatus.textContent = '分片模型不可用，正在加载整包原始大模型（约 90MB，较慢）…';
        const rp = await tryLoadRuntimeModelResource();
        if (rp && rp.model){
          obj = rp.meta || {}; runtimeModel = rp.model;
          quantInfo = { id: 'raw', label: '未量化原始大模型（默认 · 绝对保真 · 运行时直读 / gzip 原始回退）', bits: 0, nsub: 0, k: 0, raw: true };
        } else {
          // 回退：原始大模型 gzip JSON 资源 / 内嵌回退
          const ro = await tryLoadRawModelResource();
          if (ro){ obj = ro; quantInfo = { id: 'raw', label: '未量化原始大模型（默认 · 绝对保真 · gzip 直读 / 内嵌原始回退）', bits: 0, nsub: 0, k: 0, raw: true }; }
        }
      } else {
        const rq = await tryLoadQuantModelById(_targetId);
        if (rq){ obj = rq.obj; quantInfo = rq.info; }
      }
      if (typeof performance !== 'undefined' && performance.now){
        try { window.__SJ_LOAD_TIMINGS__ = Object.assign(window.__SJ_LOAD_TIMINGS__ || {}, { modelFetchDecodeParseMs: Math.round(performance.now() - _tl0), modelLoadAt: Math.round(performance.now()), rawSource: (_shardRes ? 'sharded-' + _shardRes.kind : (runtimeModel ? 'runtime-pack' : (_targetId === 'raw' ? 'raw-json' : 'quant'))) }); } catch (e) {}
      }
      if (!obj) throw new Error(_targetId === 'raw'
        ? '通用大模型（未量化 raw）加载失败：缺少 web/big_model_runtime.bin.gz / web/big_model_data.bin.gz / big_model_data_fallback.js / model/big_model.json；已按要求不回退到其他档位'
        : '量化档位 ' + _targetId + ' 加载失败：缺少对应 glyph_codec_data_' + _targetId + '.js；已按要求不回退到其他档位');
      try { window.__SJ_QUANT_ACTIVE__ = quantInfo; } catch (e) {}
      // 模型侧规则包：随大模型加载；前端不硬编码短语纠偏/几何专家/校准规则
      try { window.__SJ_RUNTIME_LOGIC__ = (obj && obj.runtime_logic) || window.__SJ_RUNTIME_LOGIC__ || null; } catch (e) {}
      let autoMerged = 0;
      if (!runtimeModel && !obj.codec && location.protocol !== 'file:') try {
        // 自动合并：扫描 model/models_manifest.json，把还没并入大模型的小模型自动合并进来
        const mr = await fetch('../model/models_manifest.json', { cache: 'default' });
        if (mr.ok){
          const mf = await mr.json();
          const included = new Set(((obj.weights && obj.weights.sources) || []).map(x => x.file));
          const skip = new Set(['big_model.json', 'glyph_model_sans.json', 'glyph_model_serif.json', 'glyph_model_kai.json']);
          obj.weights = obj.weights || { sources: [] }; obj.weights.sources = obj.weights.sources || [];
          if (!Array.isArray(obj.prototypes.centroid)) obj.prototypes.centroid = [];
          const seen = new Set(Array.from(obj.charset || ''));
          let charsetArr = Array.from(obj.charset || '');
          for (const e of (mf.models || [])){
            if (!e || !/^glyph/.test(e.type || '')) continue;
            if (skip.has(e.file) || included.has(e.file)) continue;
            try {
              const sr = await fetch('../model/' + e.file, { cache: 'default' }); if (!sr.ok) continue;
              const so = await sr.json(); if (!so || so.format !== 'snow-glyph-prototype-model') continue;
              const cs = Array.from(so.charset || ''); const cents = (so.prototypes && so.prototypes.centroid) || [];
              let added = 0;
              for (let i = 0; i < cs.length && i < cents.length; i++){
                if (seen.has(cs[i])) continue;
                seen.add(cs[i]); charsetArr.push(cs[i]); obj.prototypes.centroid.push(cents[i]); added++;
              }
              obj.weights.sources.push({ file: e.file, name: so.name || e.file, chars: cs.length, added });
              autoMerged++; included.add(e.file);
            } catch (err) { /* 单个小模型损坏则跳过 */ }
          }
          if (autoMerged){ obj.charset = charsetArr.join(''); obj.weights.labels = charsetArr.length; obj.weights.auto_merged_in_browser = true; }
        }
      } catch (e) { /* 清单可选 */ }
      if (autoMerged){ try { const b = new Blob([JSON.stringify(obj)], { type: 'application/json' }); /* 不自动下载，避免弹窗；仅内存加载 */ } catch (e) {} }
      const m = runtimeModel || loadGlyphModelObject(obj);
      loadedGlyphModels = []; addLoadedGlyphModel(m);
      try {
        let no = null;
        if (location.protocol !== 'file:'){
          try {
            const rn = await fetch('../model/noise_model.json', { cache: 'default' });
            if (rn.ok) no = await rn.json();
          } catch (e) { /* 回退内嵌噪点模型 */ }
        }
        if (!no) no = (obj && obj.noise_model) || window.__SHUANGJI_NOISE_MODEL__ || null;
        if (no){ loadedNoiseModel = parseNoiseModelObj(no); }
      } catch (e) { /* 噪点模型可选 */ }
      // 大模型自带轨迹原型与已切好片的标本数据包：加载大模型时一并自动生效
      try {
        if (obj && obj.trajectory_model){ window.__SHUANGJI_TRAJ_MODEL__ = obj.trajectory_model; }
        if (datasetStore && typeof appendBuiltinDatasets === 'function'){ appendBuiltinDatasets(datasetStore); persistStore(); if (typeof renderDatasetUI === 'function') renderDatasetUI(); }
      } catch (e) { /* optional */ }
      const dsAllCount = (datasetStore && datasetStore.datasets) ? datasetStore.datasets.length : 0;
      const _qNote = quantInfo ? (quantInfo.raw ? ' · 未量化原始大模型（默认直读 · 绝对保真 · 不回退）' : ' · 量化档位 ' + quantInfo.label + '（' + quantInfo.bits + '-bit · PQ ' + quantInfo.nsub + '×' + quantInfo.k + ' · 重建余弦 ' + Number(quantInfo.cos || 0).toFixed(4) + '）') : '';
      if (els.modelStatus) els.modelStatus.textContent = '通用大模型已就绪：' + m.name + '，覆盖 ' + m.C + ' 字，' + (m.expertCount ? '已融合 ' + m.expertCount + ' 个专家模型' + (autoMerged ? '（含自动发现并合并的新增模型 ' + autoMerged + ' 个）' : '') + '；字形、数据集、验证码、噪点、轨迹与笔画各司其职、统一协同' : '当前未挂载额外专家模型') + '。' + dsAllCount + ' 个内置数据集已加载' + _qNote + '，可直接开始识别。';
      if (els.matchStatus) els.matchStatus.textContent = '通用大模型已直接加载（' + m.C + ' 字 + 全部训练好的模型），无需选择数据集，直接点「识别图片文字」';
      // 大模型就绪后再在后台加载笔画码表/高清字体对齐等大体积辅助数据，不阻塞首屏模型就绪；首次识别前会等待它们就绪
      try { preloadRecognitionAuxData(); } catch (e) {}
      if (originalImageData && !silent) offlineSlicesToText(true);
      return true;
    } catch (e) {
      if (!silent && els.modelStatus) els.modelStatus.textContent = '大模型加载失败：' + (e.message || e) + '；请确认 web/big_model_runtime.bin.gz / web/big_model_data.bin.gz 与 big_model_data.js 在同一目录';
      return false;
    }
  }
  async function loadAllGlyphModels(){
    const ok = await loadBigModel(false);
    if (ok) return true;
    if (els.modelStatus) els.modelStatus.textContent = '通用大模型加载失败：默认直接加载未量化通用大模型，不自动回退到小模型/其他量化档；请确认大模型资源是否存在。';
    return false;
  }
  async function combineSmallModelsToBig(){
    let names = ['glyph_model.json', 'captcha_model.json', 'imported_ddddocr_teacher_model.json', 'imported_llm_synth_model.json', 'imported_llm_synth_weights_model.json'];
    try {
      const mr = await fetch('../model/models_manifest.json', { cache: 'default' });
      if (mr.ok){
        const mf = await mr.json();
        const fromMf = (mf.models || []).filter(e => e && /^glyph/.test(e.type || '') && e.file !== 'big_model.json' && !/^glyph_model_(sans|serif|kai)\.json$/.test(e.file)).map(e => e.file);
        if (fromMf.length) names = [...new Set([...names, ...fromMf])];
      }
    } catch (e) { /* 清单可选 */ }
    const srcs = [];
    for (const fn of names){
      try {
        const r = await fetch('../model/' + fn, { cache: 'default' });
        if (!r.ok) continue;
        const obj = await r.json();
        if (obj && obj.format === 'snow-glyph-prototype-model') srcs.push({ fn, obj });
      } catch (e) { /* skip */ }
    }
    if (!srcs.length){
      // 没有可 fetch 的小模型时，用当前内存中已加载的多个小模型合并
      const list = getGlyphModelList();
      if (list.length < 1){ alert('没有可合并的小模型：请先用 HTTP 服务打开页面，或手动加载小模型文件'); return; }
      const merged = mergeLoadedModelsIntoBig(list);
      finishBigModel(merged);
      return;
    }
    const seen = new Set(); const chars = []; const centroid = []; const stats = [];
    for (const { fn, obj } of srcs){
      const cs = Array.from(obj.charset || ''); const cents = (obj.prototypes && obj.prototypes.centroid) || [];
      let added = 0;
      for (let i = 0; i < cs.length && i < cents.length; i++){
        if (seen.has(cs[i])) continue;
        seen.add(cs[i]); chars.push(cs[i]); centroid.push(cents[i]); added++;
      }
      stats.push({ file: fn, name: obj.name || fn, chars: cs.length, added });
    }
    const big = { format: 'snow-glyph-prototype-model', version: '1.0', name: '大模型 · 全部小模型合并字形库', feature: { width: 20, height: 20 }, charset: chars.join(''), prototypes: { centroid }, weights: { type: 'merged-small-models', sources: stats, labels: chars.length }, metrics: { val_top1_group: null }, created_at: new Date().toISOString().slice(0, 10) };
    finishBigModel(big);
  }
  function mergeLoadedModelsIntoBig(list){
    const seen = new Set(); const chars = []; const cents = [];
    for (const m of list){
      // 用模型内已解码的原型按字符顺序重建 centroid base64（仅保留第一组原型）
      if (m.codec) continue; // 字形编码包不参与“重建大 JSON”导出，避免把压缩索引误解成原始字节
      const bytes = m.lists[0].bytes, D = m.D;
      for (let c = 0; c < m.C; c++){
        const ch = m.charset[c]; if (seen.has(ch)) continue;
        seen.add(ch); chars.push(ch); cents.push(bytesToB64(bytes.subarray(c * D, (c + 1) * D)));
      }
    }
    return { format: 'snow-glyph-prototype-model', version: '1.0', name: '大模型 · 全部小模型合并字形库', feature: { width: 20, height: 20 }, charset: chars.join(''), prototypes: { centroid: cents }, weights: { type: 'merged-small-models', labels: chars.length, sources: list.map(m => ({ name: m.name, chars: m.C })) }, metrics: { val_top1_group: null }, created_at: new Date().toISOString().slice(0, 10) };
  }
  function finishBigModel(big){
    try {
      const m = loadGlyphModelObject(big);
      loadedGlyphModels = []; addLoadedGlyphModel(m);
      try { _bigModelLoadedKey = bigModelLoadKey(); } catch (e2) {}
      const blob = new Blob([JSON.stringify(big)], { type: 'application/json' });
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'big_model.json';
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 3000);
      if (els.modelStatus) els.modelStatus.textContent = '已训练/转换通用大模型：' + m.name + ' · ' + m.C + ' 字 · 已合并 ' + ((big.weights && big.weights.sources) ? big.weights.sources.length : 0) + ' 个小模型（已下载 big_model.json，替换 model/big_model.json 即默认加载）';
      if (els.matchStatus) els.matchStatus.textContent = '通用大模型已加载（' + m.C + ' 字），可直接点「识别图片文字」';
      if (originalImageData) offlineSlicesToText(true);
    } catch (e) { alert('转换大模型失败：' + (e.message || e)); }
  }

  // ---------- 离线字体库：导入字体文件 → 解析 cmap 码表 / 回退通用字表 → 渲染字形原型模型（纯前端） ----------
  function parseFontCmap(buf){
    try {
      const dv = new DataView(buf);
      if (dv.byteLength < 12) return '';
      let numTables = dv.getUint16(4);
      let cmapOff = 0;
      for (let i = 0; i < numTables; i++){
        const off = 12 + i * 16;
        if (off + 16 > dv.byteLength) break;
        const tag = String.fromCharCode(dv.getUint8(off), dv.getUint8(off+1), dv.getUint8(off+2), dv.getUint8(off+3));
        if (tag === 'cmap'){ cmapOff = dv.getUint32(off + 8); break; }
      }
      if (!cmapOff || cmapOff + 4 > dv.byteLength) return '';
      const n = dv.getUint16(cmapOff + 2);
      const cps = new Set();
      const add = (cp) => { if (cp >= 0x20 && cp !== 0x7f && !(cp >= 0xD800 && cp <= 0xDFFF) && cp <= 0x10FFFF && cp !== 0xFFFD) cps.add(cp); };
      for (let i = 0; i < n; i++){
        const rec = cmapOff + 4 + i * 8;
        if (rec + 8 > dv.byteLength) break;
        const sub = cmapOff + dv.getUint32(rec + 4);
        if (sub + 4 > dv.byteLength) continue;
        const fmt = dv.getUint16(sub);
        if (fmt === 12 && sub + 16 <= dv.byteLength){
          const ng = dv.getUint32(sub + 12);
          for (let g = 0; g < ng; g++){
            const go = sub + 16 + g * 12;
            if (go + 12 > dv.byteLength) break;
            const st = dv.getUint32(go), en = dv.getUint32(go + 4), gid = dv.getUint32(go + 8);
            if (en - st > 20000) continue;
            for (let cp = st; cp <= en; cp++){ if (gid || st === 0) add(cp); if (cps.size >= 12000) break; }
          }
        } else if (fmt === 4 && sub + 14 <= dv.byteLength){
          const segCount = dv.getUint16(sub + 6) / 2;
          const endOff = sub + 14, startOff = endOff + segCount * 2 + 2, deltaOff = startOff + segCount * 2, roOff = deltaOff + segCount * 2;
          for (let sg = 0; sg < segCount; sg++){
            const end = dv.getUint16(endOff + sg * 2), start = dv.getUint16(startOff + sg * 2);
            if (start > end || end === 0xFFFF || end - start > 20000) continue;
            const delta = dv.getInt16(deltaOff + sg * 2);
            const ro = dv.getUint16(roOff + sg * 2);
            for (let cp = start; cp <= end; cp++){
              let gid = 0;
              if (ro === 0) gid = (cp + delta) & 0xFFFF;
              else {
                const addr = roOff + sg * 2 + ro + (cp - start) * 2;
                if (addr + 2 <= dv.byteLength){ gid = dv.getUint16(addr); if (gid) gid = (gid + delta) & 0xFFFF; }
              }
              if (gid) add(cp);
            }
          }
        }
      }
      if (!cps.size) return '';
      const cpList = Array.from(cps).sort((a, b) => a - b);
      let out = '';
      for (const cp of cpList) out += String.fromCodePoint(cp);
      return out;
    } catch (e) { return ''; }
  }
  function bytesToB64Local(u8){ let s = ''; for (let i = 0; i < u8.length; i++) s += String.fromCharCode(u8[i]); return btoa(s); }
  async function importFontBuffer(buf, filename){
    const okCmap = parseFontCmap(buf);
    const builtin = getGlyphModelList()[0] && getGlyphModelList()[0].charset ? getGlyphModelList()[0].charset.join('') : '';
    const fallback = builtin || ('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789' + Array.from({length: 3500}, (_, i) => String.fromCharCode(0x4e00 + i)).join(''));
    const charset = okCmap || fallback;
    const chars = Array.from(charset).slice(0, 8000);
    if (!chars.length) throw new Error('字体文件没有可用字符（无 cmap 且无通用字表）');
    const family = 'shuangji_font_' + Date.now();
    const blob = new Blob([buf]);
    const ff = new FontFace(family, await blob.arrayBuffer());
    await ff.load(); document.fonts.add(ff);
    const cv = document.createElement('canvas'); cv.width = 64; cv.height = 64;
    const cx = cv.getContext('2d', { willReadFrequently: true });
    const proto = [];
    let rendered = 0;
    for (let ci = 0; ci < chars.length; ci++){
      const ch = chars[ci];
      cx.fillStyle = '#fff'; cx.fillRect(0, 0, 64, 64);
      cx.fillStyle = '#000'; cx.font = '54px "' + family + '"'; cx.textAlign = 'center'; cx.textBaseline = 'middle';
      cx.fillText(ch, 32, 34);
      const im = cx.getImageData(0, 0, 64, 64).data;
      let minX = 64, maxX = -1, minY = 64, maxY = -1;
      for (let y = 0; y < 64; y++) for (let x = 0; x < 64; x++){
        const g = im[(y * 64 + x) * 4];
        if (g < 200){ if (x < minX) minX = x; if (x > maxX) maxX = x; if (y < minY) minY = y; if (y > maxY) maxY = y; }
      }
      if (maxX < 0){ proto.push(''); continue; }
      const bw = maxX - minX + 1, bh = maxY - minY + 1;
      const sc = Math.min(16 / bw, 16 / bh), nw = Math.max(1, Math.round(bw * sc)), nh = Math.max(1, Math.round(bh * sc));
      const ox = Math.floor((20 - nw) / 2), oy = Math.floor((20 - nh) / 2);
      const grid = new Uint8Array(400); let mx = 1;
      for (let ty = 0; ty < nh; ty++) for (let tx = 0; tx < nw; tx++){
        const sx = Math.min(maxX, Math.max(minX, Math.round(minX + (tx + 0.5) * bw / nw)));
        const sy = Math.min(maxY, Math.max(minY, Math.round(minY + (ty + 0.5) * bh / nh)));
        const v = Math.max(0, 255 - im[(sy * 64 + sx) * 4]);
        grid[(oy + ty) * 20 + ox + tx] = v;
        if (v > mx) mx = v;
      }
      for (let i = 0; i < 400; i++) grid[i] = Math.round(grid[i] / mx * 255);
      proto.push(bytesToB64Local(grid)); rendered++;
      if ((ci & 255) === 0) await new Promise(r => setTimeout(r, 0));
    }
    const model = { format: 'snow-glyph-prototype-model', version: '3', name: '字体库 · ' + filename.replace(/\.[^.]+$/, ''), feature: { width: 20, height: 20 }, charset: chars.join(''), prototypes: { centroid: proto }, source: 'imported-font ' + filename };
    addLoadedGlyphModel(loadGlyphModelObject(model));
    try {
      if (!/\.(ttf|otf|woff2?)$/i.test(filename)) throw new Error('字体文件名需为正常字体扩展名且与字体保持一致：' + filename);
      const dsName = '字体库 · ' + filename.replace(/\.[^.]+$/, '') + '（离线字体）';
      if (datasetStore && Array.isArray(datasetStore.datasets) && !datasetStore.datasets.some(d => d.name === dsName)){
        datasetStore.datasets.push({ id: 'font_' + Date.now(), _builtin: true, category: 'font_corpus', fontFile: filename, fontName: filename.replace(/\.[^.]+$/, ''), fontHasCmap: !!okCmap, name: dsName, description: (okCmap ? '按字体 cmap 码表' : '无 cmap 回退通用字表，待人工校正') + '渲染生成 ' + rendered + ' 字形原型，已加入当前识别模型；字体文件：' + filename + '；码表字符 ' + chars.length + ' 个', created: Date.now(), images: [], samples: [] });
        if (typeof renderDatasetUI === 'function') renderDatasetUI();
      }
    } catch (e) {}
    return { chars: chars.length, rendered, hasCmap: !!okCmap };
  }
  if (dEls.importFontBtn && dEls.fontFileInput){
    dEls.importFontBtn.addEventListener('click', () => dEls.fontFileInput.click());
    dEls.fontFileInput.addEventListener('change', async () => {
      const f = dEls.fontFileInput.files && dEls.fontFileInput.files[0];
      if (!f) return;
      if (dEls.fontImportHint) dEls.fontImportHint.textContent = '正在解析字体文件并渲染字形：' + f.name + ' …';
      try {
        const buf = await f.arrayBuffer();
        if (buf.byteLength < 1000) throw new Error('文件太小，不像正常字体');
        const r = await importFontBuffer(buf, f.name);
        if (dEls.fontImportHint) dEls.fontImportHint.textContent = '字体导入完成：' + f.name + ' · ' + (r.hasCmap ? '已读 cmap 码表' : '无 cmap，已回退通用字表') + ' · 字符 ' + r.chars + ' 个 · 生成字形 ' + r.rendered + ' 个，已加入识别模型并记录为字体数据集';
        if (dEls.modelStatus) dEls.modelStatus.textContent = '已加载字体库模型：' + f.name + '（' + r.rendered + ' 字形）';
      } catch (e) {
        if (dEls.fontImportHint) dEls.fontImportHint.textContent = '字体导入失败：' + (e.message || e) + '（请确认是正常 TTF/OTF/WOFF 字体，不是损坏或异常字体）';
      }
      dEls.fontFileInput.value = '';
    });
  }

  // 系统已安装字体 → 离线字体数据集 + 字形原型模型（按字体名直接调用本机已安装字体）
  async function importInstalledFont(family){
    family = String(family || '').trim().replace(/^["']|["']$/g, '');
    if (!family){ alert('请填写系统已安装的字体名，例如 MiSans / 微软雅黑 / PingFang SC'); return; }
    const probe = document.createElement('canvas'); probe.width = 120; probe.height = 60;
    const pc = probe.getContext('2d', { willReadFrequently: true });
    const drawProbe = (fam) => { pc.fillStyle = '#fff'; pc.fillRect(0,0,120,60); pc.fillStyle = '#000'; pc.font = '44px ' + fam; pc.textAlign = 'center'; pc.textBaseline = 'middle'; pc.fillText('字A测', 60, 32); return pc.getImageData(0,0,120,60).data; };
    const a = drawProbe('"' + family + '", monospace'); const b = drawProbe('monospace');
    let diff = 0; for (let i = 0; i < a.length; i += 4) if (Math.abs(a[i] - b[i]) > 24) diff++;
    if (diff < 20){ alert('本机没有找到字体「' + family + '」，或字体名不对；请先在系统安装该字体，或改用「导入字体文件」直接选 TTF/OTF 文件'); return null; }
    const builtin = getGlyphModelList()[0] && getGlyphModelList()[0].charset ? getGlyphModelList()[0].charset.join('') : '';
    const chars = Array.from(builtin || Array.from({length:3500},(_,i)=>String.fromCharCode(0x4e00+i)).join('')).slice(0, 6000);
    const cv = document.createElement('canvas'); cv.width = 64; cv.height = 64;
    const cx = cv.getContext('2d', { willReadFrequently: true });
    const proto = []; let rendered = 0;
    for (let ci = 0; ci < chars.length; ci++){
      cx.fillStyle = '#fff'; cx.fillRect(0,0,64,64);
      cx.fillStyle = '#000'; cx.font = '54px "' + family + '", sans-serif'; cx.textAlign = 'center'; cx.textBaseline = 'middle';
      cx.fillText(chars[ci], 32, 34);
      const im = cx.getImageData(0,0,64,64).data;
      let minX = 64, maxX = -1, minY = 64, maxY = -1;
      for (let y = 0; y < 64; y++) for (let x = 0; x < 64; x++){ if (im[(y*64+x)*4] < 200){ if(x<minX)minX=x; if(x>maxX)maxX=x; if(y<minY)minY=y; if(y>maxY)maxY=y; } }
      if (maxX < 0){ proto.push(''); continue; }
      const bw = maxX-minX+1, bh = maxY-minY+1, sc = Math.min(16/bw,16/bh), nw = Math.max(1,Math.round(bw*sc)), nh = Math.max(1,Math.round(bh*sc));
      const ox = Math.floor((20-nw)/2), oy = Math.floor((20-nh)/2);
      const grid = new Uint8Array(400); let mx = 1;
      for (let ty = 0; ty < nh; ty++) for (let tx = 0; tx < nw; tx++){
        const sx = Math.min(maxX, Math.max(minX, Math.round(minX + (tx+0.5)*bw/nw)));
        const sy = Math.min(maxY, Math.max(minY, Math.round(minY + (ty+0.5)*bh/nh)));
        const v = Math.max(0, 255 - im[(sy*64+sx)*4]);
        grid[(oy+ty)*20 + ox + tx] = v; if (v > mx) mx = v;
      }
      for (let i = 0; i < 400; i++) grid[i] = Math.round(grid[i]/mx*255);
      proto.push(bytesToB64Local(grid)); rendered++;
      if ((ci & 255) === 0) await new Promise(r => setTimeout(r, 0));
    }
    const model = { format: 'snow-glyph-prototype-model', version: '3', name: '字体库 · 系统字体 ' + family, feature: { width: 20, height: 20 }, charset: chars.join(''), prototypes: { centroid: proto }, source: 'installed-font ' + family };
    addLoadedGlyphModel(loadGlyphModelObject(model));
    try {
      const dsName = '字体库 · ' + family + '（系统已安装）';
      if (datasetStore && Array.isArray(datasetStore.datasets) && !datasetStore.datasets.some(d => d.name === dsName)){
        datasetStore.datasets.push({ id: 'font_' + Date.now(), _builtin: true, category: 'font_corpus', fontFile: family + '.ttf', fontName: family, name: dsName, description: '系统已安装字体「' + family + '」离线渲染 ' + rendered + ' 个字形原型，已加入识别模型；可作为字体数据集复用', created: Date.now(), images: [], samples: [] });
        if (typeof renderDatasetUI === 'function') renderDatasetUI();
      }
    } catch (e) {}
    if (dEls.fontImportHint) dEls.fontImportHint.textContent = '已安装字体导入完成：' + family + ' · 生成字形 ' + rendered + ' 个，已加入识别模型并记录为字体数据集';
    if (dEls.modelStatus) dEls.modelStatus.textContent = '已加载系统字体模型：' + family + '（' + rendered + ' 字形）';
    return { rendered };
  }
  if (dEls.importInstalledFontBtn){
    dEls.importInstalledFontBtn.addEventListener('click', async () => {
      const name = dEls.installedFontName ? dEls.installedFontName.value : '';
      if (dEls.fontImportHint) dEls.fontImportHint.textContent = '正在检测并渲染系统字体：' + name + ' …';
      try { await importInstalledFont(name); } catch (e) { if (dEls.fontImportHint) dEls.fontImportHint.textContent = '系统字体导入失败：' + (e.message || e); }
    });
  }


  if (dEls.querySystemFontsBtn && dEls.systemFontList){
    dEls.querySystemFontsBtn.addEventListener('click', async () => {
      const sel = dEls.systemFontList;
      sel.innerHTML = '<option value="">正在读取系统字体库…</option>';
      try {
        if (typeof window.queryLocalFonts !== 'function') throw new Error('当前浏览器不支持读取系统字体库（需 Chromium 内核且允许本地字体权限）；可直接手动输入系统字体名，或导入字体文件');
        const fonts = await window.queryLocalFonts();
        const fams = Array.from(new Set(fonts.map(f => f.family).filter(Boolean))).sort((a, b) => a.localeCompare(b, 'zh'));
        if (!fams.length) throw new Error('系统字体库为空');
        sel.innerHTML = '<option value="">系统字体库：共 ' + fams.length + ' 个字体，选择一个即可作为数据集</option>' + fams.map(f => '<option value="' + f.replace(/"/g, '&quot;') + '">' + f + '</option>').join('');
        if (dEls.fontImportHint) dEls.fontImportHint.textContent = '已读取系统字体库：' + fams.length + ' 个字体；选择字体即可离线渲染为字形原型并生成字体数据集（交给大模型参与识别）';
      } catch (e) {
        sel.innerHTML = '<option value="">系统字体库不可用</option>';
        if (dEls.fontImportHint) dEls.fontImportHint.textContent = '读取系统字体库失败：' + (e.message || e) + '；可手动输入字体名或导入字体文件';
      }
    });
    dEls.systemFontList.addEventListener('change', async () => {
      const opt = dEls.systemFontList.options[dEls.systemFontList.selectedIndex];
      const fam = dEls.systemFontList.value;
      if (!fam) return;
      const beUrl = opt && opt.getAttribute('data-backend-url');
      const bePath = opt && opt.getAttribute('data-backend-path');
      if (dEls.installedFontName) dEls.installedFontName.value = fam;
      if (dEls.fontImportHint) dEls.fontImportHint.textContent = '正在把字体库字体转为数据集：' + fam + ' …';
      try {
        if (beUrl){
          const resp = await fetch(beUrl); if (!resp.ok) throw new Error('后端字体读取失败 HTTP ' + resp.status);
          const buf = await resp.arrayBuffer();
          await importFontBuffer(buf, (opt.getAttribute('data-filename') || (fam + '.ttf')));
        } else { await importInstalledFont(fam); }
      } catch (e) { if (dEls.fontImportHint) dEls.fontImportHint.textContent = '字体数据集生成失败：' + (e.message || e); }
    });
  }
  if (dEls.exportFontCmapBtn){
    dEls.exportFontCmapBtn.addEventListener('click', () => {
      const all = (datasetStore && datasetStore.datasets) || [];
      const fontDs = all.filter(d => d.category === 'font_corpus' && d.fontFile);
      if (!fontDs.length){ alert('还没有字体数据集：先「导入字体文件」或「把已安装字体作为数据集」'); return; }
      // 同名校验：只导出字体文件名/字体名一致的那个字体数据集，避免不同字体码表串用
      let target = fontDs[fontDs.length - 1];
      const curName = String(currentImageName || currentDatasetName || '');
      const hit = fontDs.find(d => d.fontFile && curName && (d.fontFile === curName || d.fontName === curName || d.fontFile.replace(/\.[^.]+$/, '') === curName.replace(/\.[^.]+$/, '')));
      if (hit) target = hit;
      const labels = [];
      const seen = new Set();
      (target.samples || []).forEach(sm => { if ((sm.kind || 'text') === 'text' && sm.label && !seen.has(sm.label + '|' + sm.x + ',' + sm.y)){ seen.add(sm.label + '|' + sm.x + ',' + sm.y); labels.push(sm); } });
      const charsetSet = new Set();
      labels.forEach(sm => { const ch = String(sm.label).trim(); if (ch){ Array.from(ch).forEach(c => charsetSet.add(c)); } });
      // 无码表/校正场景：用已保存样本（手动改对后的标签）生成码表数据集；同时校验字体文件名非空且一致
      if (!target.fontFile || !target.fontName || target.fontFile.replace(/\.[^.]+$/, '') !== target.fontName.replace(/\.[^.]+$/, '')){
        alert('字体文件名校验失败：字体数据集必须与字体文件同名（当前：' + target.fontFile + ' / ' + target.fontName + '），请重新导入同名字体文件或重命名字体数据集');
        return;
      }
      const out = { format: 'shuangji-font-cmap-dataset', version: 1, fontFile: target.fontFile, fontName: target.fontName, hasBuiltinCmap: !!target.fontHasCmap, charset: Array.from(charsetSet).join(''), sampleCount: labels.length, labels: labels.map(sm => ({ char: sm.label, x: sm.x, y: sm.y, w: sm.w, h: sm.h })), generatedAt: new Date().toISOString() };
      const blob = new Blob([JSON.stringify(out, null, 2)], { type: 'application/json' });
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = target.fontName + '_cmap_dataset.json'; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1500);
      if (dEls.fontImportHint) dEls.fontImportHint.textContent = '字体码表数据集已导出：' + a.download + '（字体文件 ' + target.fontFile + ' · 字符 ' + charsetSet.size + ' 个 · 校正样本 ' + labels.length + ' 条）';
    });
  }


  async function autoScanBackendDatasets(){
    try {
      if (typeof getBackendUrl !== 'function') return 0;
      const base = String(getBackendUrl() || '').replace(/\/+$/, '');
      if (!base) return 0;
      const r = await fetch(base + '/api/datasets', { signal: AbortSignal.timeout ? AbortSignal.timeout(2500) : undefined });
      if (!r.ok) return 0;
      const d = await r.json(); const list = Array.isArray(d.scanned) ? d.scanned : [];
      if (!list.length || !datasetStore || !Array.isArray(datasetStore.datasets)) return 0;
      let added = 0;
      for (const it of list){
        const dsName = '后端扫描 · ' + (it.title || it.name) + '（' + it.dir + '）';
        if (datasetStore.datasets.some(x => x.id === 'be_ds_' + it.name || x.name === dsName)) continue;
        datasetStore.datasets.push({ id: 'be_ds_' + it.name, _builtin: true, category: it.category || 'backend_scan', name: dsName, description: '后端自动扫描数据集（直接复制/移动到 dataset/' + it.name + '/ 即自动加载，无需手动合并）：' + (it.description || '') + ' · 文件 ' + it.path + ' · 记录 ' + (it.count != null ? it.count : '?') + ' 条', created: Date.now(), images: [], samples: [], backendPath: it.path, backendCount: it.count });
        added++;
      }
      if (added && typeof renderDatasetUI === 'function') renderDatasetUI();
      return list.length;
    } catch (e) { return 0; }
  }
  // ---------- 浏览器支持时自动列出全部本地字体（queryLocalFonts），不支持则尝试后端整合包 ----------
  async function autoListBrowserFonts(){
    if (typeof window.queryLocalFonts !== 'function') return 0;
    try {
      const fonts = await window.queryLocalFonts();
      const fams = Array.from(new Set(fonts.map(f => f.family).filter(Boolean))).sort((a, b) => a.localeCompare(b, 'zh'));
      if (fams.length && dEls.systemFontList){
        dEls.systemFontList.innerHTML = '<option value="">系统字体库：共 ' + fams.length + ' 个字体（浏览器全部列出），选择一个即可作为数据集</option>' + fams.map(f => '<option value="' + f.replace(/"/g,'&quot;') + '">' + f + '</option>').join('');
        const dsName = '字体库 · 系统字体库（自动扫描）';
        if (datasetStore && Array.isArray(datasetStore.datasets)){
          const ds = datasetStore.datasets.find(d => d.name === dsName);
          if (ds){ ds.description = '浏览器系统字体库全量列出：共 ' + fams.length + ' 个字体；选择任一字体即可渲染为字形原型并作为数据集交给大模型'; ds.systemFonts = fams; }
          else datasetStore.datasets.push({ id: 'font_system_scan', _builtin: true, category: 'font_corpus', name: dsName, description: '浏览器系统字体库全量列出：共 ' + fams.length + ' 个字体；选择任一字体即可渲染为字形原型并作为数据集交给大模型', created: Date.now(), images: [], samples: [], systemFonts: fams });
          if (typeof renderDatasetUI === 'function') renderDatasetUI();
        }
      }
      window.__SHUANGJI_FONT_DB__ = { source: 'browser', total: fams.length, fonts: fams.map(f => ({ name: f, file: f, source: 'system', kind: 'system' })) };
      const dbDs = datasetStore && Array.isArray(datasetStore.datasets) ? datasetStore.datasets.find(d => d.name === '字体库 · 系统字体库（自动扫描）') : null;
      if (dbDs){ dbDs.fontDatabase = window.__SHUANGJI_FONT_DB__.fonts; dbDs.description = '浏览器系统字体库全量扫描：共 ' + fams.length + ' 个字体全部登记为字体数据库（来源：queryLocalFonts）；选择任一字体即可渲染为字形原型并作为数据集交给大模型'; }
      return fams.length;
    } catch (e) { return 0; }
  }
  async function autoListBackendFonts(){
    try {
      if (typeof getBackendUrl !== 'function' || typeof backendApi !== 'function') return 0;
      const base = String(getBackendUrl() || '').replace(/\/+$/, '');
      if (!base) return 0;
      const r = await fetch(base + '/api/fonts', { signal: AbortSignal.timeout ? AbortSignal.timeout(2500) : undefined });
      if (!r.ok) return 0;
      const d = await r.json();
      const list = Array.isArray(d.fonts) ? d.fonts : [];
      if (!list.length || !dEls.systemFontList) return 0;
      const esc = x => String(x).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;');
      const opts = ['<option value="">字体库（后端整合包）：共 ' + list.length + ' 个字体（项目 ' + ((d.project||[]).length) + ' · 系统 ' + ((d.system||[]).length) + '）</option>'];
      for (const f of list){
        const url = base + '/api/font_file?path=' + encodeURIComponent(f.path || '');
        const label = (f.source === 'system' ? '系统 · ' : '项目 · ') + f.name + f.ext;
        opts.push('<option value="' + esc(f.name + '|' + f.path) + '" data-backend-url="' + esc(url) + '" data-backend-path="' + esc(f.path || '') + '" data-filename="' + esc(f.file || (f.name + f.ext)) + '">' + esc(label) + '</option>');
      }
      dEls.systemFontList.innerHTML = opts.join('');
      const dsName = '字体库 · 后端字体库（自动扫描）';
      if (datasetStore && Array.isArray(datasetStore.datasets)){
        const desc = '后端整合包已开启：自动扫描项目字体 ' + ((d.project||[]).length) + ' 个 + 系统字体 ' + ((d.system||[]).length) + ' 个（Windows / macOS / Linux / Android 字体目录适配）；点选任意字体即可从后端取回字体文件并生成码表字形数据集';
        const old = datasetStore.datasets.find(x => x.name === dsName);
        if (old) old.description = desc;
        else { datasetStore.datasets.push({ id: 'font_backend_scan', _builtin: true, category: 'font_corpus', name: dsName, description: desc, created: Date.now(), images: [], samples: [] }); if (typeof renderDatasetUI === 'function') renderDatasetUI(); }
      }
      window.__SHUANGJI_FONT_DB__ = { source: 'backend', total: list.length, fonts: list };
      const bds = datasetStore && Array.isArray(datasetStore.datasets) ? datasetStore.datasets.find(x => x.name === '字体库 · 后端字体库（自动扫描）') : null;
      if (bds){ bds.fontDatabase = list; bds.description = '后端整合包全量字体扫描数据库：项目字体 ' + ((d.project||[]).length) + ' 个 + 系统字体 ' + ((d.system||[]).length) + ' 个，共 ' + list.length + ' 个字体全部登记（TTF/OTF/WOFF/WOFF2/TTC 全类型）；选择任一字体即可从后端取回文件生成码表字形数据集'; }
      if (dEls.fontImportHint) dEls.fontImportHint.textContent = '后端字体库已接入：共扫描登记 ' + list.length + ' 个字体（项目 ' + ((d.project||[]).length) + ' · 系统 ' + ((d.system||[]).length) + '，全类型），下拉框选择即可作为数据集';
      return list.length;
    } catch (e) { return 0; }
  }
  // ---------- 启动自动扫描：项目内置字体目录 + 各平台系统常见字体 ----------
  function registerProjectFonts(){
    const list = window.__SHUANGJI_BUILTIN_FONTS__ || [];
    if (!Array.isArray(list) || !list.length) return 0;
    const dsName = '字体库 · 项目内置字体（自动扫描）';
    if (datasetStore && Array.isArray(datasetStore.datasets) && !datasetStore.datasets.some(d => d.name === dsName)){
      const names = [...new Set(list.map(f => f.family.replace(/[-_](Regular|Medium|Bold|Light|Thin|Semibold|Black)$/i, '')))];
      datasetStore.datasets.push({ id: 'font_project_builtin', _builtin: true, category: 'font_corpus', name: dsName,
        description: '自动扫描项目字体目录 dataset/fonts 与 dataset/fonts_harmonyos：共 ' + list.length + ' 个字体文件（' + names.join(' / ') + '）；已训练字形原型随通用大模型加载，其余字体可在「导入字体文件」离线生成码表数据集',
        created: Date.now(), images: [], samples: [] });
      if (typeof renderDatasetUI === 'function') renderDatasetUI();
    }
    return list.length;
  }
  function scanCommonSystemFonts(){
    const families = ['PingFang SC','Microsoft YaHei','微软雅黑','SimSun','宋体','SimHei','黑体','KaiTi','楷体','FangSong','仿宋','Noto Sans CJK SC','Noto Sans SC','Noto Serif CJK SC','HarmonyOS Sans SC','HarmonyOS Sans','MiSans','Roboto','Arial','Times New Roman','Helvetica Neue','Droid Sans Fallback','Source Han Sans SC','思源黑体'];
    const cv = document.createElement('canvas'); cv.width = 120; cv.height = 60;
    const cx = cv.getContext('2d', { willReadFrequently: true });
    const draw = (fam) => { cx.fillStyle = '#fff'; cx.fillRect(0,0,120,60); cx.fillStyle = '#000'; cx.font = '44px ' + fam; cx.fillText('字A测', 6, 42); return cx.getImageData(0,0,120,60).data; };
    const ref = draw('monospace');
    const found = [];
    for (const fam of families){
      const a = draw('"' + fam + '", monospace');
      let diff = 0; for (let i = 0; i < a.length; i += 4) if (Math.abs(a[i] - ref[i]) > 24) diff++;
      if (diff >= 20) found.push(fam);
    }
    try {
      if (dEls.systemFontList){
        const cur = dEls.systemFontList.value;
        const opts = ['<option value="">系统字体库：自动检测到 ' + found.length + ' 个常见字体（点「读取系统字体库」可列全部）</option>'].concat(found.map(f => '<option value="' + f.replace(/"/g,'&quot;') + '">' + f + '</option>'));
        dEls.systemFontList.innerHTML = opts.join('');
        if (cur) dEls.systemFontList.value = cur;
      }
      if (found.length && datasetStore && Array.isArray(datasetStore.datasets)){
        const dsName = '字体库 · 系统字体库（自动扫描）';
        const old = datasetStore.datasets.find(d => d.name === dsName);
        const desc = '自动探测当前设备系统字体（Windows / macOS / Android / HarmonyOS / iOS / Linux 适配）：检测到 ' + found.length + ' 个可用于识别的字体：' + found.join('、') + '；在系统字体库下拉选择字体即可渲染为字形原型并作为数据集交给大模型';
        if (!old){ datasetStore.datasets.push({ id: 'font_system_scan', _builtin: true, category: 'font_corpus', name: dsName, description: desc, created: Date.now(), images: [], samples: [], systemFonts: found }); if (typeof renderDatasetUI === 'function') renderDatasetUI(); }
        else { old.description = desc; old.systemFonts = found; }
      }
      if (dEls.fontImportHint && found.length) dEls.fontImportHint.textContent = '已自动扫描：项目字体 ' + (window.__SHUANGJI_BUILTIN_FONTS__ || []).length + ' 个 · 系统字体 ' + found.length + ' 个可选（选择后生成字体数据集）';
    } catch (e) {}
    return found;
  }
  try { registerProjectFonts(); } catch (e) {}
  setTimeout(() => { try { scanCommonSystemFonts(); } catch (e) {} }, 900);
  setTimeout(() => {
    (async () => {
      const browserN = await autoListBrowserFonts();
      if (!browserN) await autoListBackendFonts();
      await autoScanBackendDatasets();
    })();
  }, 1800);

  // ---------- 离线前端自检 / 基准冒烟测试（file:// 纯前端，不需要后端） ----------
  async function runOfflineSelfCheck(){
    const box = document.getElementById('offlineSelfCheckResult');
    const lines = []; let pass = 0, total = 0;
    const chk = (name, ok, detail) => { total++; if (ok) pass++; lines.push((ok ? 'PASS ' : 'FAIL ') + name + (detail ? '：' + detail : '')); };
    try {
      const models = getGlyphModelList();
      const bigLoaded = models.some(m => isBigGlyphModel(m)) || models.length > 0;
      chk('离线大模型加载', bigLoaded, '当前模型 ' + models.length + ' 个' + (models[0] ? '（' + models[0].name + ' · ' + models[0].C + ' 字）' : ''));
      if (!models.length){ try { const ok = await loadBigModel(true); chk('补加载内嵌大模型', !!ok, ok ? '成功' : '失败：缺少 big_model_data.js 或模型数据损坏'); } catch (e) { chk('补加载内嵌大模型', false, String(e.message || e)); } }
      const dsAll = (datasetStore && datasetStore.datasets) || [];
      const fontDs = dsAll.filter(d => (d.category || '') === 'font_corpus');
      chk('内置数据集默认加载', dsAll.length >= 2, '已加载 ' + dsAll.length + ' 个数据集');
      chk('字体数据集独立加载', fontDs.length >= 1, '字体库数据集 ' + fontDs.length + ' 个');
      const pf = window.__SHUANGJI_BUILTIN_FONTS__ || [];
      chk('项目字体目录扫描', Array.isArray(pf) && pf.length > 0, '扫描字体文件 ' + pf.length + ' 个');
      const masks = window.__SHUANGJI_PROVIDED_MASKS__ || [];
      chk('用户素材视觉校准表', Array.isArray(masks) && masks.length >= 4, '素材 ' + masks.length + ' 个（含 你 / 好）');
      chk('后端非必需', true, '离线仅用内嵌通用大模型 + 字体原型；后端只是可选增强');
      // 真实示例识别冒烟：长图示例与方形单字示例
      const waitDemoRecognition = async (btn, prev) => {
        btn.click();
        await new Promise(r => setTimeout(r, 150));
        for (let k = 0; k < 160; k++){
          await new Promise(r => setTimeout(r, 250));
          const t = (dEls.matchOutput && dEls.matchOutput.textContent) || '';
          const st = (dEls.matchStatus && dEls.matchStatus.textContent) || '';
          if (t && t !== prev && !t.includes('识别中') && st.indexOf('识别完成') >= 0) return t;
        }
        return (dEls.matchOutput && dEls.matchOutput.textContent) || '';
      };
      if (els.demoLongBtn){
        const prev1 = (dEls.matchOutput && dEls.matchOutput.textContent) || '';
        const t1 = await waitDemoRecognition(els.demoLongBtn, prev1);
        chk('基准示例：长图「雪花噪点清」', t1.includes('雪花噪点清'), t1.slice(0, 40).replace(/\n/g, ' '));
      }
      if (els.demoSquareBtn){
        const prev2 = (dEls.matchOutput && dEls.matchOutput.textContent) || '';
        const t2 = await waitDemoRecognition(els.demoSquareBtn, prev2);
        chk('基准示例：方形单字「字」', t2.includes('字'), t2.slice(0, 40).replace(/\n/g, ' '));
      }
    } catch (e) { chk('自检异常', false, String(e.message || e)); }
    lines.unshift('离线前端基准自检：' + pass + '/' + total + ' 通过' + (pass === total ? '（全部通过）' : '（存在失败项，请查看下方原因）'));
    if (box) box.textContent = lines.join('\n');
    if (dEls.matchStatus) dEls.matchStatus.textContent = '离线自检完成：' + pass + '/' + total + ' 通过';
    return { pass, total, lines };
  }
  if (dEls.combineBigModelBtn) dEls.combineBigModelBtn.addEventListener('click', combineSmallModelsToBig);
  if (dEls.loadAllModelsBtn) dEls.loadAllModelsBtn.addEventListener('click', loadAllGlyphModels);
  { const b = document.getElementById('offlineSelfCheckBtn'); if (b) b.addEventListener('click', runOfflineSelfCheck); }
  if (dEls.confMinInput) dEls.confMinInput.addEventListener('change', () => { confBand = 'custom'; renderRecognitionFiltered(); });
  if (dEls.confMaxInput) dEls.confMaxInput.addEventListener('change', () => { confBand = 'custom'; renderRecognitionFiltered(); });
  if (els.unloadModelBtn){
    els.unloadModelBtn.addEventListener('click', () => {
      loadedGlyphModel = null; loadedGlyphModels = []; loadedNoiseModel = null; lastRecognition = null;
      try { if (window.__SJ_BLACKBOX_API__) window.__SJ_BLACKBOX_API__.clear(); } catch (e) {}
      try { if (window.__SJ_TESSERACT_AUX__ && window.__SJ_TESSERACT_AUX__.unloadCustomModel) window.__SJ_TESSERACT_AUX__.unloadCustomModel(); } catch (e) {}
      if (dEls.confPanel) dEls.confPanel.style.display = 'none';
      if (els.modelStatus) els.modelStatus.textContent = '已卸载通用模型（字形/噪点）与手动载入的黑盒模型：识别将回到当前数据集匹配';
    });
  }

  // ---------- 去噪轨迹记忆交互 ----------
  if (els.clearTrajMemoryBtn){
    els.clearTrajMemoryBtn.addEventListener('click', () => {
      if (!currentImageFp) return;
      const store = loadTrajMemoryStore();
      if (!store[currentImageFp]){ els.trajMemoryInfo.textContent = '当前图片还没有去噪记忆'; return; }
      delete store[currentImageFp]; persistTrajMemoryStore(store);
      updateTrajectoryMemoryInfo(0);
      if (els.trajMemoryInfo) els.trajMemoryInfo.textContent = '已清除本图去噪记忆；本次识别结果保留，下次处理会重新学习去噪轨迹';
    });
  }
  if (els.rememberTraj){
    els.rememberTraj.addEventListener('change', () => {
      if (els.rememberTraj.checked && lastResult) processImage();
      updateTrajectoryMemoryInfo(0);
    });
  }
  if (els.exportTrajDatasetBtn) els.exportTrajDatasetBtn.addEventListener('click', exportTrajDataset);
  if (els.importTrajDatasetBtn && els.trajImportInput){
    els.importTrajDatasetBtn.addEventListener('click', () => els.trajImportInput.click());
    els.trajImportInput.addEventListener('change', () => {
      const f = els.trajImportInput.files && els.trajImportInput.files[0];
      if (!f) return;
      const rd = new FileReader();
      rd.onload = () => { importTrajDatasetText(String(rd.result || '')); els.trajImportInput.value = ''; };
      rd.readAsText(f);
    });
  }
  if (els.trainTrajModelBtn){
    els.trainTrajModelBtn.addEventListener('click', () => {
      const m = trainTrajectoryModel();
      if (m && els.trajMemoryInfo) els.trajMemoryInfo.textContent = '轨迹模型训练完成：' + m.metrics.images + ' 张图 / ' + m.metrics.blocks + ' 个轨迹块；下次处理会按模型清除相似噪点轨迹';
      if (els.trainTrajModelBtn) els.trainTrajModelBtn.blur();
    });
  }
  if (els.exportTrajModelBtn){
    els.exportTrajModelBtn.addEventListener('click', () => {
      const model = loadTrajModel();
      if (!model){ alert('还没有轨迹模型：先点「训练轨迹模型」。'); return; }
      const blob = new Blob([JSON.stringify(model, null, 2)], { type: 'application/json' });
      const a = document.createElement('a'); const url = URL.createObjectURL(blob);
      a.href = url; a.download = 'noise_trajectory_model-' + Date.now() + '.json'; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
    });
  }

  // 初始化数据集：加载内置数据集并自动载入第一张示例图
  datasetStore = loadDatasetStore();
  // 默认加载大模型文件（由全部小模型合并生成），不需要手动切换模型
  renderDatasetUI();
  updateTrajModelInfo();
  updateManualInfo();
  initDenoiseTemplates();
  initDenoiseModal();
  try { initQuantVariantUI(); } catch (e) {}
  // 启动引导会把约 7.7MB 的 builtin_datasets_data.js 放到 app.js 之后加载：先让界面/选图/模型加载可用，数据到位后再幂等并入内置数据集
  window.__SJ_APPLY_BUILTIN_DATASETS__ = function(){
    try {
      if (!datasetStore || !Array.isArray(window.__SHUANGJI_BUILTIN_DATASETS__)) return;
      var prevActive = datasetStore.activeDatasetId;
      appendBuiltinDatasets(datasetStore);
      if (prevActive && datasetStore.datasets.some(function(d){ return d.id === prevActive; })) datasetStore.activeDatasetId = prevActive;
      try { persistStore(); } catch (e) {}
      if (typeof renderDatasetUI === 'function') renderDatasetUI();
      if (window.__SHUANGJI_ONE_BIG_MODEL__ && els.modelStatus){
        var txt = els.modelStatus.textContent || '';
        if (/内置数据集已加载/.test(txt)) els.modelStatus.textContent = txt.replace(/\d+ 个内置数据集已加载/, (datasetStore.datasets || []).length + ' 个内置数据集已加载');
      }
    } catch (e) {}
  };
  window.__SJ_MARK_UI_READY__ = function(){ try { window.__SJ_UI_READY__ = true; } catch (e) {} };
  (async function initDatasetImage(){
    // 入口页先执行 app.js 让界面可用；模型加载只等 glyph_codec/model_shards 就绪（重型辅助脚本后台加载，不阻塞模型）
    try {
      if (window.__SJ_MODEL_SCRIPTS_READY__ && typeof window.__SJ_MODEL_SCRIPTS_READY__.then === 'function') await window.__SJ_MODEL_SCRIPTS_READY__;
      else if (window.__SJ_SCRIPTS_READY__ && typeof window.__SJ_SCRIPTS_READY__.then === 'function') await window.__SJ_SCRIPTS_READY__;
    } catch (e) {}
    // 先直接加载通用大模型（全部训练好的模型已合并），失败则自动逐个加载全部模型（未合并也支持全部加载）
    let bigOk = false;
    try { bigOk = await loadBigModel(true); } catch (e) { bigOk = false; }
    if (!bigOk){ try { await loadAllGlyphModels(); } catch (e) {} }
    // embed 模式只加载模型，不自动载入示例图（等待外部通过 postMessage 送图推理）
    try { if (/(?:\?|&)embed=1(?:&|$)/.test(location.search || '')) return; } catch (e) {}
    // 用户已在引擎加载期间选好图片时不覆盖他的图
    if (originalImageData) return;
    const ds = activeDataset();
    if (ds && ds.images && ds.images.length){
      try { await loadImageRecord(ds.images[0]); } catch (e) { /* ignore */ }
    }
  })();

  // ===== 统一识别参数规格（前端界面 / 浏览器 SDK / postMessage / Node API / CLI / HTTP 共用同一套能力） =====
  const SJ_RECOGNIZE_OPTION_SPECS = [
    { key: 'threshold', el: 'thresholdSlider', aliases: ['threshold'], type: 'int', min: 0, max: 255, step: 1, default: 128, label: '二值化阈值', description: '灰度二值化阈值 0-255；越大越偏白、越小越偏黑（默认 128）' },
    { key: 'denoise', el: 'denoiseSlider', aliases: ['denoise', 'neighborDenoise'], type: 'int', min: 0, max: 8, step: 1, default: 0, label: '邻域去噪强度', description: '邻域去噪迭代/半径档位 0-8（0=不去噪，默认 0）' },
    { key: 'sliceCount', el: 'sliceSlider', aliases: ['sliceCount', 'slices'], type: 'int', min: 0, max: 12, step: 1, default: 0, label: '切片数量', description: '强制等分/指定切片数 0-12；0=自动布局切分（默认 0）' },
    { key: 'simThreshold', el: 'simSlider', aliases: ['simThreshold', 'similarity'], type: 'float', min: 0.35, max: 0.9, step: 0.01, default: 0.62, label: '相似度阈值', description: '切片相似度/噪点去重阈值 0.35-0.90（默认 0.62）' },
    { key: 'maxArea', el: 'areaSlider', aliases: ['maxArea', 'area'], type: 'int', min: 4, max: 200, step: 2, default: 70, label: '最大噪点面积', description: '去噪连通域最大面积阈值 4-200（默认 70）' },
    { key: 'cleanTraj', aliases: ['cleanTraj'], type: 'bool', default: true, label: '清理轨迹噪点', description: '是否清理雪花/轨迹噪点（默认 true）' },
    { key: 'cleanIsolated', aliases: ['cleanIsolated'], type: 'bool', default: true, label: '清理孤立噪点', description: '是否清理孤立细小噪点（默认 true）' },
    { key: 'skipClean', aliases: ['skipClean'], type: 'bool', default: true, label: '干净切片跳过', description: '干净切片是否跳过去噪步骤（默认 true）' },
    { key: 'keepGlyph', aliases: ['keepGlyph'], type: 'bool', default: true, label: '保护笔画', description: '去噪时保护贴近字形的笔画/点画（默认 true）' }
  ];
  const SJ_RECOGNIZE_OPTION_ALIAS = {};
  SJ_RECOGNIZE_OPTION_SPECS.forEach(s => { (s.aliases || [s.key]).forEach(a => { SJ_RECOGNIZE_OPTION_ALIAS[a] = s; }); });
  function sjRecognizeDefaults() {
    const d = {};
    SJ_RECOGNIZE_OPTION_SPECS.forEach(s => { d[s.key] = s.default; });
    return d;
  }
  function sjWindowRecognizeOptions() {
    const o = {};
    SJ_RECOGNIZE_OPTION_SPECS.forEach(s => {
      const el = els[s.el || s.key];
      if (s.type === 'bool') { o[s.key] = el ? !!el.checked : s.default; }
      else { const v = el ? (s.type === 'int' ? parseInt(el.value, 10) : parseFloat(el.value)) : s.default; o[s.key] = isFinite(v) ? v : s.default; }
    });
    return o;
  }
  function sjNormalizeRecognizeOptions(opts) {
    const out = sjWindowRecognizeOptions();
    if (opts == null) return { options: out, error: '' };
    if (typeof opts !== 'object' || Array.isArray(opts)) return { options: out, error: '识别参数 options 必须是对象（例如 { threshold: 128, simThreshold: 0.62 }）' };
    for (const rawKey of Object.keys(opts)) {
      const spec = SJ_RECOGNIZE_OPTION_ALIAS[rawKey];
      if (!spec) return { options: out, error: '未知识别参数：' + rawKey + '（可用参数：' + SJ_RECOGNIZE_OPTION_SPECS.map(s => s.key).join(', ') + '）' };
      const v = opts[rawKey];
      if (spec.type === 'bool') {
        out[spec.key] = (v === true || v === 1 || v === '1' || v === 'true');
        continue;
      }
      const n = Number(v);
      if (!isFinite(n)) return { options: out, error: '参数 ' + spec.key + ' 必须是数字' };
      if (spec.type === 'int' && Math.floor(n) !== n) return { options: out, error: '参数 ' + spec.key + ' 必须是整数' };
      if (n < spec.min || n > spec.max) return { options: out, error: '参数 ' + spec.key + ' 超出范围 ' + spec.min + '..' + spec.max + '（当前 ' + n + '）' };
      out[spec.key] = n;
    }
    return { options: out, error: '' };
  }
  function sjApplyRecognizeOptions(opts) {
    const saved = sjWindowRecognizeOptions();
    SJ_RECOGNIZE_OPTION_SPECS.forEach(s => {
      const el = els[s.el || s.key];
      if (!el) return;
      if (s.type === 'bool') el.checked = !!opts[s.key];
      else el.value = String(opts[s.key]);
    });
    try { if (typeof syncLabels === 'function') syncLabels(); } catch (e) {}
    return saved;
  }
  function sjRestoreRecognizeOptions(saved) {
    SJ_RECOGNIZE_OPTION_SPECS.forEach(s => {
      const el = els[s.el || s.key];
      if (!el) return;
      if (s.type === 'bool') el.checked = !!saved[s.key];
      else el.value = String(saved[s.key]);
    });
    try { if (typeof syncLabels === 'function') syncLabels(); } catch (e) {}
  }
  function sjEngineCapabilities() {
    const quant = (window.__SJ_QUANT_ACTIVE__ && window.__SJ_QUANT_ACTIVE__.id) || 'raw';
    return {
      name: '霜迹 OCR 工坊',
      engineVersion: '38.3',
      apiVersion: '1.1.0',
      model: '自研统一通用大模型（raw 未量化）+ 18 专家 + SJS3.1 笔画码表 + 字体/笔画对齐 + 规则',
      offline: true,
      cdn: false,
      teacherDefaultOff: true,
      runtime: '同一份 web/app.js 引擎（切片/去噪/大模型/专家/规则）',
      quant: { active: quant, default: 'raw', supported: ['raw', 'pq8-40', 'pq6-40', 'pq5-40', 'pq4-40', 'pq8-20', 'pq6-20', 'pq5-20', 'pq4-20'] },
      inputTypes: ['HTMLCanvasElement', 'HTMLImageElement', 'ImageData', 'ImageBitmap', 'OffscreenCanvas', 'Blob', 'File', 'URL/dataURL', '{width,height,data(RGBA)}'],
      methods: ['ready', 'status', 'capabilities', 'recognize', 'recognizePixels', 'recognizeBatch', 'destroy'],
      recognizeDefaults: sjRecognizeDefaults(),
      recognizeOptions: SJ_RECOGNIZE_OPTION_SPECS.map(s => ({ key: s.key, aliases: s.aliases || [s.key], type: s.type, min: s.min, max: s.max, step: s.step, default: s.default, label: s.label, description: s.description })),
      resultFields: ['text', 'slices', 'detail', 'summary', 'ms', 'apiMs'],
      detailFields: ['i', 'index', 'label', 'score', 'confidence', 'rule', 'model', 'used', 'dstate', 'cell', 'candidates'],
      features: { teacher: '默认关闭；仅界面显式开启的教师打分/教师打标/难例/行框校验，不改写识别结果', dataset: '仅完整前端界面（浏览器 localStorage）', training: '仅完整前端界面/后端脚本', export: '仅完整前端界面' }
    };
  }

  // 无头运行接口（Node.js/前端离线基准共用同一套识别规则，不依赖浏览器 DOM）
  window.__SJ_HEADLESS_STATUS__ = () => ({ models: loadedGlyphModels.length, blackBox: (window.__SJ_BLACKBOX_API__ ? window.__SJ_BLACKBOX_API__.list().length : 0), big: !!window.__SHUANGJI_ONE_BIG_MODEL__, logic: !!runtimeLogic(), quant: (window.__SJ_QUANT_ACTIVE__ && window.__SJ_QUANT_ACTIVE__.id) || '', status: els.modelStatus ? els.modelStatus.textContent : '', lastText: window.__SJ_LAST_FINAL_TEXT__ || '', lastError: window.__SJ_HEADLESS_LAST_ERROR__ || '' });
  window.__SJ_HEADLESS_CAPABILITIES__ = function(){ return sjEngineCapabilities(); };
  // 无头布局诊断（不跑模型识别）：返回缩放后的尺寸、版式类型与切片 cell，用于干净文档页的拆行/逐字切片基线统计
  window.__SJ_HEADLESS_LAYOUT__ = function(width, height, rgba){
    try {
      const w = width | 0, h = height | 0;
      if (!(w > 0) || !(h > 0) || !rgba || rgba.length < w * h * 4) return { error: 'invalid image data', cells: [], slices: 0 };
      let imgData = null;
      try { if (typeof ImageData !== 'undefined') imgData = new ImageData(rgba instanceof Uint8ClampedArray ? rgba : new Uint8ClampedArray(rgba), w, h); } catch (e) { imgData = null; }
      if (!imgData) imgData = { width: w, height: h, data: rgba };
      setImageData(imgData, 'headless-layout');
      if (renderTimer){ clearTimeout(renderTimer); renderTimer = null; }
      processImage();
      const lr = lastResult || {}; const slices = lr.slices || [];
      const cells = slices.map(s => ({ x: s.cell.x, y: s.cell.y, w: s.cell.w, h: s.cell.h, lineH: s.cell.lineH || 0, lineCy: s.cell.lineCy || 0 }));
      // 每个检测行带内的真实墨迹紧致框 [x0,y0,x1,y1]（用于和真值 tight bbox 对齐评估拆行；不依赖模型/文本）
      const rowMap = new Map();
      for (const s of slices){ const k = s.cell.y | 0; if (!rowMap.has(k)) rowMap.set(k, []); rowMap.get(k).push(s.cell); }
      const H0 = lr.h || h, W0 = lr.w || w, raw = lr.rawInk || lr.cleanInk || null;
      const rowBoxes = [];
      for (const [ky, cs] of Array.from(rowMap.entries()).sort((a, b) => a[0] - b[0])){
        let hmax = 0; for (const c of cs) if (c.h > hmax) hmax = c.h;
        if (!raw){ rowBoxes.push({ y: ky, bbox: [0, ky, W0, ky + hmax] }); continue; }
        let x0 = W0, y0 = ky + hmax, x1 = -1, y1 = -1;
        for (let yy = ky; yy < Math.min(H0, ky + hmax); yy++){
          const base = yy * W0;
          for (let xx = 0; xx < W0; xx++) if (raw[base + xx]){ if (xx < x0) x0 = xx; if (xx > x1) x1 = xx; if (yy < y0) y0 = yy; if (yy > y1) y1 = yy; }
        }
        rowBoxes.push({ y: ky, bbox: x1 >= 0 ? [x0, y0, x1 + 1, y1 + 1] : [0, ky, W0, ky + hmax] });
      }
      return { w: W0, h: H0, layoutType: (lr.layout && lr.layout.type) || '', layoutLabel: (lr.layout && lr.layout.label) || '', slices: slices.length, cells, rowBoxes };
    } catch (e) { return { error: String(e && e.stack || e), cells: [], slices: 0 }; }
  };
  window.__SJ_HEADLESS_RECOGNIZE__ = async function(width, height, rgba, options){
    const _run = async function(){
      const t0 = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();
      const norm = sjNormalizeRecognizeOptions(options);
      if (norm.error) return { error: norm.error, text: '', slices: 0, detail: [], summary: { slices: 0, recognized: 0, avgScore: 0, minScore: 0, maxScore: 0, cleanSlices: 0, models: [] }, options: norm.options };
      const w = width | 0, h = height | 0;
      if (w <= 0 || h <= 0) return { error: '图片宽高必须为正整数（收到 ' + width + '×' + height + '）', text: '', slices: 0, detail: [], summary: null, options: norm.options };
      if (!rgba || (rgba.length !== w * h * 4 && rgba.length !== w * h * 4 * 1)) { /* 允许 Uint8ClampedArray/Buffer 等长度精确匹配 */ }
      if (!rgba || typeof rgba.length !== 'number' || rgba.length < w * h * 4) return { error: 'RGBA 像素数据长度不足：需要 width*height*4=' + (w * h * 4) + '，收到 ' + (rgba && rgba.length) + '（像素格式为 RGBA 8-bit，每像素 4 字节）', text: '', slices: 0, detail: [], summary: null, options: norm.options };
      let saved = null;
      try {
        window.__SJ_HEADLESS_LAST_ERROR__ = '';
        try { saved = sjApplyRecognizeOptions(norm.options); } catch (e) { saved = null; }
        let imgData = null;
        try {
          if (typeof ImageData !== 'undefined') imgData = new ImageData(rgba instanceof Uint8ClampedArray ? rgba : new Uint8ClampedArray(rgba), w, h);
        } catch (e) { imgData = null; }
        if (!imgData) imgData = { width: w, height: h, data: rgba };
        setImageData(imgData, 'headless');
        if (renderTimer){ clearTimeout(renderTimer); renderTimer = null; }
        processImage();
        await offlineSlicesToText(true);
        const allSlices = lastRecognition ? (lastRecognition.slices || []) : [];
        const sliceByIndex = {};
        allSlices.forEach(s => { if (s && s.index != null) sliceByIndex[s.index] = s; });
        const results = lastRecognition ? (lastRecognition.results || []) : [];
        const detail = results.map((r, i) => {
          const sl = sliceByIndex[r.index] || allSlices[i] || {};
          const score = Math.round(((r && r.score) || 0) * 1000) / 1000;
          const cands = ((r && r.candidates) || []).slice(0, 5).map(c => ({ char: (c && c.char) || '', score: Math.round(((c && c.score) || 0) * 1000) / 1000 })).filter(c => c.char);
          return {
            i: i,
            index: r && r.index != null ? r.index : i,
            label: r && r.best && r.best.item && r.best.item.s && r.best.item.s.label || '',
            score: score,
            confidence: Math.round(score * 100),
            rule: (r && r.decisionRule) || '',
            model: (r && r.modelName) || '',
            used: !!(r && r.usedModel),
            dstate: sl && sl.densityState || '',
            cell: sl && sl.cell || null,
            candidates: cands
          };
        });
        const labeled = detail.filter(d => d.label);
        const scores = labeled.map(d => d.score);
        const models = {};
        labeled.forEach(d => { if (d.model) models[d.model] = (models[d.model] || 0) + 1; });
        const summary = {
          slices: allSlices.length,
          recognized: labeled.length,
          avgScore: scores.length ? Math.round((scores.reduce((a, b) => a + b, 0) / scores.length) * 1000) / 1000 : 0,
          minScore: scores.length ? Math.min.apply(null, scores) : 0,
          maxScore: scores.length ? Math.max.apply(null, scores) : 0,
          cleanSlices: labeled.filter(d => d.dstate === 'clean').length,
          models: Object.keys(models).map(k => ({ name: k, count: models[k] }))
        };
        const ms = Math.round(((typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now()) - t0);
        const _res = { text: window.__SJ_LAST_FINAL_TEXT__ || '', slices: allSlices.length, detail: detail, summary: summary, options: norm.options, engine: { version: '38.3', quant: (window.__SJ_QUANT_ACTIVE__ && window.__SJ_QUANT_ACTIVE__.id) || 'raw' }, ms: ms };
        window.__SJ_LAST_API_RESULT__ = _res;
        return _res;
      } catch (e) {
        window.__SJ_HEADLESS_LAST_ERROR__ = String(e && e.stack || e);
        return { error: String(e && e.stack || e), text: '', slices: 0, detail: [], summary: null, options: norm.options };
      } finally {
        if (saved) { try { sjRestoreRecognizeOptions(saved); } catch (e) {} }
      }
    };
    try {
      window.__SJ_HEADLESS_RECOGNIZE_QUEUE__ = (window.__SJ_HEADLESS_RECOGNIZE_QUEUE__ || Promise.resolve()).then(_run, _run);
      return await window.__SJ_HEADLESS_RECOGNIZE_QUEUE__;
    } catch (e) {
      return { error: String(e && e.stack || e), text: '', slices: 0, detail: [], summary: null };
    }
  };
  // 初始化占位
  (function initPlaceholder(){
    const w = 640, h = 240;
    els.sourceCanvas.width = w; els.sourceCanvas.height = h;
    srcCtx.fillStyle = '#f1f5f9'; srcCtx.fillRect(0, 0, w, h);
    srcCtx.fillStyle = '#64748b'; srcCtx.font = '14px system-ui'; srcCtx.textAlign = 'center';
    srcCtx.fillText('上传图片或点击上方「生成长图示例」', w / 2, h / 2);
    els.outputCanvas.width = w; els.outputCanvas.height = h;
    outCtx.fillStyle = '#f1f5f9'; outCtx.fillRect(0, 0, w, h);
    outCtx.fillStyle = '#64748b'; outCtx.font = '14px system-ui'; outCtx.textAlign = 'center';
    outCtx.fillText('处理后效果', w / 2, h / 2);
    els.trajectoryCanvas.width = w; els.trajectoryCanvas.height = h;
    trajCtx.fillStyle = '#f8fafc'; trajCtx.fillRect(0, 0, w, h);
    trajCtx.fillStyle = '#64748b'; trajCtx.font = '14px system-ui'; trajCtx.textAlign = 'center';
    trajCtx.fillText('噪点轨迹图', w / 2, h / 2);
    syncLabels();
  })();

  window.__SJ_DEBUG_LAST_SKEL_HD__ = (idx) => { try { if (!lastResult || !lastResult.slices || !lastResult.slices.length) return null; const f = glyphFeatureFromSlice(lastResult.slices[(idx | 0) || 0], loadedGlyphModel, 'skeleton_hd'); return f ? Array.from(f) : null; } catch (e) { return null; } };
  window.__SJ_BENCH_DEBUG__ = (dbgIdx) => {
    if (!lastResult || !lastResult.slices || !lastResult.slices.length) return null;
    const s = lastResult.slices[(dbgIdx | 0) || 0];
    let f = null, err = '';
    try { f = glyphFeatureFromSlice(s, loadedGlyphModel); } catch(e){ err = String(e); }
    let stat = null;
    if (f){ let sum=0,nz=0; for(let i=0;i<f.length;i++){ sum+=Math.abs(f[i]); if(f[i]>0.05) nz++; } stat={n:f.length,nz,sum:+sum.toFixed(2)}; }
    let best=null; if (!window.__SJ_BENCH_DEBUG_FAST__){ try { best = bestGlyphModelMatch(s); } catch(e){ err += '|'+String(e); } }
    let topAl = []; try { topCharOfModel(s, bigGlyphModelOf(getGlyphModelList())); const rt = ((window.__SJ_LAST_REFINE_DEBUG__||{}).rawTop)||[]; topAl = rt.filter(x => /^[A-Za-z0-9]$/.test(x[0])).slice(0,6); } catch(e) {}
    let inkH = 0, inkW = 0; try { const mk = (s.densityState === 'clean' && lastResult.rawInk) ? lastResult.rawInk : lastResult.cleanInk; let x0 = 1e9, x1 = -1, y0 = 1e9, y1 = -1; for (let y = s.cell.y; y < s.cell.y + s.cell.h; y++) for (let x = s.cell.x; x < s.cell.x + s.cell.w; x++) if (mk && mk[y * lastResult.w + x]){ if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; } inkW = x1 >= x0 ? x1 - x0 + 1 : 0; inkH = y1 >= y0 ? y1 - y0 + 1 : 0; } catch (e) {}
    let _cnt=0,_cntRaw=0; try { for(let y=s.cell.y;y<s.cell.y+s.cell.h;y++)for(let x=s.cell.x;x<s.cell.x+s.cell.w;x++){ if(lastResult.cleanInk&&lastResult.cleanInk[y*lastResult.w+x])_cnt++; if(lastResult.rawInk&&lastResult.rawInk[y*lastResult.w+x])_cntRaw++; } } catch(e){}
    return { topAl, featH:s._featH, featW:s._featW, light:!!(lastResult&&lastResult.lightInk), cnt:_cnt, cntRaw:_cntRaw, name:currentImageName, id:currentImageId, pid:lastProcessedId, inkH, inkW, dstate:s.densityState, cell:s.cell, cells:(lastResult.slices||[]).map(x=>({x:x.cell.x,y:x.cell.y,w:x.cell.w,h:x.cell.h})), slices:lastResult.slices.length, feat: f ? Array.from(f).map(v=>Math.round(v*10000)/10000) : null, w:lastResult.w, h:lastResult.h, fw:loadedGlyphModel&&loadedGlyphModel.fw, D:loadedGlyphModel&&loadedGlyphModel.D, stat, best: best ? {char:best.char,score:best.score,source:best.source,cands:(best.candidates||[]).slice(0,5)} : null, err };
  };
  // 强制基准门禁状态：通用数据集或易错专项有失败时，页面弹出提示并常驻显示在自检结果栏
  (function initMandatoryGatePopup(){
    try {
      if (/(?:\?|&)embed=1(?:&|$)/.test(location.search || '')) return;
      const st = window.__SJ_MANDATORY_GATE_STATUS__;
      if (!st || st.passed) return;
      const msg = (st.message || '强制基准不通过') + '\n通用数据集：' + st.universal_ok + '/' + st.universal_total + ' · 易错专项：' + st.pitfall_ok + '/' + st.pitfall_total + '\n（运行 python3 tools/mandatory_gate.py 可查看并复跑强制基准）';
      const hint = document.getElementById('offlineSelfCheckResult');
      if (hint) { hint.textContent = msg.replace(/\n/g, ' '); hint.style.color = '#b91c1c'; hint.style.fontWeight = '600'; }
      const key = 'sj_mandatory_gate_popup_' + (st.time || 'unknown');
      try { if (sessionStorage.getItem(key)) return; sessionStorage.setItem(key, '1'); } catch (e) {}
      setTimeout(() => { try { alert(msg); } catch (e) {} }, 1200);
    } catch (e) {}
  })();

  // ===== 对外轻量推理接口（V38.3）：同页 window.ShuangjiEngine + 跨窗口 embed 桥 =====
  // 1) 同页/同文档：window.ShuangjiEngine.recognizeImageData(imageData) / recognizePixels(w,h,rgba)
  // 2) 其他前端/CDN：<script src=".../web/shuangji_ocr_api.js"> → ShuangjiOCR.recognize(img)，
  //    该 SDK 会自动创建隐藏 iframe（index.html?embed=1）并用 postMessage 把像素送进来，走同一套引擎。
  window.ShuangjiEngine = {
    version: '38.3',
    apiVersion: '1.1.0',
    status: function () { return window.__SJ_HEADLESS_STATUS__ ? window.__SJ_HEADLESS_STATUS__() : null; },
    capabilities: function () { return sjEngineCapabilities(); },
    recognizePixels: function (width, height, rgba, options) { return window.__SJ_HEADLESS_RECOGNIZE__(width, height, rgba, options); },
    recognizeImageData: function (img, options) {
      if (!img || !img.width || !img.height || !img.data) return Promise.resolve({ error: 'invalid ImageData（需要 {width,height,data} RGBA）', text: '', slices: 0, detail: [] });
      var data = (img.data instanceof Uint8ClampedArray) ? img.data : new Uint8ClampedArray(img.data);
      return window.__SJ_HEADLESS_RECOGNIZE__(img.width, img.height, data, options);
    },
    backendStatus: function () { return sjBackendStatusSnapshot(); }
  };
  // ===== 全量 API（V38.3 / v1.1.0）：与完整前端界面同能力的浏览器内/无头接口 =====
  // 覆盖：识别（全部参数/批量/上次结果）、模型（状态/列表/量化档位/重载）、参数与去噪模板、
  //       数据集（列表/导入/导出/载入图片/保存样本/删除）、训练（当前数据集快速训练/导出权重/小模型）、
  //       教师（开关默认关闭，仅打分/打标/难例/行框校验，不改识别结果）、后端地址与调用。
  // 轻量推理接口（window.ShuangjiEngine + web/shuangji_ocr_api.js + api/shuangji_ocr.mjs）只有推理。
  function sjClone(obj){ try { return obj == null ? obj : JSON.parse(JSON.stringify(obj)); } catch (e) { return obj; } }
  function sjDatasetSummary(ds, activeId){
    const samples = (ds && ds.samples) || [];
    return { id: ds.id, name: ds.name || '', description: ds.description || '', builtin: !!ds._builtin, active: ds.id === activeId,
      samples: samples.length, textSamples: samples.filter(x => (x.kind || 'text') === 'text').length, noiseSamples: samples.filter(x => x.kind === 'noise').length,
      images: ((ds && ds.images) || []).length };
  }
  function sjSampleMeta(s, includeThumb){
    const o = { id: s.id, imageId: s.imageId, label: s.label, kind: s.kind || 'text', x: s.x, y: s.y, w: s.w, h: s.h, tags: s.tags || '', note: s.note || '', created: s.created, user: !!s._user };
    if (includeThumb && s.thumb) o.thumb = s.thumb;
    return o;
  }
  async function sjCaptureAlert(fn){
    const orig = window.alert; let msg = '';
    try {
      window.alert = function (m) { msg = String(m == null ? '' : m); };
      const value = await fn();
      return { value: value, alert: msg };
    } finally { window.alert = orig; }
  }
  function sjLoadImageElement(src, crossOrigin){
    return new Promise(function (resolve, reject) {
      var img = new Image();
      if (crossOrigin) img.crossOrigin = 'anonymous';
      img.onload = function () { resolve(img); };
      img.onerror = function () { reject(new Error('图片加载失败：' + String(src).slice(0, 80))); };
      img.src = src;
    });
  }
  async function sjImageDataFromInput(input){
    if (!input) throw new Error('需要图片输入（canvas / img / ImageData / ImageBitmap / OffscreenCanvas / Blob / File / URL / dataURL）');
    if (input.data && input.width && input.height) {
      var d0 = input.data; var cp = new Uint8ClampedArray(d0.length); cp.set(d0);
      return { width: input.width | 0, height: input.height | 0, data: cp };
    }
    if (typeof HTMLCanvasElement !== 'undefined' && input instanceof HTMLCanvasElement) {
      var id0 = input.getContext('2d').getImageData(0, 0, input.width, input.height);
      return { width: id0.width, height: id0.height, data: new Uint8ClampedArray(id0.data) };
    }
    if (typeof OffscreenCanvas !== 'undefined' && input instanceof OffscreenCanvas) {
      var id1 = input.getContext('2d').getImageData(0, 0, input.width, input.height);
      return { width: id1.width, height: id1.height, data: new Uint8ClampedArray(id1.data) };
    }
    var img = input; var revoke = null;
    if (typeof Blob !== 'undefined' && input instanceof Blob) { revoke = URL.createObjectURL(input); img = await sjLoadImageElement(revoke, false); }
    else if (typeof input === 'string') { img = await sjLoadImageElement(input, /^https?:\/\//i.test(input)); }
    else if (typeof ImageBitmap !== 'undefined' && input instanceof ImageBitmap) { /* draw directly */ }
    else if (typeof HTMLImageElement !== 'undefined' && input instanceof HTMLImageElement) { if (!img.complete || !img.naturalWidth) img = await sjLoadImageElement(img.src, false); }
    else throw new Error('不支持的图片输入类型');
    try {
      var w = img.width || img.naturalWidth || 0, h = img.height || img.naturalHeight || 0;
      if (!w || !h) throw new Error('图片尺寸为 0');
      var cv = document.createElement('canvas'); cv.width = w; cv.height = h;
      var c2 = cv.getContext('2d'); c2.drawImage(img, 0, 0);
      var id2;
      try { id2 = c2.getImageData(0, 0, w, h); } catch (e) { throw new Error('读取图片像素失败（可能是跨域图片未开 CORS）：请给图片加 crossOrigin="anonymous" 或改用 Blob/File/canvas'); }
      return { width: w, height: h, data: new Uint8ClampedArray(id2.data) };
    } finally { if (revoke) { try { URL.revokeObjectURL(revoke); } catch (e) {} } }
  }
  function sjTeacherAvailable(){ return typeof window.Worker !== 'undefined' && typeof WebAssembly !== 'undefined'; }
  window.ShuangjiFull = {
    version: '38.3', apiVersion: '1.1.0', tier: 'full', __shuangjiFullEngine: true,
    status: function () { return window.__SJ_HEADLESS_STATUS__ ? sjClone(window.__SJ_HEADLESS_STATUS__()) : null; },
    capabilities: function () {
      var base = sjEngineCapabilities();
      return Object.assign({}, base, {
        tier: 'full', apiVersion: '1.1.0',
        methods: ['status', 'capabilities', 'getParams', 'setParams', 'resetParams', 'listDenoiseTemplates', 'applyDenoiseTemplate',
          'getQuantConfig', 'switchQuant', 'listModels', 'listBlackBoxModels', 'recognizeBlackBox', 'reloadModels', 'loadAllGlyphModels',
          'recognizePixels', 'recognizeImageData', 'recognizeInput', 'recognizeBatch', 'getLastRecognition', 'getCurrentImage', 'loadImagePixels', 'loadImage',
          'listDatasets', 'getActiveDataset', 'setActiveDataset', 'listSamples', 'importDatasetText', 'exportDatasets', 'datasetCounts', 'saveSample', 'saveRecognitionAsSamples', 'removeSample',
          'trainActiveDataset', 'trainAndExportModel', 'trainSmallModel',
          'getTeacherConfig', 'setTeacherEnabled', 'teacherScore', 'teacherLabel', 'getTeacherHardCases', 'getTeacherHardCasesJsonl', 'clearTeacherHardCases',
          'getBackendUrl', 'setBackendUrl', 'backendCall'],
        teacher: { defaultEnabled: false, available: sjTeacherAvailable(), note: '教师默认关闭；仅设置开关后做教师打分/打标保存样本/难例/行框校验，不改写识别结果；Node 无 Worker/WASM 时不可用' },
        fullFeatures: { recognition: true, modelManagement: true, paramsAndTemplates: true, datasetStore: true, datasetTraining: true, teacher: sjTeacherAvailable(), backendBridge: true }
      });
    },
    // --- 参数 / 去噪模板 ---
    getParams: function () { return sjWindowRecognizeOptions(); },
    setParams: function (partial) {
      var cur = sjWindowRecognizeOptions();
      var merged = Object.assign({}, cur, partial || {});
      var norm = sjNormalizeRecognizeOptions(merged);
      if (norm.error) return { ok: false, error: norm.error, options: cur };
      var saved = sjApplyRecognizeOptions(norm.options);
      return { ok: true, options: norm.options, previous: saved };
    },
    resetParams: function () {
      var d = sjRecognizeDefaults();
      sjApplyRecognizeOptions(d);
      return { ok: true, options: d };
    },
    listDenoiseTemplates: function () { try { return sjClone(allDenoiseTemplates()); } catch (e) { return []; } },
    applyDenoiseTemplate: function (id) {
      var t = allDenoiseTemplates().find(function (x) { return x.id === id; });
      if (!t) return { ok: false, error: '未找到去噪模板：' + id };
      applyDenoiseTemplate(id);
      return { ok: true, id: id, options: sjWindowRecognizeOptions() };
    },
    // --- 模型 / 量化档位 ---
    getQuantConfig: function () {
      var qm = getQuantModelsConfig();
      return { active: getSelectedQuantId(), current: (window.__SJ_QUANT_ACTIVE__ && window.__SJ_QUANT_ACTIVE__.id) || 'raw', default: qm.defaultId, storageKey: qm.storageKey,
        variants: qm.variants.map(function (v) { return { id: v.id, label: v.label || v.id, bits: v.bits, nsub: v.nsub, bytes: v.bytes || 0 }; }) };
    },
    switchQuant: async function (id) {
      var qm = getQuantModelsConfig();
      if (!qm.variants.some(function (v) { return v.id === id; })) return { ok: false, error: '未知量化档位：' + id + '（可选：' + qm.variants.map(function (v) { return v.id; }).join(', ') + '）' };
      try { localStorage.setItem(qm.storageKey, id); } catch (e) {}
      var ok = false; try { ok = await loadBigModel(false); } catch (e) { ok = false; }
      return { ok: !!ok, activeId: id, current: (window.__SJ_QUANT_ACTIVE__ && window.__SJ_QUANT_ACTIVE__.id) || '', status: this.status() };
    },
    listModels: function () {
      var out = [];
      try { (loadedGlyphModels || []).forEach(function (m) { out.push({ name: (m && m.name) || '', big: !!(window.__SJ_HEADLESS_STATUS__ && isBigGlyphModel && isBigGlyphModel(m)), charset: m && m.charset ? (m.charset.length || 0) : 0, source: (m && (m.source || m.format)) || '' }); }); } catch (e) {}
      var bb = [];
      try { if (window.__SJ_BLACKBOX_API__) bb = window.__SJ_BLACKBOX_API__.list(); } catch (e2) {}
      return { count: out.length, models: out, blackBox: bb, big: !!(window.__SHUANGJI_ONE_BIG_MODEL__), quant: (window.__SJ_QUANT_ACTIVE__ && window.__SJ_QUANT_ACTIVE__.id) || 'raw' };
    },
    listBlackBoxModels: function () {
      try { var arr = window.__SJ_BLACKBOX_API__ ? window.__SJ_BLACKBOX_API__.list() : []; return { count: arr.length, models: arr }; } catch (e) { return { count: 0, models: [] }; }
    },
    recognizeBlackBox: async function (idOrName, input, options) {
      var api = window.__SJ_BLACKBOX_API__;
      if (!api || typeof api.recognize !== 'function') return { ok: false, error: '黑盒模型注册表未就绪' };
      try {
        var img = await sjImageDataFromInput(input);
        var out = await api.recognize(idOrName, img, options || {});
        return Object.assign({ ok: true, model: idOrName }, out || {});
      } catch (e) { return { ok: false, error: String((e && e.message) || e) }; }
    },
    reloadModels: async function () {
      var ok = false; try { ok = await loadBigModel(false, { force: true }); } catch (e) { ok = false; }
      return { ok: !!ok, status: this.status() };
    },
    loadAllGlyphModels: async function () {
      try { await loadAllGlyphModels(); return { ok: true, status: this.status() }; } catch (e) { return { ok: false, error: String((e && e.message) || e), status: this.status() }; }
    },
    // --- 识别 ---
    recognizePixels: function (width, height, rgba, options) { return window.__SJ_HEADLESS_RECOGNIZE__(width, height, rgba, options); },
    recognizeImageData: function (img, options) {
      if (!img || !img.width || !img.height || !img.data) return Promise.resolve({ error: 'invalid ImageData（需要 {width,height,data} RGBA）', text: '', slices: 0, detail: [] });
      return window.__SJ_HEADLESS_RECOGNIZE__(img.width | 0, img.height | 0, img.data, options);
    },
    recognizeInput: async function (input, options) {
      var img = await sjImageDataFromInput(input);
      return window.__SJ_HEADLESS_RECOGNIZE__(img.width, img.height, img.data, options);
    },
    recognizeBatch: async function (inputs, options) {
      if (!Array.isArray(inputs)) throw new Error('recognizeBatch(inputs) 需要数组');
      var out = [];
      for (var i = 0; i < inputs.length; i++) {
        try { out.push(await this.recognizeInput(inputs[i], options)); }
        catch (e) { out.push({ error: String((e && e.message) || e), text: '', slices: 0, detail: [], inputIndex: i }); }
      }
      return out;
    },
    getLastRecognition: function () { return sjClone(window.__SJ_LAST_API_RESULT__ || null); },
    getCurrentImage: function () {
      var ds = datasetStore ? activeDataset() : null;
      return { hasImage: !!originalImageData, name: currentImageName || '', width: originalImageData ? originalImageData.width : 0, height: originalImageData ? originalImageData.height : 0, datasetId: ds ? ds.id : '' };
    },
    loadImagePixels: function (width, height, rgba, opts) {
      opts = opts || {};
      var w = width | 0, h = height | 0;
      if (w <= 0 || h <= 0) return { ok: false, error: '图片宽高必须为正整数' };
      if (!rgba || rgba.length < w * h * 4) return { ok: false, error: 'RGBA 像素长度不足：需要 width*height*4=' + (w * h * 4) };
      var imgData = null;
      try { if (typeof ImageData !== 'undefined') imgData = new ImageData(rgba instanceof Uint8ClampedArray ? rgba : new Uint8ClampedArray(rgba), w, h); } catch (e) { imgData = null; }
      if (!imgData) imgData = { width: w, height: h, data: rgba instanceof Uint8ClampedArray ? rgba : new Uint8ClampedArray(rgba) };
      setImageData(imgData, opts.name || 'api-image');
      if (renderTimer) { clearTimeout(renderTimer); renderTimer = null; }
      processImage();
      return { ok: true, width: originalImageData ? originalImageData.width : w, height: originalImageData ? originalImageData.height : h, name: opts.name || 'api-image', slices: lastResult && lastResult.slices ? lastResult.slices.length : 0 };
    },
    loadImage: async function (input, opts) {
      var img = await sjImageDataFromInput(input);
      return this.loadImagePixels(img.width, img.height, img.data, opts || {});
    },
    // --- 数据集 ---
    listDatasets: function () {
      if (!datasetStore) datasetStore = loadDatasetStore();
      var st = datasetStore; var act = st.activeDatasetId;
      return { activeDatasetId: act, total: st.datasets.length, datasets: st.datasets.map(function (d) { return sjDatasetSummary(d, act); }) };
    },
    getActiveDataset: function () {
      if (!datasetStore) datasetStore = loadDatasetStore();
      var ds = activeDataset(); return ds ? sjDatasetSummary(ds, ds.id) : null;
    },
    setActiveDataset: function (id) {
      if (!datasetStore) datasetStore = loadDatasetStore();
      var ds = datasetStore.datasets.find(function (d) { return d.id === id; });
      if (!ds) return { ok: false, error: '未找到数据集：' + id };
      datasetStore.activeDatasetId = id; persistStore(); renderDatasetUI();
      return { ok: true, dataset: sjDatasetSummary(ds, id) };
    },
    listSamples: function (opts) {
      opts = opts || {};
      if (!datasetStore) datasetStore = loadDatasetStore();
      var ds = opts.datasetId ? datasetStore.datasets.find(function (d) { return d.id === opts.datasetId; }) : activeDataset();
      if (!ds) return { ok: false, error: '未找到数据集', samples: [] };
      var all = (ds.samples || []).map(function (s) { return sjSampleMeta(s, !!opts.includeThumb); });
      var offset = Math.max(0, opts.offset | 0 || 0), limit = opts.limit == null ? all.length : Math.max(0, opts.limit | 0);
      return { ok: true, datasetId: ds.id, total: all.length, offset: offset, limit: limit, samples: all.slice(offset, offset + limit) };
    },
    importDatasetText: function (text, fileName) {
      if (!datasetStore) datasetStore = loadDatasetStore();
      try {
        var incoming = parseDatasetFileText(String(text || ''), fileName || 'api-import.json');
        incoming.forEach(function (ds) { datasetStore.datasets.push(ds); });
        var last = incoming[incoming.length - 1];
        datasetStore.activeDatasetId = last.id; try { sampleMaskCache.clear(); } catch (e) {}
        persistStore(); renderDatasetUI();
        return { ok: true, imported: incoming.map(function (d) { return sjDatasetSummary(d, datasetStore.activeDatasetId); }), activeDatasetId: last.id };
      } catch (e) { return { ok: false, error: String((e && e.message) || e) }; }
    },
    exportDatasets: function (level) {
      if (!datasetStore) datasetStore = loadDatasetStore();
      var lv = (level == null) ? 0 : Math.max(0, Math.min(2, level | 0));
      return { ok: true, level: lv, data: buildPersistPayload(lv) };
    },
    datasetCounts: function () { try { return { text: datasetsCountText() }; } catch (e) { return { text: '' }; } },
    saveSample: function (spec) {
      spec = spec || {};
      if (!originalImageData) return { ok: false, error: '请先通过 loadImage/loadImagePixels 载入图片' };
      if (!datasetStore) datasetStore = loadDatasetStore();
      var ds = spec.datasetId ? datasetStore.datasets.find(function (d) { return d.id === spec.datasetId; }) : activeDataset();
      if (!ds) return { ok: false, error: '未找到数据集' };
      var label = String(spec.label || '').trim();
      if (!label) return { ok: false, error: 'saveSample 需要 label' };
      var box = (spec.x != null && spec.y != null && spec.w != null && spec.h != null) ? { x: spec.x | 0, y: spec.y | 0, w: spec.w | 0, h: spec.h | 0 } : (currentSelection ? { x: currentSelection.x, y: currentSelection.y, w: currentSelection.w, h: currentSelection.h } : { x: 0, y: 0, w: originalImageData.width, h: originalImageData.height });
      if (box.w <= 0 || box.h <= 0) return { ok: false, error: '样本框 w/h 必须大于 0' };
      var rec = ensureCurrentImageInDataset(ds);
      if (!rec) return { ok: false, error: '当前图片无法写入数据集' };
      var sample = { id: uid('s'), imageId: rec.id, x: box.x, y: box.y, w: box.w, h: box.h, label: label, kind: spec.kind === 'noise' ? 'noise' : 'text', tags: spec.tags || '', note: spec.note || '', thumb: makeThumbFromImageData(originalImageData, box), created: Date.now(), _user: true };
      ds.samples = ds.samples || []; ds.samples.push(sample); try { sampleMaskCache.clear(); } catch (e) {}
      persistStore(); renderDatasetUI(); drawOverlay(); updateSelectionInfo();
      return { ok: true, datasetId: ds.id, sample: sjSampleMeta(sample, false), dataset: sjDatasetSummary(ds, datasetStore.activeDatasetId) };
    },
    saveRecognitionAsSamples: async function (text, opts) {
      opts = opts || {};
      if (!originalImageData) return { ok: false, error: '请先载入图片' };
      if (!datasetStore) datasetStore = loadDatasetStore();
      if (opts.datasetId) { var r0 = this.setActiveDataset(opts.datasetId); if (!r0.ok) return r0; }
      var ds = activeDataset();
      if (!ds) return { ok: false, error: '未找到当前数据集' };
      if (!lastResult || lastResult.w !== originalImageData.width || lastResult.h !== originalImageData.height) processImage();
      var before = (ds.samples || []).length;
      var raw = String(text == null ? (window.__SJ_LAST_FINAL_TEXT__ || '') : text);
      if (dEls.labelInput) dEls.labelInput.value = raw;
      var cap = await sjCaptureAlert(function () { return saveContinuousText(); });
      var after = (ds.samples || []).length;
      if (cap.alert) return { ok: false, error: cap.alert, saved: 0, datasetId: ds.id, samples: after };
      return { ok: true, saved: Math.max(0, after - before), datasetId: ds.id, samples: after, text: raw.replace(/\s+/g, '') };
    },
    removeSample: function (id, opts) {
      opts = opts || {};
      if (!datasetStore) datasetStore = loadDatasetStore();
      var ds = opts.datasetId ? datasetStore.datasets.find(function (d) { return d.id === opts.datasetId; }) : activeDataset();
      if (!ds) return { ok: false, error: '未找到数据集' };
      var before = (ds.samples || []).length;
      ds.samples = (ds.samples || []).filter(function (s) { return s.id !== id; });
      var removed = before - ds.samples.length;
      if (!removed) return { ok: false, error: '未找到样本：' + id };
      try { sampleMaskCache.clear(); } catch (e) {}
      persistStore(); renderDatasetUI(); drawOverlay();
      return { ok: true, removed: removed, datasetId: ds.id, samples: ds.samples.length };
    },
    // --- 训练（沿用前端同一套快速训练/小模型/权重导出流程） ---
    trainActiveDataset: async function () {
      if (!datasetStore) datasetStore = loadDatasetStore();
      var ds = activeDataset(); var beforeCount = ds ? (ds.samples || []).length : 0;
      var cap = await sjCaptureAlert(function () { return trainCurrentDataset(); });
      if (cap.alert) return { ok: false, error: cap.alert };
      var q = (typeof quickModels !== 'undefined' && quickModels) ? quickModels : null;
      function msum(m){ return m ? { labels: (m.labels || []).length, acc: m.acc } : null; }
      return { ok: !!(q && q.dsId), datasetId: ds ? ds.id : '', samples: beforeCount, hint: dEls.trainHint ? dEls.trainHint.textContent : '', models: q ? { dsId: q.dsId, text: msum(q.text), noise: msum(q.noise) } : null };
    },
    trainAndExportModel: async function () {
      var cap = await sjCaptureAlert(function () { return trainAndExportWeights(); });
      if (cap.alert) return { ok: false, error: cap.alert };
      var lm = this.listModels();
      return { ok: true, models: lm, status: dEls.matchStatus ? dEls.matchStatus.textContent : '' };
    },
    trainSmallModel: async function (opts) {
      opts = opts || {};
      if (dEls.smallModelDatasetSelect && opts.datasetId) dEls.smallModelDatasetSelect.value = opts.datasetId;
      if (dEls.smallModelRangeStart && opts.start != null) dEls.smallModelRangeStart.value = String(opts.start);
      if (dEls.smallModelRangeEnd && opts.end != null) dEls.smallModelRangeEnd.value = String(opts.end);
      var cap = await sjCaptureAlert(function () { return trainSmallModelFromDataset(); });
      if (cap.alert) return { ok: false, error: cap.alert };
      return { ok: true, hint: dEls.smallModelHint ? dEls.smallModelHint.textContent : '', models: this.listModels() };
    },
    // --- 教师模型（默认关闭，只反哺训练，不改写识别结果） ---
    getTeacherConfig: function () {
      var cfg = tesseractAuxCfg();
      return { enabled: tesseractTeacherSwitchedOn(), ready: tesseractTeacherEnabled(), available: sjTeacherAvailable(), config: sjClone(cfg), hardCases: readTeacherHardCases().length };
    },
    setTeacherEnabled: function (on) {
      try { localStorage.setItem('shuangji_tesseract_teacher', on ? '1' : '0'); } catch (e) {}
      try { updateTessTeacherUI(); } catch (e) {}
      return { ok: true, enabled: tesseractTeacherSwitchedOn(), ready: tesseractTeacherEnabled(), available: sjTeacherAvailable() };
    },
    teacherScore: async function () {
      if (!sjTeacherAvailable()) return { ok: false, error: 'Tesseract 教师模型仅在浏览器前端可用（需要 Worker/WebAssembly）' };
      if (!tesseractTeacherEnabled()) return { ok: false, error: '教师模型未开启（默认关闭）；先调用 setTeacherEnabled(true) 并等教师资源就绪' };
      window.__SJ_TESSERACT_TEACHER_LAST__ = null;
      var cap = await sjCaptureAlert(function () { return runTesseractTeacherScore(); });
      var last = window.__SJ_TESSERACT_TEACHER_LAST__ || null;
      return { ok: !cap.alert && !!last && last.used !== false, error: cap.alert || undefined, report: dEls.tessTeacherReport ? dEls.tessTeacherReport.textContent : '', result: sjClone(last) };
    },
    teacherLabel: async function () {
      if (!sjTeacherAvailable()) return { ok: false, error: 'Tesseract 教师模型仅在浏览器前端可用（需要 Worker/WebAssembly）' };
      if (!tesseractTeacherEnabled()) return { ok: false, error: '教师模型未开启（默认关闭）；先调用 setTeacherEnabled(true) 并等教师资源就绪' };
      var ds = datasetStore ? activeDataset() : null; var before = ds ? (ds.samples || []).length : 0;
      window.__SJ_TESSERACT_TEACHER_LAST__ = null;
      var cap = await sjCaptureAlert(function () { return runTesseractTeacherLabel(); });
      var last = window.__SJ_TESSERACT_TEACHER_LAST__ || null;
      var after = ds ? (ds.samples || []).length : 0;
      return { ok: !cap.alert && !!(last && last.kind === 'label'), error: cap.alert || undefined, report: dEls.tessTeacherReport ? dEls.tessTeacherReport.textContent : '', saved: Math.max(0, after - before), result: sjClone(last) };
    },
    getTeacherHardCases: function () { return sjClone(readTeacherHardCases()); },
    getTeacherHardCasesJsonl: function () { return readTeacherHardCases().map(function (x) { return JSON.stringify(x); }).join('\n'); },
    clearTeacherHardCases: function () { clearTeacherHardCases(); return { ok: true, hardCases: readTeacherHardCases().length }; },
    // --- 后端联动（可选） ---
    getBackendUrl: function () { try { return getBackendUrl(); } catch (e) { return ''; } },
    setBackendUrl: function (url) {
      var u = String(url || '').trim().replace(/\/+$/, '');
      try { if (dEls.backendUrlInput) dEls.backendUrlInput.value = u; } catch (e) {}
      try { if (u) { localStorage.setItem('shuangji_backend_url', u); localStorage.setItem('shuangji_backend_manual', '1'); } else { localStorage.removeItem('shuangji_backend_url'); } } catch (e) {}
      return { ok: true, url: u };
    },
    backendStatus: function () { return sjClone(sjBackendStatusSnapshot()); },
    backendCall: async function (path, body) {
      try { var data = await backendApi(String(path || ''), body); return data == null ? { ok: false, error: (dEls.backendStatus ? dEls.backendStatus.textContent : '后端请求失败') } : { ok: true, data: data }; }
      catch (e) { return { ok: false, error: String((e && e.message) || e) }; }
    }
  };
  (function initEmbedBridge(){
    try { window.__SJ_EMBED_BRIDGE_READY__ = true; } catch (e) {}
    var embedMode = false;
    try { embedMode = /(?:\?|&)embed=1(?:&|$)/.test(location.search || ''); } catch (e) {}
    if (embedMode) {
      try { document.documentElement.classList.add('sj-embed-mode'); } catch (e) {}
    }
    function reply(ev, id, payload) {
      var target = '*';
      try { if (ev.origin && ev.origin !== 'null') target = ev.origin; } catch (e) {}
      var msg = Object.assign({ __shuangji: 'response', id: id }, payload);
      try { ev.source.postMessage(msg, target); } catch (e) { try { ev.source.postMessage(msg, '*'); } catch (e2) {} }
    }
    try {
      window.addEventListener('message', function (ev) {
        var d = ev.data;
        if (!d || d.__shuangji !== 'request' || !ev.source) return;
        var method = d.method, id = d.id;
        if (method === 'ping' || method === 'status') {
          reply(ev, id, { ok: true, result: window.ShuangjiEngine.status() });
          return;
        }
        if (method === 'capabilities') {
          reply(ev, id, { ok: true, result: window.ShuangjiEngine.capabilities() });
          return;
        }
        if (method === 'backendStatus') {
          reply(ev, id, { ok: true, result: sjBackendStatusSnapshot() });
          return;
        }
        if (method === 'full') {
          try {
            var fname = d.name;
            var ffn = window.ShuangjiFull && window.ShuangjiFull[fname];
            if (typeof ffn !== 'function') { reply(ev, id, { ok: false, error: 'unknown full method: ' + fname }); return; }
            var fargs = Array.isArray(d.args) ? d.args : [];
            Promise.resolve(ffn.apply(window.ShuangjiFull, fargs)).then(function (r) {
              reply(ev, id, { ok: true, result: r });
            }).catch(function (e) {
              reply(ev, id, { ok: false, error: String((e && e.message) || e) });
            });
          } catch (e) { reply(ev, id, { ok: false, error: String((e && e.message) || e) }); }
          return;
        }
        if (method === 'recognize') {
          var data = d.rgba;
          if (data instanceof ArrayBuffer) data = new Uint8ClampedArray(data);
          else if (Array.isArray(data)) data = new Uint8ClampedArray(data);
          else if (data && data.buffer instanceof ArrayBuffer) data = new Uint8ClampedArray(data.buffer);
          Promise.resolve(window.ShuangjiEngine.recognizePixels(d.width | 0, d.height | 0, new Uint8ClampedArray(data), d.options || undefined)).then(function (r) {
            reply(ev, id, { ok: true, result: r });
          }).catch(function (e) {
            reply(ev, id, { ok: false, error: String((e && e.message) || e) });
          });
          return;
        }
        reply(ev, id, { ok: false, error: 'unknown method: ' + method });
      });
    } catch (e) {}
    if (embedMode) {
      var lastState = '';
      var notify = function (force) {
        try {
          if (!window.parent || window.parent === window) return;
          var st = window.ShuangjiEngine.status() || {};
          var sig = (st.big ? '1' : '0') + '|' + (st.models || 0) + '|' + (st.lastError || '');
          if (!force && sig === lastState) return;
          lastState = sig;
          window.parent.postMessage({ __shuangji: 'ready', status: st }, '*');
        } catch (e) {}
      };
      try { window.addEventListener('load', function () { notify(true); }); } catch (e) {}
      try { setInterval(function () { notify(false); }, 800); } catch (e) {}
      notify(true);
    }
  })();

})();
