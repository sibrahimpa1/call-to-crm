/* Settings: rules, where calls come from, the CRM mapping, alerts, access, jobs, audit and the evals.
   Everything except the rules is the record of a run of the Python service (sitebuild.svc_payload). */
(function (A) {
  "use strict";
  var S = A.S, D = A.D, R = A.R, X = D.svc, esc = A.esc;
  var code = function (s) { return "<code>" + esc(s) + "</code>"; }, pre = function (s) { return '<pre tabindex="0">' + esc(s) + "</pre>"; };
  var GOOD = ["done", "synced", "accepted", "ingested"], BAD = ["dead", "dropped", "rejected", "no transcript"], WAIT = ["held", "queued", "retry"];
  var st = function (s) { return A.badge(esc(s.charAt(0).toUpperCase() + s.slice(1)), GOOD.indexOf(s) >= 0 ? "good" : BAD.indexOf(s) >= 0 ? "bad" : WAIT.indexOf(s) >= 0 ? "warn" : ""); };
  var cap = function (t) { return esc(t.charAt(0).toUpperCase() + t.slice(1)); };
  var sec = function (title, html, icon, end) { return A.card(icon, title, '<div class="pad">' + html + "</div>", end); }, tab = function (title, html, icon, end) { return A.card(icon, title, html, end); };

  function whatIf(pct) {
    var rows = [];
    S.calls.forEach(function (c) {
      if (c.status === "synced" || c.failed || !A.sees(c.deal, c.id)) return;
      c.items.forEach(function (i) {
        var a = S.crm[c.deal].amount;
        if (i.field !== "amount" || (i.state !== "proposed" && i.state !== "awaiting_manager") || !a) return;
        var ch = Math.round(100 * (i.to - a) / a), now = Math.abs(ch) >= S.rules.manager_amount_change_pct, then = Math.abs(ch) >= pct;
        rows.push([esc(S.crm[c.deal].company), A.money(a) + " → " + A.money(i.to), (ch > 0 ? "+" : "") + ch + "%", then ? "Tom" + (now ? "" : ", new") : "Rep" + (now ? ", new" : "")]);
      });
    });
    return rows.length ? A.table(["Open change", "Amount", "Change", "Who approves"], rows) : '<p class="none">No open amount changes.</p>';
  }
  var P = {};
  P.rules = function () {
    var pct = S.pct || S.rules.manager_amount_change_pct, may = A.can("settings.edit");
    return '<div class="grid g2">' + sec("Manager approval", '<div class="range"><label for="thr">Amount changes that need Tom</label><output for="thr" id="thrv">' + pct + '%</output><input type="range" id="thr" min="5" max="50" step="5" value="' + pct + '"></div><div id="whatif">' + whatIf(pct) + '</div><div class="row">' +
        A.btn("Apply", "apply-thr", { cls: "primary", off: !may || pct === S.rules.manager_amount_change_pct }) + (may ? "" : '<p class="small">Lin Park, RevOps, can change this.</p>') + "</div>", "stamp") +
      sec("Promises an email can't make", '<ul class="terms">' + S.gated.map(function (g) { return '<li class="badge">' + esc(g) + (may ? A.btn("", "ungate", { arg: g, bare: 1, icon: "x", aria: "Remove " + g }) : "") + "</li>"; }).join("") + "</ul>" + (may ? '<form class="inline" data-form="gate"><input id="newgate" type="text" aria-label="Add a promise" placeholder="Add a promise" maxlength="60" required><button class="btn">Add</button></form>' : ""), "shield-check") + "</div>" +
      sec("Pipeline", '<ol class="flow">' + D.stages.map(function (s) { return "<li><b>" + esc(s) + "</b>" + (S.rules.manager_for_stage.indexOf(s) >= 0 ? A.badge("Needs Tom", "warn") : S.rules.needs_for_stage[s] ? "<small>" + S.rules.needs_for_stage[s].map(function (f) { return A.FIELD[f]; }).join(", ") + "</small>" : "") + "</li>"; }).join("") + "</ol>", "milestone", A.badge("One stage per call"));
  };
  P.sources = function () {
    return tab("Arrivals", A.table(["Call", "From", "Status", "Note"], X.calls.map(function (c) { return ["<b>" + esc(c.title) + "</b>", esc(c.source), st(c._status), esc((c.gate || "").replace(/^./, function (x) { return x.toUpperCase(); })) + (c.unknown && c.unknown.length ? '<span class="sub">Unknown speaker: ' + esc(c.unknown.join(", ")) + "</span>" : "")]; })), "radio") +
      sec("One call, four formats", Object.keys(X.formats).map(function (s) { var raw = X.formats[s]; if (s !== "Zoom") try { raw = JSON.stringify(JSON.parse(raw), null, 1); } catch (e) { /* as sent */ } return "<details><summary>" + esc(s) + "</summary>" + pre(raw) + "</details>"; }).join("") + "<details open><summary>Parsed</summary>" + pre(JSON.stringify(X.parsed, null, 1)) + "</details>", "file-text");
  };
  P.crm = function () {
    var ks = Object.keys(X.crm_maps);
    return tab("Field mapping", A.table(["Debrief"].concat(ks.map(function (k) { return esc(X.crm_maps[k].name) + (k === X.settings.crm ? " " + A.badge("Active", "good") : ""); })), Object.keys(X.crm_maps[ks[0]].fields).map(function (f) { return ["<b>" + esc(A.FIELD[f] || f) + "</b>"].concat(ks.map(function (k) { return code(X.crm_maps[k].fields[f]); })); })), "database") +
      '<div class="grid g2">' + sec("Lumen Dental, as each CRM receives it", ks.map(function (k) { return "<details" + (k === X.settings.crm ? " open" : "") + "><summary>" + esc(X.crm_maps[k].name) + ", " + A.words(X.crm_requests[k].length, "request") + "</summary>" + X.crm_requests[k].map(function (r) { return pre(r.method + " " + r.url + "\nIdempotency-Key: " + r.key + (r.body ? "\n" + JSON.stringify(r.body, null, 1) : "")); }).join("") + "</details>"; }).join(""), "plug") +
      sec("The sync", '<ol class="steps">' + X.c105_steps.map(function (s) { return '<li class="' + (s.ok ? "ok" : "warn") + '">' + A.icon(s.ok ? "check" : "clock") + "<div><b>" + esc(s.step) + "</b><p>" + esc(s.detail) + "</p></div></li>"; }).join("") + "</ol>", "refresh-cw") + "</div>";
  };
  P.alerts = function () {
    return '<div class="grid">' + tab("Slack", '<ul class="msgs">' + X.slack.map(function (m) { return "<li><b>" + esc(m.channel) + "</b><p>" + esc(m.text) + "</p></li>"; }).join("") + "</ul>", "bell") +
      '<div class="col-l">' + tab("Outgoing webhooks", A.table(["URL", "Events"], X.subscriptions.map(function (s) { return [code(s.url), s.events.map(code).join(" ")]; })), "plug") + tab("Deliveries", A.table(["Delivery", "Event", "Signature"], X.deliveries.map(function (d) { var b = JSON.parse(d.body); return ['<span class="wrap">' + code(b.id) + "</span>", code(b.event), code(d.headers["X-Debrief-Signature"].slice(0, 12) + "…")]; })), "workflow") + "</div></div>";
  };
  P.access = function () {
    var rs = X.roles.roles;
    return tab("Roles", A.table(["Permission"].concat(rs.map(esc)), Object.keys(X.roles.actions).map(function (p) { return [code(p)].concat(X.roles.actions[p].map(function (x) { return x ? '<span class="yes">' + A.icon("check") + '<span class="hide">Yes</span></span>' : '<span class="muted" aria-label="No">–</span>'; })); })), "user-check") +
      '<div class="grid g2">' + tab("API keys", A.table(["Key", "Acts as", "Label", "State"], X.keys.map(function (k) { return [code(k.prefix + "…"), esc(A.name(k.user_id)), esc(k.label), k.revoked_at ? st("dropped") : A.badge("Active", "good")]; })), "key-round") +
      tab("Limits", A.table(["Setting", "Now", "Allowed"], Object.keys(X.limits).map(function (k) { return [code(k), esc(X.settings[k]), X.limits[k][0] + " to " + X.limits[k][1]]; })), "sliders-horizontal") + "</div>";
  };
  P.jobs = function () {
    return tab("Recent jobs", A.table(["Job", "For", "Status", "Tries", "Last error"], X.jobs.map(function (j) { return [j.id + " " + code(j.kind), esc(j.payload.call || j.payload.channel || j.payload.event || ""), st(j.status), j.attempts, esc(j.last_error || "")]; })), "workflow") +
      '<div class="grid g2">' + tab("Incoming webhooks", A.table(["When", "From", "Outcome", "Why"], X.webhook_log.map(function (w) { return [A.when(w.at), esc(w.source), st(w.outcome), esc(w.reason || "")]; })), "radio") +
      tab("Connections", A.table(["Service", "Mode", "Calls", "Needs"], X.integrations.map(function (i) { return [esc(i.name), A.badge(esc(i.mode)), i.calls, i.needs.map(code).join(" ")]; })), "plug") + "</div>" +
      sec("Log", pre(X.logs.map(function (l) { return JSON.stringify(l); }).join("\n")), "scroll-text");
  };
  P.audit = function () {
    return tab("Audit trail", A.table(["When", "Who", "Action", "On", "Detail"], X.audit.map(function (a) { return [A.when(a.at), esc(A.name(a.actor)), code(a.action), esc(a.target || ""), a.detail && Object.keys(a.detail).length ? '<span class="wrap">' + code(JSON.stringify(a.detail)) + "</span>" : ""]; })), "scroll-text",
      A.badge(X.audit_ok.ok ? "Chain intact" : "Chain broken", X.audit_ok.ok ? "good" : "bad", "shield-check") + (A.can("export") ? ["calls", "risks", "audit"].map(function (k) { return '<button type="button" class="btn sm" data-csv="' + k + '">' + A.icon("download") + "Export " + k + "</button>"; }).join("") : ""));
  };
  P.checks = function () {
    var E = D.evals, ok = function (x) { return x ? A.badge("Pass", "good", "check") : A.badge("Fail", "bad", "x"); };
    return tab("Planted mistakes", A.table(["Mistake", "Call", "Result"], E.planted.map(function (p) { return ["<b>" + cap(p.mistake) + "</b>", '<a href="#call/' + p.call + "/" + p.item + '">' + esc(p.call) + "</a>", ok(p.caught)]; })), "flask-conical", A.badge("False alarms: " + (E.false_alarms.length || "none"), E.false_alarms.length ? "bad" : "good")) +
      '<div class="grid g2">' + tab("Across calls", A.table(["Case", "Kind", "Result"], E.deals.map(function (x) { return [cap(x.case), cap(x.group), ok(x.ok)]; })), "phone-call") +
      tab("Guardrails", A.table(["Rule", "Result"], Object.keys(E.guards).map(function (g) { return [esc(g.replace(/_/g, " ").replace(/^./, function (c) { return c.toUpperCase(); })), ok(E.guards[g])]; })), "shield-check") +
      tab("Risk signals", A.table(["Deal", "Score", "Missed", "False"], E.risk.map(function (r) { return ['<a href="#deals/' + r.deal + '">' + esc(S.crm[r.deal].company) + "</a>", r.score, r.missed.join(", ") || "none", r.false.join(", ") || "none"]; })), "triangle-alert") +
      tab("Search answers", A.table(["Question", "From", "Found"], E.search.map(function (x) { return ['<a href="#ask?q=' + encodeURIComponent(x.q) + '">' + esc(x.q) + "</a>", esc(x.speaker), ok(x.found)]; })), "search") + "</div>";
  };
  var NAV = [["rules", "Rules"], ["sources", "Sources"], ["crm", "CRM"], ["alerts", "Alerts"], ["access", "Access"], ["jobs", "Jobs"], ["audit", "Audit"], ["checks", "Evals"]];
  A.views.settings = function (parts) {
    var id = P[parts[1]] ? parts[1] : "rules";
    var main = (id === "jobs" || id === "audit" || id === "alerts") && !A.can("audit.read") ? A.empty("Not open to reps", "Tom Reyes and Lin Park can open this.", "", "lock") : P[id]();
    A.paint(A.head("Settings") + '<nav class="seg" aria-label="Settings">' + NAV.map(function (n) { return '<a href="#settings/' + n[0] + '"' + (n[0] === id ? ' aria-current="page"' : "") + ">" + n[1] + "</a>"; }).join("") + "</nav>" + main);
    var on = A.$(".seg [aria-current]"); if (on) on.parentNode.scrollLeft = on.offsetLeft - 40;
  };

  /* a changed rule re-checks every open call, and an accepted proposal that no longer passes is open again */
  function recheckAll() {
    S.calls.forEach(function (c) {
      if (c.status === "synced" || c.failed) return;
      c.undo = [];
      c.items.forEach(function (i) { if (i.kind !== "crm" && i.kind !== "email") return; A.recheck(c, i); if (R.blocked(i) && i.state !== "rejected") { i.state = "proposed"; i.decided_by = null; } });
    });
  }
  function rule(text, fn) {
    var was = { calls: A.clone(S.calls), rules: A.clone(S.rules), gated: S.gated.slice() };
    fn(); recheckAll(); S.pct = null;
    A.toast(text, function () { S.calls = was.calls; S.rules = was.rules; S.gated = was.gated; });
    A.render();
  }
  A.acts["apply-thr"] = function () { var p = S.pct; rule("Changes of " + p + "% or more go to Tom", function () { S.rules.manager_amount_change_pct = p; }); };
  A.acts.ungate = function (id, g) { rule("Removed: " + g, function () { S.gated = S.gated.filter(function (x) { return x !== g; }); }); };
  A.forms.gate = function () { var v = A.$("#newgate").value.trim().toLowerCase(); A.$("#newgate").value = ""; if (v && S.gated.indexOf(v) < 0) rule("Added: " + v, function () { S.gated.push(v); }); };
  A.slide = function (v) { S.pct = +v; A.$("#thrv").textContent = v + "%"; A.$("#whatif").innerHTML = whatIf(+v); A.$('[data-act="apply-thr"]').disabled = !A.can("settings.edit") || +v === S.rules.manager_amount_change_pct; };

  A.csv = function (what) {
    var rows = what === "calls" ? X.calls.map(function (c) { return { call: c.id, title: c.title, deal: c.deal, source: c.source, at: c.at, status: c._status }; })
      : what === "risks" ? A.risk().map(function (r) { return { deal: r.deal, company: r.company, score: r.score, level: r.level, signals: r.signals.map(function (s) { return s.text; }).join("; ") }; })
      : X.audit.map(function (a) { return { seq: a.seq, actor: a.actor, role: a.role, action: a.action, target: a.target }; });
    var q = function (v) { v = String(v == null ? "" : v); if (/^[=+\-@\t\r]/.test(v)) v = "'" + v; return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
    return [Object.keys(rows[0]).join(",")].concat(rows.map(function (r) { return Object.keys(r).map(function (k) { return q(r[k]); }).join(","); })).join("\n") + "\n";
  };
})(App);
