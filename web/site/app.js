/* techdeal front end: shows the data the server builds once a day. No libraries. */
(function () {
  "use strict";
  var DATA = "/data/";
  var PAGE = 40;
  var $ = function (id) { return document.getElementById(id); };
  var state = { meta: null, cat: null, data: null, sel: {}, deals: {}, shops: null, q: "", sort: "price", shown: PAGE };
  var shopInfo = {};

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function money(v) {
    if (v == null) return "";
    var whole = Math.abs(v - Math.round(v)) < 0.005;
    return v.toLocaleString("en-US", { minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2 }) + " ₾";
  }
  function getJSON(path) {
    return fetch(DATA + path, { cache: "no-cache" }).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    });
  }
  function shop(id) { return shopInfo[id] || { name: id, color: "#374151", dash: "" }; }
  function fmtDay(d, withYear) {
    var dt = new Date(d + "T00:00:00");
    return dt.toLocaleDateString("en-GB", withYear ? { day: "numeric", month: "short", year: "numeric" } : { day: "numeric", month: "short" });
  }

  /* ---------- start ---------- */
  getJSON("meta.json").then(function (meta) {
    state.meta = meta;
    (meta.shops || []).forEach(function (s) { shopInfo[s.id] = s; });
    if (!meta.categories || !meta.categories.length) return showEmpty();
    if (meta.updated) $("updated").textContent = "Prices updated " + new Date(meta.updated).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    $("tabs").innerHTML = meta.categories.map(function (c) {
      return '<a href="#' + esc(c.id) + '" data-cat="' + esc(c.id) + '">' + esc(c.name) + '<span class="n">' + c.count + "</span></a>";
    }).join("");
    window.addEventListener("hashchange", route);
    route();
  }).catch(showEmpty);

  function showEmpty() {
    $("title").textContent = "Prices are on their way";
    $("rows").innerHTML = '<tr><td colspan="8" class="empty">The first daily price check has not finished yet. It starts automatically and takes about an hour; refresh this page later.</td></tr>';
  }

  function route() {
    var id = location.hash.slice(1);
    var cats = state.meta.categories;
    var cat = cats.filter(function (c) { return c.id === id; })[0] || cats[0];
    if (state.cat === cat.id && state.data) return;
    state.cat = cat.id;
    state.sel = {}; state.deals = {}; state.shops = null; state.shown = PAGE;
    Array.prototype.forEach.call($("tabs").children, function (a) {
      if (a.dataset.cat === cat.id) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    $("title").textContent = cat.name + ": cheapest first";
    document.title = cat.name + " – techdeal";
    $("rows").innerHTML = '<tr><td colspan="8" class="empty">Loading…</td></tr>';
    getJSON(cat.id + ".json").then(function (data) {
      state.data = data;
      var shops = {};
      data.items.forEach(function (it) { it.offers.forEach(function (o) { shops[o.shop] = 1; }); });
      state.allShops = Object.keys(shops).sort(function (a, b) { return shop(a).name.localeCompare(shop(b).name); });
      state.shops = new Set(state.allShops);
      renderFilters();
      render();
    }).catch(showEmpty);
  }

  /* ---------- filters ---------- */
  var DEALS = [
    { key: "stock", label: "In stock" },
    { key: "real", label: "Real discount" },
    { key: "low90", label: "Lowest in 90 days" }
  ];

  function chip(group, value, label, on, count) {
    return '<button type="button" class="chip" data-g="' + esc(group) + '" data-v="' + esc(value) + '" aria-pressed="' + (on ? "true" : "false") + '">' +
      esc(label) + (count != null ? "<small>" + count + "</small>" : "") + "</button>";
  }

  function renderFilters() {
    var d = state.data, html = "";
    html += '<div class="fgroup"><span>Deals</span><div class="fopts">' + DEALS.map(function (x) {
      return chip("_deal", x.key, x.label, !!state.deals[x.key]);
    }).join("") + "</div></div>";
    if (state.allShops.length > 1) {
      html += '<div class="fgroup"><span>Shops</span><div class="fopts">' + state.allShops.map(function (s) {
        return chip("_shop", s, shop(s).name, state.shops.has(s));
      }).join("") + "</div></div>";
    }
    d.filters.forEach(function (f) {
      var sel = state.sel[f.key] || new Set();
      html += '<div class="fgroup"><span>' + esc(f.label) + '</span><div class="fopts">' + f.options.map(function (o) {
        return chip(f.key, o.value, o.value, sel.has(o.value), o.count);
      }).join("") + "</div></div>";
    });
    $("filters").innerHTML = html;
    renderActive();
  }

  $("filters").addEventListener("click", function (e) {
    var b = e.target.closest(".chip");
    if (!b) return;
    var g = b.dataset.g, v = b.dataset.v;
    if (g === "_deal") state.deals[v] = !state.deals[v];
    else if (g === "_shop") {
      if (state.shops.has(v)) { if (state.shops.size > 1) state.shops.delete(v); } else state.shops.add(v);
    } else {
      var s = state.sel[g] || (state.sel[g] = new Set());
      if (s.has(v)) s.delete(v); else s.add(v);
    }
    state.shown = PAGE;
    renderFilters();
    render();
  });

  function renderActive() {
    var parts = [], n = 0;
    DEALS.forEach(function (x) { if (state.deals[x.key]) { n++; parts.push(['_deal', x.key, x.label]); } });
    if (state.shops && state.shops.size < state.allShops.length) {
      state.allShops.forEach(function (s) { if (!state.shops.has(s)) { n++; parts.push(["_shop", s, "No " + shop(s).name]); } });
    }
    Object.keys(state.sel).forEach(function (k) {
      state.sel[k].forEach(function (v) { n++; parts.push([k, v, v]); });
    });
    $("active").innerHTML = parts.map(function (p) {
      return '<button type="button" class="chip-x" data-g="' + esc(p[0]) + '" data-v="' + esc(p[1]) + '" aria-label="Remove filter ' + esc(p[2]) + '">' + esc(p[2]) + "</button>";
    }).join("") + (n ? '<button type="button" class="clear" id="clear">Clear all</button>' : "");
    $("filter-count").hidden = !n;
    $("filter-count").textContent = n;
  }

  $("active").addEventListener("click", function (e) {
    if (e.target.id === "clear") { state.sel = {}; state.deals = {}; state.shops = new Set(state.allShops); }
    else {
      var b = e.target.closest(".chip-x");
      if (!b) return;
      var g = b.dataset.g, v = b.dataset.v;
      if (g === "_deal") state.deals[v] = false;
      else if (g === "_shop") state.shops.add(v);
      else state.sel[g].delete(v);
    }
    state.shown = PAGE;
    renderFilters();
    render();
  });

  $("filter-toggle").addEventListener("click", function () {
    var open = $("filters").hidden;
    $("filters").hidden = !open;
    this.setAttribute("aria-expanded", open ? "true" : "false");
  });
  var qTimer;
  $("q").addEventListener("input", function () {
    clearTimeout(qTimer);
    var v = this.value;
    qTimer = setTimeout(function () { state.q = v.trim().toLowerCase(); state.shown = PAGE; render(); }, 150);
  });
  $("sort").addEventListener("change", function () { state.sort = this.value; render(); });
  $("more").addEventListener("click", function () { state.shown += PAGE; render(); });

  /* ---------- list ---------- */
  function visible() {
    var words = state.q.split(/\s+/).filter(Boolean);
    var out = [];
    state.data.items.forEach(function (it) {
      var offers = it.offers.filter(function (o) { return state.shops.has(o.shop); });
      if (!offers.length) return;
      for (var k in state.sel) {
        if (state.sel[k].size && !state.sel[k].has(it.specs[k])) return;
      }
      var inStock = offers.filter(function (o) { return o.stock !== false; });
      var best = (inStock[0] || offers[0]);
      var bestFull = best.shop === it.best.shop ? it.best : { shop: best.shop, price: best.price, old: best.old, url: best.url,
        discount: best.old && best.old > best.price ? Math.round((best.old - best.price) / best.old * 100) : null, real: null };
      if (state.deals.stock && !inStock.length) return;
      if (state.deals.real && !(bestFull.discount && bestFull.real === true)) return;
      if (state.deals.low90 && !it.low90) return;
      if (words.length) {
        var hay = (it.name + " " + (it.code || "") + " " + it.line).toLowerCase();
        for (var i = 0; i < words.length; i++) if (hay.indexOf(words[i]) < 0) return;
      }
      out.push({ it: it, offers: offers, best: bestFull });
    });
    var s = state.sort;
    out.sort(function (a, b) {
      if (s === "price-desc") return b.best.price - a.best.price;
      if (s === "discount") return (b.best.discount || 0) - (a.best.discount || 0) || a.best.price - b.best.price;
      if (s === "shops") return b.offers.length - a.offers.length || a.best.price - b.best.price;
      return a.best.price - b.best.price;
    });
    return out;
  }

  function render() {
    var list = visible();
    var total = state.data.items.length;
    $("result-count").textContent = list.length === total ? total + " devices" : list.length + " of " + total + " devices";
    if (!list.length) {
      $("rows").innerHTML = '<tr><td colspan="8" class="empty">Nothing matches these filters.</td></tr>';
      $("more").hidden = true;
      return;
    }
    $("rows").innerHTML = list.slice(0, state.shown).map(row).join("");
    $("more").hidden = list.length <= state.shown;
  }

  function stockTag(s) {
    if (s === true) return '<span class="st st-in">In stock</span>';
    if (s === false) return '<span class="st st-out">Out</span>';
    return '<span class="st st-unk" title="The shop does not show stock on its list page">Ask</span>';
  }

  function row(r, i) {
    var it = r.it, b = r.best;
    var badges = "";
    if (b.discount) badges += '<span class="b b-disc">−' + b.discount + "%</span>";
    if (it.low90) badges += '<span class="b b-low">Lowest in 90 days</span>';
    if (b.discount && b.real === false) badges += '<span class="b b-fake" title="This shop sold it cheaper in the last 30 days">Not a real discount</span>';
    var offers = r.offers.map(function (o) {
      var sh = shop(o.shop);
      return '<li><span class="dot" style="background:' + sh.color + '"></span><a href="' + esc(o.url) + '" target="_blank" rel="noopener nofollow">' +
        esc(sh.name) + '</a><span class="p">' + money(o.price) + "</span>" + stockTag(o.stock) + "</li>";
    }).join("");
    var rating = it.ratings && it.ratings.length ? it.ratings.map(function (x) {
      return '<div><b>' + x.score + (x.max === 100 ? "%" : "/" + x.max) + "</b> " + esc(x.site) + "</div>";
    }).join("") : '<span class="dash" title="Expert ratings are being added">—</span>';
    var ref = it.ref ? "<b>$" + it.ref.price_usd + "</b>" : '<span class="dash" title="Reference prices are being added">—</span>';
    return "<tr>" +
      '<td class="c-n">' + (i + 1) + "</td>" +
      '<th scope="row" class="c-dev" style="font-weight:400"><span class="dev-name">' + esc(it.name) + "</span>" +
      (it.line ? '<span class="dev-line">' + esc(it.line) + "</span>" : "") +
      (it.code && it.name.toUpperCase().replace(/[^A-Z0-9]/g, "").indexOf(it.code) < 0 ? '<span class="dev-code">' + esc(it.code) + "</span>" : "") + "</th>" +
      '<td class="c-best" data-label="Best price"><div class="price">' + money(b.price) + "</div>" +
      (b.old ? '<s class="old">' + money(b.old) + "</s>" : "") +
      (badges ? '<div class="badges">' + badges + "</div>" : "") +
      '<a class="shop-link" href="' + esc(b.url) + '" target="_blank" rel="noopener nofollow">' + esc(shop(b.shop).name) + " →</a></td>" +
      '<td class="c-shops" data-label="Shops & stock"><ul class="offers">' + offers + "</ul></td>" +
      '<td class="c-hist" data-label="Price history">' + spark(it) + "</td>" +
      '<td class="c-rate" data-label="Expert rating">' + rating + "</td>" +
      '<td class="c-ref ref" data-label="Reference price">' + ref + "</td>" +
      '<td class="c-vs ref" data-label="vs US"><span class="dash">—</span></td>' +
      "</tr>";
  }

  /* ---------- charts ---------- */
  function paths(series, n, x0, x1, y0, y1, lo, hi) {
    var out = {};
    var span = hi - lo || 1;
    Object.keys(series).forEach(function (s) {
      var d = "", pen = false;
      series[s].forEach(function (v, i) {
        if (v == null) { pen = false; return; }
        var x = n > 1 ? x0 + (x1 - x0) * i / (n - 1) : (x0 + x1) / 2;
        var y = y1 - (y1 - y0) * (v - lo) / span;
        d += (pen ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1);
        pen = true;
      });
      out[s] = d;
    });
    return out;
  }
  function range(series) {
    var lo = Infinity, hi = -Infinity;
    Object.keys(series).forEach(function (s) {
      series[s].forEach(function (v) { if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); } });
    });
    if (lo === Infinity) return null;
    var pad = Math.max((hi - lo) * 0.12, hi * 0.01);
    return [lo - pad, hi + pad];
  }
  function lineSvg(series, w, h, padX, padY, lo, hi, width) {
    var n = 0;
    Object.keys(series).forEach(function (s) { n = Math.max(n, series[s].length); });
    var p = paths(series, n, padX, w - padX, padY, h - padY, lo, hi);
    return Object.keys(p).map(function (s) {
      var sh = shop(s);
      return '<path d="' + p[s] + '" fill="none" stroke="' + sh.color + '" stroke-width="' + width + '" stroke-linejoin="round" stroke-linecap="round"' +
        (sh.dash ? ' stroke-dasharray="' + sh.dash + '"' : "") + "/>";
    }).join("");
  }

  function spark(it) {
    var series = it.spark || {};
    var pts = 0;
    Object.keys(series).forEach(function (s) { series[s].forEach(function (v) { if (v != null) pts++; }); });
    var label = it.historyDays > 1 ? "Open chart · " + it.historyDays + " days" : "History starts today";
    var r = range(series);
    var svg = r && pts > 1 ? '<svg viewBox="0 0 200 48" preserveAspectRatio="none" aria-hidden="true"><line x1="0" y1="47" x2="200" y2="47" stroke="#e3e6eb"/>' +
      lineSvg(series, 200, 48, 2, 4, r[0], r[1], 2) + "</svg>" :
      '<svg viewBox="0 0 200 48" aria-hidden="true"><line x1="0" y1="47" x2="200" y2="47" stroke="#e3e6eb"/></svg>';
    return '<button type="button" class="spark" data-id="' + it.id + '" aria-label="Price history of ' + esc(it.name) + '">' + svg + "<small>" + label + "</small></button>";
  }

  $("rows").addEventListener("click", function (e) {
    var b = e.target.closest(".spark");
    if (b) openChart(+b.dataset.id);
  });

  var chart = { item: null, hist: null, days: 90, hidden: {} };

  function openChart(id) {
    var it = state.data.items.filter(function (x) { return x.id === id; })[0];
    if (!it) return;
    chart.item = it; chart.hidden = {}; chart.hist = null;
    $("m-title").textContent = it.name;
    $("m-sub").textContent = "Lowest price per shop, each day. Best today: " + money(it.best.price) + " at " + shop(it.best.shop).name + ".";
    $("m-chart").innerHTML = '<p class="sub">Loading…</p>';
    $("m-legend").innerHTML = "";
    $("m-foot").textContent = "";
    $("modal").hidden = false;
    document.body.style.overflow = "hidden";
    $("m-close").focus();
    getJSON("history/" + id + ".json").then(function (h) {
      chart.hist = h;
      // shops on the chart by default: the three cheapest today
      var top = it.offers.slice(0, 3).map(function (o) { return o.shop; });
      Object.keys(h.shops).forEach(function (s) { if (top.indexOf(s) < 0) chart.hidden[s] = true; });
      drawChart();
    }).catch(function () { $("m-chart").innerHTML = '<p class="sub">No history yet for this device.</p>'; });
  }

  function closeChart() {
    $("modal").hidden = true;
    document.body.style.overflow = "";
  }
  $("m-close").addEventListener("click", closeChart);
  $("modal").addEventListener("click", function (e) { if (e.target === this) closeChart(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !$("modal").hidden) closeChart(); });
  $("m-range").addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) return;
    chart.days = +b.dataset.days;
    Array.prototype.forEach.call(this.children, function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
    drawChart();
  });
  $("m-legend").addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) return;
    chart.hidden[b.dataset.shop] = !chart.hidden[b.dataset.shop];
    drawChart();
  });

  function niceTicks(lo, hi, count) {
    var step = (hi - lo) / count;
    var mag = Math.pow(10, Math.floor(Math.log10(step)));
    var norm = step / mag;
    step = (norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10) * mag;
    var out = [];
    for (var v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v);
    return out;
  }

  function drawChart() {
    var h = chart.hist, it = chart.item;
    if (!h) return;
    // legend
    $("m-legend").innerHTML = Object.keys(h.shops).map(function (s) {
      var sh = shop(s);
      return '<button type="button" data-shop="' + esc(s) + '" aria-pressed="' + (chart.hidden[s] ? "false" : "true") + '">' +
        '<svg viewBox="0 0 26 8" aria-hidden="true"><line x1="1" y1="4" x2="25" y2="4" stroke="' + sh.color + '" stroke-width="3"' +
        (sh.dash ? ' stroke-dasharray="' + sh.dash + '"' : "") + "/></svg>" + esc(sh.name) + "</button>";
    }).join("");

    // full calendar of days in the range (missing days stay empty)
    var lastDay = h.days[h.days.length - 1];
    var end = new Date(lastDay + "T00:00:00");
    var days = [];
    for (var i = chart.days - 1; i >= 0; i--) {
      var d = new Date(end); d.setDate(d.getDate() - i);
      days.push(d.toISOString().slice(0, 10));
    }
    var idx = {}; h.days.forEach(function (d, i) { idx[d] = i; });
    var series = {};
    Object.keys(h.shops).forEach(function (s) {
      if (chart.hidden[s]) return;
      series[s] = days.map(function (d) { return idx[d] != null ? h.shops[s][idx[d]] : null; });
    });
    var r = range(series);
    var W = 920, H = 320, L = 70, R = 14, T = 14, B = 34;
    if (!r) { $("m-chart").innerHTML = '<p class="sub">No prices in this period for the selected shops.</p>'; return; }
    var ticks = niceTicks(r[0], r[1], 4);
    var grid = ticks.map(function (v) {
      var y = (H - B) - (H - B - T) * (v - r[0]) / (r[1] - r[0]);
      return '<line x1="' + L + '" y1="' + y.toFixed(1) + '" x2="' + (W - R) + '" y2="' + y.toFixed(1) + '" stroke="#eef0f3"/>' +
        '<text x="' + (L - 8) + '" y="' + (y + 4).toFixed(1) + '" text-anchor="end" font-size="12" fill="#5b6270">' + Math.round(v).toLocaleString("en-US") + " ₾</text>";
    }).join("");
    var nx = Math.min(6, days.length);
    var xl = "";
    for (var k = 0; k < nx; k++) {
      var j = Math.round(k * (days.length - 1) / (nx - 1 || 1));
      var x = L + (W - L - R) * j / (days.length - 1 || 1);
      xl += '<text x="' + x.toFixed(1) + '" y="' + (H - 10) + '" text-anchor="' + (k === 0 ? "start" : k === nx - 1 ? "end" : "middle") + '" font-size="12" fill="#5b6270">' + fmtDay(days[j]) + "</text>";
    }
    var p = paths(series, days.length, L, W - R, T, H - B, r[0], r[1]);
    var lines = Object.keys(p).map(function (s) {
      var sh = shop(s);
      return '<path d="' + p[s] + '" fill="none" stroke="' + sh.color + '" stroke-width="2.5" stroke-linejoin="round"' + (sh.dash ? ' stroke-dasharray="' + sh.dash + '"' : "") + "/>";
    }).join("");
    $("m-chart").innerHTML = '<svg id="big" viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Price history chart">' + grid + xl + lines +
      '<line id="cross" x1="0" x2="0" y1="' + T + '" y2="' + (H - B) + '" stroke="#14161a" stroke-width="1" visibility="hidden"/><g id="dots"></g>' +
      '<rect x="' + L + '" y="' + T + '" width="' + (W - L - R) + '" height="' + (H - B - T) + '" fill="transparent"/></svg><div class="tip" id="tip" hidden></div>';

    // summary under the chart
    var foot = [];
    Object.keys(series).forEach(function (s) {
      var vals = series[s].filter(function (v) { return v != null; });
      if (!vals.length) return;
      foot.push(shop(s).name + ": " + money(Math.min.apply(null, vals)) + " – " + money(Math.max.apply(null, vals)));
    });
    $("m-foot").textContent = "Lowest – highest in this period · " + foot.join(" · ") +
      (h.days.length < chart.days ? " · Prices are being recorded since " + fmtDay(h.days[0], true) + "." : "");

    // interaction: hover / touch shows every shop's price that day
    var svg = $("big"), tip = $("tip"), cross = $("cross"), dots = $("dots");
    function at(evt) {
      var box = svg.getBoundingClientRect();
      var px = (evt.clientX - box.left) / box.width * W;
      var j = Math.round((px - L) / (W - L - R) * (days.length - 1));
      j = Math.max(0, Math.min(days.length - 1, j));
      var x = L + (W - L - R) * j / (days.length - 1 || 1);
      var rowsHtml = "", dotHtml = "", any = false;
      Object.keys(series).sort(function (a, b) { return (series[a][j] || 1e12) - (series[b][j] || 1e12); }).forEach(function (s) {
        var v = series[s][j];
        if (v == null) return;
        any = true;
        var y = (H - B) - (H - B - T) * (v - r[0]) / (r[1] - r[0]);
        dotHtml += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="4.5" fill="#fff" stroke="' + shop(s).color + '" stroke-width="2.5"/>';
        rowsHtml += '<div><i style="background:' + shop(s).color + '"></i>' + esc(shop(s).name) + ": " + money(v) + "</div>";
      });
      cross.setAttribute("x1", x); cross.setAttribute("x2", x);
      cross.setAttribute("visibility", "visible");
      dots.innerHTML = dotHtml;
      tip.innerHTML = "<b>" + fmtDay(days[j], true) + "</b>" + (any ? rowsHtml : "<div>No prices this day</div>");
      tip.hidden = false;
      var left = x / W * box.width;
      var tw = tip.offsetWidth;
      left = Math.max(tw / 2, Math.min(box.width - tw / 2, left));
      tip.style.left = left + "px";
      tip.style.top = "4px";
    }
    svg.addEventListener("pointermove", at);
    svg.addEventListener("pointerdown", at);
    svg.addEventListener("pointerleave", function () { tip.hidden = true; cross.setAttribute("visibility", "hidden"); dots.innerHTML = ""; });
  }
})();
