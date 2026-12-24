/* Deals, forecast, approvals and search. */
(function (A) {
  "use strict";
  var S = A.S, D = A.D, R = A.R, V = A.V, esc = A.esc;
  var CAT = { commit: "Commit", best: "Best case", pipeline: "Pipeline", omitted: "Leave out", later: "Next quarter" };
  var CHECK = { price: "Price said", date: "Date in " + D.quarter.name.slice(0, 2), signer: "Signer on a call", yes: "Said yes", promises: "Promises kept", rival: "No rival" };
  var ROLE = { signer: "Signs", sponsor: "Sponsor", evaluator: "Evaluates", user: "Uses it", legal: "Legal" };
  var FACT = { price: "Price", budget: "Their budget", sign_by: "Signing date", sites: "Sites", dso: "Days to collect" };
  var STANCE = { "for": "in favour", against: "against", unsure: "undecided" };
  var RISK = { high: "High risk", medium: "Some risk", low: "On track" };
  var fact = function (k, v) { return k === "price" || k === "budget" ? A.money(v) : k === "sign_by" ? A.day(v) : v; };

  /* ---------- promises */
  A.promiseState = function (p) {
    var word = { kept: "Kept", broken: p.ours ? "Not kept, they asked again" : "Not kept", overdue: "Overdue by " + A.words(p.late, "day"), moved: "Moved", open: p.due ? "Due " + A.day(p.due) : "Open" }[p.state];
    if (p.state === "broken" && !p.evidence) word = "Not kept";
    return '<p class="small"><span class="st ' + p.state + '">' + word + "</span>" + (p.marked_by ? ", marked by " + esc(A.first(p.marked_by)) : p.evidence ? ", " + A.at(p.evidence) : "") + "</p>";
  };
  function promiseRow(deal, p, axis) {
    var may = A.mine(deal, "deal.edit"), h = '<li class="promise"><div><p class="chg"><b>' + esc(p.text) + '</b></p><p class="small">' + esc(A.name(p.by)) + ", " + A.at({ call: p.call, line: p.line }, A.day(p.at)) + "</p></div>";
    if (axis) {
      var end = p.evidence ? A.call(p.evidence.call).at : D.today, a = axis(p.at), b = axis(end), due = p.due && axis(p.due);
      h += '<div class="track" aria-hidden="true"><i class="' + p.state + '" style="left:' + a + "%;width:" + Math.max(0, b - a) + '%"></i><b style="left:' + a + '%"></b>' + (due != null ? '<u style="left:' + due + '%"></u>' : "") + '<b class="end ' + p.state + '" style="left:' + b + '%"></b></div>';
    }
    h += "<div>" + A.promiseState(p) + "</div>";
    if (may) h += '<div class="row">' + (p.marked_by ? A.btn("Use the calls", "mark", { id: p.id, arg: "", cls: "quiet" }) : (p.state === "kept" ? "" : A.btn("Kept", "mark", { aria: "Mark as kept: " + p.text, id: p.id, arg: "kept", cls: "quiet" })) + (p.state === "broken" ? "" : A.btn("Not kept", "mark", { aria: "Mark as not kept: " + p.text, id: p.id, arg: "broken", cls: "quiet" }))) + "</div>";
    return h + "</li>";
  }
  A.acts.mark = function (id, arg) {
    var deal = A.call(id.replace(/-p\d+$/, "")).deal;
    A.change(deal, arg === "kept" ? "Marked as kept" : arg ? "Marked as not kept" : "Back to what the calls show", function (st) { if (arg) st.marks[id] = { state: arg, by: S.user, at: D.today }; else delete st.marks[id]; });
    A.render();
  };

  /* ---------- deals */
  function dealList(risks, cur) {
    var late = 0; risks.forEach(function (r) { A.deal(r.deal).promises.forEach(function (p) { if (p.ours && (p.state === "broken" || p.state === "overdue")) late++; }); });
    return '<nav class="side" aria-label="Deals" data-scroll="deals"><ul><li><a href="#deals/promises"' + (cur === "promises" ? ' aria-current="page"' : "") + "><b>Open promises</b><span>" + (late ? '<span class="bad">' + late + " of ours late</span>" : "None of ours late") + "</span></a></li></ul><h2>Deals</h2><ul>" + risks.map(function (r) {
      return '<li><a href="#deals/' + r.deal + '"' + (r.deal === cur ? ' aria-current="page"' : "") + "><b>" + esc(r.company) + '</b><span class="lv ' + r.level + '">' + RISK[r.level] + "</span><span>" + esc(r.stage) + (r.amount ? ", " + A.money(r.amount) : "") + "</span></a></li>";
    }).join("") + "</ul></nav>";
  }
  A.views.deals = function (parts) {
    var risks = A.risk(), wide = matchMedia("(min-width:1024px)").matches, id = parts[1];
    if (!risks.length) return A.paint(A.empty("No deals to show", "Deals you own, or whose calls you were on, show up here."));
    if (!id && !wide) return A.paint('<h1 class="hide">Deals</h1><div class="desk only">' + dealList(risks, null) + "</div>");
    id = id || risks[0].deal;
    var main = id === "promises" ? allPromises(risks) : risks.some(function (r) { return r.deal === id; }) ? dealView(id, risks.filter(function (r) { return r.deal === id; })[0])
      : A.empty("This deal isn't available", "It doesn't exist, or " + esc(A.first(S.user)) + " can't open it.");
    A.paint('<div class="desk two">' + dealList(risks, id) + '<div class="tabs"><a href="#deals">All deals</a></div><div class="page" data-scroll="deal-' + esc(id) + '">' + main + "</div></div>");
  };
  function allPromises(risks) {
    var rows = [];
    risks.forEach(function (r) { A.deal(r.deal).promises.forEach(function (p) { if (p.state !== "kept" && p.state !== "moved") rows.push({ d: r.deal, p: p }); }); });
    var rank = { broken: 0, overdue: 1, open: 2 };
    rows.sort(function (a, b) { return rank[a.p.state] - rank[b.p.state] || ((a.p.due || "9") < (b.p.due || "9") ? -1 : 1); });
    var part = function (ours, title) {
      var l = rows.filter(function (x) { return x.p.ours === ours; });
      return "<section><h2>" + title + "</h2>" + (l.length ? '<ul class="plist flat">' + l.map(function (x) { return promiseRow(x.d, x.p).replace('<p class="small">', '<p class="small"><a href="#deals/' + x.d + '">' + esc(S.crm[x.d].company) + "</a>, "); }).join("") + "</ul>" : '<p class="small">Nothing open.</p>') + "</section>";
    };
    return '<header><h1 id="h" tabindex="-1">Open promises</h1></header>' + part(true, "Ours") + part(false, "Theirs");
  }
  function dealView(id, risk) {
    var v = A.deal(id), deal = S.crm[id], may = A.mine(id, "deal.edit"), st = S.states[id], f = A.forecast([]).rows.filter(function (r) { return r.deal === id; })[0];
    var h = '<header><h1 id="h" tabindex="-1">' + esc(deal.name) + '</h1><p class="facts"><span>' + esc(A.name(deal.owner)) + "</span><span>" + esc(deal.stage) + "</span><span>" + (deal.amount ? A.money(deal.amount) : "No amount") + "</span><span>" + (deal.close_date ? "Closes " + A.day(deal.close_date) : "No close date") +
      '</span><a href="#forecast">' + "Forecast: " + CAT[(f.manager || {}).call || f.rep].toLowerCase() + ", calls support " + CAT[f.backed].toLowerCase() + "</a></p></header>";
    if (!v.calls.length) return h + A.empty("Nothing to read yet", "No call on this deal has a transcript.");
    var days = v.calls.map(function (c) { return A.call(c).at; }), ends = v.promises.map(function (p) { return p.due || ""; }).concat([D.today]).sort();
    var a0 = Date.parse(days[0].slice(0, 10)), a1 = Math.max(Date.parse(ends[ends.length - 1]), a0 + 864e5), axis = function (d) { return +(2 + 95 * Math.max(0, Date.parse(d.slice(0, 10)) - a0) / (a1 - a0)).toFixed(2); };
    if (v.promises.length) h += '<section><h2>Promises</h2><div class="axis" aria-hidden="true"><div>' + v.calls.filter(function (c) { return axis(D.today) - axis(A.call(c).at) > 24; }).map(function (c) { return '<span style="left:' + axis(A.call(c).at) + '%">' + A.day(A.call(c).at) + "</span>"; }).join("") + '<span class="today" style="left:' + axis(D.today) + '%">Today</span></div></div><ul class="plist">' + v.promises.map(function (p) { return promiseRow(id, p, axis); }).join("") + "</ul></section>";
    var moved = v.facts.filter(function (x) { return x.changed; }), same = v.facts.filter(function (x) { return !x.changed; });
    h += '<section><h2>What changed</h2><dl class="kv">' + moved.concat(same).map(function (x) {
      return "<dt>" + FACT[x.key] + "</dt><dd>" + x.values.map(function (y, k) { var last = k === x.values.length - 1; return A.at(y, (last ? "<b>" : "<s>") + fact(x.key, y.value) + (last ? "</b>" : "</s>")); }).join(' <span aria-hidden="true">→</span> ') + "</dd>";
    }).join("") + "</dl></section>";
    h += '<section><h2>Buying group</h2><ul class="people">' + v.people.map(function (p) {
      var n = "-" + p.name.replace(/[^A-Za-z]+/g, "-");
      var c = p.who && D.contacts[p.who];
      return "<li><div><b>" + esc(p.name) + "</b>" + (c ? ' <span class="small">' + esc(c.title) + "</span>" : "") + '<p class="small">' + (p.met ? "On " + A.words(p.calls.length, "call") : "Not on a call yet") + (p.stance ? ", " + A.at(p.stance_evidence, STANCE[p.stance]) : "") + (!p.met && p.evidence ? ", named by " + A.at(p.evidence, esc(A.first(p.named_by))) : "") + "</p></div>" +
        (may ? '<label class="hide" for="role' + n + '">Role of ' + esc(p.name) + '</label><select id="role' + n + '" data-change="role" data-id="' + id + '" data-arg="' + esc(p.name) + '">' + A.options([""].concat(V.ROLES), p.role, Object.assign({ "": "No role" }, ROLE)) + "</select>" : "<span>" + (ROLE[p.role] || "No role") + "</span>") + "</li>";
    }).join("") + "</ul>";
    if (v.gaps.length) h += '<h3>Missing</h3><ul class="gaps">' + v.gaps.map(function (g) {
      return "<li><span>" + esc(V.gapTask(g, deal.company, D.contacts)) + (g.evidence ? ' <span class="small">' + A.at(g.evidence) + "</span>" : "") + "</span>" + (g.task ? '<span class="st kept">Task ' + esc(g.task) + "</span>" : may ? A.btn("Add task", "gap", { id: id, arg: g.id }) : "") + "</li>";
    }).join("") + "</ul>";
    h += "</section>";
    if (risk.signals.length) h += '<section><h2>' + RISK[risk.level] + ', ' + risk.score + ' of 100</h2><ul class="signals">' + risk.signals.map(function (s) {
      return "<li><b>" + s.weight + "</b><div><p>" + esc(s.text) + (s.evidence ? " " + A.at(s.evidence) : "") + '</p><p class="small">' + esc(s.next) + "</p></div></li>";
    }).join("") + "</ul></section>";
    return h;
  }
  A.acts.gap = function (deal, gid) {
    var g = A.deal(deal).gaps.filter(function (x) { return x.id === gid; })[0]; if (!g || g.task) return;
    var tasks = A.clone(S.tasks), id = A.task(V.gapTask(g, S.crm[deal].company, D.contacts), S.crm[deal].owner);
    A.change(deal, "Task " + id + " added for " + A.first(S.crm[deal].owner), function (st) { st.tasks[gid] = id; });
    var back = A.undoLast; A.undoLast = function () { back(); S.tasks = tasks; };
    A.render();
  };
  A.changes = {
    role: function (el) { A.change(el.dataset.id, el.dataset.arg + (el.value ? ": " + ROLE[el.value].toLowerCase() : ": no role"), function (st) { if (el.value) st.roles[el.dataset.arg] = el.value; else delete st.roles[el.dataset.arg]; }); },
    rep: function (el) { A.change(el.dataset.id, S.crm[el.dataset.id].company + ": " + CAT[el.value].toLowerCase(), function (st) { st.rep = el.value; }); },
    mgr: function (el) {
      var id = el.dataset.id, st = S.states[id];
      if (!el.value) { A.change(id, "Manager's call removed", function (s) { s.manager = null; }); S.mgr = null; }
      else if (el.value === st.rep) { A.change(id, "Same as the rep: " + CAT[el.value].toLowerCase(), function (s) { s.manager = { call: el.value, note: "", by: S.user, at: D.today }; }); S.mgr = null; }
      else S.mgr = { deal: id, call: el.value };
    }
  };

  /* ---------- forecast */
  function bar(label, parts, top) {
    return '<div class="fbar"><span>' + label + '</span><div>' + parts.map(function (p) { return p[1] ? '<i class="' + p[0] + '" style="width:' + (100 * p[1] / top).toFixed(2) + '%"></i>' : ""; }).join("") + '<u style="left:' + (100 * D.quarter.target / top).toFixed(2) + '%"></u></div><b>' + A.money(parts.reduce(function (a, p) { return a + (p[0] === "best" ? 0 : p[1]); }, 0)) + "</b></div>";
  }
  A.views.forecast = function () {
    var f = A.forecast(S.assume), base = A.forecast([]), t = f.total, top = 1.04 * Math.max(t.target, t.won + t.rep, t.won + t.manager, t.won + t.backed + t.best), boss = A.role() === "Sales manager", now = f.rows.filter(function (r) { return r.in_quarter; }), later = f.rows.filter(function (r) { return !r.in_quarter; });
    if (!f.rows.length) return A.paint(A.empty("Nothing to forecast", "Deals you own show up here."));
    var h = '<div class="page wide"><header><h1 id="h" tabindex="-1">' + esc(D.quarter.name) + ' forecast</h1></header><section class="fbars" aria-label="Forecast against target">' + bar("Reps commit", [["won", t.won], ["rep", t.rep]], top) + (t.manager !== t.rep ? bar("Manager commits", [["won", t.won], ["rep", t.manager]], top) : "") +
      bar("Calls support", [["won", t.won], ["backed", t.backed], ["best", t.best]], top) + '<p class="facts"><span class="k won">Won ' + A.money(t.won) + '</span><span class="k backed">Backed by calls ' + A.money(t.backed) + '</span><span class="k best">Best case ' + A.money(t.best) + "</span><span>Target " + A.money(t.target) + "</span><span>" + A.money(t.short) + " short on what the calls back</span></p></section>";
    if (S.assume.length) h += '<div class="what" role="status"><p>What if: calls back ' + A.money(base.total.backed) + ' <span aria-hidden="true">→</span> <b>' + A.money(t.backed) + "</b></p>" + A.btn("Clear", "assume-clear") + "</div>";
    var row = function (r) {
      var st = S.states[r.deal], own = A.can("forecast.call") && r.owner === S.user, who = esc(r.company), gaps = r.checks.filter(function (c) { return !c.ok; });
      var h = '<tr><th scope="row"><a href="#deals/' + r.deal + '">' + who + '</a><span class="small">' + (r.amount && r.amount !== r.crm_amount && r.crm_amount ? "<s>" + A.money(r.crm_amount) + "</s> " + A.money(r.amount) : r.amount ? A.money(r.amount) : "No amount") + "</span></th>";
      h += '<td data-l="Rep">' + (own ? '<label class="hide" for="rep-' + r.deal + '">Rep call for ' + who + '</label><select id="rep-' + r.deal + '" data-change="rep" data-id="' + r.deal + '">' + A.options(["commit", "best", "pipeline", "omitted"], r.rep, CAT) + "</select>" : CAT[r.rep]) + "</td>";
      var mc = S.mgr && S.mgr.deal === r.deal ? S.mgr.call : (r.manager || {}).call;
      h += '<td data-l="Manager">' + (boss ? '<label class="hide" for="mgr-' + r.deal + '">Manager call for ' + who + '</label><select id="mgr-' + r.deal + '" data-change="mgr" data-id="' + r.deal + '">' + A.options(["", "commit", "best", "pipeline", "omitted"], mc, Object.assign({ "": "Same as rep" }, CAT)) + "</select>" : r.manager ? CAT[r.manager.call] : "Same") +
        (r.manager && r.manager.note ? '<span class="small">' + esc(r.manager.note) + "</span>" : "") + "</td>";
      h += r.checks.map(function (c) {
        return '<td class="ck" data-l="' + CHECK[c.id] + '">' + (c.ok ? (c.evidence ? A.at(c.evidence, "Yes") : "<span>Yes</span>") : A.btn(c.assumed ? "If yes" : "No", "assume", { arg: r.deal + ":" + c.id, cls: "ckb", pressed: !!c.assumed, aria: CHECK[c.id] + " for " + r.company + ": " + (c.assumed ? "assumed yes" : "no, try yes") })) + "</td>";
      }).join("");
      h += '<td data-l="Calls support" class="out ' + r.backed + '">' + CAT[r.backed] + "</td></tr>";
      if (S.mgr && S.mgr.deal === r.deal) h += '<tr class="why"><td colspan="10"><form class="edit" data-form="mgr" data-id="' + r.deal + '"><label for="mnote">Why ' + CAT[S.mgr.call].toLowerCase() + " and not " + CAT[r.rep].toLowerCase() + '?</label><input id="mnote" maxlength="300" required><div class="row"><button class="btn main">Save</button>' + A.btn("Cancel", "mgr-cancel") + "</div></form></td></tr>";
      var why = gaps.filter(function (c) { return c.evidence; }).map(function (c) {
        return (c.id === "date" ? "Signing " + A.day(c.value) : c.id === "promises" ? A.words(c.value, "promise") + " of ours late" : c.id === "rival" ? "Another vendor came up" : CHECK[c.id]) + " " + A.at(c.evidence);
      });
      return h + (why.length ? '<tr class="why"><td colspan="10">' + why.map(function (x) { return "<span>" + x + "</span>"; }).join("") + "</td></tr>" : "");
    };
    var head = "<thead><tr><th scope=\"col\">Deal</th><th scope=\"col\">Rep</th><th scope=\"col\">Manager</th>" + V.CHECKS.map(function (c) { return '<th scope="col">' + CHECK[c] + "</th>"; }).join("") + '<th scope="col">Calls support</th></tr></thead>';
    h += '<section><table class="matrix">' + head + "<tbody>" + (now.map(row).join("") || '<tr><td colspan="10">No deals of yours close this quarter.</td></tr>') + "</tbody>" + (later.length ? '<tbody><tr class="grp"><th colspan="10" scope="colgroup">Not in this quarter</th></tr>' + later.map(row).join("") + "</tbody>" : "") + "</table></section></div>";
    A.paint(h, S.mgr ? "#mnote" : null);
  };
  A.acts.assume = function (id, arg) { var k = S.assume.indexOf(arg); if (k >= 0) S.assume.splice(k, 1); else S.assume.push(arg); A.render(); };
  A.acts["assume-clear"] = function () { S.assume = []; A.render(); };
  A.acts["mgr-cancel"] = function () { S.mgr = null; A.render(); };
  A.forms.mgr = function (id) {
    var note = A.$("#mnote").value.trim(); if (!note) return;
    A.change(id, S.crm[id].company + ": " + CAT[S.mgr.call].toLowerCase(), function (st) { st.manager = { call: S.mgr.call, note: note, by: S.user, at: D.today }; });
    S.mgr = null; A.render();
  };

  /* ---------- approvals */
  A.views.approvals = function () {
    var q = A.waiting(), may = A.can("call.approve_big");
    var h = '<div class="page"><header class="split"><h1 id="h" tabindex="-1">Approvals</h1>' + (may && q.length > 1 ? A.btn("Approve all " + q.length, "ok-all") : "") + "</header>";
    if (!q.length) h += A.empty("Nothing waiting", "Amount changes of " + S.rules.manager_amount_change_pct + "% or more, and closing a deal, wait here for Tom.");
    else h += '<ul class="queue">' + q.map(function (x) {
      var i = x.i, c = x.c, l = c.lines[i.line], pct = i.field === "amount" && i.from ? Math.round(100 * (i.to - i.from) / i.from) : null;
      return '<li><div><h2><a href="#deals/' + c.deal + '">' + esc(S.crm[c.deal].company) + '</a></h2><p class="small">' + A.FIELD[i.field] + ", from " + esc(A.first(i.decided_by)) + '</p><p class="big">' + A.change_(i) + (pct != null ? ' <span class="small">' + (pct > 0 ? "+" : "") + pct + "%</span>" : "") + "</p>" + (l ? '<blockquote>“' + A.text(l.text) + "” " + A.at({ call: c.id, line: i.line }) + "</blockquote>" : "") + "</div>" +
        (may ? '<div class="row">' + A.btn("Approve", "ok", { id: i.id, arg: c.id, cls: "main" }) + A.btn("Reject", "no", { id: i.id, arg: c.id }) + "</div>" : '<p class="small">Tom decides</p>') + "</li>";
    }).join("") + "</ul>";
    A.paint(h + "</div>");
  };
  function rule(id, cid, yes) { var c = A.call(cid), i = A.item(c, id); A.step(c, S.crm[c.deal].company + (yes ? " approved" : " rejected"), function () { A.decide(i, yes); }); A.render(); }
  A.acts.ok = function (id, cid) { rule(id, cid, true); };
  A.acts.no = function (id, cid) { rule(id, cid, false); };
  A.acts["ok-all"] = function () {
    var q = A.waiting(), backs = q.map(function (x) { A.step(x.c, "", function () { A.decide(x.i, true); }); return A.undoLast; });
    A.toast(q.length + " changes approved", function () { backs.reverse().forEach(function (b) { b(); }); }); A.render();
  };

  /* ---------- search */
  var TRY = ["competitor", "\"sign before\"", "budget", "security", "who decides", "timeline"];
  function link(q, o) { var p = Object.assign({}, q, o); return "#ask?" + ["q", "who", "deal"].filter(function (k) { return p[k]; }).map(function (k) { return k + "=" + encodeURIComponent(p[k]); }).join("&"); }
  function mark(text, terms) {
    var ws = terms.map(function (t) { var w = t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); return t === "$" ? "\\$[\\d,]*" : /^[a-z0-9]+$/i.test(t) ? "\\b" + w.replace(/(ing|ed|es|s|e)$/, "") + "[a-z]*" : w; });
    if (!ws.length) return A.text(text);
    return text.split(new RegExp("(" + ws.join("|") + ")", "ig")).map(function (x, k) { return k % 2 ? "<mark>" + A.text(x) + "</mark>" : A.text(x); }).join("");
  }
  A.views.ask = function (parts, q) {
    var seen = Object.keys(S.crm).filter(function (d) { return A.sees(d); });
    var h = '<div class="page"><header><h1 class="hide" id="h" tabindex="-1">Search the calls</h1></header><form class="ask" data-form="ask" role="search"><label for="q">Search what was said</label><input id="q" type="search" maxlength="200" autocomplete="off" value="' + esc(q.q || "") + '"><button class="btn main">Search</button><div class="row">' +
      '<label class="hide" for="qwho">Who said it</label><select id="qwho" data-change="ask">' + A.options(["", "customer", "team"], q.who, { "": "Anyone", customer: "The customer", team: "Us" }) + '</select><label class="hide" for="qdeal">Deal</label><select id="qdeal" data-change="ask">' +
      '<option value="">Every deal</option>' + seen.map(function (d) { return '<option value="' + d + '"' + (d === q.deal ? " selected" : "") + ">" + esc(S.crm[d].company) + "</option>"; }).join("") + "</select></div></form>";
    var tries = '<p class="facts">' + TRY.map(function (x) { return '<a href="' + esc(link(q, { q: x })) + '">' + esc(x) + "</a>"; }).join("") + "</p>";
    if (!q.q) return A.paint(h + tries + "</div>");
    var r = R.search(A.entries(null, true).filter(function (e) { return A.sees(e.call.deal, e.call.id); }), q.q, q.who || null, q.deal || null, D.team, 40);
    h += '<p class="small" role="status">' + A.words(r.total, "line") + "</p>";
    h += r.total ? '<ol class="hits">' + r.hits.map(function (x) {
      return '<li><a href="#call/' + x.call + "/L" + x.line + '"><span class="small"><b>' + esc(S.crm[x.deal].company) + "</b> " + A.day(x.at) + " at " + A.mmss(x.t) + '</span><p><span class="who ' + (x.customer ? "them" : "us") + '">' + esc(x.who) + "</span> " + mark(x.text, x.matched) + "</p></a></li>";
    }).join("") + "</ol>" : A.empty("Nobody said that", "Try a shorter word, or one of these.", tries);
    A.paint(h + "</div>");
  };
  function ask() { location.hash = link({}, { q: A.$("#q").value.trim(), who: A.$("#qwho").value, deal: A.$("#qdeal").value }); }
  A.forms.ask = ask;
  A.changes.ask = ask;
})(App);
