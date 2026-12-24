/* Calls: the list, and one call with its transcript beside the CRM changes it leads to. */
(function (A) {
  "use strict";
  var S = A.S, D = A.D, R = A.R, esc = A.esc;
  var STATUS = { review: ["To review", "accent"], manager: ["Waiting for Tom", "warn"], ready: ["Ready to sync", "good"], failed: ["No transcript", "bad"], synced: ["Synced", ""] };
  var KINDS = [["crm", "CRM fields"], ["action", "Tasks"], ["decision", "Decisions"], ["risk", "Risks"], ["email", "Follow-up email"]];
  var ICON = { stage: "milestone", amount: "circle-dollar-sign", close_date: "calendar-days", next_step: "arrow-right", competitor: "swords", decision_maker: "user-check", action: "list-checks", email: "mail", decision: "git-commit-horizontal", risk: "flag" };
  var MARK = { block: "circle-alert", conflict: "git-compare-arrows", warn: "triangle-alert", fixed: "sparkles", info: "info" };
  var blocked = R.blocked;
  A.label = function (i) { return i.kind === "crm" ? A.FIELD[i.field] : { action: "Task", email: "Email", decision: "Decision", risk: "Risk" }[i.kind]; };
  function order(c) { var o = KINDS.map(function (k) { return k[0]; }); return c.items.slice().sort(function (a, b) { return o.indexOf(a.kind) - o.indexOf(b.kind); }); }
  function clean(c) { return c.items.filter(function (i) { return i.state === "proposed" && !i.problems.length; }); }
  function editable(c) { return !c.past && c.status !== "synced" && c.status !== "failed" && A.mine(c.deal, "call.review"); }
  A.progress = function (c) {
    var open = c.items.filter(function (i) { return i.state === "proposed"; });
    return { open: open.length, fix: open.filter(blocked).length, done: c.items.length - open.length, all: c.items.length };
  };
  A.statusBadge = function (c) { var s = STATUS[A.status(c)]; return A.badge(s[0], s[1]); };

  /* ---------- list */
  function row(c) {
    var p = A.progress(c), st = A.status(c), live = !c.past && c.status !== "synced" && c.items.length;
    return '<li><a href="#call/' + c.id + '">' + A.face(S.crm[c.deal].company) + '<span class="two"><b>' + esc(S.crm[c.deal].company) + "</b><small>" + esc(c.title.split(":")[0]) + '</small></span><span class="strip" aria-hidden="true">' + (c.lines.length ? A.wave(c, 44) : "") + "</span>" +
      '<span class="two when"><span>' + A.dow(c.at) + "</span><small>" + (c.duration ? Math.round(c.duration / 60) + " min, " : "") + esc(c.source) + '</small></span><span class="prog">' + (live ? '<span class="bar"><i style="width:' + Math.round(100 * p.done / p.all) + '%"></i></span><small>' + p.done + " of " + p.all + " decided</small>" : "") + "</span>" +
      '<span class="tags">' + (p.fix && st === "review" ? A.badge(p.fix + " to fix", "bad") : "") + A.statusBadge(c) + "</span>" + A.icon("chevron-right") + "</a></li>";
  }
  A.views.calls = function () {
    var all = S.calls.concat(D.past).filter(function (c) { return A.sees(c.deal, c.id); }).sort(function (a, b) { return a.at < b.at ? 1 : -1; });
    var set = { all: all }, F = [["all", "All"], ["review", "To review"], ["manager", "With Tom"], ["ready", "Ready"], ["synced", "Synced"]];
    F.slice(1).forEach(function (f) { set[f[0]] = all.filter(function (c) { return A.status(c) === f[0]; }); });
    var seg = '<div class="seg" role="group" aria-label="Show">' + F.map(function (f) { return A.btn(f[1] + " <small>" + set[f[0]].length + "</small>", "list", { bare: 1, arg: f[0], pressed: S.list === f[0] }); }).join("") + "</div>";
    var l = set[S.list];
    A.paint(A.head("Calls", "", seg) + (l.length ? '<section class="card flush"><ul class="calls">' + l.map(row).join("") + "</ul></section>" : A.empty(all.length ? "Nothing here" : "No calls yet", all.length ? "" : "Calls you were on, and calls on your deals, show up here.", "", "phone-call")));
  };
  A.acts.list = function (id, arg) { S.list = arg; A.render(); };

  /* ---------- transcript */
  function transcript(c) {
    var ev = A.quoted(c), s = c.stats;
    var h = '<div class="well sum"><p>' + esc(c.summary) + "</p>" + (c.redacted.length ? A.badge("Removed: " + c.redacted.map(function (r) { return esc(r.kind); }).join(", "), "", "eye-off") : "") + "</div>";
    return '<section class="card flush tx-card"><div class="card-head">' + A.chip("message-square-quote", "Transcript") + '<div class="end">' + A.badge("We talked " + s.our_share + "%", s.our_share > 60 ? "warn" : "") + A.badge(A.words(s.questions, "question")) + '</div></div><div class="tx" data-scroll="tx-' + c.id + '">' + h + '<ol class="lines">' + c.lines.map(function (l, k) {
      var its = ev[k] || [], us = A.ours(l.who);
      return '<li id="L' + k + '" tabindex="-1" class="' + (us ? "us" : "them") + (S.line === k ? " now" : "") + '">' + A.face(A.name(l.who), us ? "on" : "") + '<div><p class="by"><b>' + esc(A.first(l.who)) + "</b>" + A.btn(A.mmss(l.t), "seek", { bare: 1, cls: "t", arg: k, aria: "Go to " + A.mmss(l.t) }) + '</p><p class="said">' + (its.length ? "<mark>" + A.text(l.text) + "</mark>" : A.text(l.text)) + "</p>" +
        (its.length ? '<div class="refs">' + its.map(function (i) { return A.btn(A.label(i), "focus", { bare: 1, icon: ICON[i.field || i.kind], cls: "ref" + (S.focus === i.id ? " on" : "") + (blocked(i) && i.state === "proposed" ? " bad" : ""), id: i.id }); }).join("") + "</div>" : "") + "</div></li>";
    }).join("") + "</ol></div></section>";
  }

  /* ---------- decisions */
  function quote(c, i) {
    if (i.line == null) return "";
    var l = c.lines[i.line], t = l.text.length > 110 ? l.text.slice(0, 108).replace(/\s\S*$/, "") + "…" : l.text;
    return '<button type="button" class="quote" data-act="line" data-id="' + i.id + '"><span>“' + A.text(t) + "”</span><small>" + esc(A.first(l.who)) + ", " + A.mmss(l.t) + "</small></button>";
  }
  function problems(list_) {
    return list_.length ? '<ul class="probs">' + list_.map(function (p) { return '<li class="' + p.level + '">' + A.icon(MARK[p.level] || "info") + "<span>" + esc(p.text) + "</span></li>"; }).join("") + "</ul>" : "";
  }
  A.change_ = function (i) { return (i.from != null && i.from !== "" ? "<s>" + A.val(i.field, i.from) + '</s><span class="to" aria-hidden="true">' + A.icon("arrow-right") + "</span>" : "") + "<b>" + A.val(i.field, i.to) + "</b>"; };
  function editor(i) {
    var h = '<form class="edit" data-form="edit" data-id="' + i.id + '">', cancel = A.btn("Cancel", "cancel");
    if (i.kind === "crm") {
      h += '<label for="ed">' + A.FIELD[i.field] + "</label>" + (i.field === "stage" ? '<select id="ed">' + A.options(D.stages, i.to) + "</select>"
        : '<input id="ed" ' + (i.field === "amount" ? 'type="number" min="0.01" max="1000000000" step="any" required' : i.field === "close_date" ? 'type="date" required' : 'type="text" maxlength="200" required') + ' value="' + esc(i.to) + '">');
    } else if (i.kind === "action") {
      h += (i.waiting_on ? "" : '<label for="ed-owner">Owner</label><select id="ed-owner">' + Object.keys(D.team).map(function (u) { return '<option value="' + u + '"' + (u === i.owner ? " selected" : "") + ">" + esc(A.name(u)) + "</option>"; }).join("") + "</select>") +
        '<label for="ed-due">Due</label><input id="ed-due" type="date" value="' + esc(i.due || "") + '">';
    } else h += '<label for="ed-body">Message</label><textarea id="ed-body" rows="14" maxlength="10000">' + esc(i.body) + '</textarea><div id="ed-check" role="status">' + problems(i.problems) + "</div>";
    return h + '<div class="row"><button class="btn primary">Check and save</button>' + cancel + "</div></form>";
  }
  function body(c, i) {
    if (S.edit === i.id) return editor(i);
    if (i.kind === "crm") return '<p class="chg">' + A.change_(i) + "</p>";
    if (i.kind === "action") return '<p class="chg"><b>' + esc(i.text) + '</b></p><p class="row">' + A.badge(esc(A.name(i.owner || i.waiting_on)) + (i.waiting_on ? ", customer" : ""), "", "user-round") + A.badge(i.due ? A.day(i.due) : "No date", i.due ? "" : "warn", "calendar-days") + "</p>";
    if (i.kind === "email") return '<p class="chg"><b>' + esc(i.subject) + '</b></p><p class="small">To ' + i.to.map(function (t) { return esc(A.name(t)); }).join(", ") + '</p><p class="letter">' + esc(i.body) + "</p>";
    return '<p class="chg txt">' + esc(i.text) + "</p>";
  }
  var DONE = { accepted: ["Accepted by ", "good", "check"], rejected: ["Rejected by ", "", "x"], awaiting_manager: ["Waiting for Tom, sent by ", "warn", "clock"] };
  function decided(i) { var d = DONE[i.state]; return A.badge(d[0] + esc(A.first(i.decided_by)), d[1], d[2]); }
  function item(c, i) {
    var done = i.state !== "proposed", open = !done || S.open === i.id || S.edit === i.id, may = editable(c), dis = blocked(i), h;
    h = '<li data-item="' + i.id + '" tabindex="-1" class="item ' + (S.focus === i.id ? "now " : "") + (done ? "done " + i.state : "") + (open ? "" : " shut") + '"><span class="tile">' + A.icon(ICON[i.field || i.kind]) + "</span>";
    if (!open) return h + '<div class="two"><h3>' + A.label(i) + '</h3><p class="short">' + (i.kind === "crm" ? A.val(i.field, i.to) : esc(i.kind === "email" ? i.subject : i.text)) + "</p>" + decided(i) + "</div>" + (may ? A.btn("Change", "reopen", { id: i.id, cls: "sm ghost", aria: "Change " + A.label(i) }) : "") + "</li>";
    h += '<div class="in"><div class="it-head"><h3>' + A.label(i) + "</h3>" + (done ? decided(i) : i.needs === "manager" ? A.badge("Needs Tom", "warn", "stamp") : "") + "</div>" + body(c, i);
    if (S.edit === i.id) return h + "</div></li>";
    h += quote(c, i) + problems(i.problems);
    if (!may) return h + "</div></li>";
    if (i.conflict && !i.conflict_resolved && !done) h += '<div class="row">' + A.btn("Use " + A.val(i.field, i.to) + " from the call", "keep-call", { id: i.id, cls: "sm yes" }) + A.btn("Keep " + A.val(i.field, S.crm[c.deal][i.field]), "keep-crm", { id: i.id, cls: "sm" }) + "</div>";
    else h += '<div class="row">' + (i.state === "accepted" ? "" : A.btn(i.needs === "manager" && A.role() !== "Sales manager" ? "Send to Tom" : i.kind === "email" ? "Accept draft" : "Accept", "accept", { id: i.id, cls: "sm yes", icon: "check", off: dis, title: dis ? "Fix the problem first" : "" })) +
      (i.state === "rejected" ? "" : A.btn("Reject", "reject", { id: i.id, cls: "sm", icon: "x" })) + (i.kind === "decision" || i.kind === "risk" ? "" : A.btn("Edit", "edit", { id: i.id, cls: "sm", icon: "pencil" })) + "</div>";
    return h + "</div></li>";
  }
  function panel(icon, title, end, body, foot) { return '<section class="card flush dec" aria-label="Decisions"><div class="card-head">' + A.chip(icon, title) + (end ? '<div class="end">' + end + "</div>" : "") + "</div>" + body + (foot ? '<div class="foot">' + foot + "</div>" : "") + "</section>"; }
  function decisions(c) {
    if (c.past) return settled(c);
    if (c.status === "synced") return receipt(c);
    var st = A.status(c), p = A.progress(c), ok = clean(c).length, may = editable(c), last = (c.undo || [])[(c.undo || []).length - 1];
    var h = '<div class="scrolls" data-scroll="dec-' + c.id + '">' + KINDS.map(function (k) {
      var its = c.items.filter(function (i) { return i.kind === k[0]; });
      return its.length ? "<h3 class=\"group\">" + k[1] + "</h3><ul>" + its.map(function (i) { return item(c, i); }).join("") + "</ul>" : "";
    }).join("") + "</div>";
    var foot = '<div class="done"><span class="bar"><i style="width:' + Math.round(100 * p.done / p.all) + '%"></i></span><p role="status">' + p.done + " of " + p.all + " decided" + (st === "manager" ? ", waiting for Tom" : "") + "</p></div>";
    if (!may) foot += '<p class="small">' + esc(A.first(D.deals[c.deal].owner)) + " and Tom review this call</p>";
    else foot += (last && last.by === S.user ? A.btn("Undo", "undo", { icon: "undo-2" }) : "") + (ok ? A.btn("Accept " + ok + " with no problems", "accept-clean", { cls: "primary" }) : "") +
      (st === "ready" || !ok ? A.btn("Sync to CRM", "sync", { cls: "primary", icon: "refresh-cw", off: st !== "ready", title: st === "ready" ? "" : st === "manager" ? "Waiting for Tom" : "Decide every proposal first" }) : "");
    return panel("git-compare-arrows", "CRM changes", p.fix ? A.badge(p.fix + " to fix", "bad") : A.statusBadge(c), h, foot);
  }
  function receipt(c) {
    var s = c.synced, acc = c.items.filter(function (i) { return i.state === "accepted"; }), deal = S.crm[c.deal], em = acc.filter(function (i) { return i.kind === "email"; })[0], live = S.syncing === c.id;
    var draft = em && S.drafts.filter(function (d) { return d.subject === em.subject; })[0];
    var h = '<div class="scrolls" data-scroll="dec-' + c.id + '"><ol class="steps" aria-live="polite">' +
      s.steps.map(function (x) { return '<li class="' + (x.run ? "run" : x.ok ? "ok" : "warn") + '">' + A.icon(x.run ? "refresh-cw" : x.ok ? "check" : "clock") + "<div><b>" + esc(x.step) + "</b><p>" + esc(x.detail) + "</p></div></li>"; }).join("") + "</ol>";
    if (!live) {
      h += '<h3 class="group">The deal now</h3><dl class="kv">' + Object.keys(A.FIELD).map(function (f) {
        return "<dt>" + A.icon(ICON[f]) + A.FIELD[f] + "</dt><dd>" + A.val(f, deal[f]) + (acc.some(function (i) { return i.field === f; }) ? " " + A.badge("From this call", "accent") : "") + "</dd>";
      }).join("") + "</dl>";
      if (draft) h += '<h3 class="group">Draft, not sent</h3><div class="well"><p class="chg"><b>' + esc(draft.subject) + '</b></p><p class="small">To ' + esc(draft.to.join(", ")) + '</p><p class="letter">' + esc(draft.body) + "</p></div>";
    }
    return panel("cloud-check", live ? "Syncing" : "Synced", s.by && !live ? '<span class="small">by ' + esc(A.first(s.by)) + ", " + A.day(s.at) + "</span>" : "", h + "</div>");
  }
  function settled(c) {
    var ps = A.deal(c.deal).promises.filter(function (p) { return p.call === c.id; });
    return panel("handshake", "Promised on this call", A.badge("Synced"), '<div class="scrolls" data-scroll="dec-' + c.id + '"><ul>' + ps.map(function (p) {
      return '<li class="item"><span class="tile">' + A.icon("handshake") + '</span><div class="in"><h3>' + esc(A.first(p.by)) + '</h3><p class="chg txt">' + esc(p.text) + "</p>" + A.promiseState(p) + "</div></li>";
    }).join("") + "</ul></div>", '<a class="btn primary" href="#deals/' + c.deal + '">Open the deal' + A.icon("arrow-right") + "</a>");
  }

  A.views.call = function () {
    var c = A.call(S.call);
    if (!c || !A.sees(c.deal, c.id)) return A.paint(A.head("Call", "", "", ["#calls", "All calls"]) + A.empty("This call isn't available", "It doesn't exist, or it is on a deal " + esc(A.first(S.user)) + " can't open.", '<a class="btn primary" href="#calls">All calls</a>', "lock"));
    var deal = S.crm[c.deal], side = S.side;
    var sub = '<a href="#deals/' + c.deal + '">' + esc(deal.stage) + (deal.amount ? ", " + A.money(deal.amount) : "") + "</a> · " + A.dow(c.at) + ", " + c.at.slice(11, 16) + (c.duration ? " · " + Math.round(c.duration / 60) + " min on " + esc(c.source) : "");
    var head = A.head(esc(c.title), sub, "", ["#calls", "All calls"]);
    if (c.failed) return A.paint(head + A.empty("No transcript", esc(c.failed), A.can("call.review") ? A.btn("Fetch again", "refetch", { cls: "primary", icon: "refresh-cw" }) : "", "mic-off"));
    A.paint(head + '<div class="desk on-' + side + '">' + A.player(c) + '<div class="seg tabs" role="group" aria-label="Show">' + A.btn("CRM changes", "side", { bare: 1, arg: "decisions", pressed: side === "decisions" }) + A.btn("Transcript", "side", { bare: 1, arg: "transcript", pressed: side === "transcript" }) + "</div>" + transcript(c) + decisions(c) + "</div>");
    A.track(c);
  };
  function show(sel) {
    var el = A.$(sel), box = el && el.closest(".tx,.scrolls"); if (!el || !el.offsetParent) return;
    if (box.scrollHeight > box.clientHeight + 1) box.scrollTop += el.getBoundingClientRect().top - box.getBoundingClientRect().top - Math.max(16, (box.clientHeight - el.offsetHeight) / 3);
    else el.scrollIntoView({ block: "center" });
  }
  A.go = function (c, line, id) {            // move the playhead, the transcript and the decisions together
    S.line = line; S.focus = id || null;
    A.render();
    if (line != null) show("#L" + line);
    if (id) show('[data-item="' + id + '"]');
    A.resume();
  };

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
      if (i.field === "amount") { v = Number(v); if (!(v > 0 && v <= 1e9)) return A.toast("Enter an amount above zero."); }
    }
    if (i.kind === "email" && !A.$("#ed-body").value.trim()) return A.toast("Write a message, or reject the draft.");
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
    c.status = "synced"; c.synced = { by: S.user, at: D.today + "T12:00", steps: steps }; S.syncing = c.id; A.undoLast = null; A.$("#toast").classList.remove("show");   // nothing from before the sync can be undone past it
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
