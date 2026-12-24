/* Overview: the quarter against the calls, the next call to review, and what is waiting for this person. */
(function (A) {
  "use strict";
  var S = A.S, D = A.D, esc = A.esc;
  function k(v) { return "$" + (v >= 1000 ? +(v / 1000).toFixed(1) + "k" : v); }

  /* every deal with a number: what the CRM holds beside what was said on its last call */
  function chart(rows) {
    var top = Math.max.apply(null, rows.map(function (r) { return Math.max(r.crm_amount || 0, r.amount || 0); }).concat([1])), step = [5000, 10000, 20000, 25000, 50000, 100000, 250000].filter(function (s) { return top / s <= 4; })[0] || Math.ceil(top / 4), max = step * Math.ceil(top / step), grid = "";
    for (var v = 0; v <= max; v += step) grid += '<span style="bottom:' + 100 * v / max + '%">' + k(v) + "</span>";
    return '<div class="chart"><div class="grid-y" aria-hidden="true">' + grid + '</div><div class="cols">' + rows.map(function (r) {
      var a = r.crm_amount || 0, b = r.amount || 0;
      return '<a class="col" href="#deals/' + r.deal + '" aria-label="' + esc(r.company) + ": CRM " + (a ? A.money(a) : "no amount") + ", calls " + (b ? A.money(b) : "no amount") + '"><span class="pair"><i class="old" style="height:' + 100 * a / max + '%"></i><i class="new" style="height:' + 100 * b / max + '%"></i></span><span class="name">' + esc(r.company.split(" ")[0]) + "</span>" +
        '<span class="tip"><b>' + esc(r.company) + "</b><span>CRM <em>" + (a ? A.money(a) : "none") + "</em></span><span>Calls <em>" + (b ? A.money(b) : "none") + "</em></span></span></a>";
    }).join("") + "</div></div>";
  }
  A.ring = function (score, level, size) {
    var c = 2 * Math.PI * 15.5;
    return '<span class="ring ' + level + (size ? " " + size : "") + '" role="img" aria-label="Risk ' + score + ' of 100"><svg viewBox="0 0 36 36" aria-hidden="true"><circle cx="18" cy="18" r="15.5"/><circle class="v" cx="18" cy="18" r="15.5" stroke-dasharray="' + (c * score / 100).toFixed(1) + " " + c.toFixed(1) + '"/></svg><b>' + score + "</b></span>";
  };
  function hero(open, wait, f) {
    if (A.can("call.approve_big") && wait.length) {
      var w = wait[0];
      return '<section class="card hero"><span class="badge">Waiting for you</span><h2>' + esc(S.crm[w.c.deal].company) + '</h2><p class="big">' + A.change_(w.i) + '</p><p>' + A.FIELD[w.i.field] + ", from " + esc(A.first(w.i.decided_by)) + '</p><a class="btn" href="#approvals">Open approvals' + A.icon("arrow-right") + "</a></section>";
    }
    var next = open.filter(function (c) { return A.mine(c.deal, "call.review"); })[0];
    if (next) {
      var p = A.progress(next), amt = next.items.filter(function (i) { return i.field === "amount" && i.to; })[0];
      return '<section class="card hero"><span class="badge">Next to review</span><h2>' + esc(next.title) + '</h2><p class="big">' + (amt ? A.change_(amt) : A.words(p.open, "proposal")) + "</p><p>" + A.words(p.open, "proposal") + (p.fix ? ", " + p.fix + " to fix" : "") + '</p><div class="wave" aria-hidden="true">' + A.wave(next, 64) + '</div><a class="btn" href="#call/' + next.id + '">Review the call' + A.icon("arrow-right") + "</a></section>";
    }
    return '<section class="card hero"><span class="badge">' + esc(D.quarter.name) + '</span><h2>The calls support</h2><p class="big"><b>' + A.money(f.total.won + f.total.backed) + "</b></p><p>of " + A.money(f.total.target) + '</p><a class="btn" href="#forecast">Open the forecast' + A.icon("arrow-right") + "</a></section>";
  }
  function todo(icon, cls, title, sub, href, act) { return '<li><span class="tile ' + cls + '">' + A.icon(icon) + '</span><div class="two"><b>' + title + "</b><small>" + sub + '</small></div><a class="btn sm" href="' + href + '" aria-label="' + act + ": " + title.replace(/<[^>]+>/g, "") + '">' + act + "</a></li>"; }

  A.views.home = function () {
    var seen = S.calls.filter(function (c) { return A.sees(c.deal, c.id); }), open = seen.filter(function (c) { return A.status(c) === "review"; }).sort(function (a, b) { return A.progress(b).fix - A.progress(a).fix || (a.at < b.at ? -1 : 1); });
    var f = A.forecast([]), t = f.total, risks = A.risk(), wait = A.waiting(), fix = 0, late = [], money = f.rows.filter(function (r) { return !r.closed && (r.crm_amount || r.amount); });
    open.forEach(function (c) { fix += A.progress(c).fix; });
    risks.forEach(function (r) { A.deal(r.deal).promises.forEach(function (p) { if (p.ours && (p.state === "broken" || p.state === "overdue")) late.push({ d: r.deal, p: p }); }); });
    late.sort(function (a, b) { return b.p.late - a.p.late; });
    var high = risks.filter(function (r) { return r.level === "high"; }), sumHigh = high.reduce(function (a, r) { return a + (r.amount || 0); }, 0), gap = t.rep - t.backed;
    if (!risks.length) return A.paint(A.head("Overview") + A.empty("Nothing here yet", "Calls you were on, and calls on your deals, show up here.", "", "phone-call"));

    var h = A.head("Overview", A.dow(D.today)) + '<div class="grid g4">' +
      A.kpi("Calls to review", open.length, fix ? A.badge(fix + " to fix", "bad") : "", "a1", "#calls") +
      A.kpi("Our late promises", late.length, late.length && late[0].p.late ? A.badge("Up to " + A.words(late[0].p.late, "day"), "bad") : A.badge("All on time", "good"), "bad", "#deals/promises") +
      A.kpi("Reps commit", A.money(t.rep), gap > 0 ? A.badge(A.money(gap) + " not backed", "warn") : A.badge("Backed by calls", "good"), "a2", "#forecast") +
      A.kpi("High-risk deals", high.length, sumHigh ? A.badge(A.money(sumHigh), "bad") : "", "warn", "#deals") + "</div>";
    var said = money.reduce(function (a, r) { return a + (r.amount || 0); }, 0), crm = money.reduce(function (a, r) { return a + (r.crm_amount || 0); }, 0), d = said - crm;
    h += '<div class="grid g-side"><section class="card"><div class="card-head"><div><p class="muted">Open deals, as said on the calls</p><p class="value">' + A.money(said) + "</p></div>" + (d ? '<div class="end">' + A.badge(A.money(Math.abs(d)) + (d > 0 ? " above the CRM" : " below the CRM"), d > 0 ? "good" : "bad", d > 0 ? "arrow-up-right" : "arrow-down-right") + "</div>" : "") + "</div>" + chart(money) + '<p class="legend"><span class="old">In the CRM</span><span class="new">On the calls</span></p></section>' + hero(open, wait, f) + "</div>";

    var list = [];
    if (A.can("call.approve_big")) wait.forEach(function (x) { list.push(todo("stamp", "warn", esc(S.crm[x.c.deal].company) + ": " + A.FIELD[x.i.field].toLowerCase(), "Sent by " + esc(A.first(x.i.decided_by)), "#approvals", "Approve")); });
    seen.filter(function (c) { return A.status(c) === "ready" && A.mine(c.deal, "call.sync"); }).forEach(function (c) { list.push(todo("refresh-cw", "good", esc(c.title), "Every proposal is decided", "#call/" + c.id, "Sync")); });
    late.slice(0, 3).forEach(function (x) { list.push(todo("handshake", "bad", esc(x.p.text), esc(S.crm[x.d].company) + (x.p.late ? ", " + A.words(x.p.late, "day") + " late" : ""), "#deals/" + x.d + "/brief", "Prep")); });
    open.filter(function (c) { return A.mine(c.deal, "call.review"); }).forEach(function (c) { var p = A.progress(c); list.push(todo("phone-call", "", esc(c.title), A.words(p.open, "proposal") + (p.fix ? ", " + p.fix + " to fix" : ""), "#call/" + c.id, "Review")); });
    h += '<div class="grid g-half">' + A.card("list-checks", "Needs you", list.length ? '<ul class="list">' + list.slice(0, 5).join("") + "</ul>" : '<p class="none">Nothing is waiting for ' + esc(A.first(S.user)) + ".</p>", "") +
      A.card("triangle-alert", "Risk", '<ul class="list">' + risks.filter(function (r) { return r.signals.length; }).slice(0, 5).map(function (r) {
        return '<li><a href="#deals/' + r.deal + '">' + A.ring(r.score, r.level) + '<span class="two"><b>' + esc(r.company) + "</b><small>" + esc(r.signals[0].text) + "</small></span>" + A.icon("chevron-right") + "</a></li>";
      }).join("") + "</ul>") + "</div>";
    A.paint(h);
  };
})(App);
