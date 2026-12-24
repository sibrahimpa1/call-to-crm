/* Calls: the list, the transcript, the decisions, and the tape in the deck. */
(function (A) {
  "use strict";
  var S = A.S, D = A.D, R = A.R, esc = A.esc;
  var GROUPS = [["review", "To review"], ["manager", "Waiting for Tom"], ["ready", "Ready to sync"], ["failed", "No transcript"], ["synced", "Synced"]];
  var KINDS = [["crm", "CRM fields"], ["action", "Tasks"], ["decision", "Decisions"], ["risk", "Risks"], ["email", "Follow-up email"]];
  var blocked = R.blocked;
  A.label = function (i) { return i.kind === "crm" ? A.FIELD[i.field] : { action: "Task", email: "Email", decision: "Decision", risk: "Risk" }[i.kind]; };
  function order(c) { var o = KINDS.map(function (k) { return k[0]; }); return c.items.slice().sort(function (a, b) { return o.indexOf(a.kind) - o.indexOf(b.kind); }); }
  function clean(c) { return c.items.filter(function (i) { return i.state === "proposed" && !i.problems.length; }); }
  function editable(c) { return !c.past && c.status !== "synced" && c.status !== "failed" && A.mine(c.deal, "call.review"); }
  function quoted(c) { var m = {}; c.items.forEach(function (i) { if (i.line != null) (m[i.line] = m[i.line] || []).push(i); }); return m; }

  /* ---------- list */
  function list(cur) {
    var seen = S.calls.filter(function (c) { return A.sees(c.deal, c.id); }), h = "";
    var row = function (c) {
      var bad = c.items.filter(function (i) { return i.state === "proposed" && blocked(i); }).length, left = c.items.filter(function (i) { return i.state === "proposed"; }).length;
      var what = c.title.split(":")[0], note = !c.past && A.status(c) === "review" ? left + " open" + (bad ? ', <span class="bad">' + bad + " to fix</span>" : "") : "";
      return '<li><a href="#call/' + c.id + '"' + (cur && c.id === cur.id ? ' aria-current="page"' : "") + "><b>" + esc(S.crm[c.deal].company) + "</b><time>" + A.day(c.at) + "</time><span>" + esc(what) + (note ? " · " + note : "") + "</span></a></li>";
    };
    GROUPS.forEach(function (g) {
      var cs = seen.filter(function (c) { return A.status(c) === g[0]; });
      if (cs.length) h += "<h2>" + g[1] + "</h2><ul>" + cs.map(row).join("") + "</ul>";
    });
    var past = D.past.filter(function (c) { return A.sees(c.deal, c.id); }).slice().reverse();
    if (past.length) h += "<h2>Earlier</h2><ul>" + past.map(row).join("") + "</ul>";
    return '<nav class="side" aria-label="Calls" data-scroll="calls">' + (h || A.empty("No calls yet", "Calls you were on, and calls on your deals, show up here.")) + "</nav>";
  }
  A.views.calls = function () {
    var first = S.calls.filter(function (c) { return A.status(c) === "review" && A.sees(c.deal, c.id); })[0] || S.calls.filter(function (c) { return A.sees(c.deal, c.id); })[0];
    if (first && matchMedia("(min-width:1024px)").matches) { S.call = first.id; S.view = "call"; return A.views.call(); }
    A.paint('<h1 class="hide">Calls</h1><div class="desk only">' + list(null) + "</div>");
  };

  /* ---------- transcript */
  function transcript(c) {
    var ev = quoted(c), s = c.stats, deal = S.crm[c.deal];
    var h = '<header><h1 tabindex="-1" id="h">' + esc(c.title) + '</h1><p class="facts"><a href="#deals/' + c.deal + '">' + esc(deal.name) + "</a><span>" + esc(deal.stage) + (deal.amount ? ", " + A.money(deal.amount) : "") + "</span><span>" + A.dow(c.at) + ", " + c.at.slice(11, 16) + "</span>" +
      (c.duration ? "<span>" + Math.round(c.duration / 60) + " min on " + esc(c.source) + "</span>" : "") + "</p></header>";
    if (c.failed) return h + A.empty("No transcript", esc(c.failed), A.can("call.review") ? A.btn("Fetch again", "refetch", { cls: "main" }) : "");
    h += '<p class="sum">' + esc(c.summary) + '</p><p class="facts">' + "<span>We talked " + s.our_share + "%</span><span>" + A.words(s.questions, "question") + " asked</span><span>Longest stretch " + A.mmss(s.longest.seconds) + ", " + esc(A.first(s.longest.who)) + "</span>" +
      (c.redacted.length ? "<span>Removed: " + c.redacted.map(function (r) { return esc(r.kind); }).join(", ") + "</span>" : "") + "</p>";
    return h + '<ol class="lines">' + c.lines.map(function (l, k) {
      var its = ev[k] || [];
      return '<li id="L' + k + '" tabindex="-1" class="' + (S.line === k ? "now" : "") + '"><span class="who ' + (A.ours(l.who) ? "us" : "them") + '">' + esc(A.first(l.who)) + "</span><time>" + A.mmss(l.t) + "</time><p>" + (its.length ? "<mark>" + A.text(l.text) + "</mark>" : A.text(l.text)) + "</p>" +
        (its.length ? '<div class="refs">' + its.map(function (i) { return A.btn(A.label(i), "focus", { cls: "ref" + (S.focus === i.id ? " on" : "") + (blocked(i) && i.state === "proposed" ? " bad" : ""), id: i.id }); }).join("") + "</div>" : "") + "</li>";
    }).join("") + "</ol>";
  }

  /* ---------- decisions */
  function quote(c, i) {
    if (i.line == null) return "";
    var l = c.lines[i.line], t = l.text.length > 110 ? l.text.slice(0, 108).replace(/\s\S*$/, "") + "…" : l.text;
    return '<button type="button" class="quote" data-act="line" data-id="' + i.id + '">“' + A.text(t) + "” <span>" + esc(A.first(l.who)) + ", " + A.mmss(l.t) + "</span></button>";
  }
  function problems(list_) {
    return list_.length ? '<ul class="probs">' + list_.map(function (p) { return '<li class="' + p.level + '">' + esc(p.text) + "</li>"; }).join("") + "</ul>" : "";
  }
  A.change_ = function (i) { return (i.from != null && i.from !== "" ? "<s>" + A.val(i.field, i.from) + "</s> <span aria-hidden=\"true\">→</span> " : "") + "<b>" + A.val(i.field, i.to) + "</b>"; };
  function editor(i) {
    var h = '<form class="edit" data-form="edit" data-id="' + i.id + '">', cancel = A.btn("Cancel", "cancel");
    if (i.kind === "crm") {
      h += '<label for="ed">' + A.FIELD[i.field] + "</label>" + (i.field === "stage" ? '<select id="ed">' + A.options(D.stages, i.to) + "</select>"
        : '<input id="ed" ' + (i.field === "amount" ? 'type="number" min="0" step="any" required' : i.field === "close_date" ? 'type="date" required' : 'type="text" maxlength="300" required') + ' value="' + esc(i.to) + '">');
    } else if (i.kind === "action") {
      h += (i.waiting_on ? "" : '<label for="ed-owner">Owner</label><select id="ed-owner">' + Object.keys(D.team).map(function (u) { return '<option value="' + u + '"' + (u === i.owner ? " selected" : "") + ">" + esc(A.name(u)) + "</option>"; }).join("") + "</select>") +
        '<label for="ed-due">Due</label><input id="ed-due" type="date" value="' + esc(i.due || "") + '">';
    } else h += '<label for="ed-body">Message</label><textarea id="ed-body" rows="14" maxlength="5000">' + esc(i.body) + '</textarea><div id="ed-check" role="status">' + problems(i.problems) + "</div>";
    return h + '<div class="row"><button class="btn main">Check and save</button>' + cancel + "</div></form>";
  }
  function body(c, i) {
    if (S.edit === i.id) return editor(i);
    if (i.kind === "crm") return '<p class="chg">' + A.change_(i) + "</p>";
    if (i.kind === "action") return '<p class="chg"><b>' + esc(i.text) + '</b></p><p class="small">' + esc(A.name(i.owner || i.waiting_on)) + (i.waiting_on ? ", customer" : "") + ", " + (i.due ? "due " + A.day(i.due) : "no date") + (i.due_phrase ? " (“" + esc(i.due_phrase) + "”)" : "") + "</p>";
    if (i.kind === "email") return '<p class="small">To ' + i.to.map(function (t) { return esc(A.name(t)); }).join(", ") + '</p><p class="chg"><b>' + esc(i.subject) + '</b></p><p class="letter">' + esc(i.body) + "</p>";
    return '<p class="chg">' + esc(i.text) + "</p>";
  }
  function decided(i) { return { accepted: "Accepted by ", rejected: "Rejected by ", awaiting_manager: "Waiting for Tom, sent by " }[i.state] + esc(A.first(i.decided_by)); }
  function row(c, i) {
    var done = i.state !== "proposed", open = !done || S.open === i.id || S.edit === i.id, may = editable(c), dis = blocked(i), h;
    h = '<li data-item="' + i.id + '" tabindex="-1" class="' + (S.focus === i.id ? "now " : "") + (done ? "done " + i.state : "") + '"><h3>' + A.label(i) + (i.needs === "manager" && i.state === "proposed" ? " <span>needs Tom</span>" : "") + "</h3>";
    if (!open) return h + '<p class="short">' + (i.kind === "crm" ? A.val(i.field, i.to) : esc(i.kind === "email" ? i.subject : i.text)) + '</p><p class="small">' + decided(i) + "</p>" + (may ? A.btn("Change", "reopen", { id: i.id, cls: "quiet", aria: "Change " + A.label(i) }) : "") + "</li>";
    h += body(c, i);
    if (S.edit === i.id) return h + "</li>";
    h += quote(c, i) + problems(i.problems);
    if (done) h += '<p class="small">' + decided(i) + "</p>";
    if (!may) return h + "</li>";
    if (i.conflict && !i.conflict_resolved && !done) h += '<div class="row">' + A.btn("Use " + A.val(i.field, i.to) + " from the call", "keep-call", { id: i.id }) + A.btn("Keep " + A.val(i.field, S.crm[c.deal][i.field]), "keep-crm", { id: i.id }) + "</div>";
    else h += '<div class="row">' + (i.state === "accepted" ? "" : A.btn(i.needs === "manager" && A.role() !== "Sales manager" ? "Send to Tom" : i.kind === "email" ? "Accept draft" : "Accept", "accept", { id: i.id, cls: "yes", off: dis, title: dis ? "Fix the problem first" : "" })) +
      (i.state === "rejected" ? "" : A.btn("Reject", "reject", { id: i.id })) + (i.kind === "decision" || i.kind === "risk" ? "" : A.btn("Edit", "edit", { id: i.id })) + "</div>";
    return h + "</li>";
  }
  function decisions(c) {
    if (c.past) return settled(c);
    if (c.status === "synced") return receipt(c);
    var st = A.status(c), n = c.items.filter(function (i) { return i.state !== "proposed"; }).length, ok = clean(c).length, may = editable(c), last = (c.undo || [])[(c.undo || []).length - 1];
    var h = '<div class="scrolls" data-scroll="dec-' + c.id + '">' + KINDS.map(function (k) {
      var its = c.items.filter(function (i) { return i.kind === k[0]; });
      return its.length ? "<section><h2>" + k[1] + "</h2><ul>" + its.map(function (i) { return row(c, i); }).join("") + "</ul></section>" : "";
    }).join("") + "</div>";
    var bar = '<p role="status">' + n + " of " + c.items.length + " decided" + (st === "manager" ? ", waiting for Tom" : "") + "</p>";
    if (!may) return h + '<div class="foot">' + bar + '<p class="small">' + esc(A.first(D.deals[c.deal].owner)) + " and Tom review this call</p></div>";
    return h + '<div class="foot">' + bar + (last && last.by === S.user ? A.btn("Undo", "undo") : "") + (ok ? A.btn("Accept " + ok + " with no problems", "accept-clean", { cls: "main" }) : "") +
      (st === "ready" || !ok ? A.btn("Sync to CRM", "sync", { cls: "main", off: st !== "ready", title: st === "ready" ? "" : st === "manager" ? "Waiting for Tom" : "Decide every proposal first" }) : "") + "</div>";
  }
  function receipt(c) {
    var s = c.synced, acc = c.items.filter(function (i) { return i.state === "accepted"; }), deal = S.crm[c.deal], em = acc.filter(function (i) { return i.kind === "email"; })[0];
    var draft = em && S.drafts.filter(function (d) { return d.subject === em.subject; })[0];
    var h = '<div class="scrolls" data-scroll="dec-' + c.id + '"><section><h2>' + (S.syncing === c.id ? "Syncing" : "Synced " + (s.by ? "by " + esc(A.first(s.by)) + ", " + A.day(s.at) : "")) + '</h2><ol class="steps" aria-live="polite">' +
      s.steps.map(function (x) { return '<li class="' + (x.run ? "run" : x.ok ? "ok" : "warn") + '"><b>' + esc(x.step) + "</b> " + esc(x.detail) + "</li>"; }).join("") + "</ol></section>";
    if (S.syncing === c.id) return h + "</div>";
    h += '<section><h2>The deal now</h2><dl class="kv">' + Object.keys(A.FIELD).map(function (f) {
      return "<dt>" + A.FIELD[f] + "</dt><dd>" + A.val(f, deal[f]) + (acc.some(function (i) { return i.field === f; }) ? ' <span class="small">from this call</span>' : "") + "</dd>";
    }).join("") + "</dl></section>";
    if (draft) h += '<section><h2>Draft, not sent</h2><p class="small">To ' + esc(draft.to.join(", ")) + '</p><p class="chg"><b>' + esc(draft.subject) + '</b></p><p class="letter">' + esc(draft.body) + "</p></section>";
    return h + "</div>";
  }
  function settled(c) {
    var ps = A.deal(c.deal).promises.filter(function (p) { return p.call === c.id; });
    return '<div class="scrolls" data-scroll="dec-' + c.id + '"><section><h2>Promised on this call</h2><ul>' + ps.map(function (p) {
      return '<li><h3>' + esc(A.first(p.by)) + '</h3><p class="chg"><b>' + esc(p.text) + "</b></p>" + A.promiseState(p) + "</li>";
    }).join("") + '</ul></section><section><a class="btn" href="#deals/' + c.deal + '">Open the deal</a></section></div>';
  }

  A.views.call = function () {
    var c = A.call(S.call);
    if (!c || !A.sees(c.deal, c.id)) return A.paint('<div class="desk">' + list(null) + '<section class="tx">' + A.empty("This call isn't available", "It doesn't exist, or it is on a deal " + esc(A.first(S.user)) + " can't open.", '<a class="btn" href="#calls">All calls</a>') + "</section></div>");
    var side = c.failed ? "transcript" : S.side;
    A.paint('<div class="desk on-' + side + (c.failed ? " alone" : "") + '">' + list(c) + '<div class="tabs"><a href="#calls">All calls</a>' + (c.failed ? "" : A.btn("Decisions", "side", { arg: "decisions", pressed: side === "decisions" }) + A.btn("Transcript", "side", { arg: "transcript", pressed: side === "transcript" })) + "</div>" +
      '<section class="tx" aria-label="Transcript" data-scroll="tx-' + c.id + '">' + transcript(c) + "</section>" + (c.failed ? "" : '<section class="dec" aria-label="Decisions">' + decisions(c) + "</section>") + "</div>");
  };
  function show(sel) { var el = A.$(sel); if (el && el.offsetParent) el.scrollIntoView({ block: "center" }); }
  A.go = function (c, line, id) {            // move the playhead, the transcript and the decisions together
    S.line = line; S.focus = id || null;
    A.render();
    if (line != null) show("#L" + line);
    if (id) show('[data-item="' + id + '"]');
  };

  /* ---------- the tape: both sides of the call, and where the quotes are */
  A.tape = function () {
    var el = A.$("#tape"), c = S.view === "call" ? A.call(S.call) : null;
    if (!c || !c.lines.length || !A.sees(c.deal, c.id)) { el.hidden = true; el.innerHTML = ""; return; }
    var ev = quoted(c), pc = function (t) { return (100 * t / c.duration).toFixed(2) + "%"; }, k = S.line, l = k == null ? null : c.lines[k], had = document.activeElement && document.activeElement.id, act = document.activeElement && document.activeElement.dataset.act;
    el.hidden = false;
    el.innerHTML = A.btn("‹", "quote-prev", { aria: "Previous quote" }) + '<div id="scrub" role="slider" tabindex="0" aria-label="Position in the call" aria-valuemin="0" aria-valuemax="' + (c.lines.length - 1) + '" aria-valuenow="' + (k || 0) + '" aria-valuetext="' + (l ? esc(A.mmss(l.t) + ", " + A.name(l.who)) : "Start") + '">' +
      c.lines.map(function (x, n) { var end = n + 1 < c.lines.length ? c.lines[n + 1].t : c.duration; return '<i class="' + (A.ours(x.who) ? "us" : "them") + (n === k ? " now" : "") + '" style="left:' + pc(x.t) + ";width:calc(" + pc(end - x.t) + ' - 1px)"></i>'; }).join("") +
      Object.keys(ev).map(function (n) { return '<b class="' + (ev[n].some(function (i) { return blocked(i) && i.state === "proposed"; }) ? "bad" : "") + '" style="left:' + pc(c.lines[n].t) + '"></b>'; }).join("") +
      (l ? '<u style="left:' + pc(l.t) + '"></u>' : "") + "</div>" + A.btn("›", "quote-next", { aria: "Next quote" }) + '<output><span class="us">Us</span><span class="them">Customer</span><b>' + A.mmss(l ? l.t : 0) + "</b> / " + A.mmss(c.duration) + "</output>";
    if (had === "scrub") A.$("#scrub").focus();
    else if (act === "quote-prev" || act === "quote-next") el.querySelector('[data-act="' + act + '"]').focus();
  };
  function toLine(n) {
    var c = A.call(S.call), hit = (quoted(c)[n] || [])[0];
    A.go(c, Math.max(0, Math.min(c.lines.length - 1, n)), hit && hit.id);
  }
  function hop(dir) {
    var ks = Object.keys(quoted(A.call(S.call))).map(Number).sort(function (a, b) { return a - b; });
    if (!ks.length) return toLine((S.line == null ? -1 : S.line) + dir);
    var nx = dir > 0 ? ks.filter(function (k) { return S.line == null || k > S.line; })[0] : ks.filter(function (k) { return S.line != null && k < S.line; }).pop();
    toLine(nx == null ? (dir > 0 ? ks[0] : ks[ks.length - 1]) : nx);
  }
  A.acts["quote-next"] = function () { hop(1); };
  A.acts["quote-prev"] = function () { hop(-1); };
  A.$("#deck").addEventListener("pointerdown", function (e) {
    var s = e.target.closest("#scrub"); if (!s) return;
    var c = A.call(S.call), b = s.getBoundingClientRect(), t = c.duration * (e.clientX - b.left) / b.width, n = 0;
    c.lines.forEach(function (l, k) { if (l.t <= t) n = k; });
    e.preventDefault(); toLine(n); A.$("#scrub").focus();
  });
  A.$("#deck").addEventListener("keydown", function (e) {
    if (e.target.id !== "scrub") return;
    var k = S.line == null ? -1 : S.line, last = A.call(S.call).lines.length - 1, to = { ArrowRight: k + 1, ArrowUp: k + 1, ArrowLeft: k - 1, ArrowDown: k - 1, Home: 0, End: last, PageUp: k + 3, PageDown: k - 3 }[e.key];
    if (to != null) { e.preventDefault(); toLine(to); }
  });

  /* ---------- review actions, the same as desk.py and service.py */
  A.recheck = function (c, i) {
    if (i.kind === "crm") {
      var r = R.checkCrm(i.field, i.to, i.line, { at: c.at, lines: c.lines }, S.crm[c.deal], { team: D.team, contacts: D.contacts, stages: D.stages, rules: S.rules });
      i.problems = r.problems.concat(i.conflict && !i.conflict_resolved ? i.problems.filter(function (p) { return p.level === "conflict"; }) : []); i.needs = r.needs;
    } else if (i.kind === "email") {
      i.problems = R.checkEmail({ to: i.to, subject: i.subject, body: i.body }, { at: c.at, lines: c.lines, speakers: c.speakers }, S.crm[c.deal], { team: D.team, contacts: D.contacts, gated: S.gated });
    } else if (i.kind === "action") {
      i.problems = i.problems.filter(function (p) { return !/before syncing\.$/.test(p.text); });
      if (!i.due && i.due_phrase) i.problems.push({ level: "warn", text: "“" + i.due_phrase + "” isn't a date. Pick one before syncing." });
    }
  };
  function remember(c) { c.undo = (c.undo || []).concat([{ by: S.user, items: A.clone(c.items) }]).slice(-10); }
  function undo(c) {
    if (c.status === "synced") return A.toast("This call is already synced.");
    if (!(c.undo || []).length || c.undo[c.undo.length - 1].by !== S.user) return A.toast("Nothing of yours to undo.");
    c.items = c.undo.pop().items; S.edit = S.open = null;
    c.items.forEach(function (i) { if (i.kind === "crm" && i.state === "proposed") A.recheck(c, i); });
  }
  A.step = function (c, text, fn) { remember(c); fn(); A.toast(typeof text === "function" ? text() : text, function () { undo(c); }); };
  A.decide = function (i, accept) { i.state = !accept ? "rejected" : i.needs === "manager" && A.role() !== "Sales manager" ? "awaiting_manager" : "accepted"; i.decided_by = S.user; };
  function next(c, i) {
    var l = order(c), k = l.indexOf(i), nx = l.slice(k + 1).concat(l.slice(0, k)).filter(function (x) { return x.state === "proposed"; })[0];
    S.open = null; S.focus = (nx || i).id; S.line = (nx || i).line;
  }
  function decide(c, i, accept) {
    if (accept && blocked(i)) return A.toast("Fix the problem first.");
    A.step(c, function () { return A.label(i) + ({ accepted: " accepted", rejected: " rejected", awaiting_manager: " sent to Tom" })[i.state]; }, function () { A.decide(i, accept); });
    next(c, i);
  }
  function save(c, i) {
    var v;
    if (i.kind === "crm") {
      v = A.$("#ed").value.trim();
      if (!v) return A.toast("Enter a value.");
      if (i.field === "amount") { v = Number(v); if (!(v >= 0 && isFinite(v))) return A.toast("Enter an amount."); }
    }
    var owner = A.$("#ed-owner") && A.$("#ed-owner").value, due = A.$("#ed-due") && A.$("#ed-due").value, text = A.$("#ed-body") && A.$("#ed-body").value;
    A.step(c, function () { return blocked(i) ? "Saved. It still has a problem to fix." : "Saved and checked"; }, function () {
      if (i.kind === "crm") { i.to = v; i.problems = i.problems.filter(function (p) { return p.level !== "fixed"; }); }
      else if (i.kind === "action") { if (owner) i.owner = owner; i.due = due || null; }
      else i.body = text;
      i.state = "proposed"; i.decided_by = null; i.edited_by = S.user; A.recheck(c, i);
    });
    S.edit = null;
  }
  function keep(c, i, which) {
    A.step(c, which === "call" ? "Using the value from the call" : "Keeping the value in the CRM", function () {
      if (which === "crm") { i.state = "rejected"; i.decided_by = S.user; }
      i.conflict_resolved = which; i.problems = i.problems.filter(function (p) { return p.level !== "conflict"; });
    });
    if (which === "crm") next(c, i);
  }
  function sync(c) {
    var deal = S.crm[c.deal], acc = c.items.filter(function (i) { return i.state === "accepted"; }), crm = acc.filter(function (i) { return i.kind === "crm"; });
    var moved = crm.filter(function (i) { return [i.from, i.to].concat(i.conflict_resolved === "call" ? [i.conflict.to] : []).indexOf(deal[i.field]) < 0; });
    if (moved.length) {
      moved.forEach(function (i) { i.conflict = { from: i.from, to: deal[i.field], by: S.user, at: D.today }; i.from = deal[i.field]; i.state = "proposed"; delete i.conflict_resolved; A.recheck(c, i);
        i.problems.push({ level: "conflict", text: "The CRM changed " + A.FIELD[i.field].toLowerCase() + " after this review." }); });
      c.undo = []; A.toast("Not synced: the CRM changed since the review."); return A.render();
    }
    var steps = [], plan = [], key = c.id + "-r" + c.rev, push = function (step, detail, ok) { steps.push({ step: step, ok: ok !== false, detail: detail }); };
    c.status = "synced"; c.synced = { by: S.user, at: D.today + "T12:00", steps: steps }; S.syncing = c.id;
    if (S.firstSync) plan.push(function () { push("CRM deal", "429 Too Many Requests: retrying with the same key, " + key + "-deal", false); S.firstSync = false; });
    plan.push(function () { crm.forEach(function (i) { deal.history.push({ field: i.field, from: deal[i.field], to: i.to, by: S.user, at: c.synced.at }); deal[i.field] = i.to; }); push("CRM deal", crm.length ? A.words(crm.length, "field") + " updated" : "no field changes"); });
    plan.push(function () { var wrong = crm.filter(function (i) { return deal[i.field] !== i.to; }); push("Read back", wrong.length ? "mismatch" : "every field matches", !wrong.length); });
    plan.push(function () { var made = acc.filter(function (i) { return i.kind === "action" && i.owner; }); made.forEach(function (i) { A.task(i.text, i.owner, i.due); }); push("Tasks", A.words(made.length, "task") + " created"); });
    plan.push(function () { var w = acc.filter(function (i) { return i.kind === "action" && i.waiting_on; }).length; push("Call note", "summary" + (w ? " and " + A.words(w, "customer promise") : "")); });
    var em = acc.filter(function (i) { return i.kind === "email"; })[0];
    if (em) plan.push(function () { S.drafts.push({ id: "DR", to: em.to.map(function (t) { return D.contacts[t].email; }), subject: em.subject, body: em.body }); push("Email", "saved as a draft for " + A.first(D.deals[c.deal].owner) + ", not sent"); });
    (function run(k) {
      if (k >= plan.length) { S.syncing = null; A.toast(deal.company + " synced"); return A.render(); }
      steps.push({ step: "Working", ok: true, detail: "", run: true }); A.render();
      setTimeout(function () { steps.pop(); plan[k](); A.render(); run(k + 1); }, 350);
    })(0);
  }
  A.task = function (title, owner, due) { var t = { id: "T-" + ("00" + (S.tasks.length + 1)).slice(-3), title: title, owner: owner, due: due || null }; S.tasks.push(t); return t.id; };

  var on = function (fn) { return function (id) { var c = A.call(S.call); fn(c, id && A.item(c, id)); A.render(); }; };
  A.acts.accept = on(function (c, i) { decide(c, i, true); });
  A.acts.reject = on(function (c, i) { decide(c, i, false); });
  A.acts.undo = on(function (c) { undo(c); });
  A.acts.edit = on(function (c, i) { S.edit = S.focus = i.id; S.line = i.line; });
  A.acts.reopen = on(function (c, i) { S.open = S.focus = i.id; S.line = i.line; });
  A.acts.cancel = on(function () { S.edit = null; });
  A.acts["keep-call"] = on(function (c, i) { keep(c, i, "call"); });
  A.acts["keep-crm"] = on(function (c, i) { keep(c, i, "crm"); });
  A.acts["accept-clean"] = on(function (c) { var its = clean(c); A.step(c, A.words(its.length, "proposal") + " accepted", function () { its.forEach(function (i) { A.decide(i, true); }); }); next(c, its[its.length - 1]); });
  A.acts.sync = function () { sync(A.call(S.call)); };
  A.acts.refetch = function () { A.toast("Still no audio from " + A.call(S.call).source + "."); };
  A.acts.side = function (id, arg) { S.side = arg; A.render(); };
  A.acts.focus = function (id) { S.side = "decisions"; var c = A.call(S.call); A.go(c, A.item(c, id).line, id); };
  A.acts.line = function (id) { S.side = "transcript"; var c = A.call(S.call); A.go(c, A.item(c, id).line, id); };
  A.forms = { edit: function (id) { var c = A.call(S.call); save(c, A.item(c, id)); A.render(); } };
  A.liveCheck = function (text) {
    var c = A.call(S.call), i = A.item(c, S.edit);
    A.$("#ed-check").innerHTML = problems(R.checkEmail({ to: i.to, subject: i.subject, body: text }, { at: c.at, lines: c.lines, speakers: c.speakers }, S.crm[c.deal], { team: D.team, contacts: D.contacts, gated: S.gated }));
  };
  A.keys = function (e) {                    // j k a x e u, only while the focus is on the call
    var c = A.call(S.call); if (!c || c.failed || !e.target.closest(".dec,.tx")) return;
    var l = order(c), k = l.map(function (x) { return x.id; }).indexOf(S.focus), i = l[k], act = { a: "accept", x: "reject", e: "edit", u: "undo" }[e.key];
    if ((e.key === "j" || e.key === "k") && l.length) {
      var nx = l[Math.max(0, Math.min(l.length - 1, k + (e.key === "j" ? 1 : -1)))]; e.preventDefault(); A.go(c, nx.line, nx.id);
      var el = A.$('[data-item="' + nx.id + '"]'); if (el) el.focus({ preventScroll: true });
    } else if (act && editable(c) && (act === "undo" || (i && (act !== "edit" || i.kind !== "decision" && i.kind !== "risk")))) { e.preventDefault(); A.acts[act](i && i.id); var to = A.$('[data-item="' + S.focus + '"]'); if (to) to.focus({ preventScroll: true }); if (act === "edit") { var f = A.$("#ed,#ed-owner,#ed-due,#ed-body"); if (f) f.focus(); } }
  };
})(App);
