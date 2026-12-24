/* Routing, the sidebar and events. */
(function (A) {
  "use strict";
  var S = A.S, D = A.D, $ = A.$;
  var OLD = { rules: "settings/rules", evals: "settings/checks", sources: "settings/sources", crm: "settings/crm", admin: "settings/jobs", week: "calls" };
  function parse() {
    var raw = location.hash.slice(1), cut = raw.indexOf("?"), path = (cut < 0 ? raw : raw.slice(0, cut)) || "home", q = {};
    (cut < 0 ? "" : raw.slice(cut + 1)).split("&").forEach(function (kv) { var p = kv.split("="); if (!p[0]) return; try { q[p[0]] = decodeURIComponent((p[1] || "").replace(/\+/g, " ")); } catch (e) { q[p[0]] = p[1]; } });
    if (OLD[path]) { path = OLD[path]; history.replaceState(null, "", "#" + path + (cut < 0 ? "" : raw.slice(cut))); }
    return { parts: path.split("/"), q: q };
  }
  document.querySelectorAll("#nav a").forEach(function (a) { a.innerHTML = '<span class="ico">' + A.icon(a.dataset.i) + '</span><span class="t">' + a.textContent + "</span>"; });
  $("#i-find").innerHTML = A.icon("search");
  function shell() {
    var top = S.view === "call" ? "calls" : S.view, me = D.svc.users[S.user];
    var n = { calls: S.calls.filter(function (c) { return A.sees(c.deal, c.id) && A.status(c) === "review"; }).length, approvals: A.waiting().length };
    document.querySelectorAll(".side [data-v]").forEach(function (a) {
      var v = a.dataset.v, c = a.querySelector(".count");
      if (v === top) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
      if (c) c.remove();
      if (n[v]) a.insertAdjacentHTML("beforeend", '<span class="count" aria-label="' + n[v] + ' waiting">' + n[v] + "</span>");
    });
    $("#me").innerHTML = A.face(me.name, "on") + '<span class="two"><b>' + A.esc(me.name) + "</b><small>" + A.esc(me.role) + "</small></span>" + A.icon("chevrons-up-down");
    $("#as").innerHTML = Object.keys(D.svc.users).map(function (u) { return '<option value="' + u + '"' + (u === S.user ? " selected" : "") + ">" + A.esc(A.name(u) + ", " + D.svc.users[u].role) + "</option>"; }).join("");
    $("#reset").hidden = !!S.syncing || !A.touched();
    var h = document.querySelector("#view h1"); document.title = (h ? h.textContent + " · " : "") + "Debrief";
  }
  A.render = function () {
    var r = parse(), v = r.parts[0];
    S.view = A.views[v] ? v : "home";
    if (S.view === "call") S.call = r.parts[1];
    A.views[S.view](r.parts, r.q);
    shell();
    A.keep();
  };
  function arrive(first) {                    // a new address: set the call's focus from it, then show it
    var r = parse(), id = r.parts[1], at = r.parts[2] || "", c = r.parts[0] === "call" && A.call(id);
    A.pause(); S.edit = S.open = S.mgr = null; S.line = S.focus = null;
    if (r.q.as && D.svc.users[r.q.as]) S.user = r.q.as;
    if (c && at) {
      var i = A.item(c, at), n = /^L\d+$/.test(at) ? +at.slice(1) : i ? i.line : null;
      S.side = i ? "decisions" : "transcript";
      if (n != null && !c.lines[n]) n = null;
      S.call = id; A.go(c, n, i ? i.id : n == null ? null : (c.items.filter(function (x) { return x.line === n; })[0] || {}).id);
    } else { S.side = "decisions"; A.render(); }
    if (!first) { var h = $("#h") || $("#view"); if (S.find && $("#q")) $("#q").focus(); else if (S.view !== "ask") h.focus({ preventScroll: true }); S.find = false; }
  }
  window.addEventListener("hashchange", function () { arrive(false); });

  document.addEventListener("click", function (e) {
    var skip = e.target.closest(".skip"), csv = e.target.closest("[data-csv]"), b = e.target.closest("[data-act]");
    if (skip) { e.preventDefault(); return $("#view").focus(); }
    if (csv) {
      var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([A.csv(csv.dataset.csv)], { type: "text/csv" })); a.download = csv.dataset.csv + ".csv"; a.click();
      return setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
    }
    if (e.target.closest("#reset")) { A.pause(); A.startOver(); return A.render(); }
    if (!b) return;
    if (b.dataset.act === "toast-undo") { var u = A.undoLast; A.undoLast = null; $("#toast").classList.remove("show"); if (u) { u(); A.render(); } return; }
    if (A.acts[b.dataset.act]) A.acts[b.dataset.act](b.dataset.id, b.dataset.arg);
  });
  document.addEventListener("submit", function (e) { e.preventDefault(); var f = e.target.dataset.form; if (A.forms[f]) A.forms[f](e.target.dataset.id); });
  document.addEventListener("change", function (e) {
    if (e.target.id === "as") { A.pause(); S.user = e.target.value; S.edit = S.open = S.mgr = null; S.assume = []; $("#toast").classList.remove("show"); return A.render(); }
    var k = e.target.dataset.change;
    if (k) { A.changes[k](e.target); if (k !== "ask") A.render(); }
  });
  document.addEventListener("input", function (e) {
    if (e.target.id === "thr") A.slide(e.target.value);
    if (e.target.id === "ed-body") A.liveCheck(e.target.value);
  });
  document.addEventListener("keydown", function (e) {
    if ((e.metaKey || e.ctrlKey) && e.key === "k") { e.preventDefault(); if (S.view === "ask") { $("#q").focus(); $("#q").select(); } else { S.find = true; location.hash = "#ask"; } return; }
    var typing = /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
    if (e.key === "Escape" && (S.edit || S.mgr)) { S.edit = S.mgr = null; return A.render(); }
    if (!typing && !e.metaKey && !e.ctrlKey && !e.altKey && S.view === "call") A.keys(e);
  });
  arrive(true);
})(App);
