// 前端自定义模型适配器钩子：用于把特殊/非内置权重（JSON/文本格式）在前端解析成霜迹原型模型。
// 用法：把自定义适配器 push 进来（也可在页面里或单独脚本里追加），例如：
// window.__SHUANGJI_MODEL_ADAPTERS__.push({
//   name: 'my_weights',
//   match: (filename, mime) => /\.myw$/i.test(filename),
//   load: async (file) => {
//     const obj = JSON.parse(await file.text());
//     // TODO: 转成霜迹原型模型对象 {format:'snow-glyph-prototype-model', feature:{width:20,height:20}, charset:'...', prototypes:{centroid:[...]}}
//     return { model: obj, note: '已由 my_weights 适配器加载' };
//   }
// });
// 返回 { model } 时会自动 addLoadedGlyphModel；返回 { models:[...] } 可一次加载多个。
// 非文本/二进制/框架权重（.onnx/.pt/.h5/.npy 等）由前端自动交后端 backend/adapters/ 钩子处理。
window.__SHUANGJI_MODEL_ADAPTERS__ = window.__SHUANGJI_MODEL_ADAPTERS__ || [];

// 内置：纯前端把常见开源权重 JSON（{charset, prototypes/embeddings/weights:[[...],...]} 或 [{label,vector}]）
// 转成霜迹字形原型模型 snow-glyph-prototype-model，不需要后端，导入后在「加载模型/权重文件」直接生效。
(function(){
  function bytesToB64(u8){
    let s = ''; for (let i = 0; i < u8.length; i++) s += String.fromCharCode(u8[i]);
    return btoa(s);
  }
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
  window.__SHUANGJI_MODEL_ADAPTERS__ = window.__SHUANGJI_MODEL_ADAPTERS__ || [];
  window.__SHUANGJI_MODEL_ADAPTERS__.push({
    name: '开源权重 JSON 转换器（纯前端）',
    match: (filename) => /\.json$/i.test(filename || ''),
    load: async (file, filename) => loadGenericJson(file, filename)
  });
})();
