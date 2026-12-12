(function (global) {
  'use strict';

  var R = global.CHMReader = global.CHMReader || {};
  R._metaWaiters = [];
  R._pageChunkWaiters = {};
  R._shardWaiters = {};
  R._pageChunks = {};      // chunkId -> { pidStr: html }
  R._pageChunkOrder = [];  // LRU order
  R._shards = {};          // shardId -> { tok: flatArray }
  R.meta = null;

  R.TIER_LABELS = {
    core: '核心规则',
    supplement: '规则扩展',
    reference: '速查参考',
    setting: '战役设定',
    module: '模组冒险',
    thirdparty: '第三方/杂项',
    general: '常规'
  };

  R.escHtml = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  R.hashStr = function (s) {
    var h = 2166136261 >>> 0;
    for (var i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 16777619) >>> 0;
    }
    return h.toString(36);
  };

  R.showToast = function (msg, ms) {
    var el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(R._toastTimer);
    R._toastTimer = setTimeout(function () { el.hidden = true; }, ms || 2400);
  };

  global.__CHM_META = function (meta) {
    R.meta = meta;
    // Expand compact section titles / zh fallbacks on read via helper
    var ws = R._metaWaiters.splice(0);
    for (var i = 0; i < ws.length; i++) ws[i](meta);
  };

  global.__CHM_P = function (chunkId, data) {
    if (!R._pageChunks[chunkId]) {
      R._pageChunkOrder.push(chunkId);
      while (R._pageChunkOrder.length > 28) {
        var evict = R._pageChunkOrder.shift();
        delete R._pageChunks[evict];
      }
    }
    R._pageChunks[chunkId] = data || {};
    var ws = R._pageChunkWaiters[chunkId] || [];
    delete R._pageChunkWaiters[chunkId];
    for (var i = 0; i < ws.length; i++) ws[i].resolve(R._pageChunks[chunkId]);
  };

  global.__CHM_IDX = function (shardId, data) {
    R._shards[shardId] = data || {};
    var ws = R._shardWaiters[shardId] || [];
    delete R._shardWaiters[shardId];
    for (var i = 0; i < ws.length; i++) ws[i].resolve(R._shards[shardId]);
  };

  R.onMetaReady = function (cb) {
    if (R.meta) cb(R.meta);
    else R._metaWaiters.push(cb);
  };

  R.getPageInfo = function (pid) {
    var p = R.meta && R.meta.pages[pid];
    if (!p) return null;
    return { chunkId: p[0], sourceId: p[1], title: p[2], group: p[3], rel: p[4] };
  };

  R.getSourceInfo = function (sourceId) {
    if (!R.meta || !R.meta.sources) return null;
    return R.meta.sources[sourceId] || null;
  };

  R.getSectionInfo = function (sid) {
    var s = R.meta && R.meta.sections[sid];
    if (!s) return null;
    var p = R.meta.pages[s[0]];
    var title = s[2] || (p ? p[2] : '');
    var zh = s[3] || title;
    return {
      sid: sid,
      pid: s[0],
      anchor: s[1],
      title: title,
      zh: zh,
      en: s[4],
      level: s[5],
      bodyLen: s[6] || 1
    };
  };
})(window);
