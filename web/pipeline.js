/* Deals, forecast, approvals and search. */
(function (A) {
  "use strict";
  var S = A.S, D = A.D, R = A.R, V = A.V, esc = A.esc;
  var CAT = { commit: "Commit", best: "Best case", pipeline: "Pipeline", omitted: "Leave out", later: "Next quarter", won: "Won", lost: "Lost" };
  var CHECK = { price: "Price said", date: "Date in " + D.quarter.name.slice(0, 2), signer: "Signer on a call", yes: "Said yes", promises: "Promises kept", rival: "No rival" };
  var ROLE = { signer: "Signs", sponsor: "Sponsor", evaluator: "Evaluates", user: "Uses it", legal: "Legal" };
  var FACT = { price: "Price", budget: "Their budget", sign_by: "Signing date", sites: "Sites", dso: "Days to collect" };
  var STANCE = { "for": "in favour", against: "against", unsure: "undecided" };
  var RISK = { high: "High risk", medium: "Some risk", low: "On track" };
  var RCLS = { high: "bad", medium: "warn", low: "good" }, FICON = { price: "circle-dollar-sign", budget: "circle-dollar-sign", sign_by: "calendar-days", sites: "layout-dashboard", dso: "clock" };
  var fact = function (k, v) { return k === "price" || k === "budget" ? A.money(v) : k === "sign_by" ? A.day(v) : v; };

  /* ---------- promises */
  var PST = { kept: ["good", "check"], broken: ["bad", "x"], overdue: ["bad", "clock"], moved: ["warn", "arrow-right"], open: ["", "clock"] };
  A.promiseState = function (p) {
    var word = { kept: "Kept", broken: p.ours && p.evidence ? "They asked again" : "Not kept", overdue: "Overdue by " + A.words(p.late, "day"), moved: "Moved", open: p.due ? "Due " + A.day(p.due) : "Open" }[p.state];
    return '<p class="pst">' + A.badge(word, PST[p.state][0], PST[p.state][1]) + (p.marked_by ? '<span class="small">Marked by ' + esc(A.first(p.marked_by)) + "</span>" : p.evidence ? A.at(p.evidence) : "") + "</p>";
  };
  function promiseRow(deal, p, axis, company) {
    var may = A.mine(deal, "deal.edit"), h = '<li class="promise">' + A.face(A.name(p.by), p.ours ? "on" : "") + '<div class="two"><b>' + esc(p.text) + "</b><small>" + (company ? '<a href="#deals/' + deal + '">' + esc(company) + "</a>, " : "") + esc(A.first(p.by)) + ", " + A.at({ call: p.call, line: p.line }, A.day(p.at)) + "</small></div>";
    if (axis) {
      var end = p.evidence ? A.call(p.evidence.call).at : D.today, a = axis(p.at), b = axis(end), due = p.due && axis(p.due);
      h += '<div class="track" aria-hidden="true"><i class="' + p.state + '" style="left:' + a + "%;width:" + Math.max(0, b - a) + '%"></i><b style="left:' + a + '%"></b>' + (due != null ? '<u style="left:' + due + '%"></u>' : "") + '<b class="end ' + p.state + '" style="left:' + b + '%"></b></div>';
    }
    h += A.promiseState(p);
    if (may) h += '<div class="acts">' + (p.marked_by ? A.btn("Use the calls", "mark", { id: p.id, arg: "", cls: "sm ghost" }) : (p.state === "kept" ? "" : A.btn("", "mark", { icon: "check", title: "Kept", aria: "Mark as kept: " + p.text, id: p.id, arg: "kept", cls: "sm icon" })) + (p.state === "broken" ? "" : A.btn("", "mark", { icon: "x", title: "Not kept", aria: "Mark as not kept: " + p.text, id: p.id, arg: "broken", cls: "sm icon" }))) + "</div>";
    return h + "</li>";
  }
  A.acts.mark = function (id, arg) {
    var deal = A.call(id.replace(/-p\d+$/, "")).deal;
    A.change(deal, arg === "kept" ? "Marked as kept" : arg ? "Marked as not kept" : "Back to what the calls show", function (st) { if (arg) st.marks[id] = { state: arg, by: S.user, at: D.today }; else delete st.marks[id]; });
    A.render();
  };

  /* ---------- deals */
  function lateOurs(v) { return v.promises.filter(function (p) { return p.ours && (p.state === "broken" || p.state === "overdue"); }).length; }
  function stages(stage) {
    var steps = D.stages.slice(0, 4), at = steps.indexOf(stage);
    return '<span class="stage" aria-hidden="true">' + steps.map(function (s, k) { return '<i class="' + (at < 0 || k <= at ? "on" : "") + '"></i>'; }).join("") + "</span>";
  }
  function deck(r) {
    var v = A.deal(r.deal), d = S.crm[r.deal], late = lateOurs(v), met = v.people.filter(function (p) { return p.met; });
    return '<li><a class="card dealcard" href="#deals/' + r.deal + '"><span class="top">' + A.face(r.company, "sq") + '<span class="two"><b>' + esc(r.company) + "</b><small>" + esc(d.name.split(" · ")[1] || d.name) + "</small></span>" + (/^Closed/.test(d.stage) ? "" : A.ring(r.score, r.level)) + '</span><span class="line"><b class="value">' + (d.amount ? A.money(d.amount) : "No amount") + "</b><small>" + (d.close_date ? "Closes " + A.day(d.close_date) : "No close date") + "</small></span>" + stages(d.stage) + '<span class="line"><small>' + esc(d.stage) + '</small><span class="faces">' + met.slice(0, 3).map(function (p) { return A.face(p.name); }).join("") + "</span></span>" +
      '<span class="tags">' + (/^Closed/.test(d.stage) ? A.badge(esc(d.stage), d.stage === "Closed Won" ? "good" : "") : A.badge(RISK[r.level], RCLS[r.level])) + (late ? A.badge(late + " late", "bad", "handshake") : "") + (v.gaps.length ? A.badge(A.words(v.gaps.length, "gap"), "warn", "users") : "") + "</span></a></li>";
  }
  A.views.deals = function (parts) {
    var risks = A.risk(), id = parts[1], back = ["#deals", "All deals"];
    var seg = '<nav class="seg" aria-label="Deals"><a href="#deals"' + (id ? "" : ' aria-current="page"') + '>Deals <small>' + risks.length + '</small></a><a href="#deals/promises"' + (id === "promises" ? ' aria-current="page"' : "") + ">Open promises</a></nav>";
    if (!risks.length) return A.paint(A.head("Deals") + A.empty("No deals to show", "Deals you own, or whose calls you were on, show up here.", "", "handshake"));
    if (!id) return A.paint(A.head("Deals", "", seg) + '<ul class="grid g3">' + risks.map(deck).join("") + "</ul>");
    if (id !== "promises" && parts[2] === "brief") return A.brief(id, risks);
    if (id === "promises") return A.paint(A.head("Deals", "", seg) + allPromises(risks));
    var r = risks.filter(function (x) { return x.deal === id; })[0];
    A.paint(r ? dealView(id, r, back) : A.head("Deal", "", "", back) + A.empty("This deal isn't available", "It doesn't exist, or " + esc(A.first(S.user)) + " can't open it.", '<a class="btn primary" href="#deals">All deals</a>', "lock"));
  };
  function allPromises(risks) {
    var rows = [];
    risks.forEach(function (r) { A.deal(r.deal).promises.forEach(function (p) { if (p.state !== "kept" && p.state !== "moved") rows.push({ d: r.deal, p: p }); }); });
    var rank = { broken: 0, overdue: 1, open: 2 };
    rows.sort(function (a, b) { return rank[a.p.state] - rank[b.p.state] || ((a.p.due || "9") < (b.p.due || "9") ? -1 : 1); });
    var part = function (ours, title, icon) {
      var l = rows.filter(function (x) { return x.p.ours === ours; }), n = l.filter(function (x) { return x.p.state !== "open"; }).length;
      return A.card(icon, title, l.length ? '<ul class="plist flat">' + l.map(function (x) { return promiseRow(x.d, x.p, null, S.crm[x.d].company); }).join("") + "</ul>" : '<p class="none">Nothing open.</p>', n ? A.badge(n + " late", "bad") : A.badge("None late", "good"));
    };
    return '<div class="grid g2">' + part(true, "We promised", "handshake") + part(false, "They promised", "users") + "</div>";
  }
  function dealView(id, risk, back) {
    var v = A.deal(id), deal = S.crm[id], may = A.mine(id, "deal.edit"), f = A.forecast([]).rows.filter(function (r) { return r.deal === id; })[0], late = lateOurs(v);
    var h = A.head(esc(deal.name), esc(A.name(deal.owner)) + ", " + esc(deal.stage), stages(deal.stage) + (v.calls.length && !f.closed ? '<a class="btn primary" href="#deals/' + id + '/brief">' + A.icon("list-checks") + "Prep the next call</a>" : ""), back);
    var off = f.amount && f.amount !== deal.amount, moved = f.close && f.close !== deal.close_date;
    h += '<div class="grid g4">' + A.kpi("Amount in the CRM", deal.amount ? A.money(deal.amount) : "None", off ? A.badge(A.money(f.amount) + " on the calls", "warn") : "", "a1") +
      A.kpi("Close date", deal.close_date ? A.day(deal.close_date) : "None", moved ? A.badge(A.day(f.close) + " on the calls", "warn") : "", "a2") +
      A.kpi("Forecast", f.closed ? CAT[f.closed] : CAT[(f.manager || {}).call || f.rep], f.closed ? "" : A.badge("Calls: " + CAT[f.backed].toLowerCase(), f.backed === "commit" ? "good" : f.backed === "later" ? "bad" : "warn"), "good", "#forecast") +
      A.kpi("Risk", f.closed ? "Closed" : RISK[risk.level], f.closed ? "" : A.ring(risk.score, risk.level), RCLS[risk.level] || "good") + "</div>";
    if (!v.calls.length) return h + A.empty("Nothing to read yet", "No call on this deal has a transcript.", "", "mic-off");
    var days = v.calls.map(function (c) { return A.call(c).at; }), ends = v.promises.map(function (p) { return p.due || ""; }).concat([D.today]).sort();
    var a0 = Date.parse(days[0].slice(0, 10)), a1 = Math.max(Date.parse(ends[ends.length - 1]), a0 + 864e5), axis = function (d) { return +(2 + 95 * Math.max(0, Date.parse(d.slice(0, 10)) - a0) / (a1 - a0)).toFixed(2); };
    var left = "", right = "";
    if (v.promises.length) left += A.card("handshake", "Promises", '<div class="axis" aria-hidden="true"><div>' + v.calls.filter(function (c) { return axis(D.today) - axis(A.call(c).at) > 24; }).map(function (c) { return '<span style="left:' + axis(A.call(c).at) + '%">' + A.day(A.call(c).at) + "</span>"; }).join("") + '<span class="today" style="left:' + axis(D.today) + '%">Today</span></div></div><ul class="plist">' + v.promises.map(function (p) { return promiseRow(id, p, axis); }).join("") + "</ul>", late ? A.badge(late + " of ours late", "bad") : "");
    var facts = v.facts.filter(function (x) { return x.changed; }).concat(v.facts.filter(function (x) { return !x.changed; }));
    if (facts.length) left += A.card("git-compare-arrows", "What changed", '<ul class="facts">' + facts.map(function (x) {
      return '<li><span class="tile">' + A.icon(FICON[x.key]) + '</span><b>' + FACT[x.key] + '</b><span class="path">' + x.values.map(function (y, k) { var last = k === x.values.length - 1; return '<span class="step' + (last ? " last" : "") + '">' + A.at(y, (last ? "<b>" : "<s>") + fact(x.key, y.value) + (last ? "</b>" : "</s>") + "<small>" + A.day(y.at) + "</small>") + "</span>"; }).join(A.icon("arrow-right")) + "</span></li>";
    }).join("") + "</ul>");
    if (risk.signals.length) right += A.card("triangle-alert", "Risk", '<ul class="signals">' + risk.signals.map(function (s) {
      return '<li><span class="w">+' + s.weight + "</span><div><b>" + esc(s.text) + "</b><p>" + esc(s.next) + "</p>" + (s.evidence ? A.at(s.evidence) : "") + "</div></li>";
    }).join("") + "</ul>");
    var ppl = '<ul class="people">' + v.people.map(function (p) {
      var n = "-" + p.name.replace(/[^A-Za-z]+/g, "-"), c = p.who && D.contacts[p.who];
      return "<li>" + A.face(p.name, p.met ? "on" : "dash") + '<div class="two"><b>' + esc(p.name) + "</b><small>" + (c ? esc(c.title) + ", " : "") + (p.met ? "on " + A.words(p.calls.length, "call") : "not on a call yet") + (p.stance ? ", " + A.at(p.stance_evidence, STANCE[p.stance]) : "") + (!p.met && p.evidence ? ", named by " + A.at(p.evidence, esc(A.first(p.named_by))) : "") + "</small></div>" +
        (may ? '<select id="role' + n + '" aria-label="Role of ' + esc(p.name) + '" data-change="role" data-id="' + id + '" data-arg="' + esc(p.name) + '">' + A.options([""].concat(V.ROLES), p.role, Object.assign({ "": "No role" }, ROLE)) + "</select>" : A.badge(ROLE[p.role] || "No role")) + "</li>";
    }).join("") + "</ul>";
    if (v.gaps.length) ppl += '<h3 class="group">Missing</h3><ul class="gaps">' + v.gaps.map(function (g) {
      return "<li><div>" + esc(V.gapTask(g, deal.company, D.contacts)) + (g.evidence ? A.at(g.evidence) : "") + "</div>" + (g.task ? A.badge("Task " + esc(g.task), "good", "check") : may ? A.btn("Add task", "gap", { id: id, arg: g.id, cls: "sm", icon: "plus" }) : "") + "</li>";
    }).join("") + "</ul>";
    right = A.card("users", "Buying group", ppl) + right;
    return h + '<div class="grid g-deal"><div class="col-l">' + left + '</div><div class="col-r">' + right + "</div></div>";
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
    return '<div class="fbar"><span>' + label + "</span><b>" + A.money(parts.reduce(function (a, p) { return a + (p[0] === "best" ? 0 : p[1]); }, 0)) + "</b><div>" + parts.map(function (p) { return p[1] ? '<i class="' + p[0] + '" title="' + A.money(p[1]) + '" style="width:' + (100 * p[1] / top).toFixed(2) + '%"></i>' : ""; }).join("") + '<u style="left:' + (100 * D.quarter.target / top).toFixed(2) + '%"></u></div></div>';
  }
  A.views.forecast = function () {
    var f = A.forecast(S.assume), base = A.forecast([]), t = f.total, top = 1.04 * Math.max(t.target, t.won + t.rep, t.won + t.manager, t.won + t.backed + t.best), boss = A.role() === "Sales manager", now = f.rows.filter(function (r) { return r.in_quarter; }), later = f.rows.filter(function (r) { return !r.in_quarter && !r.closed; }), closed = f.rows.filter(function (r) { return r.closed; });
    if (!f.rows.length) return A.paint(A.head("Forecast") + A.empty("Nothing to forecast", "Deals you own show up here.", "", "target"));
    var h = A.head("Forecast", esc(D.quarter.name) + ", target " + A.money(t.target)), sure = t.won + t.backed;
    h += '<div class="grid g-side fc"><section class="card fbars" aria-label="Forecast against target">' + bar("Reps commit", [["won", t.won], ["rep", t.rep]], top) + (t.manager !== t.rep ? bar("Manager commits", [["won", t.won], ["rep", t.manager]], top) : "") +
      bar("Calls support", [["won", t.won], ["backed", t.backed], ["best", t.best]], top) + '<p class="legend"><span class="won">Won ' + A.money(t.won) + '</span><span class="rep">Commit</span><span class="backed">Backed by calls</span><span class="best">Best case ' + A.money(t.best) + '</span><span class="tgt">Target</span></p></section>' +
      '<section class="card hero"><span class="badge">' + (S.assume.length ? "What if" : "On what the calls back") + '</span><p class="big"><b>' + A.money(sure) + '</b></p><p>' + (t.short ? A.money(t.short) + " short of target" : "Target reached") + '</p><span class="bar" role="img" aria-label="' + Math.round(100 * sure / t.target) + '% of target"><i style="width:' + Math.min(100, 100 * sure / t.target) + '%"></i></span>' +
      (S.assume.length ? '<div class="what" role="status"><p>Calls back ' + A.money(base.total.backed) + " → <b>" + A.money(t.backed) + "</b></p>" + A.btn("Clear", "assume-clear", { cls: "sm" }) + "</div>" : "<p>" + Math.round(100 * sure / t.target) + "% of target</p>") + "</section></div>";
    var row = function (r) {
      var st = S.states[r.deal], own = A.can("forecast.call") && r.owner === S.user, who = esc(r.company), gaps = r.checks.filter(function (c) { return !c.ok; });
      var h = '<tr><th scope="row"><a href="#deals/' + r.deal + '">' + who + '</a><span class="sub">' + (r.amount && r.amount !== r.crm_amount && r.crm_amount ? "<s>" + A.money(r.crm_amount) + "</s> " + A.money(r.amount) : r.amount ? A.money(r.amount) : "No amount") + "</span></th>";
      h += '<td data-l="Rep">' + (own ? '<select id="rep-' + r.deal + '" aria-label="Rep call for ' + who + '" data-change="rep" data-id="' + r.deal + '">' + A.options(["commit", "best", "pipeline", "omitted"], r.rep, CAT) + "</select>" : CAT[r.rep]) + "</td>";
      var mc = S.mgr && S.mgr.deal === r.deal ? S.mgr.call : (r.manager || {}).call;
      h += '<td data-l="Manager">' + (boss ? '<select id="mgr-' + r.deal + '" aria-label="Manager call for ' + who + '" data-change="mgr" data-id="' + r.deal + '">' + A.options(["", "commit", "best", "pipeline", "omitted"], mc, Object.assign({ "": "Same as rep" }, CAT)) + "</select>" : r.manager ? CAT[r.manager.call] : '<span class="muted">Same</span>') +
        (r.manager && r.manager.note ? '<span class="sub">' + esc(r.manager.note) + "</span>" : "") + "</td>";
      h += r.checks.map(function (c) {
        return '<td class="ck" data-l="' + CHECK[c.id] + '">' + (c.ok ? (c.evidence ? A.at(c.evidence, '<span class="yes">' + A.icon("check") + '<span class="hide">Yes</span></span>') : '<span class="yes">' + A.icon("check") + '<span class="hide">Yes</span></span>') : A.btn("", "assume", { bare: 1, icon: c.assumed ? "check" : "x", arg: r.deal + ":" + c.id, cls: "ckb", pressed: !!c.assumed, title: c.assumed ? "Assumed" : "Try as passed", aria: CHECK[c.id] + " for " + r.company + ": " + (c.assumed ? "assumed yes" : "no, try yes") })) + "</td>";
      }).join("");
      h += '<td data-l="Calls support">' + A.badge(CAT[r.backed], { commit: "good", best: "accent", later: "bad" }[r.backed]) + "</td></tr>";
      if (S.mgr && S.mgr.deal === r.deal) h += '<tr class="why"><td colspan="10"><form class="edit" data-form="mgr" data-id="' + r.deal + '"><label for="mnote">Why ' + CAT[S.mgr.call].toLowerCase() + " and not " + CAT[r.rep].toLowerCase() + '?</label><input id="mnote" type="text" maxlength="300" required><div class="row"><button class="btn primary">Save</button>' + A.btn("Cancel", "mgr-cancel") + "</div></form></td></tr>";
      var why = gaps.filter(function (c) { return c.evidence; }).map(function (c) {
        return (c.id === "date" ? "Signing " + A.day(c.value) : c.id === "promises" ? A.words(c.value, "promise") + " of ours late" : c.id === "rival" ? "Another vendor came up" : CHECK[c.id]) + " " + A.at(c.evidence);
      });
      return h + (why.length ? '<tr class="why"><td colspan="10">' + why.map(function (x) { return "<span>" + x + "</span>"; }).join("") + "</td></tr>" : "");
    };
    var head = "<thead><tr><th scope=\"col\">Deal</th><th scope=\"col\">Rep</th><th scope=\"col\">Manager</th>" + V.CHECKS.map(function (c) { return '<th scope="col" class="ck">' + CHECK[c] + "</th>"; }).join("") + '<th scope="col">Calls support</th></tr></thead>';
    h += A.card("list-checks", "Evidence by deal", '<div class="scroll"><table class="matrix">' + head + "<tbody>" + (now.map(row).join("") || '<tr><td colspan="10">No deals of yours close this quarter.</td></tr>') + "</tbody>" + (later.length ? '<tbody><tr class="grp"><th colspan="10" scope="colgroup">Not in this quarter</th></tr>' + later.map(row).join("") + "</tbody>" : "") + (closed.length ? '<tbody><tr class="grp"><th colspan="10" scope="colgroup">Closed</th></tr>' + closed.map(function (r) { return '<tr class="shut"><th scope="row"><a href="#deals/' + r.deal + '">' + esc(r.company) + '</a><span class="sub">' + (r.crm_amount ? A.money(r.crm_amount) : "No amount") + '</span></th><td colspan="9">' + A.badge(CAT[r.closed], r.closed === "won" ? "good" : "bad") + "</td></tr>"; }).join("") + "</tbody>" : "") + "</table></div>");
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
    var h = A.head("Approvals", "", may && q.length > 1 ? A.btn("Approve all " + q.length, "ok-all", { cls: "primary", icon: "check" }) : "");
    if (!q.length) h += A.empty("Nothing waiting", "Amount changes of " + S.rules.manager_amount_change_pct + "% or more, and closing a deal, wait here for Tom.", "", "stamp");
    else h += '<ul class="queue grid g2">' + q.map(function (x) {
      var i = x.i, c = x.c, l = c.lines[i.line], pct = i.field === "amount" && i.from ? Math.round(100 * (i.to - i.from) / i.from) : null;
      return '<li class="card"><div class="top">' + A.face(S.crm[c.deal].company, "sq") + '<div class="two"><h2><a href="#deals/' + c.deal + '">' + esc(S.crm[c.deal].company) + "</a></h2><small>" + A.FIELD[i.field] + ", from " + esc(A.first(i.decided_by)) + "</small></div>" + (pct != null ? A.badge((pct > 0 ? "+" : "") + pct + "%", pct > 0 ? "good" : "bad", pct > 0 ? "arrow-up-right" : "arrow-down-right") : "") + '</div><p class="big">' + A.change_(i) + "</p>" + (l ? '<blockquote class="well">“' + A.text(l.text) + "”<br>" + A.at({ call: c.id, line: i.line }) + "</blockquote>" : "") +
        (may ? '<div class="row">' + A.btn("Approve", "ok", { id: i.id, arg: c.id, cls: "primary", icon: "check" }) + A.btn("Reject", "no", { id: i.id, arg: c.id, icon: "x" }) + "</div>" : A.badge("Tom decides", "warn", "clock")) + "</li>";
    }).join("") + "</ul>";
    A.paint(h);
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
    var h = A.head("Search calls") + '<form class="card ask" data-form="ask" role="search"><div class="search">' + A.icon("search") + '<input id="q" type="search" aria-label="Search what was said" placeholder="Search what was said" maxlength="200" autocomplete="off" value="' + esc(q.q || "") + '"></div>' +
      '<select id="qwho" aria-label="Who said it" data-change="ask">' + A.options(["", "customer", "team"], q.who, { "": "Anyone", customer: "The customer", team: "Us" }) + '</select><select id="qdeal" aria-label="Deal" data-change="ask">' +
      '<option value="">Every deal</option>' + seen.map(function (d) { return '<option value="' + d + '"' + (d === q.deal ? " selected" : "") + ">" + esc(S.crm[d].company) + "</option>"; }).join("") + '</select><button class="btn primary">Search</button><p class="tries">' + TRY.map(function (x) { return '<a href="' + esc(link(q, { q: x })) + '"' + (x === q.q ? ' aria-current="true"' : "") + ">" + esc(x) + "</a>"; }).join("") + "</p></form>";
    if (!q.q) return A.paint(h);
    var r = R.search(A.entries(null, true).filter(function (e) { return A.sees(e.call.deal, e.call.id); }), q.q, q.who || null, q.deal || null, D.team, 40);
    h += r.total ? A.card("message-square-quote", "What was said", '<ol class="hits">' + r.hits.map(function (x) {
      return '<li><a href="#call/' + x.call + "/L" + x.line + '">' + A.face(x.who, x.customer ? "" : "on") + '<div><p class="by"><b>' + esc(x.who) + "</b><small>" + esc(S.crm[x.deal].company) + ", " + A.day(x.at) + " at " + A.mmss(x.t) + '</small></p><p class="said">' + mark(x.text, x.matched) + "</p></div>" + A.icon("chevron-right") + "</a></li>";
    }).join("") + "</ol>", '<span class="small" role="status">' + A.words(r.total, "line") + "</span>") : A.empty("Nobody said that", "Try a shorter word.", "", "search");
    A.paint(h);
  };
  function ask() { location.hash = link({}, { q: A.$("#q").value.trim(), who: A.$("#qwho").value, deal: A.$("#qdeal").value }); }
  A.forms.ask = ask;
  A.changes.ask = ask;
})(App);
