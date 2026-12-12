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
      _totalCount++;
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
    if (node.flags & 1) row.title = node.name + '（原 CHM 中缺失此页面）';
    else row.title = node.name;

    row.appendChild(arrow);
    row.appendChild(label);
    wrap.appendChild(row);

    arrow.addEventListener('click', function (e) {
      if (!hasKids) return;
      e.stopPropagation();
      toggleExpand(node, filterActive);
    });

    if (!hasKids && node.pid >= 0 && !(node.flags & 3)) {
      row.draggable = true;
      row.addEventListener('dragstart', function (e) {
        R.ui.beginDrag(e, {
          kind: 'toc',
          pid: node.pid,
          anchor: node.frag || '',
          title: node.name
        }, row);
      });
    }

    row.addEventListener('click', function (e) {
      if (node.flags & 1) return;
      if (node.flags & 2) {
        if (node.frag) global.open(node.frag, '_blank', 'noopener,noreferrer');
        return;
      }
      if (node.pid >= 0) {
        R.ui.navigate(node.pid, node.frag, {
          preview: !(e.ctrlKey || e.metaKey),
          newTab: e.ctrlKey || e.metaKey,
          split: e.shiftKey
        });
        T.setActiveNode(node);
        if (global.innerWidth <= 860) R.ui.closeMobileNav();
      } else if (hasKids) {
        toggleExpand(node, filterActive);
      }
    });

    row.addEventListener('dblclick', function (e) {
      if (hasKids) {
        e.preventDefault();
        toggleExpand(node, filterActive);
        return;
      }
      if (node.pid >= 0 && !(node.flags & 3)) {
        e.preventDefault();
        R.ui.navigate(node.pid, node.frag, { newTab: true, pin: true });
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

  T.init = function (meta, container) {
    _container = container;
    _roots = buildModel(meta.toc || [], null);
    var stats = document.getElementById('tocStats');
    if (stats) {
      stats.textContent = '共 ' + _totalCount + ' 条目录 · ' + (meta.pages ? meta.pages.length : 0) + ' 页';
    }
    renderTree(false);
  };

  T.filter = function (term) {
    _filterTerm = (term || '').trim().toLowerCase();
    if (!_filterTerm) {
      renderTree(false);
      var stats = document.getElementById('tocStats');
      if (stats) stats.textContent = '共 ' + _totalCount + ' 条目录 · ' + (R.meta.pages ? R.meta.pages.length : 0) + ' 页';
      return;
    }

    var matchCount = 0;
    function walk(node) {
      if (node.flags & 4) {
        node._vis = false;
        return false;
      }
      var selfMatch = node.name.toLowerCase().indexOf(_filterTerm) >= 0;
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
    var statsEl = document.getElementById('tocStats');
    if (statsEl) statsEl.textContent = '目录匹配 ' + matchCount + ' 条';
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

  T.revealPage = function (pid) {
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
      node.domRow.scrollIntoView({ block: 'nearest' });
    }
  };
})(window);
