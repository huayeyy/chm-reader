(function (global) {
  'use strict';

  var R = global.CHMReader;
  var St = R.state = {};

  var _bookKey = 'default';
  var _prefs = {
    theme: 'light',
    fontFamily: 'sans',
    fontSize: 16,
    lineHeight: 1.75,
    readingWidth: 780,
    navWidth: 286,
    navClosed: false,
    outlineClosed: false,
    profileId: 'default',
    weights: {},     // sourceId -> number
    muted: {},       // sourceId -> true
    bookmarks: [],   // [{pid, anchor, title, sourceName, ts}]
    workspace: null  // {activePane, splitVisible, splitRatio, primary, secondary}
  };

  function lsGet(k) {
    try { return localStorage.getItem(k); } catch (e) { return null; }
  }
  function lsSet(k, v) {
    try { localStorage.setItem(k, v); } catch (e) {}
  }

  St.init = function (meta) {
    _bookKey = 'chmreader.' + R.hashStr(meta.book || 'book');
    var gTheme = lsGet('chmreader.global.theme');
    if (gTheme) _prefs.theme = gTheme;
    else if (global.matchMedia && global.matchMedia('(prefers-color-scheme: dark)').matches) {
      _prefs.theme = 'dark';
    }

    var raw = lsGet(_bookKey + '.prefs');
    if (raw) {
      try {
        var saved = JSON.parse(raw);
        for (var k in saved) {
          if (Object.prototype.hasOwnProperty.call(saved, k)) _prefs[k] = saved[k];
        }
      } catch (e) {}
    }

    if (!Object.keys(_prefs.weights).length) {
      St.applyProfile(_prefs.profileId || (meta.profiles[0] && meta.profiles[0].id) || 'default', true);
    }
    St.applyAppearance();
  };

  St.save = function () {
    lsSet('chmreader.global.theme', _prefs.theme);
    lsSet(_bookKey + '.prefs', JSON.stringify(_prefs));
  };

  St.get = function (k) { return _prefs[k]; };
  St.set = function (k, v) { _prefs[k] = v; St.save(); };

  St.saveWorkspace = function (ws) {
    _prefs.workspace = ws || null;
    St.save();
  };

  St.getWorkspace = function () {
    return _prefs.workspace || null;
  };

  St.applyAppearance = function () {
    document.documentElement.setAttribute('data-theme', _prefs.theme);
    var root = document.documentElement.style;
    root.setProperty('--reader-font-size', _prefs.fontSize + 'px');
    root.setProperty('--reader-line-height', String(_prefs.lineHeight));
    root.setProperty('--reader-max-width', _prefs.readingWidth + 'px');
    root.setProperty(
      '--reader-font-family',
      _prefs.fontFamily === 'serif' ? 'var(--font-serif)' : 'var(--font-sans)'
    );

    if (_prefs.navWidth) {
      var w = Math.max(220, Math.min(480, Number(_prefs.navWidth) || 286));
      root.setProperty('--sidebar-width', w + 'px');
    }

    document.body.classList.toggle('nav-closed', !!_prefs.navClosed);
    document.body.classList.toggle('outline-closed', !!_prefs.outlineClosed);

    var navBtn = document.getElementById('btnToggleNav');
    if (navBtn) navBtn.classList.toggle('active', !_prefs.navClosed);
    var outBtn = document.getElementById('btnToggleOutline');
    if (outBtn) outBtn.classList.toggle('active', !_prefs.outlineClosed);
  };

  St.applyProfile = function (profileId, silent) {
    var meta = R.meta;
    if (!meta || !meta.profiles) return;
    var prof = null;
    for (var i = 0; i < meta.profiles.length; i++) {
      if (meta.profiles[i].id === profileId) { prof = meta.profiles[i]; break; }
    }
    if (!prof) prof = meta.profiles[0];
    if (!prof) return;

    _prefs.profileId = prof.id;
    _prefs.weights = {};
    _prefs.muted = {};
    var ws = prof.weights || {};
    for (var sid in ws) {
      if (Object.prototype.hasOwnProperty.call(ws, sid)) {
        _prefs.weights[sid] = ws[sid];
      }
    }
    var ms = prof.muted || [];
    for (var j = 0; j < ms.length; j++) {
      _prefs.muted[String(ms[j])] = true;
    }
    if (!silent) St.save();
  };

  St.getSourceWeight = function (sourceId) {
    var key = String(sourceId);
    if (Object.prototype.hasOwnProperty.call(_prefs.weights, key)) {
      return Number(_prefs.weights[key]);
    }
    var src = R.getSourceInfo(sourceId);
    return src ? Number(src.weight || 1.0) : 1.0;
  };

  St.isMuted = function (sourceId) {
    var key = String(sourceId);
    return !!_prefs.muted[key] || St.getSourceWeight(sourceId) <= 0;
  };

  St.setSourceWeight = function (sourceId, weight) {
    var key = String(sourceId);
    var w = Math.max(0, Math.min(3, Math.round(weight * 20) / 20));
    _prefs.weights[key] = w;
    if (w <= 0) _prefs.muted[key] = true;
    else delete _prefs.muted[key];
    _prefs.profileId = 'custom';
    St.save();
  };

  St.isBookmarked = function (pid, anchor) {
    var anc = anchor || '';
    for (var i = 0; i < _prefs.bookmarks.length; i++) {
      var b = _prefs.bookmarks[i];
      if (b.pid === pid && (b.anchor || '') === anc) return true;
    }
    return false;
  };

  St.toggleBookmark = function (pid, anchor, title, sourceName) {
    var anc = anchor || '';
    for (var i = 0; i < _prefs.bookmarks.length; i++) {
      var b = _prefs.bookmarks[i];
      if (b.pid === pid && (b.anchor || '') === anc) {
        _prefs.bookmarks.splice(i, 1);
        St.save();
        return false;
      }
    }
    _prefs.bookmarks.unshift({
      pid: pid,
      anchor: anc,
      title: title || '未命名词条',
      sourceName: sourceName || '',
      ts: Date.now()
    });
    St.save();
    return true;
  };

  St.removeBookmark = function (idx) {
    if (idx >= 0 && idx < _prefs.bookmarks.length) {
      _prefs.bookmarks.splice(idx, 1);
      St.save();
    }
  };
})(window);
