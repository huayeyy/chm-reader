(function (global) {
  'use strict';

  var R = global.CHMReader;
  var UI = R.ui = {};

  var _activeScope = 'all';
  var _searchResults = [];
  var _selectedIdx = 0;
  var _searchTimer = null;
  var _includeMutedTemp = false;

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

  function otherPane(p) {
    return p === 'primary' ? 'secondary' : 'primary';
  }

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

  UI.getActivePane = function () {
    return _activePane;
  };

  UI.setActivePane = function (paneName) {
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
  };

  UI.setSplitVisible = function (show) {
    _splitVisible = !!show;
    var sec = document.getElementById('paneSecondary');
    var div = document.getElementById('paneDivider');
    var btn = document.getElementById('btnToggleSplit');
    if (sec) sec.hidden = !_splitVisible;
    if (div) div.hidden = !_splitVisible;
    if (btn) btn.classList.toggle('active', _splitVisible);
    if (!_splitVisible && _activePane === 'secondary') {
      UI.setActivePane('primary');
    }
    applySplitRatio();
  };

  UI.closeGroup = function (paneName) {
    if (paneName === 'secondary') {
      _groups.secondary.tabs = [];
      _groups.secondary.activeId = null;
      renderGroupTabs('secondary');
      UI.setSplitVisible(false);
      UI.setActivePane('primary');
      return;
    }
    if (paneName === 'primary' && _splitVisible && _groups.secondary.tabs.length) {
      _groups.primary.tabs = _groups.secondary.tabs.slice();
      _groups.primary.activeId = _groups.secondary.activeId;
      _groups.secondary.tabs = [];
      _groups.secondary.activeId = null;
      UI.setSplitVisible(false);
      activateTab('primary', _groups.primary.activeId);
    }
  };

  function renderGroupTabs(paneName) {
    var bar = document.getElementById(paneName === 'secondary' ? 'secondaryTabs' : 'primaryTabs');
    var g = _groups[paneName];
    if (!bar || !g) return;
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
          }
        });
        item.addEventListener('auxclick', function (e) {
          if (e.button === 1) {
            e.preventDefault();
            closeTab(paneName, tb.id);
          }
        });

        item.addEventListener('dragstart', function (e) {
          UI.beginDrag(e, {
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
        UI.closeGroup(paneName);
      }
      return;
    }

    g.tabs.splice(idx, 1);
    if (g.activeId === tid) {
      var next = g.tabs[Math.min(idx, g.tabs.length - 1)];
      activateTab(paneName, next.id);
    } else {
      renderGroupTabs(paneName);
    }
  }

  function activateTab(paneName, tid) {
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
  }

  UI.navigate = function (pid, anchor, opts) {
    opts = opts || {};
    var page = R.getPageInfo(pid);
    if (!page) return;
    var anc = anchor || '';

    var targetPane = opts.split ? 'secondary' : (opts.pane || _activePane);
    if (targetPane === 'secondary') {
      UI.setSplitVisible(true);
    }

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

    // Default in-place update for active tab (e.g. clicking an internal link in page)
    var cur = getTab(targetPane);
    if (cur) {
      cur.pid = pid;
      cur.anchor = anc;
      cur.title = page.title;
      cur.terms = opts.terms || null;
      activateTab(targetPane, cur.id);
    }
  };

  /* ---------- Drag & Drop Split Workspace ---------- */
  UI.beginDrag = function (e, payload, el) {
    _dragPayload = payload;
    _dragEl = el || null;
    if (_dragEl) _dragEl.classList.add('dragging');
    if (e && e.dataTransfer) {
      e.dataTransfer.effectAllowed = 'move';
      try { e.dataTransfer.setData('text/plain', payload.title || String(payload.pid)); } catch (err) {}
    }
    if (payload.kind === 'search') {
      setTimeout(hideSearchPopover, 0);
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
    if (targetPane === 'secondary') UI.setSplitVisible(true);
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
        return;
      }

      // Cross-pane tab drag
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

      // Remove from source if source still has another tab; if sole tab, keep source open so comparison works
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
        UI.closeGroup('secondary');
      }

      activateTab(targetPane, newTabObj.id);
      return;
    }

    // TOC or Search item dropped onto pane
    UI.navigate(payload.pid, payload.anchor || '', {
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

  // Expose helper for programmatic tests / automation
  UI.splitMoveOrOpen = function (payload, targetPane) {
    handleDropOnPane(payload, targetPane, null);
  };
  UI.getStateSnapshot = function () {
    return {
      activePane: _activePane,
      splitVisible: _splitVisible,
      primaryTabs: _groups.primary.tabs.map(function (t) { return { id: t.id, pid: t.pid, title: t.title, preview: !!t.preview }; }),
      secondaryTabs: _groups.secondary.tabs.map(function (t) { return { id: t.id, pid: t.pid, title: t.title, preview: !!t.preview }; }),
      primaryActive: _groups.primary.activeId,
      secondaryActive: _groups.secondary.activeId
    };
  };

  /* ---------- Direct Search Popover ---------- */
  function showSearchPopover() {
    var pop = document.getElementById('searchPopover');
    if (!pop) return;
    _includeMutedTemp = false;
    renderScopeChips();
    pop.hidden = false;
  }

  function hideSearchPopover() {
    var pop = document.getElementById('searchPopover');
    if (pop) pop.hidden = true;
  }

  function renderScopeChips() {
    var host = document.getElementById('scopeChips');
    if (!host || !R.meta) return;
    var curProf = R.state.get('profileId');
    var items = [
      { kind: 'scope', id: 'all', label: '全部范围' },
      { kind: 'scope', id: 'core', label: '仅核心' },
      { kind: 'scope', id: 'rules', label: '核心+扩展' }
    ];
    var profs = R.meta.profiles || [];
    for (var i = 0; i < profs.length; i++) {
      items.push({ kind: 'profile', id: profs[i].id, label: profs[i].label });
    }

    host.innerHTML = '';
    for (var j = 0; j < items.length; j++) {
      var it = items[j];
      var btn = document.createElement('button');
      btn.className = 'chip';
      if (it.kind === 'scope' && _activeScope === it.id) btn.className += ' active';
      if (it.kind === 'profile' && curProf === it.id) btn.className += ' active';
      btn.textContent = it.label;
      (function (cfg) {
        btn.addEventListener('click', function () {
          if (cfg.kind === 'scope') {
            _activeScope = cfg.id;
          } else {
            R.state.applyProfile(cfg.id);
            updateProfilePill();
          }
          renderScopeChips();
          triggerSearch(true);
        });
      })(it);
      host.appendChild(btn);
    }
  }

  function renderSearchHits(res, query) {
    var box = document.getElementById('searchResults');
    var status = document.getElementById('searchStatus');
    var mutedEl = document.getElementById('mutedBanner');
    if (!box || !status) return;

    _searchResults = res.hits || [];
    _selectedIdx = 0;

    if (!query.trim()) {
      status.textContent = '输入关键词即时检索';
      box.innerHTML = '<div class="muted" style="padding:18px;text-align:center;">输入法术、专长、状态或关键词（空格表 AND，如 <code>免疫 心灵</code>）</div>';
      if (mutedEl) mutedEl.hidden = true;
      return;
    }

    status.textContent = '命中 ' + res.totalRaw + ' 项 · ' + res.ms + ' ms';

    if (mutedEl) {
      if (res.mutedCount > 0 && !_includeMutedTemp) {
        mutedEl.hidden = false;
        mutedEl.innerHTML =
          '<span>已按当前优先级屏蔽 ' + res.mutedCount + ' 条低优先级来源结果</span>' +
          '<button class="text-btn" id="btnShowMutedTmp">临时显示全部</button>';
        var b = document.getElementById('btnShowMutedTmp');
        if (b) {
          b.addEventListener('click', function () {
            _includeMutedTemp = true;
            triggerSearch(true);
          });
        }
      } else {
        mutedEl.hidden = true;
      }
    }

    if (!_searchResults.length) {
      box.innerHTML = '<div class="muted" style="padding:24px;text-align:center;">未找到匹配条目</div>';
      return;
    }

    var terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    var html = '';
    for (var i = 0; i < _searchResults.length; i++) {
      var h = _searchResults[i];
      var snip = R.search.extractSnippetFromCachedPage(h, query);
      html +=
        '<div class="hit-card' + (i === 0 ? ' selected' : '') + '" data-idx="' + i + '" draggable="true">' +
          '<div class="hit-top">' +
            '<span class="hit-title">' + R.highlightText(h.title, terms) + '</span>' +
            '<span class="hit-badges">' +
              '<span class="src-badge" data-tier="' + R.escHtml(h.sourceTier) + '">' + R.escHtml(h.sourceName) + '</span>' +
              '<span class="match-badge">' + R.escHtml(h.matchType) + '</span>' +
            '</span>' +
          '</div>' +
          '<div class="hit-sub">' +
            '<span>' + R.escHtml(h.group + (h.title !== h.pageTitle ? ' · ' + h.pageTitle : '')) + '</span>' +
            '<span class="hit-actions">' +
              '<button class="mini-btn act-tab" title="新标签打开">新标签</button>' +
              '<button class="mini-btn act-split" title="分屏打开">分屏</button>' +
            '</span>' +
          '</div>' +
          (snip ? '<div class="hit-snip">' + snip + '</div>' : '') +
        '</div>';
    }
    box.innerHTML = html;
    hydrateTopSnippets(query);
  }

  function hydrateTopSnippets(query) {
    var box = document.getElementById('searchResults');
    if (!box) return;
    var limit = Math.min(8, _searchResults.length);
    for (var i = 0; i < limit; i++) {
      (function (idx, hit) {
        var card = box.querySelector('.hit-card[data-idx="' + idx + '"]');
        if (!card || card.querySelector('.hit-snip')) return;
        R.loader.loadPage(hit.pid).then(function () {
          var snip = R.search.extractSnippetFromCachedPage(hit, query);
          if (snip && card.isConnected && !card.querySelector('.hit-snip')) {
            var div = document.createElement('div');
            div.className = 'hit-snip';
            div.innerHTML = snip;
            card.appendChild(div);
          }
        }).catch(function () {});
      })(i, _searchResults[i]);
    }
  }

  function triggerSearch(immediate) {
    var input = document.getElementById('searchInput');
    var clearBtn = document.getElementById('btnClearSearch');
    if (!input) return;
    var q = input.value.trim();
    if (clearBtn) clearBtn.hidden = !input.value;
    clearTimeout(_searchTimer);

    if (!q) {
      _includeMutedTemp = false;
      renderSearchHits({ hits: [], totalRaw: 0, mutedCount: 0, ms: 0 }, '');
      return;
    }

    var opts = { scope: _activeScope, includeMuted: _includeMutedTemp };
    var exec = function () {
      var settled = false;
      // Show Stage 1 immediately only if index shard loading takes > 110ms
      var fallbackTimer = setTimeout(function () {
        if (!settled && input.value.trim() === q) {
          renderSearchHits(R.search.quickStage1(q, opts), q);
        }
      }, 110);

      R.search.fullSearch(q, opts).then(function (res) {
        settled = true;
        clearTimeout(fallbackTimer);
        if (input.value.trim() === q) {
          renderSearchHits(res, q);
        }
      });
    };

    if (immediate) exec();
    else _searchTimer = setTimeout(exec, 75);
  }

  function openSearchHit(idx, mode) {
    var h = _searchResults[idx];
    if (!h) return;
    var q = (document.getElementById('searchInput') || {}).value || '';
    var terms = q.trim().split(/\s+/).filter(Boolean);
    hideSearchPopover();
    UI.navigate(h.pid, h.anchor, {
      preview: !(mode && (mode.newTab || mode.split)),
      newTab: !!(mode && mode.newTab),
      split: !!(mode && mode.split),
      terms: terms
    });
  }

  UI.openSearch = function () {
    closeModals();
    var input = document.getElementById('searchInput');
    if (!input) return;
    showSearchPopover();
    input.focus();
    input.select();
    triggerSearch(true);
  };

  /* ---------- Priority Modal ---------- */
  function updateProfilePill() {
    var pill = document.getElementById('activeProfilePill');
    if (!pill || !R.meta) return;
    var pid = R.state.get('profileId');
    var label = '自定义';
    var profs = R.meta.profiles || [];
    for (var i = 0; i < profs.length; i++) {
      if (profs[i].id === pid) { label = profs[i].label; break; }
    }
    pill.textContent = label;
  }

  function refreshSearchIfOpen() {
    var pop = document.getElementById('searchPopover');
    var inp = document.getElementById('searchInput');
    if (pop && !pop.hidden && inp && inp.value.trim()) {
      renderScopeChips();
      triggerSearch(true);
    }
  }

  function renderPriorityModal() {
    var profHost = document.getElementById('profilePills');
    var srcHost = document.getElementById('sourcePriorityList');
    if (!profHost || !srcHost || !R.meta) return;

    var curProf = R.state.get('profileId');
    profHost.innerHTML = '';
    var profs = R.meta.profiles || [];
    for (var i = 0; i < profs.length; i++) {
      var p = profs[i];
      var btn = document.createElement('button');
      btn.className = 'profile-pill' + (p.id === curProf ? ' active' : '');
      btn.innerHTML = '<div class="pp-name">' + R.escHtml(p.label) + '</div>' +
        '<div class="pp-desc">' + R.escHtml(p.desc || '') + '</div>';
      (function (pid) {
        btn.addEventListener('click', function () {
          R.state.applyProfile(pid);
          updateProfilePill();
          renderPriorityModal();
          refreshSearchIfOpen();
        });
      })(p.id);
      profHost.appendChild(btn);
    }

    srcHost.innerHTML = '';
    var groups = [];
    var groupMap = {};
    var srcs = R.meta.sources || [];
    for (var j = 0; j < srcs.length; j++) {
      var s = srcs[j];
      var g = s.group || '其他';
      if (!groupMap[g]) {
        groupMap[g] = [];
        groups.push(g);
      }
      groupMap[g].push(s);
    }

    for (var gIdx = 0; gIdx < groups.length; gIdx++) {
      var gName = groups[gIdx];
      var gt = document.createElement('div');
      gt.className = 'src-group-title';
      gt.textContent = gName;
      srcHost.appendChild(gt);

      var list = groupMap[gName];
      for (var k = 0; k < list.length; k++) {
        (function (src) {
          var w = R.state.getSourceWeight(src.id);
          var row = document.createElement('div');
          row.className = 'src-row';
          row.innerHTML =
            '<div class="src-info">' +
              '<div class="src-name">' + R.escHtml(src.name) + '</div>' +
              '<div class="src-meta">' + R.escHtml(R.TIER_LABELS[src.tier] || src.tier) + ' · ' + src.pages + ' 页</div>' +
            '</div>' +
            '<div class="src-ctrl">' +
              '<button class="w-btn" data-w="2.0">高</button>' +
              '<button class="w-btn" data-w="1.4">中</button>' +
              '<button class="w-btn" data-w="1.0">标</button>' +
              '<button class="w-btn" data-w="0.5">低</button>' +
              '<button class="w-btn" data-w="0">屏蔽</button>' +
              '<input class="w-slider" type="range" min="0" max="2.5" step="0.1" value="' + w + '">' +
              '<span class="w-val">' + w.toFixed(1) + '</span>' +
            '</div>';

          var slider = row.querySelector('.w-slider');
          var valEl = row.querySelector('.w-val');
          var btns = row.querySelectorAll('.w-btn');

          function syncRowUI(val) {
            slider.value = String(val);
            valEl.textContent = val <= 0 ? '屏蔽' : val.toFixed(1);
            for (var b = 0; b < btns.length; b++) {
              var bw = Number(btns[b].getAttribute('data-w'));
              btns[b].classList.toggle('active', Math.abs(bw - val) < 0.06);
            }
          }
          syncRowUI(w);

          for (var b2 = 0; b2 < btns.length; b2++) {
            btns[b2].addEventListener('click', function () {
              var nw = Number(this.getAttribute('data-w'));
              R.state.setSourceWeight(src.id, nw);
              updateProfilePill();
              syncRowUI(nw);
              clearCustomProfileHighlight();
              refreshSearchIfOpen();
            });
          }
          slider.addEventListener('input', function () {
            var nw = Number(this.value);
            R.state.setSourceWeight(src.id, nw);
            updateProfilePill();
            syncRowUI(nw);
            clearCustomProfileHighlight();
            refreshSearchIfOpen();
          });

          srcHost.appendChild(row);
        })(list[k]);
      }
    }
  }

  function clearCustomProfileHighlight() {
    if (R.state.get('profileId') === 'custom') {
      var pills = document.querySelectorAll('#profilePills .profile-pill');
      for (var j = 0; j < pills.length; j++) pills[j].classList.remove('active');
    }
  }

  /* ---------- Bookmarks & Settings ---------- */
  function renderBookmarks() {
    var host = document.getElementById('bookmarksList');
    if (!host) return;
    var list = R.state.get('bookmarks') || [];
    if (!list.length) {
      host.innerHTML = '<div class="muted" style="padding:24px;text-align:center;">还没有收藏内容。打开任意页面后点击右上角 ☆ 即可收藏。</div>';
      return;
    }
    host.innerHTML = '';
    for (var i = 0; i < list.length; i++) {
      (function (idx, bm) {
        var row = document.createElement('div');
        row.className = 'bm-item';
        row.innerHTML =
          '<div>' +
            '<div style="font-weight:600">' + R.escHtml(bm.title) + '</div>' +
            '<div class="muted">' + R.escHtml(bm.sourceName) + '</div>' +
          '</div>' +
          '<button class="mini-btn" title="删除">✕</button>';
        row.addEventListener('click', function (e) {
          if (e.target.tagName === 'BUTTON') {
            R.state.removeBookmark(idx);
            renderBookmarks();
            return;
          }
          closeModals();
          UI.navigate(bm.pid, bm.anchor, { newTab: true, pin: true });
        });
        host.appendChild(row);
      })(i, list[i]);
    }
  }

  function syncSettingsUI() {
    var th = R.state.get('theme');
    var lh = String(R.state.get('lineHeight'));
    var rw = String(R.state.get('readingWidth'));
    document.getElementById('fontSizeVal').textContent = R.state.get('fontSize') + 'px';
    document.getElementById('lineHeightVal').textContent = lh;

    document.querySelectorAll('#themeGroup button').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-theme-val') === th);
    });
    document.querySelectorAll('#lhGroup button').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-lh') === lh);
    });
    document.querySelectorAll('#widthGroup button').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-w') === rw);
    });

    var offlineRow = document.getElementById('offlineRow');
    if (offlineRow) {
      offlineRow.hidden = !R.loader.canUseSW();
    }
  }

  function closeModals() {
    ['priorityModal', 'bookmarksModal', 'settingsModal'].forEach(function (id) {
      var el = document.getElementById(id);
      if (el) el.hidden = true;
    });
  }

  UI.closeMobileNav = function () { document.body.classList.remove('mobile-nav-open'); };
  UI.closeMobileOutline = function () { document.body.classList.remove('mobile-outline-open'); };

  UI.init = function () {
    updateProfilePill();

    // Top bar controls
    document.getElementById('btnHome').addEventListener('click', function () {
      UI.navigate(R.meta.home || 0, '');
    });
    document.getElementById('activeProfilePill').addEventListener('click', function (e) {
      e.stopPropagation();
      hideSearchPopover();
      closeModals();
      renderPriorityModal();
      document.getElementById('priorityModal').hidden = false;
    });
    document.getElementById('btnOpenPriority').addEventListener('click', function () {
      hideSearchPopover();
      closeModals();
      renderPriorityModal();
      document.getElementById('priorityModal').hidden = false;
    });
    document.getElementById('btnBookmarks').addEventListener('click', function () {
      hideSearchPopover();
      closeModals();
      renderBookmarks();
      document.getElementById('bookmarksModal').hidden = false;
    });
    document.getElementById('btnSettings').addEventListener('click', function () {
      hideSearchPopover();
      closeModals();
      syncSettingsUI();
      document.getElementById('settingsModal').hidden = false;
    });
    document.getElementById('btnToggleSplit').addEventListener('click', function () {
      if (_splitVisible) {
        UI.closeGroup('secondary');
      } else {
        UI.setSplitVisible(true);
        if (!_groups.secondary.tabs.length) {
          var pTab = getTab('primary');
          if (pTab) {
            UI.navigate(pTab.pid, pTab.anchor, { split: true, pin: true });
          }
        }
      }
    });
    document.getElementById('btnToggleNav').addEventListener('click', function () {
      if (global.innerWidth <= 860) {
        document.body.classList.toggle('mobile-nav-open');
      } else {
        var closed = !R.state.get('navClosed');
        R.state.set('navClosed', closed);
        R.state.applyAppearance();
      }
    });
    document.getElementById('navBackdrop').addEventListener('click', UI.closeMobileNav);
    document.getElementById('btnToggleOutline').addEventListener('click', function () {
      if (global.innerWidth <= 860) {
        document.body.classList.toggle('mobile-outline-open');
      } else {
        var closed = !document.body.classList.contains('outline-closed');
        R.state.set('outlineClosed', closed);
        R.state.applyAppearance();
      }
    });
    document.getElementById('btnCloseOutline').addEventListener('click', function () {
      if (global.innerWidth <= 860) {
        UI.closeMobileOutline();
      } else {
        R.state.set('outlineClosed', true);
        R.state.applyAppearance();
      }
    });

    // Pane click activates editor group
    document.getElementById('panePrimary').addEventListener('mousedown', function () {
      if (_activePane !== 'primary') UI.setActivePane('primary');
    });
    document.getElementById('paneSecondary').addEventListener('mousedown', function () {
      if (_activePane !== 'secondary') UI.setActivePane('secondary');
    });

    // Tabbar empty-area drag-and-drop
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

    // Panes drop overlay for dragging TOC / Tab / Search hit directly to split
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
      var onRight = e.clientX >= rect.left + rect.width * 0.55;
      leftZone.classList.toggle('drag-active', !onRight);
      rightZone.classList.toggle('drag-active', onRight);
    });

    dropOverlay.addEventListener('dragover', function (e) {
      if (!_dragPayload) return;
      e.preventDefault();
      var rect = panesEl.getBoundingClientRect();
      var onRight = e.clientX >= rect.left + rect.width * 0.55;
      leftZone.classList.toggle('drag-active', !onRight);
      rightZone.classList.toggle('drag-active', onRight);
    });

    dropOverlay.addEventListener('drop', function (e) {
      if (!_dragPayload) return;
      e.preventDefault();
      e.stopPropagation();
      var rect = panesEl.getBoundingClientRect();
      var onRight = e.clientX >= rect.left + rect.width * 0.55;
      var p = _dragPayload;
      clearDragState();
      handleDropOnPane(p, onRight ? 'secondary' : 'primary', null);
    });

    document.addEventListener('dragend', clearDragState);

    // Split pane divider resize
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
      };
      paneDiv.addEventListener('pointerup', endSplitDrag);
      paneDiv.addEventListener('pointercancel', endSplitDrag);
      paneDiv.addEventListener('dblclick', function () {
        _splitRatio = 50;
        applySplitRatio();
      });
    }

    // TOC filter & expand
    var tocInput = document.getElementById('tocFilterInput');
    tocInput.addEventListener('input', function () { R.toc.filter(tocInput.value); });
    document.getElementById('btnTocExpand').addEventListener('click', R.toc.toggleExpandTop);

    // Direct topbar search input & popover
    var sInput = document.getElementById('searchInput');
    sInput.addEventListener('focus', function () {
      closeModals();
      showSearchPopover();
      triggerSearch(true);
    });
    sInput.addEventListener('input', function () {
      var pop = document.getElementById('searchPopover');
      if (pop && pop.hidden) showSearchPopover();
      triggerSearch(false);
    });
    sInput.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (_searchResults.length) {
          _selectedIdx = (_selectedIdx + 1) % _searchResults.length;
          updateSelectedHit();
        }
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (_searchResults.length) {
          _selectedIdx = (_selectedIdx - 1 + _searchResults.length) % _searchResults.length;
          updateSelectedHit();
        }
      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (_searchResults.length) {
          openSearchHit(_selectedIdx, { newTab: e.ctrlKey || e.metaKey, split: e.shiftKey });
        } else {
          triggerSearch(true);
        }
      } else if (e.key === 'Escape') {
        e.preventDefault();
        hideSearchPopover();
        sInput.blur();
      }
    });

    var srEl = document.getElementById('searchResults');
    srEl.addEventListener('click', function (e) {
      var card = e.target.closest('.hit-card');
      if (!card) return;
      var idx = Number(card.getAttribute('data-idx'));
      if (e.target.closest('.act-tab')) openSearchHit(idx, { newTab: true });
      else if (e.target.closest('.act-split')) openSearchHit(idx, { split: true });
      else openSearchHit(idx, { newTab: e.ctrlKey || e.metaKey, split: e.shiftKey });
    });
    srEl.addEventListener('dragstart', function (e) {
      var card = e.target.closest('.hit-card');
      if (!card) return;
      var h = _searchResults[Number(card.getAttribute('data-idx'))];
      if (!h) return;
      var q = (sInput.value || '').trim();
      UI.beginDrag(e, {
        kind: 'search',
        pid: h.pid,
        anchor: h.anchor || '',
        title: h.title,
        terms: q ? q.split(/\s+/).filter(Boolean) : null
      }, card);
    });

    document.getElementById('btnClearSearch').addEventListener('click', function () {
      sInput.value = '';
      triggerSearch(false);
      sInput.focus();
    });

    // Click outside searchWrap closes popover
    document.addEventListener('mousedown', function (e) {
      var pop = document.getElementById('searchPopover');
      var wrap = document.getElementById('searchWrap');
      if (pop && !pop.hidden && wrap && !wrap.contains(e.target)) {
        hideSearchPopover();
      }
    });

    document.getElementById('btnClosePriority').addEventListener('click', closeModals);
    document.getElementById('btnCloseBookmarks').addEventListener('click', closeModals);
    document.getElementById('btnCloseSettings').addEventListener('click', closeModals);
    document.getElementById('btnResetPriority').addEventListener('click', function () {
      var defId = (R.meta.profiles && R.meta.profiles[0] && R.meta.profiles[0].id) || 'default';
      R.state.applyProfile(defId);
      updateProfilePill();
      renderPriorityModal();
      refreshSearchIfOpen();
      R.showToast('已重置为默认优先级');
    });

    ['priorityModal', 'bookmarksModal', 'settingsModal'].forEach(function (id) {
      document.getElementById(id).addEventListener('click', function (e) {
        if (e.target === this) closeModals();
      });
    });

    // Settings buttons
    document.querySelectorAll('#themeGroup button').forEach(function (b) {
      b.addEventListener('click', function () {
        R.state.set('theme', this.getAttribute('data-theme-val'));
        R.state.applyAppearance();
        syncSettingsUI();
      });
    });
    document.getElementById('btnFontDec').addEventListener('click', function () {
      R.state.set('fontSize', Math.max(13, R.state.get('fontSize') - 1));
      R.state.applyAppearance();
      syncSettingsUI();
    });
    document.getElementById('btnFontInc').addEventListener('click', function () {
      R.state.set('fontSize', Math.min(22, R.state.get('fontSize') + 1));
      R.state.applyAppearance();
      syncSettingsUI();
    });
    document.getElementById('btnFontReset').addEventListener('click', function () {
      R.state.set('fontSize', 16);
      R.state.applyAppearance();
      syncSettingsUI();
    });
    document.querySelectorAll('#lhGroup button').forEach(function (b) {
      b.addEventListener('click', function () {
        R.state.set('lineHeight', Number(this.getAttribute('data-lh')));
        R.state.applyAppearance();
        syncSettingsUI();
      });
    });
    document.querySelectorAll('#widthGroup button').forEach(function (b) {
      b.addEventListener('click', function () {
        R.state.set('readingWidth', Number(this.getAttribute('data-w')));
        R.state.applyAppearance();
        syncSettingsUI();
      });
    });

    var precacheBtn = document.getElementById('btnPrecacheAll');
    if (precacheBtn) {
      precacheBtn.addEventListener('click', function () {
        var st = document.getElementById('offlineStatus');
        precacheBtn.disabled = true;
        R.loader.precacheAll(function (done, total, bad) {
          if (st) st.textContent = '缓存进度 ' + done + '/' + total + (bad ? ' (失败 ' + bad + ')' : '');
        }).then(function (res) {
          precacheBtn.disabled = false;
          if (st) st.textContent = '离线就绪 · 已缓存全部 ' + res.total + ' 个分片';
          R.showToast('整本书已完成离线缓存');
        }).catch(function (err) {
          precacheBtn.disabled = false;
          if (st) st.textContent = err.message;
        });
      });
    }

    // Sidebar drag resize
    var handle = document.getElementById('splitHandle');
    var drag = null;
    if (handle) {
      handle.addEventListener('pointerdown', function (e) {
        var sb = document.getElementById('sidebar');
        drag = { x: e.clientX, w: sb.getBoundingClientRect().width };
        handle.classList.add('dragging');
        document.body.classList.add('resizing');
        try { handle.setPointerCapture(e.pointerId); } catch (err) {}
      });
      handle.addEventListener('pointermove', function (e) {
        if (!drag) return;
        R.state.set('navWidth', drag.w + (e.clientX - drag.x));
        R.state.applyAppearance();
      });
      var endDrag = function () {
        if (!drag) return;
        drag = null;
        handle.classList.remove('dragging');
        document.body.classList.remove('resizing');
      };
      handle.addEventListener('pointerup', endDrag);
      handle.addEventListener('pointercancel', endDrag);
      handle.addEventListener('dblclick', function () {
        R.state.set('navWidth', 320);
        R.state.applyAppearance();
      });
    }

    // Global keyboard shortcuts
    document.addEventListener('keydown', function (e) {
      var tag = (e.target && e.target.tagName) || '';
      var inField = tag === 'INPUT' || tag === 'TEXTAREA';
      if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) {
        e.preventDefault();
        UI.openSearch();
      } else if ((e.ctrlKey || e.metaKey) && (e.key === 'b' || e.key === 'B')) {
        e.preventDefault();
        var closed = !R.state.get('navClosed');
        R.state.set('navClosed', closed);
        R.state.applyAppearance();
      } else if (e.key === '/' && !inField) {
        e.preventDefault();
        UI.openSearch();
      } else if (e.key === '@' && !inField) {
        e.preventDefault();
        if (R.state.get('navClosed')) {
          R.state.set('navClosed', false);
          R.state.applyAppearance();
        }
        tocInput.focus();
      } else if (e.key === 'Escape') {
        hideSearchPopover();
        closeModals();
        UI.closeMobileNav();
      }
    });
  };

  function updateSelectedHit() {
    var box = document.getElementById('searchResults');
    if (!box) return;
    var cards = box.querySelectorAll('.hit-card');
    for (var i = 0; i < cards.length; i++) {
      var on = i === _selectedIdx;
      cards[i].classList.toggle('selected', on);
      if (on && cards[i].scrollIntoView) cards[i].scrollIntoView({ block: 'nearest' });
    }
  }
})(window);
