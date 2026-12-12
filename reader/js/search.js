(function (global) {
  'use strict';

  var R = global.CHMReader;
  var S = R.search = {};

  var RE_TOKEN = /([\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+)|([A-Za-z0-9_]+)/g;

  S.tokenize = function (text) {
    if (!text) return [];
    var out = [];
    RE_TOKEN.lastIndex = 0;
    var m;
    while ((m = RE_TOKEN.exec(text)) !== null) {
      if (m[1]) {
        var cjk = m[1];
        if (cjk.length === 1) {
          out.push(cjk);
        } else {
          for (var i = 0; i < cjk.length - 1; i++) {
            out.push(cjk.slice(i, i + 2));
          }
        }
      } else if (m[2]) {
        out.push(m[2].toLowerCase());
      }
    }
    return out;
  };

  S.tokenShard = function (tok, numShards) {
    var h = 2166136261 >>> 0;
    var i = 0;
    while (i < tok.length) {
      var cp = tok.codePointAt(i);
      h ^= cp;
      h = Math.imul(h, 16777619) >>> 0;
      i += cp > 0xffff ? 2 : 1;
    }
    return h % numShards;
  };

  function matchStringScore(candidate, qLow, terms) {
    if (!candidate) return 0;
    var low = candidate.toLowerCase();
    if (low === qLow) return 120;
    if (low.indexOf(qLow) === 0) return 75;
    if (terms.length > 1) {
      for (var i = 0; i < terms.length; i++) {
        if (low.indexOf(terms[i]) < 0) return 0;
      }
      return 52;
    }
    if (low.indexOf(qLow) > 0) return 42;
    return 0;
  }

  function applyFiltersAndScore(rawMap, scopeFilter, includeMuted) {
    var meta = R.meta;
    var St = R.state;
    var mutedCount = 0;
    var list = [];

    for (var sidStr in rawMap) {
      if (!Object.prototype.hasOwnProperty.call(rawMap, sidStr)) continue;
      var rec = rawMap[sidStr];
      var sid = Number(sidStr);
      var sec = R.getSectionInfo(sid);
      if (!sec) continue;
      var page = R.getPageInfo(sec.pid);
      if (!page) continue;
      var src = R.getSourceInfo(page.sourceId);
      if (!src) continue;

      if (scopeFilter && scopeFilter !== 'all') {
        if (scopeFilter === 'core' && src.tier !== 'core') continue;
        if (scopeFilter === 'rules' && src.tier !== 'core' && src.tier !== 'supplement' && src.tier !== 'reference') continue;
      }

      if (!includeMuted && St.isMuted(page.sourceId)) {
        mutedCount++;
        continue;
      }

      var sw = St.getSourceWeight(page.sourceId);
      if (sw <= 0) sw = 0.05; // when includeMuted=true
      var finalScore = rec.baseScore * sw;

      list.push({
        sid: sid,
        pid: sec.pid,
        anchor: sec.anchor,
        title: sec.title,
        zh: sec.zh,
        en: sec.en,
        pageTitle: page.title,
        group: page.group,
        sourceId: page.sourceId,
        sourceName: src.name,
        sourceTier: src.tier,
        sourceWeight: sw,
        matchType: rec.matchType,
        tfSum: rec.tfSum || 0,
        score: finalScore
      });
    }

    list.sort(function (a, b) {
      return b.score - a.score || a.pid - b.pid || a.sid - b.sid;
    });

    // Group/cap per page to avoid one monster/spell list flooding top results
    var perPage = {};
    var deduped = [];
    for (var i = 0; i < list.length; i++) {
      var item = list[i];
      var cnt = perPage[item.pid] || 0;
      if (cnt >= 2) continue;
      perPage[item.pid] = cnt + 1;
      deduped.push(item);
      if (deduped.length >= 100) break;
    }

    return { hits: deduped, totalRaw: list.length, mutedCount: mutedCount };
  }

  var _pageFirstSid = null;
  var _pageAncSid = null;

  function ensureSectionLookup() {
    if (_pageFirstSid) return;
    _pageFirstSid = {};
    _pageAncSid = {};
    var secs = R.meta.sections;
    for (var i = 0; i < secs.length; i++) {
      var row = secs[i];
      if (_pageFirstSid[row[0]] === undefined) _pageFirstSid[row[0]] = i;
      if (row[1]) _pageAncSid[row[0] + '|' + row[1]] = i;
    }
  }

  function seedTitleAndHhkHits(qLow, terms) {
    var meta = R.meta;
    var rawMap = {};
    for (var sid = 0; sid < meta.sections.length; sid++) {
      var sec = R.getSectionInfo(sid);
      var s1 = matchStringScore(sec.title, qLow, terms);
      var s2 = sec.zh !== sec.title ? matchStringScore(sec.zh, qLow, terms) : 0;
      var s3 = sec.en ? matchStringScore(sec.en, qLow, terms) : 0;
      var best = Math.max(s1, s2, s3);
      if (best > 0) {
        var mt = best >= 120 ? '精确词条' : (best >= 75 ? '前缀匹配' : '标题命中');
        rawMap[sid] = { baseScore: best, matchType: mt, tfSum: 0 };
      }
    }

    if (meta.hhk && meta.hhk.length) {
      ensureSectionLookup();
      for (var j = 0; j < meta.hhk.length; j++) {
        var h = meta.hhk[j];
        var hs = matchStringScore(h[0], qLow, terms);
        if (hs > 0) {
          var targetSid = (h[2] && _pageAncSid[h[1] + '|' + h[2]] !== undefined)
            ? _pageAncSid[h[1] + '|' + h[2]]
            : _pageFirstSid[h[1]];
          if (targetSid !== undefined) {
            var bonus = hs * 0.85;
            if (!rawMap[targetSid] || rawMap[targetSid].baseScore < bonus) {
              rawMap[targetSid] = { baseScore: bonus, matchType: '索引词条', tfSum: 0 };
            }
          }
        }
      }
    }
    return rawMap;
  }

  S.quickStage1 = function (query, opts) {
    opts = opts || {};
    var q = (query || '').trim();
    if (!q || !R.meta) return { hits: [], totalRaw: 0, mutedCount: 0, ms: 0 };

    var t0 = performance.now();
    var qLow = q.toLowerCase();
    var terms = qLow.split(/\s+/).filter(Boolean);
    var rawMap = seedTitleAndHhkHits(qLow, terms);
    var res = applyFiltersAndScore(rawMap, opts.scope, opts.includeMuted);
    res.ms = Math.round(performance.now() - t0);
    return res;
  };

  S.fullSearch = function (query, opts) {
    opts = opts || {};
    var q = (query || '').trim();
    if (!q || !R.meta) return Promise.resolve({ hits: [], totalRaw: 0, mutedCount: 0, ms: 0 });

    var t0 = performance.now();
    var qLow = q.toLowerCase();
    var terms = qLow.split(/\s+/).filter(Boolean);
    var rawMapSeed = seedTitleAndHhkHits(qLow, terms);

    // Collect tokens for all query terms
    var tokList = [];
    var tokSeen = {};
    for (var i = 0; i < terms.length; i++) {
      var toks = S.tokenize(terms[i]);
      for (var j = 0; j < toks.length; j++) {
        if (!tokSeen[toks[j]]) {
          tokSeen[toks[j]] = true;
          tokList.push(toks[j]);
        }
      }
    }

    if (!tokList.length) {
      var fallbackRes = applyFiltersAndScore(rawMapSeed, opts.scope, opts.includeMuted);
      fallbackRes.ms = Math.round(performance.now() - t0);
      return Promise.resolve(fallbackRes);
    }

    var numShards = R.meta.shardCount || 64;
    var shardSet = {};
    for (var k = 0; k < tokList.length; k++) {
      shardSet[S.tokenShard(tokList[k], numShards)] = true;
    }

    var shardPromises = [];
    for (var sidStr in shardSet) {
      if (Object.prototype.hasOwnProperty.call(shardSet, sidStr)) {
        shardPromises.push(R.loader.loadShard(Number(sidStr)));
      }
    }

    return Promise.all(shardPromises).then(function () {
      var rawMap = rawMapSeed;

      // Lookup posting lists for every token
      var lists = [];
      for (var t = 0; t < tokList.length; t++) {
        var tok = tokList[t];
        var shId = S.tokenShard(tok, numShards);
        var shard = R._shards[shId] || {};
        var arr = shard[tok];
        if (!arr || !arr.length) {
          // If an ASCII query token >= 3 chars had no exact match, check prefix matches in that shard?
          // Keep strict AND for multi-token; if single ASCII token >= 3 chars, allow prefix fallback
          if (tokList.length === 1 && /^[a-z0-9_]{3,}$/.test(tok)) {
            var merged = [];
            for (var key in shard) {
              if (Object.prototype.hasOwnProperty.call(shard, key) && key.indexOf(tok) === 0) {
                var sub = shard[key];
                for (var x = 0; x < sub.length; x += 2) {
                  merged.push(sub[x], sub[x + 1]);
                }
              }
            }
            if (merged.length) {
              lists.push(merged);
              continue;
            }
          }
          lists = null;
          break;
        }
        lists.push(arr);
      }

      if (lists && lists.length) {
        // Sort posting lists by length ascending for fast intersection
        lists.sort(function (a, b) { return a.length - b.length; });
        var first = lists[0];
        var acc = {};
        for (var p = 0; p < first.length; p += 2) {
          var docSid = first[p];
          var packed = first[p + 1];
          acc[docSid] = { mask: packed & 7, tf: packed >> 3 };
        }
        for (var l = 1; l < lists.length; l++) {
          var nextArr = lists[l];
          var nextAcc = {};
          for (var q2 = 0; q2 < nextArr.length; q2 += 2) {
            var d2 = nextArr[q2];
            if (acc[d2]) {
              var pk = nextArr[q2 + 1];
              nextAcc[d2] = {
                mask: acc[d2].mask | (pk & 7),
                tf: acc[d2].tf + (pk >> 3)
              };
            }
          }
          acc = nextAcc;
        }

        for (var sidStr in acc) {
          if (!Object.prototype.hasOwnProperty.call(acc, sidStr)) continue;
          var dSid = Number(sidStr);
          var info = acc[sidStr];
          var secInfo = R.getSectionInfo(dSid);
          if (!secInfo) continue;

          var fieldBonus = 0;
          if (info.mask & 2) fieldBonus += 18;
          if (info.mask & 4) fieldBonus += 14;
          var dlNorm = 1 + Math.log(1 + secInfo.bodyLen / 220);
          var bm = (Math.log(1 + info.tf) * 10) / dlNorm;
          var ftScore = 8 + fieldBonus + bm;

          if (rawMap[dSid]) {
            rawMap[dSid].baseScore += ftScore * 0.45;
            rawMap[dSid].tfSum = info.tf;
          } else {
            rawMap[dSid] = {
              baseScore: ftScore,
              matchType: (info.mask & 2) ? '标题命中' : ((info.mask & 4) ? '索引词条' : ('全文 ' + info.tf + ' 处')),
              tfSum: info.tf
            };
          }
        }
      }

      var finalRes = applyFiltersAndScore(rawMap, opts.scope, opts.includeMuted);
      finalRes.ms = Math.round(performance.now() - t0);
      return finalRes;
    });
  };

  S.extractSnippetFromCachedPage = function (hit, query) {
    var page = R.getPageInfo(hit.pid);
    if (!page) return '';
    var chunk = R._pageChunks[page.chunkId];
    if (!chunk) return '';
    var html = chunk[String(hit.pid)];
    if (!html) return '';
    var tmp = document.createElement('div');
    tmp.innerHTML = html;

    var text = '';
    if (hit.anchor) {
      var ancEl = tmp.querySelector('[id="' + hit.anchor.replace(/"/g, '\\"') + '"]');
      if (ancEl) {
        var parts = [];
        var cur = ancEl.nextElementSibling;
        while (cur && !/^H[1-6]$/.test(cur.tagName) && parts.join(' ').length < 240) {
          parts.push(cur.textContent || '');
          cur = cur.nextElementSibling;
        }
        text = parts.join(' ').replace(/\s+/g, ' ').trim();
      }
    }
    if (!text) text = (tmp.textContent || '').replace(/\s+/g, ' ').trim();
    if (!text) return '';

    var terms = (query || '').toLowerCase().split(/\s+/).filter(Boolean);
    var low = text.toLowerCase();
    var pos = -1;
    for (var i = 0; i < terms.length; i++) {
      pos = low.indexOf(terms[i]);
      if (pos >= 0) break;
    }
    var a = pos >= 0 ? Math.max(0, pos - 38) : 0;
    var b = Math.min(text.length, a + 135);
    var seg = (a > 0 ? '…' : '') + text.slice(a, b) + (b < text.length ? '…' : '');
    return R.highlightText(seg, terms);
  };

  R.highlightText = function (text, terms) {
    if (!terms || !terms.length) return R.escHtml(text);
    var low = text.toLowerCase();
    var marks = [];
    for (var i = 0; i < terms.length; i++) {
      var t = terms[i];
      if (!t) continue;
      var from = 0, p;
      while ((p = low.indexOf(t, from)) >= 0) {
        marks.push([p, p + t.length]);
        from = p + t.length;
      }
    }
    if (!marks.length) return R.escHtml(text);
    marks.sort(function (a, b) { return a[0] - b[0]; });
    var merged = [];
    for (var j = 0; j < marks.length; j++) {
      var m = marks[j];
      var last = merged[merged.length - 1];
      if (last && m[0] <= last[1]) last[1] = Math.max(last[1], m[1]);
      else merged.push([m[0], m[1]]);
    }
    var out = '', cur = 0;
    for (var k = 0; k < merged.length; k++) {
      out += R.escHtml(text.slice(cur, merged[k][0])) +
        '<mark>' + R.escHtml(text.slice(merged[k][0], merged[k][1])) + '</mark>';
      cur = merged[k][1];
    }
    return out + R.escHtml(text.slice(cur));
  };
})(window);
