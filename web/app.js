/* Routing, the deck and events. */
(function (A) {
  "use strict";
  var S = A.S, D = A.D, $ = A.$;
  var OLD = { rules: "settings/rules", evals: "settings/checks", sources: "settings/sources", crm: "settings/crm", admin: "settings/jobs", week: "calls" };
  function parse() {
    var raw = location.hash.slice(1), cut = raw.indexOf("?"), path = (cut < 0 ? raw : raw.slice(0, cut)) || "calls", q = {};
    (cut < 0 ? "" : raw.slice(cut + 1)).split("&").forEach(function (kv) { var p = kv.split("="); if (!p[0]) return; try { q[p[0]] = decodeURIComponent((p[1] || "").replace(/\+/g, " ")); } catch (e) { q[p[0]] = p[1]; } });
    if (OLD[path]) { path = OLD[path]; history.replaceState(null, "", "#" + path + (cut < 0 ? "" : raw.slice(cut))); }
    return { parts: path.split("/"), q: q };
  }
  function shell() {
    var n = A.waiting().length, top = S.view === "call" ? "calls" : S.view;
    $("#apcount").textContent = n || ""; $("#apcount").setAttribute("aria-label", n ? n + " waiting" : "");
    document.querySelectorAll("#nav a").forEach(function (a) { if (a.dataset.v === top) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
    $("#as").innerHTML = Object.keys(D.svc.users).map(function (u) { return '<option value="' + u + '"' + (u === S.user ? " selected" : "") + ">" + A.esc(A.name(u) + ", " + D.svc.users[u].role) + "</option>"; }).join("");
    var h = document.querySelector("#view h1"); document.title = (h ? h.textContent + " · " : "") + "Debrief";
  }
  A.render = function () {
    var r = parse(), v = r.parts[0];
    S.view = A.views[v] ? v : "calls";
    if (S.view === "call") S.call = r.parts[1];
    A.views[S.view](r.parts, r.q);
    A.tape();
    shell();
  };
  function arrive(first) {                    // a new address: set the call's focus from it, then show it
    var r = parse(), id = r.parts[1], at = r.parts[2] || "", c = r.parts[0] === "call" && A.call(id);
    S.edit = S.open = S.mgr = null; S.line = S.focus = null;
    if (r.q.as && D.svc.users[r.q.as]) S.user = r.q.as;
    if (c && at) {
      var i = A.item(c, at), n = /^L\d+$/.test(at) ? +at.slice(1) : i ? i.line : null;
      S.side = i ? "decisions" : "transcript";
      if (n != null && !c.lines[n]) n = null;
      S.call = id; A.go(c, n, i ? i.id : n == null ? null : (c.items.filter(function (x) { return x.line === n; })[0] || {}).id);
    } else { S.side = "decisions"; A.render(); }
    if (!first) { var h = $("#h") || $("#view"); if (S.view !== "ask") h.focus({ preventScroll: true }); }
  }
  window.addEventListener("hashchange", function () { arrive(false); });

  document.addEventListener("click", function (e) {
    var skip = e.target.closest(".skip"), csv = e.target.closest("[data-csv]"), b = e.target.closest("[data-act]");
    if (skip) { e.preventDefault(); return $("#view").focus(); }
    if (csv) {
      var a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([A.csv(csv.dataset.csv)], { type: "text/csv" })); a.download = csv.dataset.csv + ".csv"; a.click();
      return setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
    }
    if (!b) return;
    if (b.dataset.act === "toast-undo") { var u = A.undoLast; A.undoLast = null; $("#toast").classList.remove("show"); if (u) { u(); A.render(); } return; }
    if (A.acts[b.dataset.act]) A.acts[b.dataset.act](b.dataset.id, b.dataset.arg);
  });
  document.addEventListener("submit", function (e) { e.preventDefault(); var f = e.target.dataset.form; if (A.forms[f]) A.forms[f](e.target.dataset.id); });
  document.addEventListener("change", function (e) {
    if (e.target.id === "as") { S.user = e.target.value; S.edit = S.open = S.mgr = null; S.assume = []; $("#toast").classList.remove("show"); return A.render(); }
    var k = e.target.dataset.change;
    if (k) { A.changes[k](e.target); if (k !== "ask") A.render(); }
  });
  document.addEventListener("input", function (e) {
    if (e.target.id === "thr") A.slide(e.target.value);
    if (e.target.id === "ed-body") A.liveCheck(e.target.value);
  });
  document.addEventListener("keydown", function (e) {
    if ((e.metaKey || e.ctrlKey) && e.key === "k") { e.preventDefault(); if (S.view !== "ask") location.hash = "#ask"; return setTimeout(function () { var q = $("#q"); if (q) q.focus(); }, 0); }
    var typing = /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
    if (e.key === "Escape" && (S.edit || S.mgr)) { S.edit = S.mgr = null; return A.render(); }
    if (!typing && !e.metaKey && !e.ctrlKey && !e.altKey && S.view === "call") A.keys(e);
  });
  matchMedia("(min-width:1024px)").addEventListener("change", A.render);
  arrive(true);
})(App);
