// 前端外部模型兼容层：仓库只带适配代码，不携带第三方模型文件。
// 用户手动选择模型文件/适配器脚本后才生效，默认加载始终是霜迹自研通用大模型。
//
// 1) 白盒原型转换：适配器返回 { model } 或 { models:[...] }，自动并入字形模型列表。
// 2) 黑盒模型：适配器返回 { blackBox:{ name, format, recognize } }，登记到黑盒模型注册表，
//    由 window.__SJ_BLACKBOX_API__ / ShuangjiFull.listBlackBoxModels()/recognizeBlackBox() 调用。
// 3) 适配器脚本：在「加载模型/权重文件」里直接手动选择本地 .js/.mjs 适配器脚本即可注册，
//    脚本中把适配器 push 到 window.__SHUANGJI_MODEL_ADAPTERS__。
window.__SHUANGJI_MODEL_ADAPTERS__ = window.__SHUANGJI_MODEL_ADAPTERS__ || [];
window.__SHUANGJI_BLACKBOX_MODELS__ = window.__SHUANGJI_BLACKBOX_MODELS__ || [];

(function(){
  function bytesToB64(u8){
    let s = ''; for (let i = 0; i < u8.length; i++) s += String.fromCharCode(u8[i]);
    return btoa(s);
  }
  function b64Len(s){ try { return atob(String(s || '')).length; } catch (e) { return -1; } }

  // ---------------- 黑盒模型注册表（不参与默认自研大模型的识别仲裁） ----------------
  let blackBoxSeq = 0;
  function blackBoxList(){
    return (window.__SHUANGJI_BLACKBOX_MODELS__ || []).map(function (m) {
      return { id: m.id, name: m.name, format: m.format || '', source: m.source || '', adapter: m.adapter || '' };
    });
  }
  function blackBoxAdd(desc){
    if (!desc || typeof desc.recognize !== 'function') throw new Error('黑盒模型描述缺少 recognize 函数');
    const name = String(desc.name || ('黑盒模型 ' + (++blackBoxSeq)));
    const entry = Object.assign({}, desc, {
      id: String(desc.id || ('blackbox-' + (++blackBoxSeq))),
      name: name,
      format: String(desc.format || 'blackbox'),
      source: String(desc.source || ''),
      adapter: String(desc.adapter || '')
    });
    const arr = window.__SHUANGJI_BLACKBOX_MODELS__ = window.__SHUANGJI_BLACKBOX_MODELS__ || [];
    const old = arr.findIndex(function (m) { return m.id === entry.id || m.name === entry.name; });
    if (old >= 0) arr[old] = entry; else arr.push(entry);
    return entry;
  }
  function blackBoxFind(idOrName){
    const arr = window.__SHUANGJI_BLACKBOX_MODELS__ || [];
    return arr.find(function (m) { return m.id === idOrName || m.name === idOrName; }) || null;
  }
  function blackBoxClear(){
    const arr = window.__SHUANGJI_BLACKBOX_MODELS__;
    if (arr) arr.length = 0;
    return true;
  }
  async function blackBoxRecognize(idOrName, source, opts){
    const m = blackBoxFind(idOrName);
    if (!m) throw new Error('未找到黑盒模型：' + idOrName);
    const out = await m.recognize(source, opts || {});
    return out == null ? { text: '', confidence: 0 } : out;
  }
  // ---------------- 通用运行时适配层（只带运行时，不带任何模型文件） ----------------
  // 已内置的通用运行时（按需懒加载、零 CDN）：
  //   tesseract.js 7.0.0   / web/vendor/tesseract/   仅运行时（worker/core），不含 .traineddata 模型
  //   onnxruntime-web 1.31.1 / web/vendor/onnxruntime/ 仅 CPU/WASM 运行时，不含 .onnx 模型
  //   tensorflow.js 4.22.0 / web/vendor/tensorflow/  仅浏览器运行时，不含模型权重
  // 模型文件仍需用户手动选择，并配合对应的模型适配器脚本；默认自研大模型不变。
  const runtimeState = { scripts: {}, custom: {} };
  function runtimeBase(sub){
    var base = '';
    try { if (window.__SJ_SCRIPT_BASE_URL__) base = String(window.__SJ_SCRIPT_BASE_URL__); } catch (e) {}
    if (!base){ try { var cs = document.currentScript; if (cs && cs.src) base = String(cs.src).replace(/[^/]*$/, ''); } catch (e) {} }
    if (base) return base.replace(/[^/]*$/, '') + 'vendor/' + sub + '/';
    return './web/vendor/' + sub + '/';
  }
  function loadRuntimeScript(src){
    if (runtimeState.scripts[src]) return runtimeState.scripts[src];
    runtimeState.scripts[src] = new Promise(function (res, rej) {
      var s = document.createElement('script');
      s.src = src;
      s.onload = function () { try { s.remove(); } catch (e) {} res(true); };
      s.onerror = function () { try { s.remove(); } catch (e) {} delete runtimeState.scripts[src]; rej(new Error('运行时加载失败：' + src)); };
      (document.head || document.body || document.documentElement).appendChild(s);
    });
    return runtimeState.scripts[src];
  }
  function ensureTesseractRuntime(){
    if (window.Tesseract) return Promise.resolve(window.Tesseract);
    return loadRuntimeScript(runtimeBase('tesseract') + 'tesseract.min.js').then(function () {
      if (!window.Tesseract) throw new Error('tesseract.min.js 已加载但未导出 Tesseract');
      return window.Tesseract;
    });
  }
  function ensureOnnxRuntime(){
    var base = runtimeBase('onnxruntime');
    function setup(ort){
      if (ort && ort.env && ort.env.wasm){
        try { ort.env.wasm.wasmPaths = base; } catch (e) {}
        try { if (ort.env.wasm.numThreads == null) ort.env.wasm.numThreads = 1; } catch (e) {}
      }
      return ort;
    }
    if (window.ort && window.ort.InferenceSession) return Promise.resolve(setup(window.ort));
    return loadRuntimeScript(base + 'ort.min.js').then(function () {
      if (!window.ort || !window.ort.InferenceSession) throw new Error('ort.min.js 已加载但未导出 onnxruntime-web');
      return setup(window.ort);
    });
  }
  function ensureTensorflowRuntime(){
    if (window.tf && window.tf.tensor) return Promise.resolve(window.tf);
    return loadRuntimeScript(runtimeBase('tensorflow') + 'tf.min.js').then(function () {
      if (!window.tf || !window.tf.tensor) throw new Error('tf.min.js 已加载但未导出 TensorFlow.js');
      return window.tf;
    });
  }
  function runtimeList(){
    var out = [
      { id: 'tesseract.js', name: 'Tesseract.js LSTM', version: '7.0.0', kind: 'ocr-runtime', bundled: true, modelsBundled: false, formats: ['.traineddata', '.traineddata.gz'], loaded: typeof window.Tesseract !== 'undefined', note: '通用运行时（worker + LSTM 内核）；不含任何语言包模型，LSTM 模型需手动选择' },
      { id: 'onnxruntime-web', name: 'ONNX Runtime Web', version: '1.31.1', kind: 'inference-runtime', bundled: true, modelsBundled: false, formats: ['.onnx'], loaded: !!(window.ort && window.ort.InferenceSession), note: '通用 CPU/WASM 推理运行时；不含任何 ONNX 模型，需配模型适配器脚本' },
      { id: 'tensorflow.js', name: 'TensorFlow.js', version: '4.22.0', kind: 'inference-runtime', bundled: true, modelsBundled: false, formats: ['model.json', '.bin'], loaded: !!(window.tf && window.tf.tensor), note: '通用浏览器推理运行时；不含模型权重，需配模型适配器脚本' }
    ];
    Object.keys(runtimeState.custom).forEach(function (k) {
      var r = runtimeState.custom[k] || {};
      out.push({ id: k, name: r.name || k, version: r.version || '', kind: r.kind || 'custom-runtime', bundled: false, modelsBundled: false, formats: r.formats || [], loaded: r.loaded === true, note: r.note || '本地适配器脚本注册的运行时' });
    });
    return out;
  }
  function runtimeStatus(){
    var o = {};
    runtimeList().forEach(function (r) { o[r.id] = r; });
    return o;
  }
  function ensureRuntime(id){
    var k = String(id || '').toLowerCase();
    if (k === 'tesseract.js' || k === 'tesseract') return ensureTesseractRuntime();
    if (k === 'onnxruntime-web' || k === 'onnxruntime' || k === 'ort') return ensureOnnxRuntime();
    if (k === 'tensorflow.js' || k === 'tfjs' || k === 'tensorflow') return ensureTensorflowRuntime();
    if (runtimeState.custom[k] && typeof runtimeState.custom[k].load === 'function') return Promise.resolve(runtimeState.custom[k].load());
    return Promise.reject(new Error('未注册的运行时：' + id));
  }
  function registerRuntime(id, desc){
    var k = String(id || '').trim(); if (!k) throw new Error('运行时 id 不能为空');
    runtimeState.custom[k.toLowerCase()] = Object.assign({}, desc || {}, { id: k });
    return true;
  }
  window.__SJ_RUNTIME_API__ = { version: '1.0', list: runtimeList, status: runtimeStatus, ensure: ensureRuntime, register: registerRuntime };

  // ---------------- 前端可运行性检测 ----------------
  function tesseractRunnable(){
    try { return !!(window.__SJ_TESSERACT_AUX__ && window.__SJ_TESSERACT_AUX__.supported && window.__SJ_TESSERACT_AUX__.supported()); } catch (e) { return false; }
  }
  function supportedFormats(){
    return [
      { format: 'snow-glyph-prototype-model', exts: ['.json', '.jsonl'], runnable: true, engine: '内置原型解码', note: '霜迹原生白盒模型' },
      { format: 'open-weights-json', exts: ['.json'], runnable: true, engine: '内置纯前端适配器', note: '通用权重矩阵/向量 JSON 转原型' },
      { format: 'external-glyph-tensor-v1', exts: ['.tpocr', '.json'], runnable: true, engine: '内置外部张量包适配器', note: '外部字形张量包转原型，模型文件手动选择、不入库' },
      { format: 'tesseract-traineddata', exts: ['.traineddata', '.traineddata.gz'], runnable: tesseractRunnable(), engine: 'Tesseract.js LSTM (WASM)', note: '黑盒 LSTM 模型手动载入，不替换默认自研大模型' },
      { format: 'blackbox-adapter-script', exts: ['.js', '.mjs'], runnable: true, engine: '本地适配器脚本', note: '手动选择脚本注册适配器，可接 ONNX/Paddle/TensorFlow.js/自定义黑盒模型' }
    ];
  }
  async function detectModelFile(file, filename){
    const name = String(filename || (file && file.name) || '');
    const low = name.toLowerCase();
    const ext = (low.split('.').pop() || '');
    const base = { name: name, format: '', runnable: false, reason: '', engine: '' };
    if (/\.traineddata(\.gz)?$/.test(low)){
      var okT = tesseractRunnable();
      return Object.assign(base, { format: 'tesseract-traineddata', kind: 'blackbox', runnable: okT, engine: 'Tesseract.js LSTM (WASM)', reason: okT ? '' : '当前浏览器缺少 Worker/WebAssembly 或 Tesseract.js 运行时，无法运行 LSTM 黑盒模型' });
    }
    if (ext === 'tpocr'){
      return Object.assign(base, { format: 'external-glyph-tensor-v1', kind: 'whitebox', runnable: true, engine: '内置外部张量包适配器' });
    }
    if (ext === 'json' || ext === 'jsonl'){
      var text = ''; try { text = await file.text(); } catch (e) {}
      var obj = null; try { obj = JSON.parse(text); } catch (e2) {}
      if (obj && typeof obj === 'object' && !Array.isArray(obj)){
        if (obj.format === 'external-glyph-tensor-v1' || obj.format === 'acme-glyph-tensor-v1') return Object.assign(base, { format: 'external-glyph-tensor-v1', kind: 'whitebox', runnable: true, engine: '内置外部张量包适配器' });
        if (obj.format === 'snow-glyph-prototype-model' || obj.format === 'snow-glyph-codec' || obj.format === 'snow-noise-prototype-model' || obj.format === 'snow-noise-trajectory-model'){
          return Object.assign(base, { format: obj.format, kind: 'whitebox', runnable: true, engine: '霜迹原生模型加载器' });
        }
        if (obj.format === 'graph-model' || obj.format === 'layers-model' || obj.modelTopology || obj.weightsManifest){
          return Object.assign(base, { format: 'tensorflowjs-model-json', kind: 'blackbox', runnable: false, engine: 'TensorFlow.js', runtime: 'tensorflow.js', runtimeBundled: true, reason: '检测到 TensorFlow.js 黑盒模型（model.json + 权重分片）；已内置 TensorFlow.js 4.22.0 通用运行时（按需懒加载），但该模型仍需对应的预处理/后处理适配器脚本；请先手动载入 .js 适配器脚本（用 __SJ_RUNTIME_API__.ensure(\'tensorflow.js\') 获取 tf），或离线转换后再用' });
        }
      }
      // generic weight JSON detection using same logic shape
      var hasWeights = false;
      if (Array.isArray(obj)){
        hasWeights = obj.some(function (item) { return item && (item.label != null || item.char != null) && Array.isArray(item.vector || item.embedding); });
      } else if (obj && typeof obj === 'object'){
        var mat = obj.prototypes || obj.embeddings || obj.weights || obj.matrix || obj.centroids;
        var cs = obj.charset || obj.chars || obj.labels || obj.classes;
        hasWeights = !!(mat && cs);
      }
      if (hasWeights) return Object.assign(base, { format: 'open-weights-json', kind: 'whitebox', runnable: true, engine: '内置开源权重 JSON 转换器' });
      return Object.assign(base, { format: 'unknown-json', kind: 'unknown', runnable: false, engine: '', reason: 'JSON 结构不是霜迹模型/通用权重/外部张量包，前端无法识别' });
    }
    if (ext === 'onnx'){
      var hasOrt = !!(window.ort && window.ort.InferenceSession);
      return Object.assign(base, { format: 'onnx', kind: 'blackbox', runnable: false, engine: 'onnxruntime-web', runtime: 'onnxruntime-web', runtimeBundled: true, runtimeLoaded: hasOrt, reason: hasOrt ? '检测到 ONNX 模型，onnxruntime-web 通用运行时已加载，但当前未注册该模型的预处理/后处理适配器；请手动载入 ONNX 模型适配器脚本' : '检测到 ONNX 黑盒模型（ddddocr/PaddleOCR.js 等常用格式）；已内置 onnxruntime-web 1.31.1 通用运行时（按需懒加载），但该模型仍需对应的预处理/后处理适配器脚本；请先手动载入 .js 适配器脚本（用 __SJ_RUNTIME_API__.ensure(\'onnxruntime-web\') 获取 ort），或开启后端/离线转换' });
    }
    if (ext === 'pt' || ext === 'pth' || ext === 'ckpt'){
      return Object.assign(base, { format: 'pytorch', kind: 'blackbox', runnable: false, engine: 'PyTorch', reason: '检测到 PyTorch 权重（.pt/.pth/.ckpt），浏览器前端不能直接运行；请离线转换为 ONNX/霜迹原型模型，或通过后端教师/转换流程处理' });
    }
    if (ext === 'pdparams' || ext === 'pdmodel' || ext === 'pdiparams'){
      return Object.assign(base, { format: 'paddle', kind: 'blackbox', runnable: false, engine: 'PaddlePaddle', reason: '检测到 PaddlePaddle 权重，浏览器前端不能直接运行；请使用 PaddleOCR.js 的 ONNX 资产或离线转换' });
    }
    if (ext === 'h5' || ext === 'keras' || ext === 'tflite'){
      return Object.assign(base, { format: 'tensorflow', kind: 'blackbox', runnable: false, engine: 'TensorFlow', reason: '检测到 TensorFlow/Keras/TFLite 权重，浏览器前端不能直接运行；请转换后使用' });
    }
    if (ext === 'npy' || ext === 'npz'){
      return Object.assign(base, { format: 'numpy', kind: 'whitebox-raw', runnable: false, engine: 'NumPy', reason: '检测到 NumPy 权重矩阵，浏览器前端不能直接读取；请先转成通用权重 JSON 或使用离线转换脚本' });
    }
    if (ext === 'pb' || ext === 'safetensors'){
      return Object.assign(base, { format: ext, kind: 'blackbox', runnable: false, engine: '', reason: '检测到 ' + ext.toUpperCase() + ' 权重，浏览器前端不能直接运行；请转换后使用' });
    }
    return Object.assign(base, { format: ext || 'unknown', kind: 'unknown', runnable: false, engine: '', reason: '无法识别的前端模型格式（' + (ext || '无扩展名') + '）；支持：霜迹 JSON、通用权重 JSON、.tpocr 张量包、.traineddata/.traineddata.gz（LSTM 黑盒）、.js/.mjs 适配器脚本' });
  }

  window.__SJ_BLACKBOX_API__ = {
    version: '1.1',
    list: blackBoxList,
    add: blackBoxAdd,
    find: blackBoxFind,
    clear: blackBoxClear,
    recognize: blackBoxRecognize,
    detect: detectModelFile,
    supportedFormats: supportedFormats,
    runtimes: runtimeList,
    runtimeStatus: runtimeStatus,
    ensureRuntime: ensureRuntime
  };

  // ---------------- 通用权重 JSON -> 霜迹原型模型 ----------------
  function vecTo400(v){
    let a = Array.from(v || [], x => Number(x) || 0);
    if (a.length === 400) return a;
    const out = new Float32Array(400);
    const n = a.length || 1;
    // 矩阵/特征向量统一重采样到 20x20
    if (a.length === 784 || a.length === 256 || a.length === 1024 || a.length === 400 || Math.abs(n - Math.round(Math.sqrt(n)) ** 2) < 1e-6 || n > 400){
      const side = Math.round(Math.sqrt(n)) || 1;
      for (let y = 0; y < 20; y++) for (let x = 0; x < 20; x++){
        const sy = Math.min(side - 1, Math.floor(y * side / 20)), sx = Math.min(side - 1, Math.floor(x * side / 20));
        const val = a[sy * side + sx] || 0;
        out[y * 20 + x] = val;
      }
      return Array.from(out);
    }
    for (let i = 0; i < n; i++) out[Math.floor(i * 400 / n)] = a[i];
    return Array.from(out);
  }
  function normalizeToBytes(v){
    let arr = vecTo400(v);
    let mn = Infinity, mx = -Infinity;
    for (const x of arr){ if (x < mn) mn = x; if (x > mx) mx = x; }
    const out = new Uint8Array(400);
    if (!(mx > mn)){
      // 负数/零向量按最小最大映射，避免全 0
      for (let i = 0; i < 400; i++){ const x = arr[i]; out[i] = Math.max(0, Math.min(255, Math.round(x <= 1 && x >= 0 ? x * 255 : x))); }
      return out;
    }
    for (let i = 0; i < 400; i++) out[i] = Math.max(0, Math.min(255, Math.round((arr[i] - mn) / (mx - mn) * 255)));
    return out;
  }
  async function loadGenericJson(file, filename){
    const text = await file.text();
    let obj = null; try { obj = JSON.parse(text); } catch (e) { return null; }
    if (!obj || (obj.format && /^snow-/.test(obj.format))) return null;
    let labels = [], vectors = [];
    if (Array.isArray(obj)){
      obj.forEach(item => { if (item && (item.label != null || item.char != null) && Array.isArray(item.vector || item.embedding)){ labels.push(String(item.label ?? item.char)); vectors.push(item.vector || item.embedding); } });
    } else if (obj && typeof obj === 'object'){
      const mat = obj.prototypes || obj.embeddings || obj.weights || obj.matrix || obj.centroids;
      const cs = obj.charset || obj.chars || obj.labels || obj.classes || '';
      if (Array.isArray(mat)){
        if (typeof cs === 'string' && cs.length){ labels = Array.from(cs); vectors = mat; }
        else if (Array.isArray(cs) && cs.length){ labels = cs.map(String); vectors = mat; }
      } else if (mat && typeof mat === 'object'){
        for (const k of Object.keys(mat)){ if (Array.isArray(mat[k])){ labels.push(k); vectors.push(mat[k]); } }
      }
    }
    if (!labels.length || !vectors.length || labels.length !== vectors.length) return null;
    const centroid = vectors.map(normalizeToBytes).map(bytesToB64);
    const model = {
      format: 'snow-glyph-prototype-model', version: '3', name: '导入开源权重 · ' + filename.replace(/\.[^.]+$/, ''),
      feature: { width: 20, height: 20 }, charset: labels.join(''),
      prototypes: { centroid }, source: 'open-weights-json', adapter: 'generic-json-to-snow-glyph'
    };
    return { model, note: '通用权重 JSON 已转成霜迹字形原型模型（' + labels.length + ' 类）' };
  }

  // ---------------- 外部字形张量包 -> 霜迹原型模型 ----------------
  // 公开交换格式（文件扩展名 .tpocr）：{ format:'external-glyph-tensor-v1', name, tensors:[{char, data_b64}] }
  // data_b64 为 20×20=400 维 uint8 特征（base64）。兼容本地测试格式 acme-glyph-tensor-v1。
  async function loadExternalTensorPack(file, filename){
    let obj = null; try { obj = JSON.parse(await file.text()); } catch (e) { return null; }
    if (!obj || !/^(external-glyph-tensor-v1|acme-glyph-tensor-v1)$/.test(String(obj.format || ''))) return null;
    const tensors = Array.isArray(obj.tensors) ? obj.tensors : [];
    if (!tensors.length) throw new Error('外部张量包缺少 tensors');
    const fw = Number((obj.feature && obj.feature.width) || 20) || 20;
    const fh = Number((obj.feature && obj.feature.height) || 20) || 20;
    const dim = fw * fh;
    const chars = [], centroid = [];
    for (const item of tensors){
      const ch = String(item && (item.char != null ? item.char : item.label != null ? item.label : '') || '');
      if (!ch || Array.from(ch).length !== 1) throw new Error('外部张量包 char 必须为单个字符');
      if (item && item.data_b64 != null){
        const got = b64Len(item.data_b64);
        if (got !== dim) throw new Error('外部张量包特征维度应为 ' + dim + '，实际 ' + got);
        chars.push(ch); centroid.push(String(item.data_b64));
      } else if (item && Array.isArray(item.vector || item.embedding || item.data)){
        chars.push(ch); centroid.push(bytesToB64(normalizeToBytes(item.vector || item.embedding || item.data)));
      } else throw new Error('外部张量包条目缺少 data_b64 或 vector');
    }
    const model = {
      format: 'snow-glyph-prototype-model', version: '3',
      name: String(obj.modelName || obj.name || ('外部字型张量包 · ' + filename.replace(/\.[^.]+$/, ''))),
      feature: { type: 'gray', width: fw, height: fh, normalize: 'l2', order: 'row-major' },
      charset: chars.join(''), prototypes: { centroid },
      source: 'external-glyph-tensor-pack', adapter: 'external-glyph-tensor-v1'
    };
    return { model, note: '外部字形张量包已转成霜迹原型模型（' + chars.length + ' 字；模型文件仅本地手动载入）' };
  }

  // ---------------- Tesseract LSTM 黑盒模型（手动选择 .traineddata / .traineddata.gz） ----------------
  async function toTesseractSource(src){
    if (!src) return src;
    if (src && typeof src.getContext === 'function') return src;
    if (src && src.width && src.height && src.data && typeof document !== 'undefined'){
      const cv = document.createElement('canvas'); cv.width = src.width; cv.height = src.height;
      const ctx = cv.getContext('2d');
      const id = ctx.createImageData(src.width, src.height);
      id.data.set(src.data);
      ctx.putImageData(id, 0, 0);
      return cv;
    }
    return src;
  }
  async function loadTesseractLstm(file, filename){
    const aux = window.__SJ_TESSERACT_AUX__;
    if (!aux || typeof aux.loadCustomModel !== 'function') throw new Error('当前页面未加载 Tesseract.js 运行时，无法手动载入 LSTM 模型');
    const info = await aux.loadCustomModel(file);
    const name = 'Tesseract LSTM 黑盒模型 · ' + (info.name || filename);
    return {
      blackBox: {
        id: 'tesseract-lstm:' + (info.name || filename),
        name: name,
        format: 'tesseract-traineddata',
        source: filename,
        adapter: 'tesseract-lstm-manual',
        recognize: async function (src, opts) {
          const out = await aux.recognize(await toTesseractSource(src), opts || {});
          return {
            text: String((out && (out.text || out.normText)) || ''),
            confidence: out && out.effectiveConfidence != null ? out.effectiveConfidence : ((out && out.confidence) || 0),
            raw: out || null
          };
        }
      },
      note: '已手动载入 LSTM 训练数据 ' + (info.name || filename) + '（黑盒模型，不替换默认自研大模型）'
    };
  }

  const ads = window.__SHUANGJI_MODEL_ADAPTERS__;
  // 顺序：先识别专用格式，通用 JSON 适配器兜底
  ads.push({
    name: '外部字形张量包适配器（.tpocr / external-glyph-tensor-v1）',
    match: (filename) => /\.tpocr$/i.test(filename || '') || /\.json$/i.test(filename || ''),
    load: loadExternalTensorPack
  });
  ads.push({
    name: '开源权重 JSON 转换器（纯前端）',
    match: (filename) => /\.json$/i.test(filename || ''),
    load: loadGenericJson
  });
  ads.push({
    name: 'Tesseract LSTM 黑盒模型（手动载入 traineddata）',
    match: (filename) => /\.traineddata(?:\.gz)?$/i.test(filename || ''),
    load: loadTesseractLstm
  });
})();
