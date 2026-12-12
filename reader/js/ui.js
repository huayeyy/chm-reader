(function (global) {
  'use strict';

  var R = global.CHMReader;
  var UI = R.ui = R.ui || {};

  function syncBookmarksBadge() {
    var list = R.state.get('bookmarks') || [];
    var badge = document.getElementById('bmCountBadge');
    if (!badge) return;
    badge.textContent = String(list.length);
    badge.hidden = list.length === 0;
  }

  function renderBookmarks() {
    syncBookmarksBadge();
    var host = document.getElementById('bookmarksList');
    if (!host) return;
    var list = R.state.get('bookmarks') || [];
    if (!list.length) {
      host.innerHTML = '<div class="muted" style="padding:28px 10px;text-align:center;">还没有收藏内容。打开任意页面后点右上角 ☆ 即可收藏。</div>';
      return;
    }
    host.innerHTML = '';
    for (var i = 0; i < list.length; i++) {
      (function (idx, bm) {
        var row = document.createElement('div');
        row.className = 'bm-card';
        row.draggable = true;
        row.innerHTML =
          '<div>' +
            '<div style="font-weight:600;font-size:13.5px;">' + R.escHtml(bm.title) + '</div>' +
            '<div class="muted">' + R.escHtml(bm.sourceName || '') + '</div>' +
          '</div>' +
          '<button class="mini-icon" title="移除">✕</button>';
        row.addEventListener('click', function (e) {
          if (e.target.tagName === 'BUTTON') {
            R.state.removeBookmark(idx);
            renderBookmarks();
            R.renderer.refreshHeads();
            return;
          }
          UI.closePopovers();
          R.tabs.navigate(bm.pid, bm.anchor || '', { newTab: true, pin: true });
        });
        row.addEventListener('dragstart', function (e) {
          R.tabs.beginDrag(e, {
            kind: 'toc',
            pid: bm.pid,
            anchor: bm.anchor || '',
            title: bm.title
          }, row);
        });
        host.appendChild(row);
      })(i, list[i]);
    }
  }

  function syncSettingsUI() {
    var th = R.state.get('theme');
    var ff = R.state.get('fontFamily') || 'sans';
    var lh = String(R.state.get('lineHeight'));
    var rw = String(R.state.get('readingWidth'));
    document.getElementById('fontSizeVal').textContent = R.state.get('fontSize') + 'px';
    document.getElementById('lineHeightVal').textContent = lh;

    document.querySelectorAll('#themeGroup button').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-theme-val') === th);
    });
    document.querySelectorAll('#fontFamGroup button').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-ff') === ff);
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

  UI.closePopovers = function () {
    var aa = document.getElementById('aaPopover');
    var bm = document.getElementById('bookmarksDrawer');
    var btnAa = document.getElementById('btnAppearance');
    var btnBm = document.getElementById('btnBookmarks');
    if (aa) aa.hidden = true;
    if (bm) bm.hidden = true;
    if (btnAa) btnAa.classList.remove('active');
    if (btnBm) btnBm.classList.remove('active');
  };

  UI.closeMobileDrawers = function () {
    document.body.classList.remove('mobile-nav-open');
    var sheet = document.getElementById('mobileSheet');
    var bd = document.getElementById('sheetBackdrop');
    if (sheet) sheet.classList.remove('open');
    if (bd) bd.style.display = '';
    document.querySelectorAll('.dock-btn').forEach(function (b) { b.classList.remove('active'); });
  };

  function openMobileSheet(kind) {
    UI.closeMobileDrawers();
    var sheet = document.getElementById('mobileSheet');
    var title = document.getElementById('mobileSheetTitle');
    var body = document.getElementById('mobileSheetBody');
    var bd = document.getElementById('sheetBackdrop');
    if (!sheet || !title || !body) return;
    if (bd) bd.style.display = 'block';
    sheet.classList.add('open');

    if (kind === 'outline') {
      title.textContent = '本页大纲';
      body.innerHTML = '';
      var items = R.renderer.getOutlineItems();
      if (!items.length) {
        body.innerHTML = '<div class="muted" style="padding:18px;text-align:center;">本页无子标题</div>';
        return;
      }
      items.forEach(function (it) {
        var a = document.createElement('a');
        a.className = 'outline-item lvl-' + it.lvl;
        a.textContent = it.text;
        a.addEventListener('click', function (e) {
          e.preventDefault();
          UI.closeMobileDrawers();
          it.jump();
        });
        body.appendChild(a);
      });
    } else if (kind === 'bookmarks') {
      title.textContent = '收藏夹';
      body.innerHTML = '';
      var bms = R.state.get('bookmarks') || [];
      if (!bms.length) {
        body.innerHTML = '<div class="muted" style="padding:18px;text-align:center;">暂无收藏</div>';
        return;
      }
      bms.forEach(function (bm) {
        var d = document.createElement('div');
        d.className = 'bm-card';
        d.innerHTML = '<div><div style="font-weight:600;">' + R.escHtml(bm.title) + '</div><div class="muted">' + R.escHtml(bm.sourceName || '') + '</div></div>';
        d.addEventListener('click', function () {
          UI.closeMobileDrawers();
          R.tabs.navigate(bm.pid, bm.anchor || '', { newTab: true, pin: true });
        });
        body.appendChild(d);
      });
    } else if (kind === 'tabs') {
      title.textContent = '已打开标签页';
      body.innerHTML = '';
      R.tabs.getAllTabs().forEach(function (tb) {
        var d = document.createElement('div');
        d.className = 'bm-card';
        d.innerHTML = '<span>' + R.escHtml(tb.title) + '</span>' + (tb.active ? '<span class="src-badge" data-tier="core">当前</span>' : '');
        d.addEventListener('click', function () {
          UI.closeMobileDrawers();
          R.tabs.activateTab(tb.pane, tb.id);
        });
        body.appendChild(d);
      });
    }
  }

  function setZenMode(on) {
    document.body.classList.toggle('zen-mode', !!on);
    if (on) {
      UI.closePopovers();
      if (R.searchUi) R.searchUi.close();
      R.showToast('已进入专注模式，按 Esc 退出');
    }
  }

  UI.syncBookmarksBadge = syncBookmarksBadge;

  UI.init = function () {
    syncBookmarksBadge();
    syncSettingsUI();

    // Topbar controls
    document.getElementById('btnHome').addEventListener('click', function () {
      R.tabs.navigate(R.meta.home || 0, '');
    });
    document.getElementById('btnHistBack').addEventListener('click', R.tabs.goBack);
    document.getElementById('btnHistFwd').addEventListener('click', R.tabs.goForward);

    document.getElementById('btnToggleNav').addEventListener('click', function () {
      if (global.innerWidth <= 860) {
        var open = !document.body.classList.contains('mobile-nav-open');
        UI.closeMobileDrawers();
        if (open) document.body.classList.add('mobile-nav-open');
      } else {
        R.state.set('navClosed', !R.state.get('navClosed'));
        R.state.applyAppearance();
      }
    });

    document.getElementById('btnToggleOutline').addEventListener('click', function () {
      var closed = !document.body.classList.contains('outline-closed');
      R.state.set('outlineClosed', closed);
      R.state.applyAppearance();
    });

    document.getElementById('btnToggleSplit').addEventListener('click', function () {
      var snap = R.tabs.getStateSnapshot();
      if (snap.splitVisible) {
        R.tabs.closeGroup('secondary');
      } else {
        var cur = R.tabs.getActiveTab('primary');
        if (cur) R.tabs.navigate(cur.pid, cur.anchor || '', { split: true, pin: true });
        else R.tabs.setSplitVisible(true);
      }
    });

    document.getElementById('btnZen').addEventListener('click', function () { setZenMode(true); });
    document.getElementById('btnExitZen').addEventListener('click', function () { setZenMode(false); });

    // No-backdrop Aa Appearance Popover
    document.getElementById('btnAppearance').addEventListener('click', function (e) {
      e.stopPropagation();
      if (R.searchUi) R.searchUi.close();
      var pop = document.getElementById('aaPopover');
      var show = pop.hidden;
      UI.closePopovers();
      if (show) {
        syncSettingsUI();
        pop.hidden = false;
        this.classList.add('active');
      }
    });
    document.getElementById('btnCloseAa').addEventListener('click', UI.closePopovers);

    document.querySelectorAll('#themeGroup button').forEach(function (b) {
      b.addEventListener('click', function () {
        R.state.set('theme', this.getAttribute('data-theme-val'));
        R.state.applyAppearance();
        syncSettingsUI();
      });
    });
    document.querySelectorAll('#fontFamGroup button').forEach(function (b) {
      b.addEventListener('click', function () {
        R.state.set('fontFamily', this.getAttribute('data-ff'));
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

    // Bookmarks right drawer
    document.getElementById('btnBookmarks').addEventListener('click', function (e) {
      e.stopPropagation();
      if (R.searchUi) R.searchUi.close();
      var dr = document.getElementById('bookmarksDrawer');
      var show = dr.hidden;
      UI.closePopovers();
      if (show) {
        renderBookmarks();
        dr.hidden = false;
        this.classList.add('active');
      }
    });
    document.getElementById('btnCloseBookmarks').addEventListener('click', UI.closePopovers);

    // Offline PWA precache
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

    // Sidebar header actions
    document.getElementById('btnTocExpandAll').addEventListener('click', R.toc.toggleExpandTop);
    document.getElementById('btnTocLocate').addEventListener('click', function () {
      var cur = R.tabs.getActiveTab();
      if (cur) R.toc.locateCurrent(cur.pid);
    });
    document.getElementById('btnClearTocFilter').addEventListener('click', R.toc.clearFilter);
    var closeMobileTocBtn = document.getElementById('btnCloseMobileToc');
    if (closeMobileTocBtn) closeMobileTocBtn.addEventListener('click', UI.closeMobileDrawers);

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
        R.state.set('navWidth', 286);
        R.state.applyAppearance();
      });
    }

    // Click outside popovers closes them
    document.addEventListener('mousedown', function (e) {
      var aa = document.getElementById('aaPopover');
      var btnAa = document.getElementById('btnAppearance');
      if (aa && !aa.hidden && !aa.contains(e.target) && (!btnAa || !btnAa.contains(e.target))) {
        aa.hidden = true;
        if (btnAa) btnAa.classList.remove('active');
      }
      var bm = document.getElementById('bookmarksDrawer');
      var btnBm = document.getElementById('btnBookmarks');
      if (bm && !bm.hidden && !bm.contains(e.target) && (!btnBm || !btnBm.contains(e.target))) {
        bm.hidden = true;
        if (btnBm) btnBm.classList.remove('active');
      }
    });

    // Mobile dock & bottom sheet
    document.querySelectorAll('.dock-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var kind = btn.getAttribute('data-dock');
        if (kind === 'toc') {
          var open = !document.body.classList.contains('mobile-nav-open');
          UI.closeMobileDrawers();
          if (open) {
            document.body.classList.add('mobile-nav-open');
            btn.classList.add('active');
          }
        } else {
          openMobileSheet(kind);
          btn.classList.add('active');
        }
      });
    });
    document.getElementById('sheetBackdrop').addEventListener('click', UI.closeMobileDrawers);
    document.getElementById('btnCloseSheet').addEventListener('click', UI.closeMobileDrawers);

    // Global keyboard shortcuts
    document.addEventListener('keydown', function (e) {
      var tag = (e.target && e.target.tagName) || '';
      var inField = tag === 'INPUT' || tag === 'TEXTAREA';
      if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) {
        e.preventDefault();
        R.searchUi.open();
      } else if ((e.ctrlKey || e.metaKey) && (e.key === 'b' || e.key === 'B')) {
        e.preventDefault();
        R.state.set('navClosed', !R.state.get('navClosed'));
        R.state.applyAppearance();
      } else if (e.key === '/' && !inField) {
        e.preventDefault();
        R.searchUi.open('all');
      } else if (e.key === '@' && !inField) {
        e.preventDefault();
        R.searchUi.open('toc');
      } else if ((e.key === 'z' || e.key === 'Z') && !inField && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        setZenMode(!document.body.classList.contains('zen-mode'));
      } else if (e.key === 'Escape') {
        if (document.body.classList.contains('zen-mode')) setZenMode(false);
        if (R.searchUi) R.searchUi.close();
        UI.closePopovers();
        UI.closeMobileDrawers();
      }
    });
  };
})(window);
