(function (global) {
  'use strict';

  var R = global.CHMReader;
  var T = R.toc = {};

  var _roots = [];
  var _pidToNode = {};
  var _totalCount = 0;
  var _container = null;
  var _activeNode = null;
  var _filterTerm = '';

  function buildModel(rawList, parent) {
    var out = [];
    for (var i = 0; i < rawList.length; i++) {
      var r = rawList[i];
      if (!(r[3] & 4)) _totalCount++;
      var node = {
        name: r[0] || '',
        pid: r[1],
        frag: r[2] || '',
        flags: r[3] || 0,
        parent: parent || null,
        children: [],
        expanded: false,
        dom: null,
        domChildren: null,
        domRow: null,
        domArrow: null
      };
      if (node.pid >= 0 && _pidToNode[node.pid] === undefined) {
        _pidToNode[node.pid] = node;
      }
      if (r[4] && r[4].length) {
        node.children = buildModel(r[4], node);
      }
      out.push(node);
    }
    return out;
  }

  function renderNode(node, filterActive) {
    if (node.flags & 4) {
      var banner = document.createElement('div');
      banner.className = 'toc-banner';
      banner.textContent = node.name.replace(/^[—\-_=*\s]+|[—\-_=*\s]+$/g, '') || node.name;
      return banner;
    }

    var wrap = document.createElement('div');
    wrap.className = 'toc-node';
    node.dom = wrap;

    var row = document.createElement('div');
    row.className = 'toc-row';
    if (node.flags & 1) row.className += ' dead';
    if (filterActive && node._ctxOnly) row.className += ' ctx';
    if (_activeNode === node) row.className += ' active';
    node.domRow = row;

    var hasKids = node.children.length > 0;
    var arrow = document.createElement('span');
    arrow.className = 'toc-arrow' + (hasKids ? (node.expanded ? ' open' : '') : ' leaf');
    arrow.textContent = '▸';
    node.domArrow = arrow;

    var label = document.createElement('span');
    label.className = 'toc-label';
    label.textContent = node.name;
    row.title = (node.flags & 1) ? (node.name + '（原 CHM 中缺失此页面）') : node.name;

    row.appendChild(arrow);
    row.appendChild(label);
    wrap.appendChild(row);

    arrow.addEventListener('click', function (e) {
      if (!hasKids) return;
      e.stopPropagation();
      toggleExpand(node, filterActive);
    });

    if (node.pid >= 0 && !(node.flags & 3)) {
      var allowDrag = !(global.matchMedia && global.matchMedia('(pointer: coarse)').matches);
      if (allowDrag) {
        row.draggable = true;
        row.addEventListener('dragstart', function (e) {
          if (global.innerWidth <= 860 || (global.matchMedia && global.matchMedia('(pointer: coarse)').matches)) {
            e.preventDefault();
            return;
          }
          R.tabs.beginDrag(e, {
            kind: 'toc',
            pid: node.pid,
            anchor: node.frag || '',
            title: node.name
          }, row);
        });
      }
    }

    row.addEventListener('click', function (e) {
      if (node.flags & 1) return;
      if (node.flags & 2) {
        if (node.frag) global.open(node.frag, '_blank', 'noopener,noreferrer');
        return;
      }
      if (node.pid >= 0) {
        R.tabs.navigate(node.pid, node.frag, {
          preview: !(e.ctrlKey || e.metaKey),
          newTab: e.ctrlKey || e.metaKey,
          split: e.shiftKey
        });
        T.setActiveNode(node);
        if (global.innerWidth <= 860 && R.ui && R.ui.closeMobileDrawers) R.ui.closeMobileDrawers();
      } else if (hasKids) {
        toggleExpand(node, filterActive);
      }
    });

    row.addEventListener('dblclick', function (e) {
      if (hasKids && node.pid < 0) {
        e.preventDefault();
        toggleExpand(node, filterActive);
        return;
      }
      if (node.pid >= 0 && !(node.flags & 3)) {
        e.preventDefault();
        R.tabs.navigate(node.pid, node.frag, { newTab: true, pin: true });
        T.setActiveNode(node);
      }
    });

    if (hasKids && node.expanded) {
      renderChildren(node, filterActive);
    }
    return wrap;
  }

  function renderChildren(node, filterActive) {
    if (!node.children.length) return;
    if (!node.domChildren) {
      var box = document.createElement('div');
      box.className = 'toc-children';
      for (var i = 0; i < node.children.length; i++) {
        var ch = node.children[i];
        if (filterActive && !ch._vis) continue;
        box.appendChild(renderNode(ch, filterActive));
      }
      node.domChildren = box;
      node.dom.appendChild(box);
    } else {
      node.domChildren.hidden = false;
    }
  }

  function toggleExpand(node, filterActive) {
    if (!node.children.length) return;
    node.expanded = !node.expanded;
    if (node.domArrow) node.domArrow.classList.toggle('open', node.expanded);
    if (node.expanded) {
      renderChildren(node, filterActive);
    } else if (node.domChildren) {
      node.domChildren.hidden = true;
    }
  }

  function renderTree(filterActive) {
    if (!_container) return;
    _container.innerHTML = '';
    var frag = document.createDocumentFragment();
    for (var i = 0; i < _roots.length; i++) {
      var n = _roots[i];
      if (filterActive && !n._vis) continue;
      frag.appendChild(renderNode(n, filterActive));
    }
    _container.appendChild(frag);
  }

  function updateTocHeader(matchCount) {
    var stats = document.getElementById('tocStats');
    var af = document.getElementById('tocActiveFilter');
    var lbl = document.getElementById('tocFilterLabel');
    if (_filterTerm) {
      if (stats) stats.textContent = '筛选 ' + matchCount + ' 条';
      if (af) af.hidden = false;
      if (lbl) lbl.textContent = '筛选：' + _filterTerm;
    } else {
      if (stats) stats.textContent = _totalCount + ' 条';
      if (af) af.hidden = true;
    }
  }

  T.init = function (meta, container) {
    _container = container;
    _roots = buildModel(meta.toc || [], null);
    updateTocHeader(0);
    renderTree(false);
  };

  T.filter = function (term) {
    _filterTerm = (term || '').trim();
    var q = _filterTerm.toLowerCase();
    if (!q) {
      renderTree(false);
      updateTocHeader(0);
      return;
    }

    var matchCount = 0;
    function walk(node) {
      if (node.flags & 4) {
        node._vis = false;
        return false;
      }
      var selfMatch = node.name.toLowerCase().indexOf(q) >= 0;
      if (selfMatch) matchCount++;
      var childMatch = false;
      for (var i = 0; i < node.children.length; i++) {
        if (walk(node.children[i])) childMatch = true;
      }
      node._vis = selfMatch || childMatch;
      node._ctxOnly = !selfMatch && childMatch;
      node.expanded = childMatch;
      node.dom = null;
      node.domChildren = null;
      return node._vis;
    }

    for (var j = 0; j < _roots.length; j++) walk(_roots[j]);
    renderTree(true);
    updateTocHeader(matchCount);
  };

  T.clearFilter = function () {
    if (_filterTerm) T.filter('');
  };

  T.getFilter = function () {
    return _filterTerm;
  };

  T.searchNodes = function (query, limit) {
    var maxItems = limit || 60;
    var q = (query || '').trim().toLowerCase();
    var terms = q ? q.split(/\s+/).filter(Boolean) : [];
    var out = [];

    function walk(list, trail) {
      for (var i = 0; i < list.length; i++) {
        if (out.length >= maxItems) return;
        var n = list[i];
        if (n.flags & 4) continue;
        var nextTrail = trail.concat([n.name]);
        if (n.pid >= 0 && !(n.flags & 3)) {
          var pathStr = trail.length ? trail.join(' / ') : '顶层目录';
          var matched = true;
          if (terms.length) {
            var hay = (n.name + ' ' + pathStr).toLowerCase();
            for (var t = 0; t < terms.length; t++) {
              if (hay.indexOf(terms[t]) < 0) { matched = false; break; }
            }
          }
          if (matched) {
            out.push({
              pid: n.pid,
              frag: n.frag || '',
              name: n.name,
              path: pathStr,
              flags: n.flags
            });
          }
        }
        if (n.children && n.children.length) {
          walk(n.children, nextTrail);
        }
      }
    }

    walk(_roots, []);
    return out;
  };

  T.toggleExpandTop = function () {
    var anyOpen = false;
    for (var i = 0; i < _roots.length; i++) {
      if (_roots[i].children.length && _roots[i].expanded) { anyOpen = true; break; }
    }
    for (var j = 0; j < _roots.length; j++) {
      var n = _roots[j];
      if (n.children.length) n.expanded = !anyOpen;
    }
    renderTree(!!_filterTerm);
  };

  T.setActiveNode = function (node) {
    if (_activeNode && _activeNode.domRow) _activeNode.domRow.classList.remove('active');
    _activeNode = node;
    if (node && node.domRow) node.domRow.classList.add('active');
  };

  T.revealPage = function (pid, smooth) {
    var node = _pidToNode[pid];
    if (!node) return;
    var chain = [];
    var cur = node.parent;
    while (cur) {
      chain.unshift(cur);
      cur = cur.parent;
    }
    for (var i = 0; i < chain.length; i++) {
      var p = chain[i];
      if (!p.expanded) {
        p.expanded = true;
        if (p.domArrow) p.domArrow.classList.add('open');
        if (p.dom) renderChildren(p, !!_filterTerm);
      }
    }
    T.setActiveNode(node);
    if (node.domRow && node.domRow.scrollIntoView) {
      node.domRow.scrollIntoView({ block: 'nearest', behavior: smooth ? 'smooth' : 'auto' });
    }
  };

  T.locateCurrent = function (pid) {
    if (_filterTerm) T.filter('');
    T.revealPage(pid, true);
  };
})(window);
