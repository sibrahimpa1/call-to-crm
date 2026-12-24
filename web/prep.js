/* The next call on a deal: what to raise, in order, each with the line behind it. */
(function (A) {
  "use strict";
  var S = A.S, D = A.D, B = DebriefBrief, esc = A.esc;
  var LOOK = { answer: ["message-square-quote", ""], owe: ["handshake", "bad"], chase: ["mail", "warn"], confirm: ["git-compare-arrows", ""], rival: ["swords", "warn"], meet: ["users", ""], close: ["stamp", "good"] };
  function make(id) { return B.brief(id, S.crm[id], A.entries(id, true), S.states[id], D.today, D); }
  A.brief = function (id, risks) {
    var back = ["#deals/" + id, "Back to the deal"];
    if (!risks.some(function (r) { return r.deal === id; })) return A.paint(A.head("Next call", "", "", ["#deals", "All deals"]) + A.empty("This deal isn't available", "It doesn't exist, or " + esc(A.first(S.user)) + " can't open it.", '<a class="btn primary" href="#deals">All deals</a>', "lock"));
    var b = make(id), n = 0;
    if (!b.points.length) return A.paint(A.head("Next call: " + esc(b.company), "", "", back) + A.empty(b.last ? "Nothing to raise" : "No call to build on yet", b.last ? "No open questions, promises or gaps on this deal." : "No call on this deal has a transcript.", '<a class="btn primary" href="#deals/' + id + '">Open the deal</a>', b.last ? "circle-check" : "mic-off"));
    var top = b.points[0], late = b.points.filter(function (p) { return p.kind === "owe" && !/^(Due|No date)/.test(p.note); }).length;
    var h = A.head("Next call: " + esc(b.company), "", '<div class="row noprint">' + A.btn("Print", "brief-print", { icon: "file-text" }) + A.btn("Copy as text", "brief-copy", { cls: "primary", icon: "scroll-text", id: id }) + "</div>", back);
    h += '<div class="grid g-prep"><section class="card hero opener"><span class="badge">Open with this</span><h2>' + esc(top.text) + "</h2><p>" + esc(top.note) + "</p>" + (top.evidence ? '<a class="btn" href="#call/' + top.evidence.call + "/L" + top.evidence.line + '">Hear it' + A.icon("play") + "</a>" : "") + "</section>" +
      '<section class="card about"><div><p class="label">With</p><ul class="who">' + b["with"].map(function (x) { return "<li>" + A.face(x, "on") + "<b>" + esc(x) + "</b></li>"; }).join("") + '</ul></div><div><p class="label">Last call</p><a href="#call/' + b.last.call + '"><b>' + esc(b.last.title) + "</b></a><p class=\"small\">" + A.dow(b.last.at) + ", " + (b.last.days ? A.words(b.last.days, "day") + " ago" : "today") + '</p></div><div class="row">' + A.badge(A.words(b.points.length, "point")) + (late ? A.badge(late + " of ours late", "bad") : "") + "</div></section></div>";
    h += '<ol class="agenda">' + B.SECTIONS.map(function (s) {
      var ps = b.points.filter(function (p) { return p.kind === s[0]; }), l = LOOK[s[0]];
      if (!ps.length) return "";
      return '<li class="card"><div class="step-h"><span class="num" aria-hidden="true">' + ++n + "</span><h2>" + s[1] + '</h2></div><ul>' + ps.map(function (p) {
        return '<li><span class="tile ' + l[1] + '">' + A.icon(l[0]) + '</span><div class="two"><b>' + A.text(p.text) + "</b>" + (p.note ? "<small>" + A.text(p.note) + "</small>" : "") + "</div>" + (p.evidence ? A.at(p.evidence) : "") + "</li>";
      }).join("") + "</ul></li>";
    }).join("") + "</ol>";
    A.paint(h);
  };
  A.acts["brief-print"] = function () { window.print(); };
  A.acts["brief-copy"] = function (id) {
    var t = B.text(make(id), D.today), old = function () {
      var a = document.createElement("textarea"); a.value = t; a.className = "hide"; document.body.appendChild(a); a.select();
      var ok = document.execCommand("copy"); a.remove(); A.toast(ok ? "Copied" : "Copying is blocked in this browser.");
    };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(t).then(function () { A.toast("Copied"); }, old); else old();
  };
})(App);
