(function (global) {
  'use strict';

  var R = global.CHMReader;
  var Tbs = R.tabs = {};
  R.ui = R.ui || {};

  var _groups = {
    primary: { tabs: [], activeId: null },
    secondary: { tabs: [], activeId: null }
  };
  var _activePane = 'primary';
  var _nextTabSeq = 1;
  var _splitVisible = false;
  var _splitRatio = 50;
  var _dragPayload = null;
  var _dragEl = null;

  var _history = [];
  var _histIdx = -1;

  function findTabIndex(group, tabId) {
    for (var i = 0; i < group.tabs.length; i++) {
      if (group.tabs[i].id === tabId) return i;
    }
    return -1;
  }

  function findTabByPid(group, pid) {
    for (var i = 0; i < group.tabs.length; i++) {
      if (group.tabs[i].pid === pid) return group.tabs[i];
    }
    return null;
  }

  function getTab(paneName, tabId) {
    var g = _groups[paneName];
    if (!g) return null;
    var idx = findTabIndex(g, tabId || g.activeId);
    return idx >= 0 ? g.tabs[idx] : null;
  }

  function updateHash(pid, anchor) {
    var h = '#p=' + pid + (anchor ? '&a=' + encodeURIComponent(anchor) : '');
    if (location.hash !== h) {
      try { history.pushState(null, '', h); } catch (e) { location.hash = h; }
    }
  }

  function updateHistoryButtons() {
    var backBtn = document.getElementById('btnHistBack');
    var fwdBtn = document.getElementById('btnHistFwd');
    if (backBtn) backBtn.disabled = _histIdx <= 0;
    if (fwdBtn) fwdBtn.disabled = _histIdx >= _history.length - 1;
  }

  function pushHistory(pid, anchor) {
    var anc = anchor || '';
    var cur = _history[_histIdx];
    if (cur && cur.pid === pid && cur.anchor === anc) return;
    _history = _history.slice(0, _histIdx + 1);
    _history.push({ pid: pid, anchor: anc });
    if (_history.length > 60) {
      _history.shift();
    }
    _histIdx = _history.length - 1;
    updateHistoryButtons();
  }

  function persistWorkspace() {
    if (!R.state || !R.state.saveWorkspace) return;
    function serGroup(g) {
      var activeIdx = findTabIndex(g, g.activeId);
      return {
        activeIdx: activeIdx >= 0 ? activeIdx : 0,
        tabs: g.tabs.map(function (t) {
          return { pid: t.pid, anchor: t.anchor || '', preview: !!t.preview };
        })
      };
    }
    R.state.saveWorkspace({
      activePane: _activePane,
      splitVisible: _splitVisible,
      splitRatio: _splitRatio,
      primary: serGroup(_groups.primary),
      secondary: serGroup(_groups.secondary)
    });
  }

  function applySplitRatio() {
    var p1 = document.getElementById('panePrimary');
    var p2 = document.getElementById('paneSecondary');
    if (!p1 || !p2) return;
    if (!_splitVisible) {
      p1.style.flex = '1 1 100%';
      p2.style.flex = '';
    } else {
      var r = Math.max(25, Math.min(75, _splitRatio));
      p1.style.flex = '0 0 ' + r + '%';
      p2.style.flex = '1 1 0';
    }
  }

  function syncMobileTabBadge() {
    var total = _groups.primary.tabs.length + _groups.secondary.tabs.length;
    var el = document.getElementById('mobileTabCount');
    if (el) el.textContent = String(total);
  }

  function renderGroupTabs(paneName) {
    var bar = document.getElementById(paneName === 'secondary' ? 'secondaryTabs' : 'primaryTabs');
    var g = _groups[paneName];
    if (!bar || !g) return;
    syncMobileTabBadge();

    if (paneName === 'primary' && !_splitVisible && g.tabs.length <= 1) {
      bar.classList.add('collapsed');
      bar.innerHTML = '';
      return;
    }
    bar.classList.remove('collapsed');
    bar.innerHTML = '';

    for (var i = 0; i < g.tabs.length; i++) {
      (function (tb) {
        var item = document.createElement('div');
        item.className = 'tab-item' +
          (tb.id === g.activeId ? ' active' : '') +
          (tb.preview ? ' preview' : '');
        item.title = tb.title + (tb.preview ? '（预览标签，双击固定）' : '');
        item.draggable = true;
        item.setAttribute('data-tab-id', tb.id);

        var span = document.createElement('span');
        span.className = 'tab-title';
        span.textContent = tb.title;
        item.appendChild(span);

        if (g.tabs.length > 1 || paneName === 'secondary' || _splitVisible) {
          var cls = document.createElement('button');
          cls.className = 'tab-close';
          cls.textContent = '×';
          cls.title = '关闭标签';
          cls.addEventListener('click', function (e) {
            e.stopPropagation();
            closeTab(paneName, tb.id);
          });
          item.appendChild(cls);
        }

        item.addEventListener('click', function () {
          activateTab(paneName, tb.id);
        });
        item.addEventListener('dblclick', function (e) {
          e.preventDefault();
          if (tb.preview) {
            tb.preview = false;
            renderGroupTabs(paneName);
            persistWorkspace();
            R.showToast('已固定标签页');
          }
        });
        item.addEventListener('auxclick', function (e) {
          if (e.button === 1) {
            e.preventDefault();
            closeTab(paneName, tb.id);
          }
        });

        item.addEventListener('dragstart', function (e) {
          Tbs.beginDrag(e, {
            kind: 'tab',
            pane: paneName,
            tabId: tb.id,
            pid: tb.pid,
            anchor: tb.anchor,
            title: tb.title,
            terms: tb.terms || null
          }, item);
        });

        item.addEventListener('dragover', function (e) {
          if (!_dragPayload) return;
          e.preventDefault();
          e.stopPropagation();
          item.classList.add('drag-over');
        });
        item.addEventListener('dragleave', function () {
          item.classList.remove('drag-over');
        });
        item.addEventListener('drop', function (e) {
          if (!_dragPayload) return;
          e.preventDefault();
          e.stopPropagation();
          item.classList.remove('drag-over');
          handleDropOnTabBar(_dragPayload, paneName, tb.id);
        });

        bar.appendChild(item);
      })(g.tabs[i]);
    }
  }

  function closeTab(paneName, tid) {
    var g = _groups[paneName];
    if (!g) return;
    var idx = findTabIndex(g, tid);
    if (idx < 0) return;

    if (g.tabs.length <= 1) {
      if (paneName === 'secondary' || _splitVisible) {
        Tbs.closeGroup(paneName);
      }
      return;
    }

    g.tabs.splice(idx, 1);
    if (g.activeId === tid) {
      var next = g.tabs[Math.min(idx, g.tabs.length - 1)];
      activateTab(paneName, next.id);
    } else {
      renderGroupTabs(paneName);
      persistWorkspace();
    }
  }

  function activateTab(paneName, tid, opts) {
    opts = opts || {};
    var g = _groups[paneName];
    if (!g) return;
    var tb = getTab(paneName, tid);
    if (!tb) return;
    g.activeId = tb.id;
    _activePane = paneName;

    var p1 = document.getElementById('panePrimary');
    var p2 = document.getElementById('paneSecondary');
    if (p1) p1.classList.toggle('active-pane', _activePane === 'primary');
    if (p2) p2.classList.toggle('active-pane', _activePane === 'secondary');

    renderGroupTabs(paneName);
    R.renderer.renderPage(paneName, tb.pid, tb.anchor, { highlightTerms: tb.terms });
    R.toc.revealPage(tb.pid);
    updateHash(tb.pid, tb.anchor);
    document.title = tb.title + ' · ' + (R.meta.book || '');
    if (!opts.skipPersist) persistWorkspace();
  }

  Tbs.getActivePane = function () { return _activePane; };
  Tbs.getActiveTab = function (paneName) { return getTab(paneName || _activePane); };
  Tbs.getAllTabs = function () {
    return _groups.primary.tabs.map(function (t) {
      return { pane: 'primary', id: t.id, pid: t.pid, title: t.title, active: t.id === _groups.primary.activeId };
    }).concat(_groups.secondary.tabs.map(function (t) {
      return { pane: 'secondary', id: t.id, pid: t.pid, title: t.title, active: t.id === _groups.secondary.activeId };
    }));
  };
  Tbs.activateTab = activateTab;

  Tbs.setActivePane = function (paneName) {
    if (paneName !== 'primary' && paneName !== 'secondary') return;
    if (paneName === 'secondary' && !_splitVisible) return;
    _activePane = paneName;
    var p1 = document.getElementById('panePrimary');
    var p2 = document.getElementById('paneSecondary');
    if (p1) p1.classList.toggle('active-pane', _activePane === 'primary');
    if (p2) p2.classList.toggle('active-pane', _activePane === 'secondary');

    var tb = getTab(_activePane);
    if (tb) {
      R.renderer.syncOutline(_activePane);
      R.toc.revealPage(tb.pid);
      updateHash(tb.pid, tb.anchor);
      document.title = tb.title + ' · ' + (R.meta.book || '');
    }
    persistWorkspace();
  };

  Tbs.setSplitVisible = function (show) {
    _splitVisible = !!show;
    var sec = document.getElementById('paneSecondary');
    var div = document.getElementById('paneDivider');
    var btn = document.getElementById('btnToggleSplit');
    if (sec) sec.hidden = !_splitVisible;
    if (div) div.hidden = !_splitVisible;
    if (btn) btn.classList.toggle('active', _splitVisible);
    document.body.classList.toggle('split-open', _splitVisible);
    if (!_splitVisible && _activePane === 'secondary') {
      Tbs.setActivePane('primary');
    }
    applySplitRatio();
    renderGroupTabs('primary');
    renderGroupTabs('secondary');
  };

  Tbs.closeGroup = function (paneName) {
    if (paneName === 'secondary') {
      _groups.secondary.tabs = [];
      _groups.secondary.activeId = null;
      renderGroupTabs('secondary');
      Tbs.setSplitVisible(false);
      Tbs.setActivePane('primary');
      persistWorkspace();
      return;
    }
    if (paneName === 'primary' && _splitVisible && _groups.secondary.tabs.length) {
      _groups.primary.tabs = _groups.secondary.tabs.slice();
      _groups.primary.activeId = _groups.secondary.activeId;
      _groups.secondary.tabs = [];
      _groups.secondary.activeId = null;
      Tbs.setSplitVisible(false);
      activateTab('primary', _groups.primary.activeId);
    }
  };

  Tbs.navigate = function (pid, anchor, opts) {
    opts = opts || {};
    var page = R.getPageInfo(pid);
    if (!page) return;
    var anc = anchor || '';

    var targetPane = opts.split ? 'secondary' : (opts.pane || _activePane);
    if (targetPane === 'secondary' && !_splitVisible) {
      Tbs.setSplitVisible(true);
    }
    if (!opts.skipHistory) pushHistory(pid, anc);

    var g = _groups[targetPane];
    var existing = findTabByPid(g, pid);
    if (existing) {
      existing.anchor = anc;
      existing.terms = opts.terms || null;
      if (opts.pin || opts.newTab) existing.preview = false;
      activateTab(targetPane, existing.id);
      return;
    }

    if (!g.tabs.length) {
      var firstId = 't' + (_nextTabSeq++);
      g.tabs.push({
        id: firstId,
        pid: pid,
        anchor: anc,
        title: page.title,
        terms: opts.terms || null,
        preview: !!opts.preview && !opts.pin && !opts.newTab
      });
      activateTab(targetPane, firstId);
      return;
    }

    if (opts.preview && !opts.newTab && !opts.pin) {
      var prevTab = null;
      for (var i = 0; i < g.tabs.length; i++) {
        if (g.tabs[i].preview) { prevTab = g.tabs[i]; break; }
      }
      if (prevTab) {
        prevTab.pid = pid;
        prevTab.anchor = anc;
        prevTab.title = page.title;
        prevTab.terms = opts.terms || null;
        activateTab(targetPane, prevTab.id);
        return;
      }
      var pvId = 't' + (_nextTabSeq++);
      g.tabs.push({
        id: pvId,
        pid: pid,
        anchor: anc,
        title: page.title,
        terms: opts.terms || null,
        preview: true
      });
      if (g.tabs.length > 12) g.tabs.shift();
      activateTab(targetPane, pvId);
      return;
    }

    if (opts.newTab || opts.pin) {
      var newId = 't' + (_nextTabSeq++);
      g.tabs.push({
        id: newId,
        pid: pid,
        anchor: anc,
        title: page.title,
        terms: opts.terms || null,
        preview: false
      });
      if (g.tabs.length > 12) g.tabs.shift();
      activateTab(targetPane, newId);
      return;
    }

    var cur = getTab(targetPane);
    if (cur) {
      cur.pid = pid;
      cur.anchor = anc;
      cur.title = page.title;
      cur.terms = opts.terms || null;
      activateTab(targetPane, cur.id);
    }
  };

  Tbs.goBack = function () {
    if (_histIdx <= 0) return;
    _histIdx--;
    updateHistoryButtons();
    var it = _history[_histIdx];
    Tbs.navigate(it.pid, it.anchor, { skipHistory: true });
  };

  Tbs.goForward = function () {
    if (_histIdx >= _history.length - 1) return;
    _histIdx++;
    updateHistoryButtons();
    var it = _history[_histIdx];
    Tbs.navigate(it.pid, it.anchor, { skipHistory: true });
  };

  Tbs.restoreWorkspace = function () {
    var ws = R.state && R.state.getWorkspace ? R.state.getWorkspace() : null;
    if (!ws || !ws.primary || !ws.primary.tabs || !ws.primary.tabs.length) return false;

    function hydrateGroup(saved) {
      var tabs = [];
      for (var i = 0; i < (saved.tabs || []).length; i++) {
        var st = saved.tabs[i];
        var pg = R.getPageInfo(st.pid);
        if (!pg) continue;
        tabs.push({
          id: 't' + (_nextTabSeq++),
          pid: st.pid,
          anchor: st.anchor || '',
          title: pg.title,
          terms: null,
          preview: !!st.preview
        });
      }
      if (!tabs.length) return { tabs: [], activeId: null };
      var aIdx = Math.max(0, Math.min(tabs.length - 1, Number(saved.activeIdx) || 0));
      return { tabs: tabs, activeId: tabs[aIdx].id };
    }

    var pri = hydrateGroup(ws.primary);
    if (!pri.tabs.length) return false;
    var sec = hydrateGroup(ws.secondary || {});
    _groups.primary = pri;
    _groups.secondary = sec;
    _splitRatio = Number(ws.splitRatio) || 50;
    var wantSplit = !!ws.splitVisible && sec.tabs.length > 0;
    Tbs.setSplitVisible(wantSplit);

    if (wantSplit) {
      var secTab = getTab('secondary', sec.activeId);
      renderGroupTabs('secondary');
      R.renderer.renderPage('secondary', secTab.pid, secTab.anchor);
    }
    var activePn = (wantSplit && ws.activePane === 'secondary') ? 'secondary' : 'primary';
    activateTab(activePn, _groups[activePn].activeId, { skipPersist: true });
    if (activePn === 'secondary') {
      var pTab = getTab('primary', pri.activeId);
      renderGroupTabs('primary');
      R.renderer.renderPage('primary', pTab.pid, pTab.anchor);
    }
    var actTab = getTab(activePn);
    if (actTab) pushHistory(actTab.pid, actTab.anchor);
    return true;
  };

  /* ---------- Drag & Drop Split Workspace ---------- */
  Tbs.beginDrag = function (e, payload, el) {
    _dragPayload = payload;
    _dragEl = el || null;
    if (_dragEl) _dragEl.classList.add('dragging');
    if (e && e.dataTransfer) {
      e.dataTransfer.effectAllowed = 'move';
      try { e.dataTransfer.setData('text/plain', payload.title || String(payload.pid)); } catch (err) {}
    }
    if (payload.kind === 'search' && R.searchUi) {
      setTimeout(R.searchUi.close, 0);
    }
  };

  function clearDragState() {
    if (_dragEl) _dragEl.classList.remove('dragging');
    _dragEl = null;
    _dragPayload = null;
    var ov = document.getElementById('dropOverlay');
    if (ov) ov.hidden = true;
    document.querySelectorAll('.drop-zone.drag-active').forEach(function (z) { z.classList.remove('drag-active'); });
    document.querySelectorAll('.tabbar.drag-target').forEach(function (b) { b.classList.remove('drag-target'); });
    document.querySelectorAll('.tab-item.drag-over').forEach(function (t) { t.classList.remove('drag-over'); });
  }

  function handleDropOnPane(payload, targetPane, insertBeforeTabId) {
    if (!payload) return;
    if (targetPane === 'secondary') Tbs.setSplitVisible(true);
    var dst = _groups[targetPane];

    if (payload.kind === 'tab') {
      var srcPane = payload.pane;
      var src = _groups[srcPane];
      if (srcPane === targetPane) {
        if (!insertBeforeTabId || insertBeforeTabId === payload.tabId) return;
        var fromIdx = findTabIndex(src, payload.tabId);
        var toIdx = findTabIndex(src, insertBeforeTabId);
        if (fromIdx < 0 || toIdx < 0) return;
        var moved = src.tabs.splice(fromIdx, 1)[0];
        toIdx = findTabIndex(src, insertBeforeTabId);
        src.tabs.splice(toIdx, 0, moved);
        renderGroupTabs(targetPane);
        persistWorkspace();
        return;
      }

      var srcTab = getTab(srcPane, payload.tabId);
      if (!srcTab) return;
      var dup = findTabByPid(dst, srcTab.pid);
      var newTabObj = dup || {
        id: 't' + (_nextTabSeq++),
        pid: srcTab.pid,
        anchor: srcTab.anchor,
        title: srcTab.title,
        terms: srcTab.terms || null,
        preview: false
      };
      newTabObj.preview = false;

      if (!dup) {
        var insIdx = insertBeforeTabId ? findTabIndex(dst, insertBeforeTabId) : -1;
        if (insIdx >= 0) dst.tabs.splice(insIdx, 0, newTabObj);
        else dst.tabs.push(newTabObj);
      }

      if (src.tabs.length > 1) {
        var rmIdx = findTabIndex(src, srcTab.id);
        src.tabs.splice(rmIdx, 1);
        if (src.activeId === srcTab.id) {
          var nextSrc = src.tabs[Math.min(rmIdx, src.tabs.length - 1)];
          src.activeId = nextSrc.id;
          renderGroupTabs(srcPane);
          R.renderer.renderPage(srcPane, nextSrc.pid, nextSrc.anchor, { highlightTerms: nextSrc.terms });
        } else {
          renderGroupTabs(srcPane);
        }
      } else if (srcPane === 'secondary') {
        Tbs.closeGroup('secondary');
      }

      activateTab(targetPane, newTabObj.id);
      return;
    }

    Tbs.navigate(payload.pid, payload.anchor || '', {
      pane: targetPane,
      newTab: true,
      pin: true,
      terms: payload.terms || null
    });
  }

  function handleDropOnTabBar(payload, targetPane, insertBeforeTabId) {
    handleDropOnPane(payload, targetPane, insertBeforeTabId);
    clearDragState();
  }

  Tbs.splitMoveOrOpen = function (payload, targetPane) {
    handleDropOnPane(payload, targetPane, null);
  };

  Tbs.getStateSnapshot = function () {
    return {
      activePane: _activePane,
      splitVisible: _splitVisible,
      primaryTabs: _groups.primary.tabs.map(function (t) { return { id: t.id, pid: t.pid, title: t.title, preview: !!t.preview }; }),
      secondaryTabs: _groups.secondary.tabs.map(function (t) { return { id: t.id, pid: t.pid, title: t.title, preview: !!t.preview }; }),
      primaryActive: _groups.primary.activeId,
      secondaryActive: _groups.secondary.activeId
    };
  };

  Tbs.init = function () {
    document.getElementById('panePrimary').addEventListener('mousedown', function () {
      if (_activePane !== 'primary') Tbs.setActivePane('primary');
    });
    document.getElementById('paneSecondary').addEventListener('mousedown', function () {
      if (_activePane !== 'secondary') Tbs.setActivePane('secondary');
    });

    ['primary', 'secondary'].forEach(function (pn) {
      var bar = document.getElementById(pn === 'secondary' ? 'secondaryTabs' : 'primaryTabs');
      if (!bar) return;
      bar.addEventListener('dragover', function (e) {
        if (!_dragPayload) return;
        e.preventDefault();
        bar.classList.add('drag-target');
      });
      bar.addEventListener('dragleave', function () {
        bar.classList.remove('drag-target');
      });
      bar.addEventListener('drop', function (e) {
        if (!_dragPayload) return;
        e.preventDefault();
        e.stopPropagation();
        bar.classList.remove('drag-target');
        handleDropOnTabBar(_dragPayload, pn, null);
      });
    });

    var panesEl = document.getElementById('panesContainer');
    var dropOverlay = document.getElementById('dropOverlay');
    var leftZone = dropOverlay.querySelector('.drop-left');
    var rightZone = dropOverlay.querySelector('.drop-right');

    panesEl.addEventListener('dragover', function (e) {
      if (!_dragPayload) return;
      if (e.target && e.target.closest('.tabbar')) {
        dropOverlay.hidden = true;
        return;
      }
      e.preventDefault();
      dropOverlay.hidden = false;
      var rect = panesEl.getBoundingClientRect();
      var onRight = e.clientX >= rect.left + rect.width * 0.52;
      leftZone.classList.toggle('drag-active', !onRight);
      rightZone.classList.toggle('drag-active', onRight);
    });

    dropOverlay.addEventListener('dragover', function (e) {
      if (!_dragPayload) return;
      e.preventDefault();
      var rect = panesEl.getBoundingClientRect();
      var onRight = e.clientX >= rect.left + rect.width * 0.52;
      leftZone.classList.toggle('drag-active', !onRight);
      rightZone.classList.toggle('drag-active', onRight);
    });

    dropOverlay.addEventListener('drop', function (e) {
      if (!_dragPayload) return;
      e.preventDefault();
      e.stopPropagation();
      var rect = panesEl.getBoundingClientRect();
      var onRight = e.clientX >= rect.left + rect.width * 0.52;
      var p = _dragPayload;
      clearDragState();
      handleDropOnPane(p, onRight ? 'secondary' : 'primary', null);
    });

    document.addEventListener('dragend', clearDragState);

    var paneDiv = document.getElementById('paneDivider');
    var splitDrag = null;
    if (paneDiv) {
      paneDiv.addEventListener('pointerdown', function (e) {
        var rect = panesEl.getBoundingClientRect();
        splitDrag = { left: rect.left, width: rect.width };
        paneDiv.classList.add('dragging');
        document.body.classList.add('resizing');
        try { paneDiv.setPointerCapture(e.pointerId); } catch (err) {}
      });
      paneDiv.addEventListener('pointermove', function (e) {
        if (!splitDrag || !splitDrag.width) return;
        _splitRatio = ((e.clientX - splitDrag.left) / splitDrag.width) * 100;
        applySplitRatio();
      });
      var endSplitDrag = function () {
        if (!splitDrag) return;
        splitDrag = null;
        paneDiv.classList.remove('dragging');
        document.body.classList.remove('resizing');
        persistWorkspace();
      };
      paneDiv.addEventListener('pointerup', endSplitDrag);
      paneDiv.addEventListener('pointercancel', endSplitDrag);
      paneDiv.addEventListener('dblclick', function () {
        _splitRatio = 50;
        applySplitRatio();
        persistWorkspace();
      });
    }
  };

  // Compatibility aliases on R.ui
  R.ui.navigate = Tbs.navigate;
  R.ui.getActivePane = Tbs.getActivePane;
  R.ui.setActivePane = Tbs.setActivePane;
  R.ui.setSplitVisible = Tbs.setSplitVisible;
  R.ui.closeGroup = Tbs.closeGroup;
  R.ui.beginDrag = Tbs.beginDrag;
  R.ui.splitMoveOrOpen = Tbs.splitMoveOrOpen;
  R.ui.getStateSnapshot = Tbs.getStateSnapshot;
})(window);
