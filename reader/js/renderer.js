(function (global) {
  'use strict';

  var R = global.CHMReader;
  var Rn = R.renderer = {};

  var _paneState = {
    primary: { pid: null, anchor: '' },
    secondary: { pid: null, anchor: '' }
  };
  var _hoverTimer = null;
  var _hideHoverTimer = null;
  var _outlineLinks = [];
  var _outlinePane = 'primary';

  function getPaneEls(paneName) {
    var isSec = paneName === 'secondary';
    return {
      pane: document.getElementById(isSec ? 'paneSecondary' : 'panePrimary'),
      head: document.getElementById(isSec ? 'secondaryHead' : 'primaryHead'),
      scroll: document.getElementById(isSec ? 'secondaryScroll' : 'primaryScroll'),
      body: document.getElementById(isSec ? 'secondaryBody' : 'primaryBody')
    };
  }

  function highlightTermsInContainer(container, terms) {
    if (!terms || !terms.length) return;
    var cleanTerms = [];
    for (var i = 0; i < terms.length; i++) {
      var t = terms[i].trim().toLowerCase();
      if (t.length >= 2 || /[\u4e00-\u9fff]/.test(t)) cleanTerms.push(t);
    }
    if (!cleanTerms.length) return;

    var walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT, null);
    var nodes = [];
    var n;
    while ((n = walker.nextNode())) {
      if (n.parentNode && !/^(SCRIPT|STYLE|MARK)$/i.test(n.parentNode.tagName) && n.nodeValue.trim()) {
        nodes.push(n);
      }
    }

    var hitsApplied = 0;
    for (var j = 0; j < nodes.length && hitsApplied < 120; j++) {
      var tn = nodes[j];
      var val = tn.nodeValue;
      var low = val.toLowerCase();
      var foundIdx = -1;
      var foundLen = 0;
      for (var k = 0; k < cleanTerms.length; k++) {
        var idx = low.indexOf(cleanTerms[k]);
        if (idx >= 0 && (foundIdx < 0 || idx < foundIdx)) {
          foundIdx = idx;
          foundLen = cleanTerms[k].length;
        }
      }
      if (foundIdx >= 0) {
        var frag = document.createDocumentFragment();
        if (foundIdx > 0) frag.appendChild(document.createTextNode(val.slice(0, foundIdx)));
        var mk = document.createElement('mark');
        mk.textContent = val.slice(foundIdx, foundIdx + foundLen);
        frag.appendChild(mk);
        if (foundIdx + foundLen < val.length) {
          frag.appendChild(document.createTextNode(val.slice(foundIdx + foundLen)));
        }
        tn.parentNode.replaceChild(frag, tn);
        hitsApplied++;
      }
    }
  }

  function renderPaneHead(paneName, pid, anchor) {
    var els = getPaneEls(paneName);
    var page = R.getPageInfo(pid);
    if (!page || !els.head) return;
    var src = R.getSourceInfo(page.sourceId);
    var srcName = src ? src.name : '';
    var srcTier = src ? src.tier : 'general';
    var starred = R.state.isBookmarked(pid, anchor);

    els.head.innerHTML =
      '<div class="pane-crumb">' +
        (srcName ? '<span class="src-badge" data-tier="' + R.escHtml(srcTier) + '">' + R.escHtml(srcName) + '</span>' : '') +
        '<span class="crumb-path" title="' + R.escHtml(page.group + ' / ' + page.title) + '">' +
          R.escHtml(page.group) + ' / <b>' + R.escHtml(page.title) + '</b>' +
        '</span>' +
      '</div>' +
      '<div class="pane-tools">' +
        '<button class="soft-btn btn-star' + (starred ? ' starred' : '') + '" title="' + (starred ? '取消收藏' : '收藏此页') + '">' +
          (starred ? '★ 已收藏' : '☆ 收藏') +
        '</button>' +
        (paneName === 'primary'
          ? '<button class="soft-btn hide-sm btn-split-this" title="在右侧分屏对照当前页">⊞ 对照</button>'
          : '<button class="soft-btn btn-close-split" title="关闭右侧分屏">✕ 关闭分屏</button>') +
      '</div>';

    var starBtn = els.head.querySelector('.btn-star');
    if (starBtn) {
      starBtn.addEventListener('click', function () {
        var nowStarred = R.state.toggleBookmark(pid, anchor, page.title, srcName);
        starBtn.classList.toggle('starred', nowStarred);
        starBtn.textContent = nowStarred ? '★ 已收藏' : '☆ 收藏';
        if (R.ui && R.ui.syncBookmarksBadge) R.ui.syncBookmarksBadge();
        R.showToast(nowStarred ? '已加入收藏夹' : '已移出收藏夹');
      });
    }
    var splitBtn = els.head.querySelector('.btn-split-this');
    if (splitBtn) {
      splitBtn.addEventListener('click', function () {
        R.tabs.navigate(pid, anchor || '', { split: true, pin: true });
      });
    }
    var closeBtn = els.head.querySelector('.btn-close-split');
    if (closeBtn) {
      closeBtn.addEventListener('click', function () {
        R.tabs.closeGroup('secondary');
      });
    }
  }

  Rn.refreshHeads = function () {
    ['primary', 'secondary'].forEach(function (pn) {
      var st = _paneState[pn];
      if (st && st.pid !== null) renderPaneHead(pn, st.pid, st.anchor);
    });
  };

  function buildOutline(bodyEl, scrollEl) {
    var listEl = document.getElementById('outlineList');
    if (!listEl) return;
    listEl.innerHTML = '';
    _outlineLinks = [];

    var heads = bodyEl.querySelectorAll('h1, h2, h3, h4, h5, h6');
    if (!heads.length) {
      listEl.innerHTML = '<div class="muted" style="padding:10px 8px;">本页无子标题</div>';
      return;
    }

    var frag = document.createDocumentFragment();
    for (var i = 0; i < heads.length; i++) {
      var h = heads[i];
      var txt = (h.textContent || '').trim();
      if (!txt) continue;
      if (!h.id) h.id = 'out-' + i;
      var lvl = Number(h.tagName.slice(1)) || 3;
      var item = document.createElement('a');
      item.className = 'outline-item lvl-' + lvl + (i === 0 ? ' active' : '');
      item.textContent = txt;
      item.title = txt;
      item.setAttribute('data-target', h.id);
      (function (targetEl, linkEl) {
        linkEl.addEventListener('click', function (e) {
          e.preventDefault();
          scrollToElement(scrollEl, targetEl);
          setActiveOutline(linkEl);
        });
      })(h, item);
      frag.appendChild(item);
      _outlineLinks.push({ el: h, link: item, text: txt, lvl: lvl });
    }
    listEl.appendChild(frag);
  }

  Rn.syncOutline = function (paneName) {
    _outlinePane = paneName || 'primary';
    var tagEl = document.getElementById('outlinePaneTag');
    if (tagEl) tagEl.textContent = _outlinePane === 'secondary' ? '右栏' : '主栏';
    var els = getPaneEls(_outlinePane);
    if (els.body && els.scroll) {
      buildOutline(els.body, els.scroll);
    }
  };

  Rn.getOutlineItems = function () {
    var scrollEl = getPaneEls(_outlinePane).scroll;
    return _outlineLinks.map(function (it) {
      return {
        text: it.text,
        lvl: it.lvl,
        jump: function () {
          scrollToElement(scrollEl, it.el);
          setActiveOutline(it.link);
        }
      };
    });
  };

  function setActiveOutline(activeLink) {
    for (var i = 0; i < _outlineLinks.length; i++) {
      _outlineLinks[i].link.classList.toggle('active', _outlineLinks[i].link === activeLink);
    }
  }

  function scrollToElement(scrollEl, target, instant) {
    if (!target || !scrollEl) return;
    var top = target.getBoundingClientRect().top - scrollEl.getBoundingClientRect().top + scrollEl.scrollTop - 16;
    scrollEl.scrollTo({ top: Math.max(0, top), behavior: instant ? 'auto' : 'smooth' });
    target.classList.remove('sec-flash');
    void target.offsetWidth;
    target.classList.add('sec-flash');
  }

  function hideHoverCard() {
    var card = document.getElementById('hoverCard');
    if (card) card.hidden = true;
  }

  function showHoverCard(linkEl, targetPid, anchor) {
    if (global.innerWidth <= 860) return;
    var card = document.getElementById('hoverCard');
    if (!card) return;
    var page = R.getPageInfo(targetPid);
    if (!page) return;
    var src = R.getSourceInfo(page.sourceId);

    R.loader.loadPage(targetPid).then(function (html) {
      var tmp = document.createElement('div');
      tmp.innerHTML = html;
      var title = page.title;
      var snippet = '';
      if (anchor) {
        var ancEl = tmp.querySelector('[id="' + anchor.replace(/"/g, '\\"') + '"]');
        if (ancEl) {
          title = (ancEl.textContent || '').trim() || title;
          var parts = [];
          var cur = ancEl.nextElementSibling;
          while (cur && !/^H[1-6]$/.test(cur.tagName) && parts.join(' ').length < 260) {
            parts.push(cur.textContent || '');
            cur = cur.nextElementSibling;
          }
          snippet = parts.join(' ').replace(/\s+/g, ' ').trim();
        }
      }
      if (!snippet) snippet = (tmp.textContent || '').replace(/\s+/g, ' ').trim();
      if (snippet.length > 220) snippet = snippet.slice(0, 220) + '…';

      var starred = R.state.isBookmarked(targetPid, anchor || '');
      card.innerHTML =
        '<div class="hover-title">' + R.escHtml(title) + '</div>' +
        '<div class="hover-snip">' + R.escHtml(snippet) + '</div>' +
        '<div class="hover-actions">' +
          '<button type="button" id="hvSplit">⊞ 右侧对照</button>' +
          '<button type="button" id="hvTab">↗ 新标签</button>' +
          '<button type="button" id="hvStar">' + (starred ? '★ 已收藏' : '☆ 收藏') + '</button>' +
        '</div>';

      var rect = linkEl.getBoundingClientRect();
      var left = Math.min(global.innerWidth - 416, Math.max(12, rect.left));
      var top = rect.bottom + 8;
      if (top + 220 > global.innerHeight) top = Math.max(12, rect.top - 210);
      card.style.left = left + 'px';
      card.style.top = top + 'px';
      card.hidden = false;

      document.getElementById('hvSplit').onclick = function () {
        hideHoverCard();
        R.tabs.navigate(targetPid, anchor || '', { split: true, pin: true });
      };
      document.getElementById('hvTab').onclick = function () {
        hideHoverCard();
        R.tabs.navigate(targetPid, anchor || '', { newTab: true, pin: true });
      };
      document.getElementById('hvStar').onclick = function () {
        R.state.toggleBookmark(targetPid, anchor || '', title, src ? src.name : '');
        if (R.ui && R.ui.syncBookmarksBadge) R.ui.syncBookmarksBadge();
        Rn.refreshHeads();
        showHoverCard(linkEl, targetPid, anchor);
      };
    }).catch(function () {});
  }

  function bindBodyInteractions(paneName, bodyEl, scrollEl) {
    bodyEl.addEventListener('click', function (e) {
      var a = e.target.closest('a');
      if (!a) return;
      if (a.classList.contains('int-link')) {
        e.preventDefault();
        hideHoverCard();
        var pid = Number(a.getAttribute('data-pid'));
        var anc = a.getAttribute('data-anc') || '';
        R.tabs.navigate(pid, anc, {
          pane: paneName,
          newTab: e.ctrlKey || e.metaKey,
          split: e.shiftKey
        });
      } else if (a.classList.contains('anc-link')) {
        e.preventDefault();
        var ancId = a.getAttribute('data-anc') || '';
        var target = ancId ? bodyEl.querySelector('[id="' + ancId.replace(/"/g, '\\"') + '"]') : null;
        if (target) scrollToElement(scrollEl, target);
      }
    });

    bodyEl.addEventListener('mouseover', function (e) {
      var a = e.target.closest('a.int-link');
      if (!a) return;
      clearTimeout(_hideHoverTimer);
      clearTimeout(_hoverTimer);
      var pid = Number(a.getAttribute('data-pid'));
      var anc = a.getAttribute('data-anc') || '';
      _hoverTimer = setTimeout(function () {
        showHoverCard(a, pid, anc);
      }, 260);
    });

    bodyEl.addEventListener('mouseout', function (e) {
      var a = e.target.closest('a.int-link');
      if (!a) return;
      clearTimeout(_hoverTimer);
      _hideHoverTimer = setTimeout(hideHoverCard, 180);
    });
  }

  Rn.init = function () {
    var pEls = getPaneEls('primary');
    var sEls = getPaneEls('secondary');
    bindBodyInteractions('primary', pEls.body, pEls.scroll);
    bindBodyInteractions('secondary', sEls.body, sEls.scroll);

    var card = document.getElementById('hoverCard');
    if (card) {
      card.addEventListener('mouseenter', function () { clearTimeout(_hideHoverTimer); });
      card.addEventListener('mouseleave', function () { _hideHoverTimer = setTimeout(hideHoverCard, 120); });
    }

    ['primary', 'secondary'].forEach(function (pn) {
      var scrollEl = getPaneEls(pn).scroll;
      scrollEl.addEventListener('scroll', function () {
        if (_outlinePane !== pn || !_outlineLinks.length) return;
        var scrollTop = scrollEl.getBoundingClientRect().top + 44;
        var best = _outlineLinks[0];
        for (var i = 0; i < _outlineLinks.length; i++) {
          if (_outlineLinks[i].el.getBoundingClientRect().top <= scrollTop) best = _outlineLinks[i];
          else break;
        }
        if (best) setActiveOutline(best.link);
      }, { passive: true });
    });
  };

  Rn.getPaneState = function (paneName) {
    return _paneState[paneName] || _paneState.primary;
  };

  Rn.renderPage = function (paneName, pid, anchor, opts) {
    opts = opts || {};
    var els = getPaneEls(paneName);
    if (!els.body) return Promise.resolve();
    _paneState[paneName] = { pid: pid, anchor: anchor || '' };

    els.body.innerHTML = '<div class="loading-box">正在加载页面…</div>';
    renderPaneHead(paneName, pid, anchor || '');

    return R.loader.loadPage(pid).then(function (html) {
      if (_paneState[paneName].pid !== pid) return;
      els.body.innerHTML = html || '<p class="muted">（空白页面）</p>';

      if (opts.highlightTerms && opts.highlightTerms.length) {
        highlightTermsInContainer(els.body, opts.highlightTerms);
      }

      if (paneName === R.tabs.getActivePane()) {
        Rn.syncOutline(paneName);
      }

      if (anchor) {
        var target = els.body.querySelector('[id="' + anchor.replace(/"/g, '\\"') + '"]');
        if (target) {
          requestAnimationFrame(function () { scrollToElement(els.scroll, target, true); });
          return;
        }
      }
      els.scroll.scrollTop = 0;
    }).catch(function (err) {
      els.body.innerHTML = '<div class="loading-box">加载失败：' + R.escHtml(err.message) + '</div>';
    });
  };
})(window);
