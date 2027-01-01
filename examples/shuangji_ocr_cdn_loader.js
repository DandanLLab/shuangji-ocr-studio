/* 霜迹 OCR 工坊 · 轻量 SDK CDN 自动回退加载器（仅浏览器，零依赖）
 *
 * 用法：
 *   <script src="examples/shuangji_ocr_cdn_loader.js"></script>
 *   <script>
 *     ShuangjiCDN.load().then(function (info) {
 *       console.log('loaded from', info.url);
 *       var ocr = ShuangjiOCR.create({ engineUrl: '../web/index.html?embed=1' });
 *       return ocr.recognize(img);
 *     }).then(function (r) { console.log(r.text); });
 *   </script>
 *
 * 说明：只加载轻量 SDK `web/shuangji_ocr_api.js`；全量 SDK 不托管 CDN。
 *       引擎页地址（engineUrl）需能访问完整 web/ 静态资源；同源时可省略。
 *       默认把轻量 SDK 钉在已验证提交 c1d86e6（v1.1.0，6 个 CDN 节点实测均返回新版 14,723 B）；
 *       这样不受 jsDelivr @master 边缘缓存滞后影响。升级 SDK 时把该提交号替换为最新提交即可。
 */
(function (root) {
  'use strict';
  var FILE_PATH = 'DandanLLab/shuangji-ocr-studio@c1d86e6/web/shuangji_ocr_api.js';
  var CDN_LIST = [
    'https://cdn.jsdelivr.net/gh/' + FILE_PATH,
    'https://fastly.jsdelivr.net/gh/' + FILE_PATH,
    'https://gcore.jsdelivr.net/gh/' + FILE_PATH,
    'https://testingcf.jsdelivr.net/gh/' + FILE_PATH,
    'https://cdn.jsdmirror.com/gh/' + FILE_PATH,
    'https://jsd.onmicrosoft.cn/gh/' + FILE_PATH
  ];

  function loadOne(url, timeoutMs) {
    return new Promise(function (resolve, reject) {
      if (typeof document === 'undefined') { reject(new Error('需要浏览器 document')); return; }
      var s = document.createElement('script');
      var done = false;
      var timer = setTimeout(function () {
        if (done) return;
        done = true;
        try { s.parentNode && s.parentNode.removeChild(s); } catch (e) {}
        reject(new Error('加载超时: ' + url));
      }, timeoutMs);
      function finish(ok, err) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        if (ok && root.ShuangjiOCR) resolve(url);
        else reject(err || new Error('加载后未找到 ShuangjiOCR: ' + url));
      }
      s.src = url;
      s.async = true;
      s.setAttribute('data-shuangji-cdn', '1');
      s.onload = function () { finish(true); };
      s.onerror = function () { finish(false, new Error('加载失败: ' + url)); };
      (document.head || document.documentElement).appendChild(s);
    });
  }

  function load(options) {
    options = options || {};
    var list = (options.urls && options.urls.length) ? options.urls.slice() : CDN_LIST.slice();
    var timeoutMs = options.timeoutMs || 8000;
    var tried = [];
    function next() {
      if (!list.length) {
        return Promise.reject(new Error('所有 CDN 均加载失败，已尝试: ' + tried.join(', ')));
      }
      var url = list.shift();
      tried.push(url);
      return loadOne(url, timeoutMs).then(function (okUrl) {
        return { url: okUrl, tried: tried };
      }, function () {
        return next();
      });
    }
    return next();
  }

  root.ShuangjiCDN = { urls: CDN_LIST.slice(), load: load, filePath: FILE_PATH };
})(typeof window !== 'undefined' ? window : this);
