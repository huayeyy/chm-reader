(function (global) {
  'use strict';

  var R = global.CHMReader;
  var UI = R.ui = {};

  var _activeScope = 'all';
  var _searchResults = [];
  var _selectedIdx = 0;
  var _searchTimer = null;
  var _includeMutedTemp = false;
  var _tabs = [];
  var _activeTabId = null;
  var _nextTabSeq = 1;
  var _splitVisible = false;

  /* ---------- Tabs & Navigation ---------- */
  function renderTabs() {
    var bar = document.getElementById('tabBar');
    if (!bar) return;
    bar.innerHTML = '';
    for (var i = 0; i < _tabs.length; i++) {
      var tb = _tabs[i];
      var item = document.createElement('div');
      item.className = 'tab-item' + (tb.id === _activeTabId ? ' active' : '');
      item.title = tb.title;

      var span = document.createElement('span');
      span.className = 'tab-title';
      span.textContent = tb.title;
      item.appendChild(span);

      if (_tabs.length > 1) {
        var cls = document.createElement('button');
        cls.className = 'tab-close';
        cls.textContent = '×';
        cls.title = '关闭标签';
        (function (tid) {
          cls.addEventListener('click', function (e) {
            e.stopPropagation();
            closeTab(tid);
          });
        })(tb.id);
        item.appendChild(cls);
      }

      (function (tabObj) {
        item.addEventListener('click', function () {
          activateTab(tabObj.id);
        });
      })(tb);
      bar.appendChild(item);
    }
  }

  function closeTab(tid) {
    var idx = -1;
    for (var i = 0; i < _tabs.length; i++) {
      if (_tabs[i].id === tid) { idx = i; break; }
    }
    if (idx < 0 || _tabs.length <= 1) return;
    _tabs.splice(idx, 1);
    if (_activeTabId === tid) {
      var next = _tabs[Math.min(idx, _tabs.length - 1)];
      activateTab(next.id);
    } else {
      renderTabs();
    }
  }

  function activateTab(tid) {
    var tb = null;
    for (var i = 0; i < _tabs.length; i++) {
      if (_tabs[i].id === tid) { tb = _tabs[i]; break; }
    }
    if (!tb) return;
    _activeTabId = tid;
    renderTabs();
    R.renderer.renderPage('primary', tb.pid, tb.anchor, { highlightTerms: tb.terms });
    R.toc.revealPage(tb.pid);
    updateHash(tb.pid, tb.anchor);
    document.title = tb.title + ' · ' + (R.meta.book || '');
  }

  function updateHash(pid, anchor) {
    var h = '#p=' + pid + (anchor ? '&a=' + encodeURIComponent(anchor) : '');
    if (location.hash !== h) {
      try { history.pushState(null, '', h); } catch (e) { location.hash = h; }
    }
  }

  UI.navigate = function (pid, anchor, opts) {
    opts = opts || {};
    var page = R.getPageInfo(pid);
    if (!page) return;
    var anc = anchor || '';

    if (opts.split) {
      UI.setSplitVisible(true);
      R.renderer.renderPage('secondary', pid, anc, { highlightTerms: opts.terms });
      return;
    }

    if (opts.pane === 'secondary') {
      R.renderer.renderPage('secondary', pid, anc, { highlightTerms: opts.terms });
      return;
    }

    if (opts.newTab || !_tabs.length) {
      var tid = 't' + (_nextTabSeq++);
      _tabs.push({ id: tid, pid: pid, anchor: anc, title: page.title, terms: opts.terms || null });
      if (_tabs.length > 10) _tabs.shift();
      activateTab(tid);
      return;
    }

    // Update current active tab
    for (var i = 0; i < _tabs.length; i++) {
      if (_tabs[i].id === _activeTabId) {
        _tabs[i].pid = pid;
        _tabs[i].anchor = anc;
        _tabs[i].title = page.title;
        _tabs[i].terms = opts.terms || null;
        break;
      }
    }
    activateTab(_activeTabId);
  };

  UI.setSplitVisible = function (show) {
    _splitVisible = !!show;
    var sec = document.getElementById('paneSecondary');
    var btn = document.getElementById('btnToggleSplit');
    if (sec) sec.hidden = !_splitVisible;
    if (btn) btn.classList.toggle('active', _splitVisible);
  };

  /* ---------- Search Modal ---------- */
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

  function renderSearchHits(res, query, isStage2) {
    var box = document.getElementById('searchResults');
    var status = document.getElementById('searchStatus');
    var mutedEl = document.getElementById('mutedBanner');
    if (!box || !status) return;

    _searchResults = res.hits || [];
    _selectedIdx = 0;

    if (!query.trim()) {
      status.textContent = '输入关键词即时检索词条与全文（空格表 AND）';
      box.innerHTML = '';
      if (mutedEl) mutedEl.hidden = true;
      return;
    }

    status.textContent = (isStage2 ? '全文检索 ' : '词条快查 ') +
      '命中 ' + res.totalRaw + ' 项 · ' + res.ms + ' ms';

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
        '<div class="hit-card' + (i === 0 ? ' selected' : '') + '" data-idx="' + i + '">' +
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

    // Lazy snippet fill for top 10 cached/unloaded pages
    hydrateTopSnippets(query, terms);
  }

  function hydrateTopSnippets(query, terms) {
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

  function triggerSearch(immediateStage2) {
    var input = document.getElementById('searchInput');
    if (!input) return;
    var q = input.value.trim();
    clearTimeout(_searchTimer);
    if (!q) {
      _includeMutedTemp = false;
      renderSearchHits({ hits: [], totalRaw: 0, mutedCount: 0, ms: 0 }, '', false);
      return;
    }

    var opts = { scope: _activeScope, includeMuted: _includeMutedTemp };
    var s1 = R.search.quickStage1(q, opts);
    renderSearchHits(s1, q, false);

    var runStage2 = function () {
      R.search.fullSearch(q, opts).then(function (res) {
        if (input.value.trim() === q) {
          renderSearchHits(res, q, true);
        }
      });
    };

    if (immediateStage2) runStage2();
    else _searchTimer = setTimeout(runStage2, 120);
  }

  function openSearchHit(idx, mode) {
    var h = _searchResults[idx];
    if (!h) return;
    var q = (document.getElementById('searchInput') || {}).value || '';
    var terms = q.trim().split(/\s+/).filter(Boolean);
    closeModals();
    UI.navigate(h.pid, h.anchor, {
      newTab: !!(mode && mode.newTab),
      split: !!(mode && mode.split),
      terms: terms
    });
  }

  UI.openSearch = function () {
    closeModals();
    var m = document.getElementById('searchModal');
    var input = document.getElementById('searchInput');
    if (!m || !input) return;
    _includeMutedTemp = false;
    renderScopeChips();
    m.hidden = false;
    input.focus();
    input.select();
    if (input.value.trim()) triggerSearch(true);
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
        });
      })(p.id);
      profHost.appendChild(btn);
    }

    // Group sources by HHC group banner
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
              renderProfileButtonsActive();
            });
          }
          slider.addEventListener('input', function () {
            var nw = Number(this.value);
            R.state.setSourceWeight(src.id, nw);
            updateProfilePill();
            syncRowUI(nw);
            renderProfileButtonsActive();
          });

          srcHost.appendChild(row);
        })(list[k]);
      }
    }
  }

  function renderProfileButtonsActive() {
    var curProf = R.state.get('profileId');
    if (curProf === 'custom') {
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
          UI.navigate(bm.pid, bm.anchor);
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
    ['searchModal', 'priorityModal', 'bookmarksModal', 'settingsModal'].forEach(function (id) {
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
    document.getElementById('btnOpenSearch').addEventListener('click', UI.openSearch);
    document.getElementById('btnOpenPriority').addEventListener('click', function () {
      closeModals();
      renderPriorityModal();
      document.getElementById('priorityModal').hidden = false;
    });
    document.getElementById('btnBookmarks').addEventListener('click', function () {
      closeModals();
      renderBookmarks();
      document.getElementById('bookmarksModal').hidden = false;
    });
    document.getElementById('btnSettings').addEventListener('click', function () {
      closeModals();
      syncSettingsUI();
      document.getElementById('settingsModal').hidden = false;
    });
    document.getElementById('btnToggleSplit').addEventListener('click', function () {
      UI.setSplitVisible(!_splitVisible);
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

    // TOC filter & expand
    var tocInput = document.getElementById('tocFilterInput');
    tocInput.addEventListener('input', function () { R.toc.filter(tocInput.value); });
    document.getElementById('btnTocExpand').addEventListener('click', R.toc.toggleExpandTop);

    // Search modal events
    var sInput = document.getElementById('searchInput');
    sInput.addEventListener('input', function () { triggerSearch(false); });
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
      }
    });

    document.getElementById('searchResults').addEventListener('click', function (e) {
      var card = e.target.closest('.hit-card');
      if (!card) return;
      var idx = Number(card.getAttribute('data-idx'));
      if (e.target.closest('.act-tab')) openSearchHit(idx, { newTab: true });
      else if (e.target.closest('.act-split')) openSearchHit(idx, { split: true });
      else openSearchHit(idx, { newTab: e.ctrlKey || e.metaKey, split: e.shiftKey });
    });

    document.getElementById('btnClearSearch').addEventListener('click', function () {
      sInput.value = '';
      triggerSearch(false);
      sInput.focus();
    });
    document.getElementById('btnCloseSearch').addEventListener('click', closeModals);
    document.getElementById('btnClosePriority').addEventListener('click', closeModals);
    document.getElementById('btnCloseBookmarks').addEventListener('click', closeModals);
    document.getElementById('btnCloseSettings').addEventListener('click', closeModals);
    document.getElementById('btnResetPriority').addEventListener('click', function () {
      var defId = (R.meta.profiles && R.meta.profiles[0] && R.meta.profiles[0].id) || 'default';
      R.state.applyProfile(defId);
      updateProfilePill();
      renderPriorityModal();
      R.showToast('已重置为默认优先级');
    });

    // Backdrop click closes modals
    ['searchModal', 'priorityModal', 'bookmarksModal', 'settingsModal'].forEach(function (id) {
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
