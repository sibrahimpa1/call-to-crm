/* Debrief in the browser. The Python desk produced every proposal and check in the page; rules.js and
   deals.js are held equal to Python by a test, and the rest lays it out. What someone does is kept for this tab, so a reload loses nothing. */
var App = (function () {
  "use strict";
  var D = JSON.parse(document.getElementById("data").textContent), R = DebriefRules, V = DebriefDeals;
  var clone = function (x) { return JSON.parse(JSON.stringify(x)); };
  var S = { user: "maya", view: "home", call: null, focus: null, line: null, edit: null, open: null, side: "decisions", list: "all", crm: clone(D.crm), calls: clone(D.calls), tasks: clone(D.tasks),
            drafts: clone(D.drafts), rules: clone(D.rules), gated: clone(D.gated), states: clone(D.states), assume: [], mgr: null, pct: null, firstSync: true, syncing: null };
  var MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" "), DOW = "Sun Mon Tue Wed Thu Fri Sat".split(" ");
  var $ = function (s) { return document.querySelector(s); };
  var A = { D: D, R: R, V: V, S: S, $: $, clone: clone };

  /* ---------- kept across a reload, for this build of the page and this tab */
  var KEEP = ["user", "crm", "calls", "tasks", "drafts", "rules", "gated", "states", "firstSync"], KEY = "debrief:" + D.build;
  var pick = function () { var o = {}; KEEP.forEach(function (k) { o[k] = S[k]; }); return JSON.stringify(o); }, first = pick();
  try { Object.assign(S, JSON.parse(sessionStorage.getItem(KEY) || "{}")); } catch (e) { /* storage is off: start fresh */ }
  A.keep = function () {                     // never half a sync: a reload in the middle goes back to before it
    if (S.syncing) return;
    try { sessionStorage.setItem(KEY, pick()); } catch (e) { /* storage is off or full */ }
  };
  A.touched = function () { var a = JSON.parse(pick()), b = JSON.parse(first); delete a.user; delete b.user; return JSON.stringify(a) !== JSON.stringify(b); };
  A.startOver = function () {
    var was = pick(), who = S.user;
    Object.assign(S, JSON.parse(first), { user: who, edit: null, open: null, mgr: null, assume: [], pct: null });
    A.toast("Back to the start", function () { Object.assign(S, JSON.parse(was)); });
  };

  A.esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return "&#" + c.charCodeAt(0) + ";"; }); };
  A.money = function (v) { return "$" + Number(v).toLocaleString("en-US"); };
  A.day = function (s) { if (!s) return "no date"; var p = s.slice(0, 10).split("-"); return MON[p[1] - 1] + " " + +p[2] + (p[0] !== D.today.slice(0, 4) ? ", " + p[0] : ""); };
  A.dow = function (s) { return DOW[new Date(s.slice(0, 10) + "T12:00:00Z").getUTCDay()] + " " + A.day(s); };
  A.mmss = function (t) { return Math.floor(t / 60) + ":" + ("0" + (t % 60)).slice(-2); };
  A.name = function (w) { return (D.team[w] || D.contacts[w] || D.svc.users[w] || { name: w }).name; };
  A.first = function (w) { return A.name(w).split(" ")[0]; };
  A.ours = function (w) { return !!D.team[w]; };
  A.words = function (n, one, many) { return n + " " + (n === 1 ? one : many || one + "s"); };
  A.when = function (ts) { var s = new Date(ts * 1000).toISOString(); return '<time class="when">' + A.day(s) + ", " + s.slice(11, 16) + "</time>"; };

  /* ---------- who may do what: the service's own table */
  A.role = function () { return D.svc.users[S.user].role; };
  A.can = function (perm) { return !!D.svc.roles.actions[perm][D.svc.roles.roles.indexOf(A.role())]; };
  A.sees = function (deal, call) {
    if (A.role() !== "Rep" || D.deals[deal].owner === S.user) return true;
    return S.calls.concat(D.past).some(function (c) { return c.deal === deal && (!call || c.id === call) && !!c.speakers[S.user]; });
  };
  A.mine = function (deal, perm) { return A.can(perm) && (D.deals[deal].owner === S.user || A.role() === "Sales manager"); };

  /* ---------- lookups */
  A.call = function (id) { return S.calls.concat(D.past).filter(function (c) { return c.id === id; })[0]; };
  A.item = function (c, id) { return c.items.filter(function (i) { return i.id === id; })[0]; };
  A.status = function (c) {
    if (c.past || c.status === "synced" || c.status === "failed") return c.past ? "synced" : c.status;
    var st = c.items.map(function (i) { return i.state; });
    return st.indexOf("proposed") >= 0 ? "review" : st.indexOf("awaiting_manager") >= 0 ? "manager" : "ready";
  };
  A.entries = function (deal, past) {
    return (past ? D.past : []).concat(S.calls).filter(function (c) { return !deal || c.deal === deal; }).map(function (c) {
      return { call: c, lines: c.lines, items: c.items, read: c.read, status: A.status(c), stats: c.stats };
    });
  };
  A.deal = function (id) { return V.view(id, S.crm[id], A.entries(id, true), S.states[id], D.today, D); };
  A.forecast = function (assume) {
    var seen = {};
    Object.keys(S.crm).forEach(function (d) { if (A.sees(d)) seen[d] = S.crm[d]; });
    return V.forecast(seen, A.entries(null, true), S.states, D.today, D.quarter, assume, D);
  };
  A.risk = function () {
    return Object.keys(S.crm).filter(function (d) { return A.sees(d); }).map(function (d) { return R.assess(d, S.crm[d], A.entries(d), D.today, D); })
      .sort(function (a, b) { return b.score - a.score; });
  };
  A.waiting = function () { var n = []; S.calls.forEach(function (c) { if (A.sees(c.deal, c.id)) c.items.forEach(function (i) { if (i.state === "awaiting_manager") n.push({ c: c, i: i }); }); }); return n; };

  /* ---------- small pieces of markup */
  var FIELD = { stage: "Stage", amount: "Amount", close_date: "Close date", next_step: "Next step", competitor: "Competitor", decision_maker: "Decision maker" };
  A.FIELD = FIELD;
  A.val = function (f, v) { return v == null || v === "" ? "Not set" : f === "amount" ? A.money(v) : f === "close_date" ? A.day(v) : A.esc(v); };
  A.text = function (t) { return A.esc(t).replace(/\[(phone|card|email|iban|id)\]/g, '<span class="gone">$1 removed</span>'); };
  A.btn = function (label, act, o) {
    o = o || {};
    return '<button type="button" class="' + (o.bare ? "" : "btn ") + (o.cls || "") + '" data-act="' + act + '"' + (o.id ? ' data-id="' + A.esc(o.id) + '"' : "") + (o.arg != null ? ' data-arg="' + A.esc(o.arg) + '"' : "") +
      (o.off ? " disabled" : "") + (o.title ? ' title="' + A.esc(o.title) + '"' : "") + (o.aria ? ' aria-label="' + A.esc(o.aria) + '"' : "") + (o.pressed != null ? ' aria-pressed="' + o.pressed + '"' : "") + ">" + (o.icon ? A.icon(o.icon) : "") + label + "</button>";
  };
  A.options = function (list, cur, names) { return list.map(function (x) { return '<option value="' + A.esc(x) + '"' + (x === (cur || "") ? " selected" : "") + ">" + A.esc((names || {})[x] || x) + "</option>"; }).join(""); };
  A.at = function (ev, label) {              // a link to the line that says so
    if (!ev) return "";
    var c = A.call(ev.call), l = c.lines[ev.line];
    return '<a class="src" href="#call/' + ev.call + "/L" + ev.line + '" title="' + A.esc(A.first(l.who) + ": " + l.text) + '">' + (label || A.esc(A.first(l.who)) + ", " + A.day(c.at) + " at " + A.mmss(l.t)) + "</a>";
  };
  A.initials = function (n) { return n.replace(/^Dr\.? /, "").split(/\s+/).slice(0, 2).map(function (x) { return x.charAt(0); }).join("").toUpperCase(); };
  A.face = function (name, cls) { return '<span class="avatar ' + (cls || "") + '" aria-hidden="true">' + A.esc(A.initials(name)) + "</span>"; };
  A.badge = function (text, cls, icon) { return '<span class="badge ' + (cls || "") + '">' + (icon ? A.icon(icon) : "") + text + "</span>"; };
  A.chip = function (icon, text) { return '<h2 class="chip"><span class="ico">' + A.icon(icon) + "</span>" + text + "</h2>"; };
  A.card = function (icon, title, body, end, cls) { return '<section class="card flush ' + (cls || "") + '"><div class="card-head">' + A.chip(icon, title) + (end ? '<div class="end">' + end + "</div>" : "") + "</div>" + body + "</section>"; };
  A.head = function (title, sub, end, back) {
    return '<header class="head">' + (back ? '<a class="btn icon" href="' + back[0] + '" aria-label="' + back[1] + '">' + A.icon("arrow-left") + "</a>" : "") + '<div class="grow"><h1 id="h" tabindex="-1">' + title + "</h1>" + (sub ? "<p>" + sub + "</p>" : "") + "</div>" + (end || "") + "</header>";
  };
  A.kpi = function (label, value, badge, color, href) {
    var t = href ? "a" : "div";
    return "<" + t + (href ? ' href="' + href + '"' : "") + ' class="card kpi"><span class="label"><i class="dot" style="--c:var(--' + (color || "a1") + ')"></i>' + label + '</span><span class="line"><b class="value">' + value + "</b>" + (badge || "") + "</span></" + t + ">";
  };
  A.empty = function (head, text, extra, icon) { return '<div class="card empty"><span class="tile">' + A.icon(icon || "circle-check") + "</span><h2>" + head + "</h2>" + (text ? "<p>" + text + "</p>" : "") + (extra || "") + "</div>"; };
  A.table = function (head, rows, cls) {
    return '<div class="scroll" tabindex="0" role="region" aria-label="' + A.esc(head[0]) + ' table"><table class="' + (cls || "") + '"><thead><tr>' + head.map(function (h) { return "<th scope=\"col\">" + h + "</th>"; }).join("") + "</tr></thead><tbody>" +
      rows.map(function (r) { return "<tr>" + r.map(function (c) { return "<td>" + c + "</td>"; }).join("") + "</tr>"; }).join("") + "</tbody></table></div>";
  };

  /* ---------- painting keeps the scroll position of each pane and the keyboard focus */
  function keyOf(el) {
    if (!el || el === document.body || !el.closest("#view")) return null;
    if (el.id) return "#" + el.id;
    var k = ["data-act", "data-item", "data-id", "data-arg", "href"].filter(function (a) { return el.hasAttribute(a); }).map(function (a) { return "[" + a + '="' + CSS.escape(el.getAttribute(a)) + '"]'; }).join("");
    return k || null;
  }
  A.paint = function (html, focus) {
    var v = $("#view"), tops = {}, had = document.activeElement, key = keyOf(had), top = window.scrollY, page = v.dataset.page;
    v.querySelectorAll("[data-scroll]").forEach(function (x) { tops[x.dataset.scroll] = x.scrollTop; });
    var typed = {}, field = function (x) { var f = x.closest("form"); return (f && f.dataset.id || "") + "#" + x.id; }, FIELDS = "input[id]:not([type=range]),textarea[id],form.edit select[id]";
    if (page === location.hash) v.querySelectorAll(FIELDS).forEach(function (x) { typed[field(x)] = { v: x.value, a: x === had && x.type !== "number" && x.type !== "date" && x.selectionStart != null ? [x.selectionStart, x.selectionEnd] : null }; });
    v.innerHTML = html;
    v.querySelectorAll(FIELDS).forEach(function (x) { var t = typed[field(x)]; if (t) { x.value = t.v; if (t.a) x.setSelectionRange(t.a[0], t.a[1]); } });
    v.dataset.page = location.hash;
    v.className = "main " + (S.view === "call" ? "fit" : "");
    window.scrollTo(0, page === v.dataset.page ? top : 0);
    v.querySelectorAll("[data-scroll]").forEach(function (x) { if (tops[x.dataset.scroll]) x.scrollTop = tops[x.dataset.scroll]; });
    var el = (focus && v.querySelector(focus)) || (key && v.querySelector(key)) || (key && S.view === "call" && S.focus && v.querySelector('[data-item="' + S.focus + '"]'));
    if (el) el.focus({ preventScroll: true });
  };
  A.toast = function (text, undo) {
    var el = $("#toast");
    el.innerHTML = "<span>" + A.esc(text) + "</span>" + (undo ? '<button type="button" data-act="toast-undo">Undo</button>' : "");
    A.undoLast = undo || null;
    el.classList.add("show");
    clearTimeout(A.toast.t);
    A.toast.t = setTimeout(function () { el.classList.remove("show"); }, undo ? 8000 : 4000);
  };
  A.change = function (deal, text, fn) {      // a change to a deal, with its way back
    var was = clone(S.states[deal]);
    fn(S.states[deal]);
    A.toast(text, function () { S.states[deal] = was; });
  };
  A.views = {}; A.acts = {};
  return A;
})();
