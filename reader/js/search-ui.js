(function (global) {
  'use strict';

  var R = global.CHMReader;
  var SU = R.searchUi = {};
  R.ui = R.ui || {};

  var _searchMode = 'all'; // 'all' | 'toc'
  var _activeScope = 'all';
  var _searchResults = [];
  var _selectedIdx = 0;
  var _searchTimer = null;
  var _includeMutedTemp = false;

  function updateProfileUI() {
    var pill = document.getElementById('activeProfileMicro');
    var pid = R.state.get('profileId');
    var label = '自定义';
    var profs = (R.meta && R.meta.profiles) || [];
    for (var i = 0; i < profs.length; i++) {
      if (profs[i].id === pid) { label = profs[i].label; break; }
    }
    if (pill) pill.textContent = label;
    renderProfileChips();
  }

  function renderProfileChips() {
    var host = document.getElementById('profileChips');
    if (!host || !R.meta) return;
    var curProf = R.state.get('profileId');
    var profs = R.meta.profiles || [];
    host.innerHTML = '';
    for (var i = 0; i < profs.length; i++) {
      var p = profs[i];
      var btn = document.createElement('button');
      btn.className = 'profile-chip' + (p.id === curProf ? ' active' : '');
      btn.textContent = p.label;
      btn.title = p.desc || '';
      (function (profId) {
        btn.addEventListener('click', function () {
          R.state.applyProfile(profId);
          updateProfileUI();
          var tune = document.getElementById('spotTunePanel');
          if (tune && !tune.hidden) renderTunePanel();
          triggerSearch(true);
        });
      })(p.id);
      host.appendChild(btn);
    }
  }

  function renderTunePanel() {
    var srcHost = document.getElementById('sourcePriorityList');
    if (!srcHost || !R.meta) return;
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
      gt.className = 'tune-group';
      gt.textContent = gName;
      srcHost.appendChild(gt);

      var list = groupMap[gName];
      for (var k = 0; k < list.length; k++) {
        (function (src) {
          var w = R.state.getSourceWeight(src.id);
          var row = document.createElement('div');
          row.className = 'tune-row';
          row.innerHTML =
            '<div class="tune-info">' +
              '<div class="tune-name">' + R.escHtml(src.name) + '</div>' +
              '<div class="tune-sub">' + R.escHtml(R.TIER_LABELS[src.tier] || src.tier) + ' · ' + src.pages + ' 页</div>' +
            '</div>' +
            '<div class="tune-ctrl">' +
              '<button class="w-btn" data-w="2.0">高</button>' +
              '<button class="w-btn" data-w="1.0">标</button>' +
              '<button class="w-btn" data-w="0.4">低</button>' +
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
              updateProfileUI();
              syncRowUI(nw);
              triggerSearch(true);
            });
          }
          slider.addEventListener('input', function () {
            var nw = Number(this.value);
            R.state.setSourceWeight(src.id, nw);
            updateProfileUI();
            syncRowUI(nw);
            triggerSearch(true);
          });

          srcHost.appendChild(row);
        })(list[k]);
      }
    }
  }

  function syncScopeUI() {
    var isToc = _searchMode === 'toc';
    var chip = document.getElementById('searchModeChip');
    var sortZone = document.getElementById('spotSortZone');
    var tune = document.getElementById('spotTunePanel');
    var profMicro = document.getElementById('activeProfileMicro');
    var inp = document.getElementById('searchInput');

    if (chip) chip.hidden = !isToc;
    if (sortZone) sortZone.hidden = isToc;
    if (isToc && tune) tune.hidden = true;
    if (profMicro) profMicro.hidden = isToc;
    if (inp) {
      inp.placeholder = isToc
        ? '输入关键词过滤目录标题… (Backspace 退出目录模式)'
        : '搜索规则、词条、全文… 输入 @ 搜目录';
    }

    document.querySelectorAll('#scopeSeg button').forEach(function (b) {
      var sc = b.getAttribute('data-scope');
      b.classList.toggle('active', isToc ? sc === 'toc' : sc === _activeScope);
    });
  }

  SU.setMode = function (mode) {
    _searchMode = mode === 'toc' ? 'toc' : 'all';
    syncScopeUI();
  };

  SU.open = function (initialMode) {
    if (R.ui && R.ui.closePopovers) R.ui.closePopovers();
    if (initialMode) SU.setMode(initialMode);
    else syncScopeUI();
    renderProfileChips();

    var pop = document.getElementById('searchPopover');
    var pill = document.getElementById('searchPill');
    var inp = document.getElementById('searchInput');
    if (!pop || !inp) return;
    _includeMutedTemp = false;
    pop.hidden = false;
    if (pill) pill.classList.add('open');
    inp.focus();
    inp.select();
    triggerSearch(true);
  };

  SU.close = function () {
    var pop = document.getElementById('searchPopover');
    var pill = document.getElementById('searchPill');
    if (pop) pop.hidden = true;
    if (pill) pill.classList.remove('open');
  };

  function renderTocHits(query) {
    var box = document.getElementById('searchResults');
    var status = document.getElementById('searchStatus');
    var mutedEl = document.getElementById('mutedBanner');
    var applyBtn = document.getElementById('btnApplyTocFilter');
    if (!box || !status) return;

    if (mutedEl) mutedEl.hidden = true;
    var items = R.toc.searchNodes(query, 60);
    _searchResults = items.map(function (it) {
      var pg = R.getPageInfo(it.pid);
      var src = pg ? R.getSourceInfo(pg.sourceId) : null;
      return {
        pid: it.pid,
        anchor: it.frag || '',
        title: it.name,
        path: it.path,
        sourceName: src ? src.name : '',
        sourceTier: src ? src.tier : 'general',
        isToc: true
      };
    });
    _selectedIdx = 0;

    var qTrim = query.trim();
    status.textContent = qTrim
      ? ('目录命中 ' + _searchResults.length + ' 项 · Ctrl+点击可连开多标签')
      : ('目录速览（前 ' + _searchResults.length + ' 项）· 输入关键词筛选');
    if (applyBtn) applyBtn.hidden = !(qTrim && _searchResults.length > 0);

    if (!_searchResults.length) {
      box.innerHTML = '<div class="muted" style="padding:24px;text-align:center;">目录中未找到匹配标题</div>';
      return;
    }

    var terms = qTrim.toLowerCase().split(/\s+/).filter(Boolean);
    var html = '';
    for (var i = 0; i < _searchResults.length; i++) {
      var h = _searchResults[i];
      html +=
        '<div class="hit-card' + (i === 0 ? ' selected' : '') + '" data-idx="' + i + '" draggable="true">' +
          '<div class="hit-top">' +
            '<span class="hit-title">' + R.highlightText(h.title, terms) + '</span>' +
            (h.sourceName ? '<span class="src-badge" data-tier="' + R.escHtml(h.sourceTier) + '">' + R.escHtml(h.sourceName) + '</span>' : '') +
          '</div>' +
          '<div class="hit-meta">' +
            '<span>' + R.escHtml(h.path) + '</span>' +
            '<span class="hit-actions">' +
              '<button class="soft-btn act-tab">新标签</button>' +
              '<button class="soft-btn act-split">右侧对照</button>' +
            '</span>' +
          '</div>' +
        '</div>';
    }
    box.innerHTML = html;
  }

  function renderSearchHits(res, query) {
    var box = document.getElementById('searchResults');
    var status = document.getElementById('searchStatus');
    var mutedEl = document.getElementById('mutedBanner');
    var applyBtn = document.getElementById('btnApplyTocFilter');
    if (!box || !status) return;
    if (applyBtn) applyBtn.hidden = true;

    _searchResults = res.hits || [];
    _selectedIdx = 0;

    if (!query.trim()) {
      status.textContent = '裸输搜词条与全文（空格表 AND，如 免疫 心灵）· 输入 @ 切目录搜索';
      box.innerHTML = '<div class="muted" style="padding:22px;text-align:center;">输入法术、怪物、规则关键词，或输入 <code>@</code> 搜索目录标题</div>';
      if (mutedEl) mutedEl.hidden = true;
      return;
    }

    status.textContent = '命中 ' + res.totalRaw + ' 项 · ' + res.ms + ' ms';

    if (mutedEl) {
      if (res.mutedCount > 0 && !_includeMutedTemp) {
        mutedEl.hidden = false;
        mutedEl.innerHTML =
          '<span>已按当前优先级屏蔽 ' + res.mutedCount + ' 条低优先级来源结果</span>' +
          '<button class="soft-btn" id="btnShowMutedTmp">临时显示全部</button>';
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
          '<div class="hit-meta">' +
            '<span>' + R.escHtml(h.group + (h.title !== h.pageTitle ? ' · ' + h.pageTitle : '')) + '</span>' +
            '<span class="hit-actions">' +
              '<button class="soft-btn act-tab">新标签</button>' +
              '<button class="soft-btn act-split">右侧对照</button>' +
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

    if (_searchMode === 'toc') {
      if (immediate) renderTocHits(q);
      else _searchTimer = setTimeout(function () { renderTocHits(input.value.trim()); }, 60);
      return;
    }

    if (!q) {
      _includeMutedTemp = false;
      renderSearchHits({ hits: [], totalRaw: 0, mutedCount: 0, ms: 0 }, '');
      return;
    }

    var opts = { scope: _activeScope, includeMuted: _includeMutedTemp };
    var exec = function () {
      var settled = false;
      var fallbackTimer = setTimeout(function () {
        if (!settled && input.value.trim() === q && _searchMode === 'all') {
          renderSearchHits(R.search.quickStage1(q, opts), q);
        }
      }, 110);

      R.search.fullSearch(q, opts).then(function (res) {
        settled = true;
        clearTimeout(fallbackTimer);
        if (input.value.trim() === q && _searchMode === 'all') {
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
    var inp = document.getElementById('searchInput');
    var q = (inp ? inp.value : '').trim();
    var terms = (!h.isToc && q) ? q.split(/\s+/).filter(Boolean) : null;
    if (!(mode && mode.keepOpen)) {
      SU.close();
    } else {
      R.showToast('已在新标签打开「' + h.title + '」');
    }
    R.tabs.navigate(h.pid, h.anchor, {
      preview: !(mode && (mode.newTab || mode.split)),
      newTab: !!(mode && mode.newTab),
      split: !!(mode && mode.split),
      terms: terms
    });
    if (mode && mode.keepOpen && inp) {
      inp.focus();
    }
  }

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

  SU.init = function () {
    updateProfileUI();
    syncScopeUI();

    var sInput = document.getElementById('searchInput');
    sInput.addEventListener('focus', function () {
      SU.open();
    });
    sInput.addEventListener('input', function () {
      var pop = document.getElementById('searchPopover');
      if (pop && pop.hidden) SU.open();
      if (_searchMode !== 'toc' && sInput.value.charAt(0) === '@') {
        sInput.value = sInput.value.slice(1).replace(/^\s+/, '');
        SU.setMode('toc');
      }
      triggerSearch(false);
    });
    sInput.addEventListener('keydown', function (e) {
      if (e.key === 'Backspace' && _searchMode === 'toc' && sInput.selectionStart === 0 && sInput.selectionEnd === 0) {
        e.preventDefault();
        SU.setMode('all');
        triggerSearch(true);
        return;
      }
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
          var multi = e.ctrlKey || e.metaKey;
          openSearchHit(_selectedIdx, { newTab: multi, split: e.shiftKey, keepOpen: multi });
        } else {
          triggerSearch(true);
        }
      } else if (e.key === 'Escape') {
        e.preventDefault();
        SU.close();
        sInput.blur();
      }
    });

    document.getElementById('btnClearModeChip').addEventListener('click', function (e) {
      e.stopPropagation();
      SU.setMode('all');
      sInput.focus();
      triggerSearch(true);
    });

    document.getElementById('btnClearSearch').addEventListener('click', function () {
      sInput.value = '';
      triggerSearch(true);
      sInput.focus();
    });

    document.getElementById('activeProfileMicro').addEventListener('click', function (e) {
      e.stopPropagation();
      SU.open('all');
      var tune = document.getElementById('spotTunePanel');
      if (tune) {
        tune.hidden = false;
        renderTunePanel();
      }
    });

    document.querySelectorAll('#scopeSeg button').forEach(function (b) {
      b.addEventListener('click', function () {
        var sc = b.getAttribute('data-scope');
        if (sc === 'toc') {
          SU.setMode('toc');
        } else {
          _activeScope = sc;
          SU.setMode('all');
        }
        sInput.focus();
        triggerSearch(true);
      });
    });

    document.getElementById('btnToggleTune').addEventListener('click', function () {
      var tune = document.getElementById('spotTunePanel');
      if (!tune) return;
      tune.hidden = !tune.hidden;
      if (!tune.hidden) renderTunePanel();
    });

    document.getElementById('btnResetPriority').addEventListener('click', function () {
      var defId = (R.meta.profiles && R.meta.profiles[0] && R.meta.profiles[0].id) || 'default';
      R.state.applyProfile(defId);
      updateProfileUI();
      renderTunePanel();
      triggerSearch(true);
      R.showToast('已重置为默认优先级');
    });

    document.getElementById('btnApplyTocFilter').addEventListener('click', function () {
      var term = sInput.value.trim();
      if (R.state.get('navClosed')) {
        R.state.set('navClosed', false);
        R.state.applyAppearance();
      }
      R.toc.filter(term);
      SU.close();
      if (global.innerWidth <= 860) document.body.classList.add('mobile-nav-open');
    });

    var srEl = document.getElementById('searchResults');
    srEl.addEventListener('click', function (e) {
      var card = e.target.closest('.hit-card');
      if (!card) return;
      var idx = Number(card.getAttribute('data-idx'));
      var multi = e.ctrlKey || e.metaKey;
      if (e.target.closest('.act-tab')) openSearchHit(idx, { newTab: true, keepOpen: multi });
      else if (e.target.closest('.act-split')) openSearchHit(idx, { split: true });
      else openSearchHit(idx, { newTab: multi, split: e.shiftKey, keepOpen: multi });
    });
    srEl.addEventListener('dragstart', function (e) {
      var card = e.target.closest('.hit-card');
      if (!card) return;
      var h = _searchResults[Number(card.getAttribute('data-idx'))];
      if (!h) return;
      var q = (sInput.value || '').trim();
      R.tabs.beginDrag(e, {
        kind: 'search',
        pid: h.pid,
        anchor: h.anchor || '',
        title: h.title,
        terms: (!h.isToc && q) ? q.split(/\s+/).filter(Boolean) : null
      }, card);
    });

    document.addEventListener('mousedown', function (e) {
      var pop = document.getElementById('searchPopover');
      var wrap = document.getElementById('searchWrap');
      if (pop && !pop.hidden && !pop.contains(e.target) && (!wrap || !wrap.contains(e.target))) {
        SU.close();
      }
    });
  };

  R.ui.openSearch = SU.open;
})(window);
