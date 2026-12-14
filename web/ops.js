/* Debrief: where calls come from, the same sync in three CRMs, and the admin view (jobs, audit,
   roles). Built from the Python service run in debrief/service.py; nothing here is simulated. */
(function () {
  "use strict";
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  var pre = function (s) { return '<pre class="code">' + esc(s) + "</pre>"; };
  var pill = function (s) {
    var k = { synced: "synced", "in review": "review", "waiting for the manager": "manager", "ready to sync": "ready", held: "manager", skipped: "failed",
      "no transcript": "failed", ingested: "ready", done: "synced", dropped: "failed", dead: "review", queued: "manager" }[s] || "failed";
    return '<span class="pill ' + k + '">' + esc(s) + "</span>";
  };
  function pretty(src, raw) { if (src === "Zoom") return raw; try { return JSON.stringify(JSON.parse(raw), null, 2); } catch (e) { return raw; } }
  function name(D, u) { var x = D.svc.users[u] || D.team[u]; return x ? x.name : u; }

  function sources(D) {
    var S = D.svc, H = { Zoom: "WebVTT file after recording.transcript_completed; x-zm-signature, URL validation",
      "Google Meet": "Meet API transcript entries; new records via Workspace Events on Pub/Sub",
      Gong: "/v2/calls/transcript monologues + /v2/calls/extensive parties; polled",
      Fireflies: "GraphQL transcript sentences; webhook signed with x-hub-signature" };
    var rows = S.calls.map(function (c) {
      return "<tr><td><b>" + esc(c.id) + "</b></td><td>" + esc(c.title) + '</td><td><span class="tag on">' + esc(c.source) + "</span></td><td>" + pill(c._status) +
        "</td><td>" + esc(c.gate || "") + (c.unknown && c.unknown.length ? '<div style="color:var(--bad);font-size:12.5px">unknown speaker: ' + esc(c.unknown.join(", ")) + "</div>" : "") + "</td></tr>";
    }).join("");
    var fmt = ["Zoom", "Google Meet", "Gong", "Fireflies"].map(function (s) {
      return '<div class="card"><h2>' + esc(s) + '</h2><p class="sub" style="font-size:12.5px">' + esc(H[s]) + "</p>" + pre(pretty(s, S.formats[s])) + "</div>";
    }).join("");
    return "<h1>Where calls come from</h1><p class=\"sub\">Zoom, Google Meet, Gong and Fireflies each deliver a transcript in their own format. Debrief checks the webhook signature, parses the format, matches every speaker to the team or the deal's contacts by email and name, and only then lets the model read it. Internal meetings are skipped, a call with no recording notice waits for the rep to confirm consent, and a speaker nobody knows is flagged instead of guessed. Statuses are from the service run shown under Admin, where Tom approved and synced the Alder Health call.</p>" +
      '<div class="card" style="margin-top:18px;padding:6px 10px"><table class="t"><thead><tr><th>Call</th><th>Title</th><th>From</th><th>Status</th><th>Before the model</th></tr></thead><tbody>' + rows + "</tbody></table></div>" +
      '<h2 style="margin:26px 0 4px">The same three lines, as each platform sends them</h2><p class="sub">From the Lumen Dental call. All four parse back to the identical transcript; the tests check this for every call.</p><div class="grid4">' + fmt + "</div>" +
      '<div class="card" style="margin-top:16px"><h2>What the rest of Debrief reads</h2>' + pre(JSON.stringify(S.parsed, null, 1)) + "</div>";
  }

  function crm(D) {
    var S = D.svc, cur = S.settings.crm;
    var maps = Object.keys(S.crm_maps).map(function (k) {
      var m = S.crm_maps[k];
      return '<div class="card"><div style="display:flex;justify-content:space-between;align-items:center"><h2>' + esc(m.name) + "</h2>" + (k === cur ? '<span class="pill synced">active</span>' : '<span class="pill failed">one setting away</span>') + "</div>" +
        '<table class="t" style="margin-top:8px"><thead><tr><th>Debrief</th><th>' + esc(m.name) + " field</th></tr></thead><tbody>" +
        Object.keys(m.fields).map(function (f) { return "<tr><td>" + esc(f.replace("_", " ")) + '</td><td><code>' + esc(m.fields[f]) + "</code>" + (m.custom.indexOf(f) >= 0 ? ' <span class="tag">custom</span>' : "") + "</td></tr>"; }).join("") +
        "</tbody></table><h3 style=\"margin:12px 0 4px;font-size:13px\">The Lumen Dental sync</h3>" +
        S.crm_requests[k].map(function (r) { return pre(r.method + " " + r.url + (r.body ? "\n" + JSON.stringify(r.body, null, 1) : "") + "\nIdempotency-Key: " + r.key); }).slice(0, 3).join("") +
        '<p class="sub" style="font-size:12.5px">+ ' + (S.crm_requests[k].length - 3) + " task request" + (S.crm_requests[k].length - 3 === 1 ? "" : "s") + "</p></div>";
    }).join("");
    var steps = S.c105_steps.map(function (s) { return '<li><b style="color:' + (s.ok ? "var(--ok)" : "var(--warn)") + '">' + (s.ok ? "✓" : "↻") + "</b> " + esc(s.step) + ": " + esc(s.detail) + "</li>"; }).join("");
    return "<h1>One review, three CRMs</h1><p class=\"sub\">Approved changes are written to HubSpot, Pipedrive or Salesforce through one mapping table per CRM: field names, custom fields and each pipeline's stage ids. A field with no mapping is refused before the sync starts, the write carries an idempotency key, and the deal is read back through the same mapping and compared field by field.</p>" +
      '<div class="card" style="margin-top:18px"><h2>What the sync did for Lumen Dental</h2><ul class="list" style="font-size:13.5px">' + steps + '</ul><p class="sub" style="font-size:12.5px">The job itself also survived a HubSpot 502 before writing anything (see Admin).</p></div>' +
      '<div class="grid3">' + maps + "</div>";
  }

  function admin(D) {
    var S = D.svc, J = S.jobs, A = S.audit;
    var kp = function (v, l) { return '<div class="card kpi"><div class="v">' + v + '</div><div class="l">' + l + "</div></div>"; };
    var jobs = J.map(function (j) { return "<tr><td>" + j.id + "</td><td><code>" + esc(j.kind) + "</code></td><td>" + pill(j.status) + "</td><td>" + j.attempts + "</td><td>" + esc((j.payload.source ? j.payload.source + " · " : "") + (j.payload.call || "")) + '</td><td style="font-size:12.5px;color:var(--mute)">' + esc(j.last_error || "") + "</td></tr>"; }).join("");
    var aud = A.map(function (a) { return "<tr><td><b>" + esc(a.actor) + '</b><div style="font-size:12px;color:var(--mute)">' + esc(a.role || "") + "</div></td><td><code>" + esc(a.action) + "</code></td><td>" + esc(a.target || "") + '</td><td style="font-size:12.5px;color:var(--mute)">' + esc(JSON.stringify(a.detail)) + "</td></tr>"; }).join("");
    var roles = S.roles.roles, mx = Object.keys(S.roles.actions).map(function (p) { return "<tr><td><code>" + esc(p) + "</code></td>" + S.roles.actions[p].map(function (x) { return "<td>" + (x ? "✓" : "") + "</td>"; }).join("") + "</tr>"; }).join("");
    var integ = S.integrations.map(function (i) { return "<tr><td><b>" + esc(i.name) + "</b></td><td>" + esc(i.mode) + "</td><td>" + i.calls + '</td><td style="font-size:12px;color:var(--mute)">' + esc(i.needs.join(", ")) + "</td></tr>"; }).join("");
    var sets = Object.keys(S.settings).map(function (k) { return "<tr><td><code>" + esc(k) + "</code></td><td>" + esc(S.settings[k]) + "</td></tr>"; }).join("");
    var logs = S.logs.map(function (l) { var r = {}; Object.keys(l).forEach(function (k) { if (["level", "logger", "msg"].indexOf(k) < 0) r[k] = l[k]; }); return '<div class="logline">' + esc(l.level) + " " + esc(l.logger) + " " + esc(l.msg) + ' <span>' + esc(JSON.stringify(r)) + "</span></div>"; }).join("");
    return "<h1>Admin</h1><p class=\"sub\">Every arriving recording and every sync is a background job with an idempotency key. Failures retry with backoff; a job that can't succeed lands in the error queue for RevOps. Reps review their own deals, the manager approves the big changes, and every action is in a hash-chained audit log.</p>" +
      '<div class="kpis">' + kp(S.job_counts.done || 0, "jobs done") + kp(J.filter(function (j) { return j.attempts > 1 && j.status === "done"; }).length, "recovered on retry") + kp(S.job_counts.dropped || 0, "dropped by RevOps") +
      kp(A.filter(function (a) { return a.action === "denied"; }).length, "refused by role") + kp(A.filter(function (a) { return a.action === "webhook.rejected"; }).length, "webhooks refused (forged or stale)") + kp(S.audit_ok.ok ? "intact" : "broken", "audit chain") + "</div>" + platform(S) + '<h2 style="margin:26px 0 10px">Jobs, roles and the audit trail</h2>' +
      '<div class="cols2"><div class="card" style="padding:6px 10px"><h2 style="margin:8px">Jobs</h2><table class="t"><thead><tr><th>#</th><th>Kind</th><th>Status</th><th>Tries</th><th>For</th><th>Last error</th></tr></thead><tbody>' + jobs + "</tbody></table></div>" +
      '<div><div class="card" style="padding:6px 10px"><h2 style="margin:8px">Roles</h2><table class="t"><thead><tr><th>Permission</th>' + roles.map(function (r) { return "<th>" + esc(r) + "</th>"; }).join("") + "</tr></thead><tbody>" + mx + "</tbody></table></div>" +
      '<div class="card" style="padding:6px 10px;margin-top:16px"><h2 style="margin:8px">Integrations</h2><table class="t"><tbody>' + integ + "</tbody></table></div>" +
      '<div class="card" style="padding:6px 10px;margin-top:16px"><h2 style="margin:8px">Settings</h2><table class="t"><tbody>' + sets + "</tbody></table></div></div></div>" +
      '<div class="cols2"><div class="card" style="padding:6px 10px"><h2 style="margin:8px">Audit log</h2><table class="t"><tbody>' + aud + "</tbody></table></div>" +
      '<div class="card"><h2>Structured logs</h2><div style="max-height:560px;overflow:auto;margin-top:8px">' + logs + "</div></div></div>";
  }

  function platform(S) {
    var t = function (head, rows) { return '<table class="t"><thead><tr>' + head.map(function (x) { return "<th>" + x + "</th>"; }).join("") + "</tr></thead><tbody>" + rows.join("") + "</tbody></table>"; };
    var when = function (ts) { if (!ts) return "—"; var d = new Date(ts * 1000); return d.toISOString().slice(5, 16).replace("T", " "); };
    var keys = S.keys.map(function (k) { return "<tr><td><code>" + esc(k.prefix) + "…</code></td><td>" + esc(k.user_id) + "</td><td>" + esc(k.label) + "</td><td>" + (k.revoked_at ? "revoked" : "active") + "</td></tr>"; });
    var subs = S.subscriptions.map(function (x) { return "<tr><td>" + esc(x.url) + "</td><td>" + x.events.map(function (e) { return "<code>" + esc(e) + "</code>"; }).join(" ") + "</td><td><code>" + esc(x.secret) + "</code></td></tr>"; });
    var del = S.deliveries.map(function (d) { var b = JSON.parse(d.body); return "<tr><td><code>" + esc(b.event) + "</code></td><td>" + esc(b.id) + '</td><td style="font:11px var(--mono);color:var(--mute)">' + esc(d.headers["X-Debrief-Signature"].slice(0, 22)) + "…</td></tr>"; });
    var hooks = S.webhook_log.map(function (w) { return "<tr><td>" + when(w.at) + "</td><td>" + esc(w.source) + "</td><td>" + pill(w.outcome === "accepted" ? "done" : w.outcome === "duplicate" ? "skipped" : "dead") + " " + esc(w.outcome) + "</td><td>" + esc(w.reason || "") + "</td></tr>"; });
    var slack = S.slack.map(function (m) { return '<div class="slackmsg"><span class="sq">' + (m.channel[0] === "#" ? "#" : "@") + "</span><div><b>" + esc(m.channel) + "</b><div>" + esc(m.text) + "</div></div></div>"; });
    var lim = Object.keys(S.limits).map(function (k) { return "<tr><td><code>" + esc(k) + "</code></td><td>" + esc(S.settings[k]) + "</td><td>" + S.limits[k][0] + " to " + S.limits[k][1] + "</td></tr>"; });
    return '<h2 style="margin:26px 0 10px">Alerts, webhooks, keys and exports</h2><div class="cols2"><div>' +
      '<div class="card" style="padding:6px 10px"><h2 style="margin:8px">Alerts sent</h2><p class="sub" style="margin:0 8px 8px;font-size:12.5px">Slack, through an adapter: the manager when a change waits for him, #deal-desk once per new deal risk, each rep’s Monday digest. A retried job never posts twice.</p>' + slack.join("") + "</div>" +
      '<div class="card" style="padding:6px 10px;margin-top:16px"><h2 style="margin:8px">Outgoing webhooks</h2>' + t(["URL", "Events", "Secret"], subs) + '<p class="sub" style="margin:8px;font-size:12.5px">Each delivery is signed: <code>X-Debrief-Signature</code> is HMAC-SHA256 of <code>timestamp.body</code>. The endpoint was down once; that delivery retried.</p>' + t(["Event", "Id", "Signature"], del) + "</div></div><div>" +
      '<div class="card" style="padding:6px 10px"><h2 style="margin:8px">Incoming webhooks</h2><p class="sub" style="margin:0 8px 8px;font-size:12.5px">Each recorder event is handled once by its id. Zoom requests older than the window are refused, so a captured request can’t be replayed.</p>' + t(["When", "From", "Outcome", "Why"], hooks) + "</div>" +
      '<div class="card" style="padding:6px 10px;margin-top:16px"><h2 style="margin:8px">API keys</h2><p class="sub" style="margin:0 8px 8px;font-size:12.5px">Shown once, stored as a hash, revocable; a key acts as one person, so the same role checks apply. Every caller has a rate limit. Schema version ' + S.schema_version + ".</p>" + t(["Key", "Acts as", "Label", "State"], keys) + "</div>" +
      '<div class="card" style="padding:6px 10px;margin-top:16px"><h2 style="margin:8px">Settings with limits</h2>' + t(["Setting", "Now", "Allowed"], lim) + "</div>" +
      '<div class="card" style="margin-top:16px"><h2>Exports</h2><p class="sub" style="font-size:12.5px">CSV for the sales manager and RevOps; each export is in the audit log.</p><div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">' +
      ["calls", "risks", "audit"].map(function (k) { return '<button class="btn sm" data-csv="' + k + '">' + k + ".csv</button>"; }).join("") + "</div></div></div></div>";
  }

  function csvOf(D, what) {
    var S = D.svc, rows;
    if (what === "calls") rows = S.calls.map(function (c) { return { call: c.id, title: c.title, deal: c.deal, source: c.source, at: c.at, gate: c.gate || "" }; });
    else if (what === "risks") rows = S.risks.map(function (r) { return { deal: r.deal, company: r.company, score: r.score, level: r.level, signals: r.signals.map(function (s) { return s.text; }).join("; ") }; });
    else rows = S.audit.map(function (a) { return { seq: a.seq, actor: a.actor, role: a.role, action: a.action, target: a.target }; });
    var q = function (v) { v = String(v == null ? "" : v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
    return [Object.keys(rows[0]).join(",")].concat(rows.map(function (r) { return Object.keys(r).map(function (k) { return q(r[k]); }).join(","); })).join("\n") + "\n";
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-csv]");
    if (!b) return;
    var a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csvOf(window.DEBRIEF, b.dataset.csv)], { type: "text/csv" }));
    a.download = b.dataset.csv + ".csv";
    a.click();
  });

  window.DebriefOps = { sources: sources, crm: crm, admin: admin };
})();
