/* Debrief demo. Proposals and checks were produced by the Python desk; this file lays
   them out and runs the review: edits are re-checked by rules.js, sync is simulated with
   the same steps as desk.py (idempotency key, retry, read-back, draft only). */
(function () {
  "use strict";
  var D = window.DEBRIEF, R = window.DebriefRules;
  var clone = function (x) { return JSON.parse(JSON.stringify(x)); };
  var S = { user: "maya", view: "calls", call: null, focus: null, edit: null, crm: clone(D.crm), calls: clone(D.calls), tasks: clone(D.tasks),
            drafts: clone(D.drafts), notes: clone(D.notes), log: clone(D.log), rules: clone(D.rules), gated: clone(D.gated), firstSync: true, syncing: null };
  var $ = function (s) { return document.querySelector(s); };
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  var money = function (v) { return "$" + Number(v).toLocaleString("en-US"); };
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  function d8(s) { if (!s) return "—"; var d = new Date(s.slice(0, 10) + "T12:00:00"); return DOW[d.getDay()] + " " + MON[d.getMonth()] + " " + d.getDate(); }
  function mmss(t) { return Math.floor(t / 60) + ":" + ("0" + (t % 60)).slice(-2); }
  function toast(t) { var el = $("#toast"); el.textContent = t; el.classList.add("show"); clearTimeout(toast.t); toast.t = setTimeout(function () { el.classList.remove("show"); }, 2800); }
  function callById(id) { return S.calls.filter(function (c) { return c.id === id; })[0]; }
  function name(who) { return R.nameOf(who, D); }
  function first(who) { return name(who).split(" ")[0]; }
  function initials(who) { return name(who).split(" ").map(function (w) { return w[0]; }).join("").slice(0, 2); }
  function ours(who) { return !!D.team[who]; }
  function blocked(it) { return R.blocked(it); }
  var FIELD = { stage: "Stage", amount: "Amount", close_date: "Close date", next_step: "Next step", competitor: "Competitor", decision_maker: "Decision maker" };
  function val(f, v) { return v == null || v === "" ? "<i style='color:var(--faint)'>empty</i>" : f === "amount" ? money(v) : f === "close_date" ? d8(v) : esc(v); }
  function counts(c) {
    var o = { block: 0, conflict: 0, fixed: 0, decided: 0, total: c.items.length, clean: 0 };
    c.items.forEach(function (it) {
      it.problems.forEach(function (p) { if (o[p.level] != null) o[p.level]++; });
      if (it.state !== "proposed") o.decided++;
      if (it.state === "proposed" && !it.problems.length) o.clean++;
    });
    return o;
  }
  function status(c) {
    if (c.status === "failed" || c.status === "synced") return c.status;
    var st = c.items.map(function (i) { return i.state; });
    return st.indexOf("proposed") >= 0 ? "review" : st.indexOf("awaiting_manager") >= 0 ? "manager" : "ready";
  }
  var STATUS = { review: "Needs review", manager: "Waiting for Tom", ready: "Ready to sync", synced: "Synced", failed: "No transcript" };
  function note(what, c) { S.log.push({ who: S.user, what: what, call: c ? c.id : null }); }
  function awaiting() { var n = []; S.calls.forEach(function (c) { c.items.forEach(function (i) { if (i.state === "awaiting_manager") n.push({ c: c, i: i }); }); }); return n; }

  /* ------------------------------------------------------------ header */
  function renderWho() {
    $("#who").innerHTML = ["maya", "tom"].map(function (u) {
      return '<button data-user="' + u + '" class="' + (S.user === u ? "on" : "") + '" title="' + esc(D.team[u].title) + '"><span class="av' + (u === "tom" ? " mgr" : "") + '">' + initials(u) + "</span>" + first(u) + " · " + (u === "tom" ? "Manager" : "AE") + "</button>";
    }).join("");
    var n = awaiting().length; $("#apcount").textContent = n ? n : "";
    $("#riskcount").textContent = liveRisk().filter(function (r) { return r.level === "high"; }).length || "";
    document.querySelectorAll("#nav a").forEach(function (a) { a.classList.toggle("on", a.dataset.v === S.view || (S.view === "call" && a.dataset.v === "calls")); });
  }

  /* ------------------------------------------------------------ calls: the week */
  function talkBar(c, h) {
    if (!c.lines.length) return '<div class="bar"></div>';
    var tot = c.duration || 1;
    return '<div class="bar" style="height:' + (h || 6) + 'px">' + c.lines.map(function (l, k) {
      var end = k + 1 < c.lines.length ? c.lines[k + 1].t : c.duration;
      return '<i style="width:' + (100 * Math.max(1, end - (k ? l.t : 0)) / tot).toFixed(2) + "%;background:" + (ours(l.who) ? "var(--ours)" : "var(--theirs)") + '"></i>';
    }).join("") + "</div>";
  }
  function riskChip(deal) {
    var r = R.assess(deal, S.crm[deal], entriesFor(deal), D.today, { team: D.team, contacts: D.contacts });
    return r.level === "low" ? "" : '<a class="riskchip ' + r.level + '" href="#deals/' + deal + '" title="' + esc(r.signals.map(function (s) { return s.text; }).join(" ")) + '">' + r.level + " risk · " + r.score + "</a>";
  }
  function renderCalls() {
    var all = S.calls, by = {}, tally = { review: 0, manager: 0, ready: 0, synced: 0, failed: 0 };
    all.forEach(function (c) { var s = status(c); tally[s]++; var d = c.at.slice(0, 10); (by[d] = by[d] || []).push(c); });
    var h = '<h1>Good morning, ' + first(S.user) + ".</h1><p class=\"sub\">" + (S.user === "tom" ? "Your team’s calls this week. Changes that need you are under Approvals." : "Your calls this week. Claude has read each one; nothing reaches the CRM until you approve it.") + "</p>";
    h += '<div class="tally">' + [["review", "to review"], ["manager", "waiting for Tom"], ["ready", "ready to sync"], ["synced", "synced"], ["failed", "no transcript"]].map(function (x) {
      return "<div><b>" + tally[x[0]] + "</b><span>" + x[1] + "</span></div>";
    }).join("") + "</div>";
    var mon = new Date("2026-11-23T12:00:00");
    h += '<div class="week">' + [0, 1, 2, 3, 4].map(function (k) {
      var d = new Date(mon.getTime() + k * 864e5), iso = d.toISOString().slice(0, 10), cs = (by[iso] || []).concat(k === 0 ? (by["2026-11-20"] || []) : []);
      return '<div class="day' + (iso === D.today ? " today" : "") + '"><h3><b>' + DOW[d.getDay()] + "</b> " + MON[d.getMonth()] + " " + d.getDate() + (iso === D.today ? " · today" : "") + "</h3>" +
        (cs.length ? cs.map(function (c) {
          var st = status(c), n = counts(c), deal = S.crm[c.deal];
          return '<a class="cc" href="#call/' + c.id + '"><div class="t">' + c.at.slice(11, 16) + " · " + (c.duration ? Math.round(c.duration / 60) + " min · " : "") + esc(c.source) + (c.at.slice(0, 10) !== iso ? " · " + d8(c.at) : "") + "</div><h4>" + esc(deal.company) + '</h4><span class="pill ' + st + '">' + STATUS[st] + "</span> " + riskChip(c.deal).replace(/<a /, "<span ").replace(/<\/a>/, "</span>") +
            talkBar(c) + '<div class="flags">' + (st === "failed" ? "Recorder captured no audio" :
              (n.block ? '<span class="flag"><span class="dot" style="background:var(--bad)"></span>' + n.block + " blocked</span>" : "") +
              (n.conflict ? '<span class="flag"><span class="dot" style="background:var(--warn)"></span>' + n.conflict + " conflict</span>" : "") +
              (n.fixed ? '<span class="flag"><span class="dot" style="background:var(--theirs)"></span>' + n.fixed + " corrected</span>" : "") +
              '<span class="flag">' + n.decided + "/" + n.total + " decided</span>") + "</div></a>";
        }).join("") : '<div class="empty-day">No recorded calls</div>') + "</div>";
    }).join("") + "</div>";
    // waiting on customers and our tasks, across every call
    var waiting = [], mine = [];
    all.forEach(function (c) {
      c.items.forEach(function (i) {
        if (i.kind !== "action" || i.state === "rejected") return;
        (i.waiting_on ? waiting : mine).push({ c: c, i: i });
      });
    });
    var li = function (x, who) {
      var done = x.c.status === "synced", late = !done && x.i.due && x.i.due < D.today;
      return '<li><span class="chip' + (who === x.i.waiting_on ? " cust" : "") + '"><span class="av' + (D.team[who] && D.team[who].role === "manager" ? " mgr" : "") + '">' + initials(who) + "</span>" + esc(first(who)) + "</span><a href=\"#call/" + x.c.id + "/" + x.i.id + '" style="text-decoration:none">' + esc(x.i.text) + ' <span style="color:var(--faint)">· ' + esc(S.crm[x.c.deal].company) + "</span></a><span class=\"when" + (late ? " late" : "") + '">' + (late ? "overdue · " : "") + d8(x.i.due) + (done ? (x.i.waiting_on ? " · in CRM note" : " · in Asana") : " · not synced") + "</span></li>";
    };
    var sortDue = function (a, b) { return (a.i.due || "9") < (b.i.due || "9") ? -1 : 1; };
    h += '<div class="cols2"><div class="card"><h2>Follow-ups the team owes</h2><p class="sub" style="font-size:13px">From every call, owners worked out by code from who made the promise.</p><ul class="list">' +
      mine.sort(sortDue).map(function (x) { return li(x, x.i.owner); }).join("") + "</ul></div>";
    h += '<div class="card"><h2>Waiting on customers</h2><p class="sub" style="font-size:13px">Promises the customer made on a call. These go into the CRM note, not anyone’s task list.</p><ul class="list">' +
      waiting.sort(sortDue).map(function (x) { return li(x, x.i.waiting_on); }).join("") + "</ul></div></div>";
    $("#view").innerHTML = h;
  }

  /* ------------------------------------------------------------ one call */
  function evLines(c) { var m = {}; c.items.forEach(function (i) { if (i.line != null) (m[i.line] = m[i.line] || []).push(i); }); return m; }
  function lineText(t) { return esc(t).replace(/\[(phone|card|email)\]/g, '<span class="red" title="Removed before the transcript went to the model">$1 removed</span>'); }
  function itemLabel(i) { return i.kind === "crm" ? FIELD[i.field] : i.kind === "action" ? "Task" : i.kind === "email" ? "Email" : i.kind === "decision" ? "Decision" : "Risk"; }
  function renderCall() {
    var c = callById(S.call);
    if (!c) { location.hash = "#calls"; return; }
    var deal = S.crm[c.deal], st = status(c);
    var h = '<div class="callhead"><div style="flex:1">' + '<span style="float:right">' + riskChip(c.deal) + '</span><a class="back" href="#calls">← This week</a><h1 style="margin-top:6px">' + esc(c.title) + '</h1><div class="meta"><span class="pill ' + st + '">' + STATUS[st] + "</span><span>" + esc(deal.name) + "</span><span>·</span><span>" + esc(deal.stage) + (deal.amount ? " · " + money(deal.amount) : "") + "</span><span>·</span><span>" + d8(c.at) + " " + c.at.slice(11, 16) + "</span>" + (c.duration ? "<span>·</span><span>" + Math.round(c.duration / 60) + " min, " + esc(c.source) + "</span>" : "") + "</div></div></div>";
    if (c.failed) {
      h += '<div class="failbox"><div class="big">No transcript</div><p style="font-size:16px">' + esc(c.failed) + '</p><p class="sub">Nothing was sent to the model and nothing will be written to the CRM for this call.</p><div style="display:flex;gap:8px;justify-content:center;margin-top:18px"><button class="btn primary" data-act="refetch">Fetch again from ' + esc(c.source) + '</button><button class="btn" data-act="manual">Add notes by hand</button></div></div>';
      $("#view").innerHTML = h; return;
    }
    var ev = evLines(c), tot = c.duration || 1;
    h += '<div class="ws"><section class="tx"><div class="sumbox"><div class="lbl">Claude’s summary</div><p>' + esc(c.summary) + "</p></div>";
    h += '<div class="timeline"><div class="lbl">The call</div><div class="tl" title="Click to jump">' + c.lines.map(function (l, k) {
      var end = k + 1 < c.lines.length ? c.lines[k + 1].t : c.duration;
      return '<i data-line="' + k + '" class="' + (ours(l.who) ? "o" : "c") + (S.focusLine === k ? " hl" : "") + '" style="width:' + (100 * Math.max(1, end - (k ? l.t : 0)) / tot).toFixed(2) + '%" title="' + esc(name(l.who)) + " · " + mmss(l.t) + '"></i>';
    }).join("") + '</div><div class="marks">' + Object.keys(ev).map(function (k) {
      var l = c.lines[k], bad = ev[k].some(blocked);
      return '<b data-line="' + k + '" class="' + (bad ? "block" : "") + '" style="left:' + (100 * (l.t + 2) / tot).toFixed(2) + '%" title="' + ev[k].length + ' proposal(s) quote this"></b>';
    }).join("") + "</div>";
    var s = c.stats;
    h += '<div class="talk"><span><span class="dot" style="background:var(--ours)"></span> Ledgerline <b>' + s.our_share + '%</b></span><span><span class="dot" style="background:var(--theirs)"></span> Customer <b>' + (100 - s.our_share) + "%</b></span><span>Questions we asked <b>" + s.questions + "</b></span><span>Longest stretch <b>" + s.longest.seconds + "s</b> (" + esc(first(s.longest.who)) + ")</span></div></div>";
    if (c.redacted.length) h += '<div class="redact">Removed before the transcript went to the model: ' + c.redacted.map(function (r) { return r.kind; }).join(", ") + ". Quotes are checked against the redacted text.</div>";
    h += '<div class="lines" id="lines">' + c.lines.map(function (l, k) {
      var its = ev[k] || [];
      return '<div class="ln' + (its.length ? " ev" : "") + (S.focusLine === k ? " focus" : "") + '" id="L' + k + '"><span class="ts">' + mmss(l.t) + '</span><span class="sp ' + (ours(l.who) ? "o" : "c") + '">' + esc(c.speakers[l.who] || name(l.who)) + '</span><span class="tt">' + lineText(l.text) + "</span>" +
        (its.length ? '<div class="tags">' + its.map(function (i) { return '<span data-item="' + i.id + '">' + itemLabel(i) + (blocked(i) ? " ✗" : "") + "</span>"; }).join("") + "</div>" : "") + "</div>";
    }).join("") + "</div></section>";
    h += '<aside class="db">' + (c.status === "synced" ? receiptHTML(c) : debriefHTML(c)) + "</aside></div>";
    $("#view").innerHTML = h;
    if (S.focusLine != null) { var el = document.getElementById("L" + S.focusLine); if (el) el.scrollIntoView({ block: "center" }); }
    if (S.focus) { var it = document.querySelector('[data-id="' + S.focus + '"]'); if (it) it.scrollIntoView({ block: "nearest" }); }
  }

  function quote(c, i) {
    if (i.line == null) return '<span class="ev" style="cursor:default;color:var(--bad)">No matching line in the call</span>';
    var l = c.lines[i.line], t = l.text.length > 120 ? l.text.slice(0, 118) + "…" : l.text;
    return '<a class="ev" data-line="' + i.line + '">“' + lineText(t) + "” <small>— " + esc(first(l.who)) + ", " + mmss(l.t) + "</small></a>";
  }
  function probsHTML(i) {
    if (!i.problems.length) return "";
    var ic = { block: "✗", conflict: "≠", fixed: "↺", warn: "!", info: "i" };
    return '<ul class="probs">' + i.problems.map(function (p) { return '<li class="' + p.level + '"><i>' + ic[p.level] + "</i><span>" + esc(p.text) + "</span></li>"; }).join("") + "</ul>";
  }
  function actsHTML(i, editable) {
    var dis = blocked(i);
    if (i.state === "accepted" || i.state === "rejected" || i.state === "awaiting_manager")
      return '<div class="acts"><button class="ib" data-act="undo" title="Undo (u)">↶</button></div>';
    return '<div class="acts">' + (editable ? '<button class="ib e" data-act="edit" title="Edit (e)">✎</button>' : "") +
      '<button class="ib n" data-act="reject" title="Reject (x)">✕</button><button class="ib y" data-act="accept" title="' + (dis ? "Fix the problem first" : "Accept (a)") + '"' + (dis ? " disabled style=\"opacity:.35\"" : "") + ">✓</button></div>";
  }
  function stateHTML(i) {
    if (i.state === "accepted") return '<div class="state accepted">✓ Accepted by ' + esc(first(i.decided_by)) + "</div>";
    if (i.state === "rejected") return '<div class="state rejected">Rejected by ' + esc(first(i.decided_by)) + "</div>";
    if (i.state === "awaiting_manager") return '<div class="state awaiting_manager">Accepted by ' + esc(first(i.decided_by)) + " · waiting for Tom</div>";
    return "";
  }
  function itemHTML(c, i) {
    var cls = "it " + i.state + (blocked(i) && i.state === "proposed" ? " blocked" : "") + (S.focus === i.id ? " focus" : "");
    var h = '<div class="' + cls + '" data-id="' + i.id + '" tabindex="0"><div class="row"><div class="what">';
    if (i.kind === "crm") {
      h += '<div class="fld">' + FIELD[i.field] + (i.needs === "manager" ? ' <span class="pill manager" style="font-size:10.5px;padding:0 7px">manager</span>' : "") + '</div><div class="chg">' + (i.from != null && i.from !== "" ? "<s>" + val(i.field, i.from) + "</s> → " : "") + "<b>" + val(i.field, i.to) + "</b></div>";
      if (S.edit === i.id) {
        var inp = i.field === "stage" ? '<select id="ed">' + D.stages.map(function (s) { return "<option" + (s === i.to ? " selected" : "") + ">" + s + "</option>"; }).join("") + "</select>"
          : i.field === "amount" ? '<input id="ed" type="number" step="100" value="' + esc(i.to) + '">' : i.field === "close_date" ? '<input id="ed" type="date" value="' + esc(i.to || "") + '">' : '<input id="ed" value="' + esc(i.to) + '" style="min-width:260px">';
        h += '<div class="editor">' + inp + '<button class="btn sm primary" data-act="save">Check and save</button><button class="btn sm" data-act="cancel">Cancel</button></div>';
      }
      if (i.conflict && !i.conflict_resolved) {
        var cur = S.crm[c.deal][i.field];
        h += '<div class="conf"><button class="btn sm" data-act="keep-call">Use the call: ' + val(i.field, i.to) + '</button><button class="btn sm" data-act="keep-crm">Keep the CRM: ' + val(i.field, cur) + "</button></div>";
      }
    } else if (i.kind === "action") {
      var who = i.owner || i.waiting_on;
      h += '<div class="chg" style="font-size:14.5px">' + esc(i.text) + '</div><div class="chips"><span class="chip' + (i.waiting_on ? " cust" : "") + '"><span class="av' + (i.owner === "tom" ? " mgr" : "") + '">' + initials(who) + "</span>" + esc(name(who)) + (i.waiting_on ? " (customer)" : "") + '</span><span class="chip" style="padding-left:9px">' + (i.due ? "Due " + d8(i.due) : "No date") + (i.due_phrase ? ' <span style="color:var(--faint);font-weight:500">“' + esc(i.due_phrase) + "”</span>" : "") + "</span></div>";
      if (S.edit === i.id) h += '<div class="editor">' + (i.waiting_on ? "" : '<select id="ed-owner">' + Object.keys(D.team).map(function (u) { return '<option value="' + u + '"' + (u === i.owner ? " selected" : "") + ">" + esc(name(u)) + "</option>"; }).join("") + "</select>") +
        '<input id="ed-due" type="date" value="' + esc(i.due || "") + '"><button class="btn sm primary" data-act="save">Save</button><button class="btn sm" data-act="cancel">Cancel</button></div>';
    } else {
      h += '<div class="chg" style="font-size:14.5px">' + esc(i.text) + "</div>";
    }
    h += quote(c, i) + probsHTML(i) + stateHTML(i) + "</div>" + actsHTML(i, i.kind === "crm" || i.kind === "action") + "</div></div>";
    return h;
  }
  function mailHTML(c, i) {
    var cls = "mail" + (S.focus === i.id ? " focus" : ""), editing = S.edit === i.id;
    var h = '<div class="' + cls + '" data-id="' + i.id + '" style="' + (blocked(i) && i.state === "proposed" ? "box-shadow:0 0 0 2px var(--bad)" : "") + '"><div class="mh"><div><span>To</span><b>' + i.to.map(function (t) { return esc(name(t)); }).join(", ") + "</b></div><div><span>Subject</span>" + esc(i.subject) + "</div></div>";
    h += editing ? '<textarea id="ed-body" spellcheck="true">' + esc(i.body) + "</textarea>" : '<div class="body">' + esc(i.body) + "</div>";
    h += '<div style="padding:0 13px 10px">' + probsHTML(i) + stateHTML(i) + "</div>";
    h += '<div class="mf"><span class="note">Saved as a draft in ' + esc(first(c.items.length ? "maya" : "maya")) + "’s mailbox. Debrief never sends email.</span>";
    if (i.state !== "proposed") h += '<button class="btn sm" data-act="undo">Undo</button>';
    else if (editing) h += '<button class="btn sm" data-act="cancel">Cancel</button><button class="btn sm primary" data-act="save">Check and save</button>';
    else h += '<button class="btn sm" data-act="edit">Edit</button><button class="btn sm no" data-act="reject">Reject</button><button class="btn sm go" data-act="accept"' + (blocked(i) ? " disabled" : "") + ">Accept draft</button>";
    return h + "</div></div>";
  }
  function debriefHTML(c) {
    var groups = [
      ["crm", "CRM changes", "each one checked against the call and the pipeline rules"],
      ["action", "Tasks and follow-ups", "owners come from who said it"],
      ["decision", "Decisions", ""], ["risk", "Risks", ""]];
    var h = '<div class="dbscroll">';
    groups.forEach(function (g) {
      var its = c.items.filter(function (i) { return i.kind === g[0]; });
      if (!its.length) return;
      h += '<div class="sec"><h3>' + g[1] + (g[2] ? " <em>" + g[2] + "</em>" : "") + "</h3>" + its.map(function (i) { return itemHTML(c, i); }).join("") + "</div>";
    });
    var em = c.items.filter(function (i) { return i.kind === "email"; })[0];
    if (em) h += '<div class="sec"><h3>Follow-up email <em>checked for prices and promises not made on the call</em></h3>' + mailHTML(c, em) + "</div>";
    h += "</div>";
    var n = counts(c), st = status(c), pct = Math.round(100 * n.decided / (n.total || 1));
    h += '<div class="foot"><div class="fb"><div class="prog">' + n.decided + " of " + n.total + " decided" + (st === "manager" ? " · waiting for Tom" : "") + '<div class="pb"><i style="width:' + pct + '%"></i></div></div>' +
      (n.clean ? '<button class="btn" data-act="accept-clean" title="Accept every proposal with no problems">Accept ' + n.clean + " clean</button>" : "") +
      '<button class="btn go" data-act="sync"' + (st === "ready" ? "" : " disabled") + ">Sync to CRM</button></div></div>";
    return h;
  }
  function receiptHTML(c) {
    var s = c.synced, deal = S.crm[c.deal];
    var h = '<div class="card receipt"><h2>' + (S.syncing === c.id ? "Syncing…" : "Synced") + '</h2><p class="sub" style="font-size:13px">' + (s.by ? "By " + esc(name(s.by)) + " · " + d8(s.at) + " " + s.at.slice(11, 16) + " · key " + esc(c.id + "-r" + c.rev) : "") + "</p>";
    h += s.steps.map(function (x) { return '<div class="step' + (x.run ? " run" : x.ok ? "" : " retry") + '"><i>' + (x.run ? "…" : x.ok ? "✓" : "↻") + "</i><div><b>" + esc(x.step) + "</b> · " + esc(x.detail) + "</div></div>"; }).join("");
    h += "</div>";
    if (S.syncing !== c.id) {
      var acc = c.items.filter(function (i) { return i.state === "accepted"; });
      h += '<div class="card" style="margin-top:12px"><div class="lbl">Deal in the CRM now</div><table class="t" style="margin-top:6px"><tbody>' + ["stage", "amount", "close_date", "next_step", "decision_maker", "competitor"].map(function (f) {
        var changed = acc.some(function (i) { return i.field === f; });
        return "<tr><td style=\"color:var(--mute)\">" + FIELD[f] + "</td><td" + (changed ? ' style="font-weight:700"' : "") + ">" + val(f, deal[f]) + (changed ? ' <span class="tag on">from this call</span>' : "") + "</td></tr>";
      }).join("") + "</tbody></table></div>";
      var draft = S.drafts.filter(function (d) { return d.call === c.id || d.subject === (acc.filter(function (i) { return i.kind === "email"; })[0] || {}).subject; })[0];
      if (draft) h += '<div class="mail" style="margin-top:12px"><div class="mh"><div><span>Draft</span><b>' + esc(draft.id) + '</b></div><div><span>To</span>' + esc(draft.to.join(", ")) + '</div><div><span>Subject</span>' + esc(draft.subject) + '</div></div><div class="body">' + esc(draft.body) + '</div><div class="mf"><span class="note">Waiting in the mailbox for a person to send.</span></div></div>';
    }
    return h;
  }

  /* ------------------------------------------------------------ review actions */
  function dealAt(c) { return S.crm[c.deal]; }
  function recheck(c, i) {
    if (i.kind === "crm") {
      var r = R.checkCrm(i.field, i.to, i.line, { at: c.at, lines: c.lines }, dealAt(c), { team: D.team, contacts: D.contacts, stages: D.stages, rules: S.rules });
      var keep = i.conflict && !i.conflict_resolved ? i.problems.filter(function (p) { return p.level === "conflict"; }) : [];
      i.problems = r.problems.concat(keep); i.needs = r.needs;
    } else if (i.kind === "email") {
      i.problems = R.checkEmail({ to: i.to, subject: i.subject, body: i.body }, { at: c.at, lines: c.lines, speakers: c.speakers }, dealAt(c), { team: D.team, contacts: D.contacts, gated: S.gated });
    } else if (i.kind === "action") {
      i.problems = i.problems.filter(function (p) { return !/before syncing\.$/.test(p.text); });
      if (!i.due && i.due_phrase) i.problems.push({ level: "warn", text: "“" + i.due_phrase + "” isn't a date. Pick one before syncing." });
    }
  }
  function decide(c, i, accept) {
    if (accept && blocked(i)) { toast("Fix the blocking problem first."); return; }
    if (!accept) i.state = "rejected";
    else if (i.needs === "manager" && S.user !== "tom") i.state = "awaiting_manager";
    else i.state = "accepted";
    i.decided_by = S.user;
    note((accept ? "accepted " : "rejected ") + i.id, c);
    if (i.state === "awaiting_manager") toast("Sent to Tom: " + FIELD[i.field] + " changes this big need a manager.");
    nextFocus(c, i);
  }
  function nextFocus(c, i) {
    var list = order(c), k = list.indexOf(i), nx = list.slice(k + 1).concat(list.slice(0, k)).filter(function (x) { return x.state === "proposed"; })[0];
    S.focus = nx ? nx.id : i.id;
  }
  function order(c) { var o = ["crm", "action", "decision", "risk", "email"]; return c.items.slice().sort(function (a, b) { return o.indexOf(a.kind) - o.indexOf(b.kind); }); }
  function save(c, i) {
    if (i.kind === "crm") {
      var v = $("#ed").value;
      if (i.field === "amount") v = v === "" ? null : Number(v);
      if (i.field === "close_date" && !v) { toast("Pick a date."); return; }
      i.to = v;
      i.problems = i.problems.filter(function (p) { return p.level !== "fixed"; });
    } else if (i.kind === "action") {
      if ($("#ed-owner")) i.owner = $("#ed-owner").value;
      i.due = $("#ed-due").value || null;
    } else if (i.kind === "email") {
      i.body = $("#ed-body").value;
    }
    recheck(c, i);
    i.edited_by = S.user; S.edit = null;
    note("edited " + i.id, c);
    toast(blocked(i) ? "Saved, but it still has a blocking problem." : "Saved and re-checked: no blocking problems.");
  }
  function resolveConflict(c, i, keep) {
    if (keep === "crm") { i.state = "rejected"; i.decided_by = S.user; }
    i.conflict_resolved = keep;
    i.problems = i.problems.filter(function (p) { return p.level !== "conflict"; });
    note("kept the " + (keep === "call" ? "call" : "CRM") + " value on " + i.id, c);
  }
  function sync(c) {
    if (status(c) !== "ready") return;
    var acc = c.items.filter(function (i) { return i.state === "accepted"; }), key = c.id + "-r" + c.rev, deal = S.crm[c.deal];
    var fields = {}; acc.forEach(function (i) { if (i.kind === "crm") fields[i.field] = i.to; });
    var steps = [];
    c.status = "synced"; c.synced = { by: S.user, at: D.today + "T" + new Date().toTimeString().slice(0, 5), steps: steps }; S.syncing = c.id;
    var plan = [];
    if (S.firstSync) plan.push(function () { steps.push({ step: "CRM deal", ok: false, detail: "429 Too Many Requests: retry after 2s; retrying with the same idempotency key " + key + "-deal" }); S.firstSync = false; });
    plan.push(function () {
      Object.keys(fields).forEach(function (f) { (deal.history = deal.history || []).push({ field: f, from: deal[f], to: fields[f], by: S.user, at: c.synced.at }); deal[f] = fields[f]; });
      var n = Object.keys(fields).length;
      steps.push({ step: "CRM deal", ok: true, detail: n ? n + " field" + (n !== 1 ? "s" : "") + " updated" : "no field changes" });
    });
    plan.push(function () {
      var wrong = Object.keys(fields).filter(function (f) { return S.crm[c.deal][f] !== fields[f]; });
      steps.push({ step: "Read back", ok: !wrong.length, detail: wrong.length ? "mismatch on " + wrong.join(", ") : "every field matches" });
    });
    plan.push(function () {
      var made = acc.filter(function (i) { return i.kind === "action" && i.owner; });
      made.forEach(function (i) { S.tasks.push({ id: "T-" + ("00" + (S.tasks.length + 1)).slice(-3), title: i.text, owner: i.owner, due: i.due }); });
      steps.push({ step: "Tasks", ok: true, detail: made.length + " task" + (made.length !== 1 ? "s" : "") + " created" });
    });
    plan.push(function () {
      var w = acc.filter(function (i) { return i.kind === "action" && i.waiting_on; });
      S.notes.push({ deal: c.deal, text: c.summary });
      steps.push({ step: "Call note", ok: true, detail: "summary" + (w.length ? " and " + w.length + " item" + (w.length !== 1 ? "s" : "") + " waiting on the customer" : "") });
    });
    var em = acc.filter(function (i) { return i.kind === "email"; })[0];
    if (em) plan.push(function () {
      var d = { id: "DR-" + ("00" + (S.drafts.length + 1)).slice(-3), to: em.to.map(function (t) { return D.contacts[t].email; }), subject: em.subject, body: em.body, call: c.id };
      S.drafts.push(d);
      steps.push({ step: "Email", ok: true, detail: "saved as draft " + d.id + " in " + first(S.user) + "’s mailbox, not sent" });
    });
    note("synced to CRM", c);
    (function next(k) {
      if (k >= plan.length) { S.syncing = null; toast("Synced " + S.crm[c.deal].company + ". Read-back matches."); render(); return; }
      steps.push({ step: "…", ok: true, detail: "working", run: true }); render();
      setTimeout(function () { steps.pop(); plan[k](); render(); next(k + 1); }, k === 0 ? 500 : 380);
    })(0);
  }

  /* ------------------------------------------------------------ approvals */
  function renderApprovals() {
    var q = awaiting(), isTom = S.user === "tom";
    var h = "<h1>Approvals</h1><p class=\"sub\">Changes the rules send to the sales manager: deal amounts that move " + S.rules.manager_amount_change_pct + "% or more, and Closed Won or Closed Lost." + (isTom ? "" : " You’re viewing as Maya; switch to Tom to approve.") + "</p><div style=\"margin-top:18px\">";
    if (!q.length) h += '<div class="failbox" style="margin:20px 0"><div class="big" style="font-size:30px">Nothing waiting</div><p class="sub">When Maya accepts a change that needs a manager, it shows up here with the line from the call that backs it.</p><a class="btn" href="#call/C-102" style="text-decoration:none;display:inline-block;margin-top:8px">Open the Alder Health call</a></div>';
    q.forEach(function (x) {
      var i = x.i, c = x.c, l = i.line != null ? c.lines[i.line] : null;
      h += '<div class="aq" data-call="' + c.id + '" data-id="' + i.id + '"><div><div class="lbl">' + esc(S.crm[c.deal].name) + " · " + FIELD[i.field] + " · accepted by " + esc(first(i.decided_by)) + '</div><div class="chg">' + (i.from != null ? "<s style=\"color:var(--faint)\">" + val(i.field, i.from) + "</s> → " : "") + "<b>" + val(i.field, i.to) + "</b></div>" + probsHTML(i) +
        (l ? "<blockquote>“" + lineText(l.text) + "” — " + esc(c.speakers[l.who] || name(l.who)) + ", " + mmss(l.t) + ' · <a href="#call/' + c.id + "/" + i.id + '">open call</a></blockquote>' : "") + "</div>" +
        '<div style="display:flex;gap:8px">' + (isTom ? '<button class="btn no" data-act="mgr-no">Send back</button><button class="btn mgr" data-act="mgr-yes">Approve</button>' : '<button class="btn" data-user="tom">Switch to Tom</button>') + "</div></div>";
    });
    var done = S.log.filter(function (l) { return /^(approved|sent back)/.test(l.what); });
    h += '</div><div class="card" style="margin-top:18px"><h2>How the rules route a change</h2><ul class="list" style="font-size:13.5px">' +
      "<li>Maya accepts a change. If it moves the amount " + S.rules.manager_amount_change_pct + "% or more, or closes the deal, it waits here instead of going to the CRM.</li>" +
      "<li>The call can’t sync until every change is decided, so nothing half-approved reaches the CRM.</li>" +
      "<li>Approving shows the exact line from the call; the threshold is a setting under Rules.</li></ul>" +
      (done.length ? '<h2 style="margin-top:16px">Decided today</h2><ul class="list">' + done.reverse().map(function (l) { return "<li><b>" + esc(first(l.who)) + "</b> " + esc(l.what) + " · " + esc(l.call) + "</li>"; }).join("") + "</ul>" : "") + "</div>";
    $("#view").innerHTML = h;
  }

  /* ------------------------------------------------------------ rules */
  function recheckAll() { S.calls.forEach(function (c) { if (c.status === "synced") return; c.items.forEach(function (i) { if (i.kind === "crm" || i.kind === "email") { var was = i.state; recheck(c, i); if (blocked(i) && was !== "proposed" && was !== "rejected") { i.state = "proposed"; } } }); }); }
  function whatIf(pct) {
    var rows = [];
    S.calls.forEach(function (c) {
      if (status(c) === "synced" || c.failed) return;
      c.items.forEach(function (i) {
        if (i.kind !== "crm" || i.field !== "amount" || (i.state !== "proposed" && i.state !== "awaiting_manager") || i.to == null) return;
        var a = S.crm[c.deal].amount; if (!a) return;
        var ch = Math.round(100 * (i.to - a) / a), now = Math.abs(ch) >= S.rules.manager_amount_change_pct, would = Math.abs(ch) >= pct;
        rows.push('<li><span><b>' + esc(S.crm[c.deal].company) + "</b> " + money(a) + " → " + money(i.to) + ' <span style="color:var(--mute)">(' + (ch > 0 ? "+" : "") + ch + "%)</span></span>" +
          '<span class="chg ' + (would === now ? "same" : would ? "to" : "off") + '">' + (would === now ? (now ? "Tom, as now" : "rep, as now") : would ? "would go to Tom" : "rep could accept") + "</span></li>");
      });
    });
    var changed = pct !== S.rules.manager_amount_change_pct;
    return '<div class="lbl">What-if on open amount changes</div><ul class="list" style="margin:6px 0">' + (rows.join("") || '<li style="color:var(--mute)">No open amount changes.</li>') + "</ul>" +
      (changed ? '<button class="btn primary sm" data-act="apply-thr">Apply ' + pct + "% and re-check every call</button>" : '<span style="font-size:12px;color:var(--mute)">Drag to preview; nothing changes until you apply.</span>');
  }
  function renderRules() {
    var h = "<h1>Rules</h1><p class=\"sub\">What code checks before anything reaches the CRM. Change a setting and every open call is re-checked at once.</p>";
    h += '<div class="grid3"><div class="card"><h2>Pipeline</h2><div class="stagepath">' + D.stages.map(function (s) { return '<span class="' + (S.rules.manager_for_stage.indexOf(s) >= 0 ? "mgr" : "") + '">' + s + "</span>"; }).join("") + '</div><ul class="list" style="font-size:13px">' +
      "<li>A deal moves forward one stage per call at most.</li><li>Proposal needs an amount and a close date; Negotiation also needs a decision maker.</li><li>Closed Won needs the customer agreeing on the call, and the manager.</li><li>Amounts must be said on the call. Close dates are worked out by code from what was said, relative to the call date.</li></ul></div>";
    h += '<div class="card"><h2>Manager approval</h2><p class="sub" style="font-size:13px">Amount changes at or above this go to ' + esc(D.team.tom.name) + ".</p><div style=\"display:flex;gap:10px;align-items:center;margin-top:14px\"><input type=\"range\" id=\"thr\" min=\"5\" max=\"50\" step=\"5\" value=\"" + (S.thrPreview || S.rules.manager_amount_change_pct) + '"><b id="thrv" style="font:700 22px var(--serif);min-width:56px">' + (S.thrPreview || S.rules.manager_amount_change_pct) + '%</b></div><div class="whatif" id="whatif">' + whatIf(S.thrPreview || S.rules.manager_amount_change_pct) + "</div>" +
      '<h2 style="margin-top:20px">Promises that need approval</h2><p class="sub" style="font-size:13px">An email may only contain these if the customer and the rep agreed on the call.</p><div class="chips" id="gated">' + S.gated.map(function (g, k) { return '<span class="chip" style="padding-left:9px">' + esc(g) + ' <button data-gate="' + k + '" style="border:0;background:none;color:var(--faint);padding:0 0 0 2px" title="Remove">×</button></span>'; }).join("") + '</div><div class="editor"><input id="newgate" placeholder="e.g. free onboarding"><button class="btn sm" data-act="addgate">Add</button></div></div>';
    h += '<div class="card"><h2>Connectors</h2>' + [["Zoom, Google Meet, Gong, Fireflies", "Transcripts by webhook or API, parsed to one shape", 0], ["HubSpot, Pipedrive, Salesforce", "Deals, notes, tasks · idempotency keys, read-back", 0], ["Asana", "Tasks for our side only", 0], ["Gmail", "Drafts only, no send scope", 0], ["Claude", "Recorded outputs in this demo", 1]].map(function (x) {
      return '<div class="conn"><div><b>' + x[0] + '</b><div style="font-size:12px;color:var(--mute)">' + x[1] + '</div></div><span class="tag' + (x[2] ? "" : " on") + '">' + (x[2] ? "replay" : "mock") + "</span></div>";
    }).join("") + '<h2 style="margin-top:18px">Before the model</h2><p style="font-size:13px;color:var(--ink2);margin:6px 0 0">Phone numbers, card numbers and email addresses are removed from the transcript before it is sent. Evidence quotes are checked against the redacted text.</p></div></div>';
    h += '<div class="card" style="margin-top:16px"><h2>Activity</h2><ul class="list">' + S.log.slice().reverse().slice(0, 12).map(function (l) { return "<li><b>" + esc(first(l.who)) + "</b> " + esc(l.what) + (l.call ? ' <span style="color:var(--faint)">· ' + esc(l.call) + "</span>" : "") + "</li>"; }).join("") + "</ul></div>";
    $("#view").innerHTML = h;
  }

  /* ------------------------------------------------------------ evals */
  function renderEvals() {
    var E = D.evals;
    var h = "<h1>Evals</h1><p class=\"sub\">Some recorded model outputs contain mistakes on purpose. The run passes only if every one is caught, nothing clean is blocked, the workflow guardrails hold, the risk watch raises what it must and nothing else, and the search finds known answers. <span class=\"pill " + (E.ok ? "synced" : "failed") + "\">" + (E.ok ? "passing" : "failing") + "</span></p>";
    h += '<div class="cols2"><div class="card"><h2>Planted mistakes</h2><table class="t" style="margin-top:8px"><thead><tr><th>Call</th><th>Mistake</th><th>Caught as</th></tr></thead><tbody>' + E.planted.map(function (p) {
      return '<tr><td><a href="#call/' + p.call + "/" + p.item + '">' + esc(p.call) + "</a></td><td>" + esc(p.mistake) + '</td><td class="' + (p.caught ? "yes" : "nope") + '">' + (p.caught ? "✓ " + p.expected : "missed") + "</td></tr>";
    }).join("") + '</tbody></table><p class="sub" style="font-size:12.5px">False alarms on clean proposals: ' + (E.false_alarms.length ? esc(E.false_alarms.join(", ")) : "none") + "</p></div>";
    var G = { manager_needed_for_big_change: "Big amount changes wait for the manager", manager_can_approve: "The manager can approve them", blocked_items_cannot_be_accepted: "Blocked proposals can't be accepted", no_sync_before_review: "No sync before every proposal is decided", edited_date_is_rechecked: "An edited close date is re-checked", past_date_is_blocked: "A close date before the call is blocked", fixed_email_passes: "A fixed email passes", retry_does_not_double_write: "A retry after a 429 doesn't write twice", email_is_never_sent: "Email is saved as a draft, never sent", phone_redacted_before_model: "Phone numbers never reach the model" };
    h += '<div class="card"><h2>Guardrails</h2><table class="t" style="margin-top:8px"><tbody>' + Object.keys(E.guards).map(function (k) { return "<tr><td>" + esc(G[k] || k) + '</td><td class="' + (E.guards[k] ? "yes" : "nope") + '">' + (E.guards[k] ? "holds" : "fails") + "</td></tr>"; }).join("") + '</tbody></table><p style="margin:10px 0 0"><span class="kbd">python -m debrief eval</span></p></div></div>';
    var RK = { approver_absent: "signer absent", competitor: "competitor", close_slipped: "close date slipped", customer_promise_due: "customer promise due", price_pressure: "price pressure", amount_down: "smaller amount", quiet: "gone quiet" };
    h += '<div class="cols2" style="margin-top:16px"><div class="card"><h2>Risk watch</h2><p class="sub" style="font-size:12.5px">On Monday Nov 30, each deal must raise these signals and must not raise others. Every quote must be a real line.</p><table class="t" style="margin-top:8px"><thead><tr><th>Deal</th><th>Score</th><th>Missed</th><th>False</th><th>Quotes real</th></tr></thead><tbody>' +
      E.risk.map(function (r) { return '<tr><td><a href="#deals/' + r.deal + '">' + esc(S.crm[r.deal].company) + "</a></td><td>" + r.score + '</td><td class="' + (r.missed.length ? "nope" : "yes") + '">' + (r.missed.map(function (k) { return RK[k] || k; }).join(", ") || "none") + '</td><td class="' + (r.false.length ? "nope" : "yes") + '">' + (r.false.join(", ") || "none") + '</td><td class="' + (r.evidence_real ? "yes" : "nope") + '">' + (r.evidence_real ? "✓" : "no") + "</td></tr>"; }).join("") + "</tbody></table></div>" +
      '<div class="card"><h2>Ask the calls</h2><p class="sub" style="font-size:12.5px">Questions with a known answer: the line must be in the top three. Redacted numbers must find nothing' + (E.search_leaks.length ? "" : " (they don’t)") + '.</p><table class="t" style="margin-top:8px"><thead><tr><th>Question</th><th>From</th><th>Answer</th><th></th></tr></thead><tbody>' +
      E.search.map(function (x) { return '<tr><td><a href="#ask?q=' + encodeURIComponent(x.q) + (x.speaker !== "anyone" ? "&who=" + x.speaker : "") + '">' + esc(x.q) + "</a></td><td>" + esc(x.speaker) + "</td><td>" + esc(x.want) + '</td><td class="' + (x.found ? "yes" : "nope") + '">' + (x.found ? "✓ top 3" : "missed") + "</td></tr>"; }).join("") + "</tbody></table></div></div>";
    $("#view").innerHTML = h;
  }

  /* ------------------------------------------------------------ routing and events */
  /* ------------------------------------------------------------ deals: the risk board */
  function entriesFor(deal) {
    return S.calls.filter(function (c) { return c.deal === deal; }).map(function (c) {
      return { call: c, lines: c.lines, items: c.items, status: status(c), stats: c.stats };
    });
  }
  function liveRisk() {
    var RD = { team: D.team, contacts: D.contacts };
    return Object.keys(S.crm).map(function (d) { return R.assess(d, S.crm[d], entriesFor(d), D.today, RD); })
      .sort(function (a, b) { return b.score - a.score; });
  }
  var LVC = { high: "var(--bad)", medium: "var(--warn)", low: "var(--ok)" };
  function dial(r) { return '<div class="dial" style="background:conic-gradient(' + LVC[r.level] + " 0 " + r.score + '%,var(--sunk) 0)"><b>' + r.score + "</b></div>"; }
  var KIND = { competitor: "Competitor", price_pressure: "Price", close_slipped: "Slipping", amount_down: "Smaller", approver_absent: "Signer absent", single_threaded: "One contact",
               customer_promise_due: "Customer owes", followups_overdue: "We owe", quiet: "Quiet", rep_talked: "Talk share", flagged: "Flagged on call" };
  function renderDeals(sel) {
    var live = liveRisk(), was = {};
    D.risk.forEach(function (r) { was[r.deal] = r.score; });
    var hi = live.filter(function (r) { return r.level === "high"; }).length;
    var cur = live.filter(function (r) { return r.deal === sel; })[0] || live[0];
    var h = '<h1 data-g="deals">Deals at risk</h1><p class="sub">Code reads every call on a deal and the CRM, and adds up the signals that predict a slip. Each one quotes the line behind it and says what usually moves it. Review a call and the board changes with it.</p>';
    h += '<div class="board"><div>' + live.map(function (r) {
      var d = r.score - (was[r.deal] || 0);
      return '<a class="dl' + (r === cur ? " on" : "") + '" href="#deals/' + r.deal + '">' + dial(r) + "<div><h4>" + esc(r.company) + '</h4><div class="m">' + esc(r.stage) + (r.amount ? " · " + money(r.amount) : "") + " · " + r.signals.length + " signal" + (r.signals.length === 1 ? "" : "s") + "</div></div>" +
        '<div style="text-align:right"><span class="lv ' + r.level + '">' + r.level + "</span>" + (d ? '<div class="delta ' + (d > 0 ? "up" : "down") + '">' + (d > 0 ? "▲ +" : "▼ ") + d + " since 08:00</div>" : "") + "</div></a>";
    }).join("") + '<p class="sub" style="font-size:12.5px">The daily watch ran at 08:00 and posted to #deal-desk once per new risk; the scores here are live.</p></div>';
    h += "<div>";
    if (cur) {
      var tot = cur.signals.reduce(function (a, s) { return a + s.weight; }, 0) || 1;
      h += '<div class="card" style="padding:16px 18px"><div style="display:flex;gap:14px;align-items:center">' + dial(cur) + '<div style="flex:1"><h2>' + esc(cur.name) + '</h2><div class="m" style="font-size:13px;color:var(--mute)">' + esc(first(cur.owner)) + "’s deal · calls " + cur.calls.join(", ") + '</div></div><span class="lv ' + cur.level + '">' + cur.level + " risk</span></div>" +
        (cur.signals.length ? '<div class="stack" title="What makes up the score">' + cur.signals.map(function (s) { return '<i title="' + esc(KIND[s.kind]) + " +" + s.weight + '" style="width:' + (100 * s.weight / tot).toFixed(1) + "%;background:" + (s.evidence ? "var(--theirs)" : "var(--ours)") + '"></i>'; }).join("") + "</div>" +
          '<div style="font-size:12px;color:var(--mute)">' + cur.signals.map(function (s) { return esc(KIND[s.kind]) + " +" + s.weight; }).join(" · ") + "</div>" : '<p class="sub">Nothing on this deal’s calls or in the CRM points to a slip.</p>') + "</div>";
      h += '<div style="margin-top:12px" data-g="signals">' + cur.signals.map(function (s) {
        var e = s.evidence;
        return '<div class="sig"><div class="w">+' + s.weight + "<small>" + esc(KIND[s.kind]) + "</small></div><div><h4>" + esc(s.text) + "</h4>" +
          (e ? "<blockquote>“" + esc(e.text) + "” <span style=\"font:12px var(--sans);color:var(--mute)\">— " + esc(e.who) + ", " + mmss(e.t) + '</span><a href="#call/' + e.call + "/L" + e.line + '">open the call at ' + mmss(e.t) + " →</a></blockquote>" : "") +
          '<div class="nx"><b>Next:</b> ' + esc(s.next) + "</div></div></div>";
      }).join("") + "</div>";
      var msgs = (D.svc.slack || []).filter(function (m) { return m.text.indexOf(cur.company) === 0; });
      if (msgs.length) h += '<div class="card" style="margin-top:12px"><div class="lbl">Posted by the watch</div>' + msgs.map(function (m) { return '<div class="slackmsg"><span class="sq">#</span><div><b>' + esc(m.channel) + "</b> · Debrief<div>" + esc(m.text) + "</div></div></div>"; }).join("") + "</div>";
    }
    h += "</div></div>";
    $("#view").innerHTML = h;
  }

  /* ------------------------------------------------------------ ask the calls */
  var EXAMPLES = ["competitor", "security", "\"sign before\"", "budget", "who decides", "integration", "timeline"];
  function hl(text, terms) {
    var out = esc(text);
    terms.forEach(function (t) {
      var w = t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      var re = t.indexOf(" ") >= 0 || !/^[a-z0-9]+$/i.test(t) ? new RegExp("(" + w + ")", "ig") : new RegExp("\\b(" + w.replace(/(ing|ed|es|s|e)$/, "") + "[a-z]*)", "ig");
      out = out.replace(re, "<mark>$1</mark>");
    });
    return out;
  }
  function renderAsk(qs) {
    var q = qs.q || "", who = qs.who || "", deal = qs.deal || "";
    var link = function (o) { var p = { q: q, who: who, deal: deal }; Object.keys(o).forEach(function (k) { p[k] = o[k]; }); return "#ask?" + Object.keys(p).filter(function (k) { return p[k]; }).map(function (k) { return k + "=" + encodeURIComponent(p[k]); }).join("&"); };
    var h = '<h1>Ask the calls</h1><p class="sub">Every line said on this week’s calls, searched as the transcript was stored: after phone numbers, cards and emails were removed. A few sales words widen to what people actually say (price finds cost and rate; security finds SSO and SOC 2). Use quotes for an exact phrase.</p>';
    h += '<div class="askhead"><div class="seg">' + [["", "Anyone"], ["customer", "The customer"], ["team", "Us"]].map(function (x) { return '<button data-go="' + link({ who: x[0] }) + '" class="' + (who === x[0] ? "on" : "") + '">' + x[1] + "</button>"; }).join("") + "</div>" +
      '<select id="askdeal" aria-label="Deal"><option value="">Every deal</option>' + Object.keys(S.crm).map(function (d) { return '<option value="' + d + '"' + (d === deal ? " selected" : "") + ">" + esc(S.crm[d].company) + "</option>"; }).join("") + "</select></div>";
    h += '<div class="sugg">' + EXAMPLES.map(function (x) { return '<a href="' + link({ q: x }) + '">' + esc(x) + "</a>"; }).join("") + "</div>";
    if (!q) { $("#view").innerHTML = h + '<div class="failbox"><div class="big" style="font-size:26px">What did they say about…</div><p class="sub">Type in the bar at the top, or pick a question above.</p></div>'; return; }
    var entries = S.calls.map(function (c) { return { call: c, lines: c.lines, items: c.items }; });
    var r = R.search(entries, q, who || null, deal || null, D.team, 40);
    h += '<p style="font-size:13px;color:var(--mute)"><b style="color:var(--ink)">' + r.total + "</b> line" + (r.total === 1 ? "" : "s") + " match “" + esc(q) + "”" + (who ? " from " + (who === "team" ? "us" : "the customer") : "") + (deal ? " on " + esc(S.crm[deal].company) : "") + "</p>";
    if (!r.total) h += '<div class="failbox"><div class="big" style="font-size:24px">Nobody said that</div><p class="sub">No line on these calls matches. Try a shorter word, or one of the questions above.</p></div>';
    h += r.hits.map(function (x) {
      var c = callById(x.call);
      return '<a class="hit" href="#call/' + x.call + "/L" + x.line + '"><div class="when"><b>' + esc(S.crm[x.deal].company) + "</b>" + d8(x.at) + " · " + mmss(x.t) + "<br>" + esc(c.source) + '</div><div><div class="by ' + (x.customer ? "c" : "o") + '">' + esc(x.who) + "</div><q>" + hl(x.text, x.matched) + "</q>" +
        (x.items.length ? '<div class="tags" style="margin-top:6px">' + x.items.map(function (id) { var it = c.items.filter(function (i) { return i.id === id; })[0]; return "<span>" + esc(itemLabel(it)) + "</span>"; }).join("") + "</div>" : "") + "</div></a>";
    }).join("");
    $("#view").innerHTML = h;
  }

  /* ------------------------------------------------------------ first-run coach */
  var TOUR = [
    ["calls", ".week", "Your week of calls", "Each card is a recorded call. Claude proposed CRM changes, tasks and an email; code checked every one against the transcript."],
    ["call/C-102", ".db", "Review a call", "Click a proposal to see the line it quotes. The amount needs Tom, and someone changed it in the CRM after the call: pick which value to keep."],
    ["deals/D-204", "[data-g=signals]", "Deals at risk", "Code adds up what predicts a slip, from every call and the CRM: a competitor, a slipping date, a signer nobody has met. Each signal quotes the call and says what to do."],
    ["ask?q=competitor&who=customer", ".hit", "Ask the calls", "Search every line said this week. Click a result to open the call at that moment."],
    ["rules", "#thr", "Try a what-if", "Drag the manager threshold: you see which open changes would go to Tom before you apply it."],
    ["admin", ".kpis", "Run it for real", "Jobs, retries, API keys, signed webhooks, Slack alerts and the audit trail behind the demo."]
  ];
  var KEY = "debrief.tour.v2";
  function coach(k) {
    var box = $("#coach");
    document.querySelectorAll(".coached").forEach(function (x) { x.classList.remove("coached"); });
    if (k == null || k >= TOUR.length) { box.hidden = true; try { localStorage.setItem(KEY, "done"); } catch (e) { /* private mode */ } return; }
    var st = TOUR[k];
    if (location.hash !== "#" + st[0]) { coach.next = k; location.hash = "#" + st[0]; return; }
    var el = document.querySelector(st[1]);
    if (el) { el.classList.add("coached"); el.scrollIntoView({ block: "center", behavior: "instant" }); }
    box.innerHTML = "<h4>" + esc(st[2]) + "</h4><div>" + esc(st[3]) + '</div><div class="row"><span>' + (k + 1) + " of " + TOUR.length + '</span><div><button class="sk" data-coach="skip">Skip</button> <button class="nx" data-coach="' + (k + 1) + '">' + (k + 1 < TOUR.length ? "Next" : "Done") + "</button></div></div>";
    box.hidden = false;
    var b = el ? el.getBoundingClientRect() : null;
    box.style.top = b ? Math.min(window.innerHeight - 190, Math.max(80, b.bottom + 12)) + "px" : "100px";
    box.style.left = b ? Math.max(12, Math.min(window.innerWidth - 360, b.left)) + "px" : "24px";
  }

  function render() {
    var parts = ((location.hash.slice(1) || "calls").split("?")[0] || "calls").split("/"), hq = {};
    (location.hash.split("?")[1] || "").split("&").forEach(function (kv) { var p = kv.split("="); if (p[0]) hq[p[0]] = decodeURIComponent((p[1] || "").replace(/\+/g, " ")); });
    S.view = parts[0] === "call" ? "call" : ["calls", "deals", "ask", "approvals", "rules", "evals", "sources", "crm", "admin"].indexOf(parts[0]) >= 0 ? parts[0] : "calls";
    if (S.view === "call") {
      if (S.call !== parts[1]) { S.call = parts[1]; S.focus = null; S.focusLine = null; S.edit = null; }
      if (parts[2] && /^L\d+$/.test(parts[2]) && !render.seen) { S.focusLine = +parts[2].slice(1); var c1 = callById(S.call), hit1 = c1 && c1.items.filter(function (x) { return x.line === S.focusLine; })[0]; S.focus = hit1 ? hit1.id : null; }
      else if (parts[2] && S.focus !== parts[2] && !render.seen) { S.focus = parts[2]; var c = callById(S.call), i = c && c.items.filter(function (x) { return x.id === parts[2]; })[0]; S.focusLine = i ? i.line : null; }
      if (parts[3] === "edit") S.edit = parts[2];
    }
    render.seen = location.hash;
    renderWho();
    var OPS = window.DebriefOps;
    if (OPS && OPS[S.view]) { $("#view").innerHTML = OPS[S.view](D); return; }
    if (S.view === "deals") renderDeals(parts[1]);
    else if (S.view === "ask") { renderAsk(hq); $("#q").value = hq.q || ""; }
    else ({ calls: renderCalls, call: renderCall, approvals: renderApprovals, rules: renderRules, evals: renderEvals })[S.view]();
    if (S.view === "call" && S.focusLine != null) { var fl = document.querySelector('[data-line="' + S.focusLine + '"]'); if (fl && !render.scrolled) { render.scrolled = true; fl.scrollIntoView({ block: "center" }); } }
    if (coach.next != null) { var k = coach.next; coach.next = null; setTimeout(function () { coach(k); }, 30); }
  }
  window.addEventListener("hashchange", function () { render.seen = null; render.scrolled = false; window.scrollTo(0, 0); render(); });
  $("#askbar").addEventListener("submit", function (e) { e.preventDefault(); var v = $("#q").value.trim(); if (v) location.hash = "#ask?q=" + encodeURIComponent(v); });
  document.addEventListener("click", function (e) {
    var cz = e.target.closest("[data-coach]");
    if (cz) { return coach(cz.dataset.coach === "skip" ? null : +cz.dataset.coach); }
    var go = e.target.closest("[data-go]");
    if (go) { location.hash = go.dataset.go; return; }
    if (e.target.closest("[data-act=tour]")) { e.preventDefault(); return coach(0); }
    if (e.target.closest("[data-act=apply-thr]")) { S.rules.manager_amount_change_pct = S.thrPreview; recheckAll(); toast("Applied: every open call re-checked at " + S.thrPreview + "%."); S.thrPreview = null; return render(); }
    var t = e.target.closest("[data-user],[data-act],[data-line],[data-item],[data-gate],.it,.mail,.aq");
    if (!t) return;
    if (t.dataset.user) { S.user = t.dataset.user; toast("Now working as " + name(S.user) + ", " + D.team[S.user].title + "."); return render(); }
    if (t.dataset.gate) { S.gated.splice(+t.dataset.gate, 1); recheckAll(); toast("Removed. Every open email re-checked."); return render(); }
    if (t.dataset.line != null && !t.dataset.act) { S.focusLine = +t.dataset.line; var c0 = callById(S.call); var hit = c0 && c0.items.filter(function (i) { return i.line === S.focusLine; })[0]; if (hit) S.focus = hit.id; return render(); }
    if (t.dataset.item) { S.focus = t.dataset.item; return render(); }
    var act = t.dataset.act;
    if (act === "addgate") { var v = ($("#newgate").value || "").trim().toLowerCase(); if (v && S.gated.indexOf(v) < 0) { S.gated.push(v); recheckAll(); toast("Added. Every open email re-checked."); } return render(); }
    if (act === "refetch") return toast("Still no audio from " + callById(S.call).source + ". Ask Maya to upload the phone recording.");
    if (act === "manual") return toast("Notes typed by hand go through the same checks. (Not part of this demo.)");
    var c = callById(S.call || (t.closest(".aq") || {}).dataset && t.closest(".aq").dataset.call);
    if (t.closest(".aq")) {
      c = callById(t.closest(".aq").dataset.call);
      var qi = c.items.filter(function (x) { return x.id === t.closest(".aq").dataset.id; })[0];
      if (act === "mgr-yes") { qi.state = "accepted"; qi.decided_by = "tom"; note("approved " + qi.id, c); toast("Approved. " + S.crm[c.deal].company + " is " + (status(c) === "ready" ? "ready to sync." : "back with Maya.")); }
      if (act === "mgr-no") { qi.state = "proposed"; qi.decided_by = null; note("sent back " + qi.id, c); toast("Sent back to Maya."); }
      return render();
    }
    if (!c) return;
    if (act === "accept-clean") { var n = 0; c.items.forEach(function (i) { if (i.state === "proposed" && !i.problems.length) { decide(c, i, true); n++; } }); toast("Accepted " + n + " clean proposal" + (n !== 1 ? "s" : "") + ". The rest need a look."); return render(); }
    if (act === "sync") { sync(c); return; }
    var host = t.closest("[data-id]"); if (!host) return;
    var i = c.items.filter(function (x) { return x.id === host.dataset.id; })[0];
    S.focus = i.id;
    if (act === "accept") decide(c, i, true);
    else if (act === "reject") decide(c, i, false);
    else if (act === "undo") { i.state = "proposed"; i.decided_by = null; note("reopened " + i.id, c); }
    else if (act === "edit") S.edit = i.id;
    else if (act === "cancel") S.edit = null;
    else if (act === "save") save(c, i);
    else if (act === "keep-call") resolveConflict(c, i, "call");
    else if (act === "keep-crm") resolveConflict(c, i, "crm");
    else if (!act && i.line != null) S.focusLine = i.line;
    render();
  });
  document.addEventListener("input", function (e) {
    if (e.target.id === "thr") { S.thrPreview = +e.target.value; $("#thrv").textContent = e.target.value + "%"; $("#whatif").innerHTML = whatIf(S.thrPreview); }
    if (e.target.id === "ed-body") {   // live check while typing
      var c = callById(S.call), i = c.items.filter(function (x) { return x.id === S.edit; })[0];
      var probs = R.checkEmail({ to: i.to, subject: i.subject, body: e.target.value }, { at: c.at, lines: c.lines, speakers: c.speakers }, dealAt(c), { team: D.team, contacts: D.contacts, gated: S.gated });
      var ul = e.target.parentNode.querySelector(".probs"), html = probsHTML({ problems: probs });
      if (ul) ul.outerHTML = html || "<ul class=\"probs\"></ul>"; else e.target.insertAdjacentHTML("afterend", '<div style="padding:0 13px">' + html + "</div>");
    }
  });
  document.addEventListener("change", function (e) {
    if (e.target.id === "askdeal") { var p = location.hash.split("?")[1] || ""; var o = {}; p.split("&").forEach(function (kv) { var x = kv.split("="); if (x[0]) o[x[0]] = x[1]; }); o.deal = e.target.value; location.hash = "#ask?" + Object.keys(o).filter(function (k) { return o[k]; }).map(function (k) { return k + "=" + o[k]; }).join("&"); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) { e.preventDefault(); $("#q").focus(); return; }
    if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) { if (e.key === "Escape") { S.edit = null; render(); } if (e.key === "Enter" && e.target.tagName === "INPUT" && S.edit) { var c0 = callById(S.call); save(c0, c0.items.filter(function (x) { return x.id === S.edit; })[0]); render(); } return; }
    if (S.view !== "call") return;
    var c = callById(S.call); if (!c || c.status === "synced" || c.failed) return;
    var list = order(c), k = list.map(function (x) { return x.id; }).indexOf(S.focus), i = list[k];
    if (e.key === "j" || e.key === "k") { var nx = list[Math.max(0, Math.min(list.length - 1, k + (e.key === "j" ? 1 : -1)))] || list[0]; S.focus = nx.id; S.focusLine = nx.line; render(); }
    else if (i && e.key === "a") { decide(c, i, true); render(); }
    else if (i && e.key === "x") { decide(c, i, false); render(); }
    else if (i && e.key === "u") { i.state = "proposed"; render(); }
    else if (i && e.key === "e" && (i.kind === "crm" || i.kind === "action" || i.kind === "email")) { e.preventDefault(); S.edit = i.id; render(); var f = document.querySelector("#ed,#ed-due,#ed-body"); if (f) f.focus(); }
  });
  // Links can open a state, for screenshots and for sharing: ?as=tom, ?prep=alder (Maya has sent the Alder amount to Tom)
  var qs = {}; (location.hash.split("?")[1] || "").split("&").forEach(function (kv) { var p = kv.split("="); if (p[0]) qs[p[0]] = p[1] || "1"; });
  if (qs.prep === "alder") {
    var ca = callById("C-102");
    ca.items.forEach(function (i) { if (i.state === "proposed" && !i.problems.length) { i.state = "accepted"; i.decided_by = "maya"; } });
    var am = ca.items.filter(function (i) { return i.field === "amount"; })[0];
    resolveConflict(ca, am, "call"); am.state = "awaiting_manager"; am.decided_by = "maya";
  }
  if (qs.as && D.team[qs.as]) S.user = qs.as;
  var seenTour = null; try { seenTour = localStorage.getItem(KEY); } catch (e) { /* private mode */ }
  render();
  if (!seenTour && !location.hash) setTimeout(function () { coach(0); }, 400);
})();
