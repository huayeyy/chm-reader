(function (global) {
  'use strict';

  var R = global.CHMReader;

  function parseRouteHash() {
    var h = location.hash || '';
    if (h.indexOf('#p=') !== 0) return null;
    var rest = h.slice(1).split('&');
    var pid = null, anchor = '';
    for (var i = 0; i < rest.length; i++) {
      var kv = rest[i].split('=');
      if (kv[0] === 'p') pid = Number(kv[1]);
      if (kv[0] === 'a') anchor = decodeURIComponent(kv[1] || '');
    }
    if (pid === null || isNaN(pid)) return null;
    return { pid: pid, anchor: anchor };
  }

  R.onMetaReady(function (meta) {
    var titleEl = document.getElementById('bookTitle');
    if (titleEl) titleEl.textContent = meta.book;

    if (global.innerWidth <= 860) {
      document.body.classList.add('outline-closed');
    }

    R.state.init(meta);
    R.toc.init(meta, document.getElementById('tocContainer'));
    R.renderer.init();
    R.ui.init();
    R.loader.registerSW();

    var initial = parseRouteHash();
    if (initial && R.getPageInfo(initial.pid)) {
      R.ui.navigate(initial.pid, initial.anchor);
    } else {
      R.ui.navigate(meta.home || 0, '');
    }

    global.addEventListener('hashchange', function () {
      var route = parseRouteHash();
      if (route && R.getPageInfo(route.pid)) {
        var cur = R.renderer.getPaneState('primary');
        if (cur.pid !== route.pid || cur.anchor !== route.anchor) {
          R.ui.navigate(route.pid, route.anchor);
        }
      }
    });
  });
})(window);
