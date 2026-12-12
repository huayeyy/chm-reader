(function (global) {
  'use strict';

  var R = global.CHMReader;
  var L = R.loader = {};

  function pad(n, width) {
    var s = String(n);
    while (s.length < width) s = '0' + s;
    return s;
  }

  function injectScript(src, onErr) {
    var s = document.createElement('script');
    s.src = src;
    s.async = true;
    s.onerror = function () {
      if (s.parentNode) s.parentNode.removeChild(s);
      onErr(new Error('Failed to load ' + src));
    };
    s.onload = function () {
      if (s.parentNode) s.parentNode.removeChild(s);
    };
    document.head.appendChild(s);
  }

  L.loadPageChunk = function (chunkId) {
    if (R._pageChunks[chunkId]) {
      return Promise.resolve(R._pageChunks[chunkId]);
    }
    return new Promise(function (resolve, reject) {
      var list = R._pageChunkWaiters[chunkId];
      if (list) {
        list.push({ resolve: resolve, reject: reject });
        return;
      }
      R._pageChunkWaiters[chunkId] = [{ resolve: resolve, reject: reject }];
      injectScript('data/p/' + pad(chunkId, 3) + '.js', function (err) {
        var ws = R._pageChunkWaiters[chunkId] || [];
        delete R._pageChunkWaiters[chunkId];
        for (var i = 0; i < ws.length; i++) ws[i].reject(err);
      });
    });
  };

  L.loadPage = function (pid) {
    var info = R.getPageInfo(pid);
    if (!info) return Promise.reject(new Error('Unknown page id: ' + pid));
    return L.loadPageChunk(info.chunkId).then(function (chunk) {
      var html = chunk[String(pid)];
      if (typeof html !== 'string') throw new Error('Page missing from chunk: ' + pid);
      return html;
    });
  };

  L.loadShard = function (shardId) {
    if (R._shards[shardId]) {
      return Promise.resolve(R._shards[shardId]);
    }
    return new Promise(function (resolve, reject) {
      var list = R._shardWaiters[shardId];
      if (list) {
        list.push({ resolve: resolve, reject: reject });
        return;
      }
      R._shardWaiters[shardId] = [{ resolve: resolve, reject: reject }];
      injectScript('data/idx/' + pad(shardId, 2) + '.js', function (err) {
        var ws = R._shardWaiters[shardId] || [];
        delete R._shardWaiters[shardId];
        for (var i = 0; i < ws.length; i++) ws[i].reject(err);
      });
    });
  };

  L.canUseSW = function () {
    if (!('serviceWorker' in navigator) || !('caches' in global)) return false;
    var proto = location.protocol;
    var h = location.hostname;
    return proto === 'https:' || h === 'localhost' || h === '127.0.0.1';
  };

  L.registerSW = function () {
    if (!L.canUseSW()) return;
    navigator.serviceWorker.register('./sw.js').catch(function () {});
  };

  L.precacheAll = function (onProgress) {
    if (!L.canUseSW()) {
      return Promise.reject(new Error('当前协议不支持离线缓存'));
    }
    return fetch('./precache.json', { cache: 'no-store' })
      .then(function (r) {
        if (!r.ok) throw new Error('无法读取 precache.json');
        return r.json();
      })
      .then(function (list) {
        return caches.open('chm-reader-data-v1').then(function (cache) {
          return cache.keys().then(function (keys) {
            var have = {};
            for (var k = 0; k < keys.length; k++) {
              have[new URL(keys[k].url).pathname] = true;
            }
            var todo = [];
            for (var i = 0; i < list.length; i++) {
              var u = list[i];
              if (!have[new URL(u, location.href).pathname]) todo.push(u);
            }
            if (!todo.length) {
              if (onProgress) onProgress(list.length, list.length, 0);
              return { total: list.length, bad: 0 };
            }
            var idx = 0, ok = 0, bad = 0, total = todo.length;
            function worker() {
              if (idx >= total) return Promise.resolve();
              var url = todo[idx++];
              return fetch(url, { cache: 'no-cache' })
                .then(function (res) {
                  if (!res.ok) throw new Error('HTTP ' + res.status);
                  return cache.put(url, res);
                })
                .then(function () { ok++; }, function () { bad++; })
                .then(function () {
                  if (onProgress) onProgress(ok + bad, total, bad);
                  return worker();
                });
            }
            return Promise.all([worker(), worker(), worker(), worker()]).then(function () {
              return { total: total, bad: bad };
            });
          });
        });
      });
  };
})(window);
