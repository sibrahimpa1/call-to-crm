/* Browser copy of view() and forecast() in debrief/deals.py. The quotes were checked in Python before they
   got here; this decides what became of each promise, what changed, who is missing and what the calls back.
   tests/test_parity.py runs both on the same cases and requires the same result. */
var DebriefDeals = (function () {
  "use strict";
  var ROLES = ["signer", "sponsor", "evaluator", "user", "legal"], CHECKS = ["price", "date", "signer", "yes", "promises", "rival"], FOR_BEST = ["price", "date", "signer"];
  var NEEDS = { Discovery: ["sponsor"], Evaluation: ["sponsor", "signer"], Proposal: ["signer", "evaluator"], Negotiation: ["signer"] };
  var ASKED = /\b(please|could you|can you|still need|still waiting|haven't|never|i'd want|we'd want|where is)\b/i;
  var DONE = /\b(got|received|shows|liked|approved|arrived|came through|as promised|here is|thanks for the|thank you for the)\b/i;
  var saysYes = (typeof module !== "undefined" ? require("./rules.js") : DebriefRules).saysYes, CLOSED = { "Closed Won": "won", "Closed Lost": "lost" };
  var RIVAL = /\b(demo from|offered us|also (looking at|talking to)|another vendor|switch(ing)? to)\b/i;
  var FIELD = { price: "amount", sign_by: "close_date" };
  function plain(t) { return t.toLowerCase().replace(/’/g, "'"); }
  function days(a, b) { return Math.round((Date.parse(b.slice(0, 10) + "T00:00:00Z") - Date.parse(a.slice(0, 10) + "T00:00:00Z")) / 864e5); }
  function has(list, x) { return list.indexOf(x) >= 0; }
  function copy(o, more) { var r = {}; Object.keys(o).forEach(function (k) { r[k] = o[k]; }); Object.keys(more || {}).forEach(function (k) { r[k] = more[k]; }); return r; }
  function cmp(a, b) { return a < b ? -1 : a > b ? 1 : 0; }

  function item(entries, call, line, kind, field) {
    for (var k = 0; k < entries.length; k++) {
      if (entries[k].call.id !== call) continue;
      for (var j = 0; j < entries[k].items.length; j++) { var it = entries[k].items[j]; if (it.kind === kind && it.line === line && (!field || it.field === field)) return it; }
    }
    return null;
  }
  function judge(p, later, promises, today, team) {
    var ours = !!team[p.by], k, i;
    if (p.brings && later.length) {
      var first = p.brings.split(" ")[0].toLowerCase(), e = later[0], who = Object.keys(e.call.speakers).filter(function (w) { return e.call.speakers[w].split(" ")[0].toLowerCase() === first; })[0];
      if (!who) return ["broken", null, null];
      var at = 0; e.lines.some(function (l, n) { if (l.who === who) { at = n; return true; } });
      return ["kept", { call: e.call.id, line: at }, null];
    }
    for (k = 0; k < later.length; k++) {
      for (i = 0; i < later[k].lines.length; i++) {
        var ln = later[k].lines[i], text = plain(ln.text);
        if (!p.about.some(function (a) { return text.indexOf(a) >= 0; })) continue;
        if (ASKED.test(text) && !!team[ln.who] !== ours) return ["broken", { call: later[k].call.id, line: i }, null];
        if (DONE.test(text)) return ["kept", { call: later[k].call.id, line: i }, null];
      }
    }
    for (k = 0; k < promises.length; k++) {
      var q = promises[k];
      if (q.at > p.at && q.by === p.by && q.about.some(function (a) { return has(p.about, a); })) return ["moved", { call: q.call, line: q.line }, q.id];
    }
    return [p.due && p.due < today ? "overdue" : "open", null, null];
  }
  function ledger(entries, state, today, team) {
    var promises = [];
    entries.forEach(function (e) {
      e.read.promises.forEach(function (p) {
        var it = item(entries, p.call, p.line, "action");
        if (it && it.state === "rejected") return;
        promises.push(copy(p, it && it.edited_by ? { due: it.due } : {}));
      });
    });
    return promises.map(function (p) {
      var v = judge(p, entries.filter(function (e) { return e.call.at > p.at; }), promises, today, team), mark = (state.marks || {})[p.id], s = mark ? mark.state : v[0];
      return copy(p, { ours: !!team[p.by], state: s, evidence: mark ? null : v[1], moved_to: mark ? null : v[2], marked_by: mark ? mark.by : null,
                       late: p.due && p.due < today && (s === "broken" || s === "overdue") ? days(p.due, today) : 0 });
    });
  }
  function tally(promises) {
    var side = function () { return { kept: 0, broken: 0, overdue: 0, moved: 0, open: 0 }; }, t = { us: side(), them: side() };
    promises.forEach(function (p) { t[p.ours ? "us" : "them"][p.state]++; });
    return t;
  }
  function facts(entries) {
    var by = {};
    entries.forEach(function (e) {
      e.read.facts.forEach(function (f) {
        var it = FIELD[f.key] ? item(entries, f.call, f.line, "crm", FIELD[f.key]) : null;
        if (it && it.state === "rejected") { if (it.conflict_resolved === "crm") delete by[f.key]; return; }
        (by[f.key] = by[f.key] || []).push({ value: f.value, call: f.call, line: f.line, at: f.at, who: f.who });
      });
    });
    return ["price", "budget", "sign_by", "sites", "dso"].filter(function (k) { return by[k]; }).map(function (k) {
      var steps = by[k].filter(function (v, i) { return i === 0 || v.value !== by[k][i - 1].value; });
      return { key: k, values: steps, changed: steps.length > 1 };
    });
  }
  function people(entries, state, team) {
    var by = {}, names = [];
    var put = function (n, p) { if (!by[n]) { by[n] = p; names.push(n); } return by[n]; };
    entries.forEach(function (e) {
      e.read.people.forEach(function (x) {
        var p = put(x.name, { name: x.name, who: x.who, role: x.role, evidence: null, named_by: x.named_by, stance: null, stance_evidence: null });
        p.role = x.role; p.evidence = { call: x.call, line: x.line };
        if (x.stance) { p.stance = x.stance; p.stance_evidence = { call: x.call, line: x.stance_line }; }
      });
      Object.keys(e.call.speakers).forEach(function (w) { if (!team[w]) put(e.call.speakers[w], { name: e.call.speakers[w], who: w, role: null, evidence: null, named_by: null, stance: null, stance_evidence: null }); });
    });
    var rank = function (p) { return p.role ? ROLES.indexOf(p.role) : 9; };
    return names.map(function (n) {
      var p = by[n], seen = entries.filter(function (e) { return Object.keys(e.call.speakers).some(function (w) { return e.call.speakers[w] === n; }); }).map(function (e) { return e.call.id; }), role = (state.roles || {})[n];
      return copy(p, { role: role || p.role, role_set: !!role, calls: seen, met: seen.length > 0 });
    }).sort(function (a, b) { return rank(a) - rank(b) || (a.met ? 0 : 1) - (b.met ? 0 : 1) || cmp(a.name, b.name); });
  }
  function gaps(deal, group, state) {
    if (CLOSED[deal.stage]) return [];
    var out = [], met = group.filter(function (p) { return p.met; });
    var add = function (kind, role, person, ask, evidence) {
      var id = kind + ":" + (person || role || "deal");
      out.push({ id: id, kind: kind, role: role || null, person: person || null, ask: ask || null, evidence: evidence || null, task: (state.tasks || {})[id] || null });
    };
    (NEEDS[deal.stage] || []).forEach(function (r) { if (!group.some(function (p) { return p.role === r; })) add("unknown", r); });
    group.forEach(function (p) {
      if (!p.met && has(["signer", "evaluator", "legal"], p.role)) add("not_met", p.role, p.name, p.named_by, p.evidence);
      if (p.role === "signer" && has(["unsure", "against"], p.stance)) add("stance", "signer", p.name, null, p.stance_evidence);
    });
    if (met.length === 1 && (deal.amount || 0) >= 20000) add("single", null, met[0].name);
    return out;
  }
  var ROLE_NAME = { signer: "who signs", sponsor: "a sponsor", evaluator: "who evaluates it", legal: "their legal contact", user: "who will use it" };
  function gapTask(g, company, contacts) {
    var who = (contacts[g.ask] || {}).name;
    if (g.kind === "not_met") return "Ask " + (who || company) + " to bring " + g.person + " to the next call";
    if (g.kind === "unknown") return (has(["signer", "evaluator"], g.role) ? "Find out " : "Find ") + ROLE_NAME[g.role] + " at " + company;
    if (g.kind === "stance") return "Settle " + g.person + "'s open point before the next call";
    return "Meet a second person at " + company + " besides " + g.person;
  }
  function usable(entries) { return entries.filter(function (e) { return e.lines && e.lines.length && e.read; }).sort(function (a, b) { return cmp(a.call.at, b.call.at); }); }
  function view(id, deal, all, state, today, D) {
    var entries = usable(all), promises = ledger(entries, state, today, D.team), group = people(entries, state, D.team);
    return { deal: id, calls: entries.map(function (e) { return e.call.id; }), promises: promises, tally: tally(promises), facts: facts(entries), people: group, gaps: gaps(deal, group, state) };
  }
  function row(id, deal, all, state, today, end, assume, D) {
    var v = view(id, deal, all, state, today, D), entries = usable(all), last = {}, yes = null, rival = null;
    v.facts.forEach(function (f) { last[f.key] = f.values[f.values.length - 1]; });
    var price = last.price, when = last.sign_by, at = function (x) { return x ? { call: x.call, line: x.line } : null; };
    var signer = v.people.filter(function (p) { return p.role === "signer" && p.met; })[0];
    entries.forEach(function (e) {
      yes = null;
      e.lines.forEach(function (ln, i) {
        if (D.team[ln.who]) return;
        if (!yes && saysYes(ln.text)) yes = { call: e.call.id, line: i };
        if (RIVAL.test(ln.text) || (deal.competitor && ln.text.toLowerCase().indexOf(deal.competitor.toLowerCase()) >= 0)) rival = { call: e.call.id, line: i };
      });
    });
    var owed = v.promises.filter(function (p) { return p.ours && has(["broken", "overdue"], p.state); });
    var found = {
      price: [!!price, price ? price.value : null, at(price)], date: [!!when && when.value <= end, when ? when.value : null, at(when)],
      signer: [!!signer, signer ? signer.name : null, signer ? signer.evidence : null], yes: [!!yes, null, yes],
      promises: [!owed.length, owed.length, owed.length ? owed[0].evidence || { call: owed[0].call, line: owed[0].line } : null], rival: [!rival, null, rival] };
    var checks = CHECKS.map(function (c) { return { id: c, ok: found[c][0], assumed: !found[c][0] && has(assume, id + ":" + c), value: found[c][1], evidence: found[c][2] }; });
    var good = checks.filter(function (c) { return c.ok || c.assumed; }).map(function (c) { return c.id; });
    var all_ = function (l) { return l.every(function (c) { return has(good, c); }); };
    var amount = price ? price.value : deal.amount == null ? null : deal.amount, crm = deal.close_date || null;
    var closed = CLOSED[deal.stage] || null, backed = closed ? closed : when && !has(good, "date") ? "later" : amount && all_(CHECKS) ? "commit" : amount && all_(FOR_BEST) ? "best" : "pipeline";
    return { deal: id, company: deal.company, owner: deal.owner, stage: deal.stage, crm_amount: deal.amount == null ? null : deal.amount, crm_close: crm, amount: amount, close: when ? when.value : crm,
             rep: state.rep || "pipeline", manager: state.manager || null, backed: backed, closed: closed, checks: checks, missing: CHECKS.filter(function (c) { return !has(good, c); }),
             in_quarter: !closed && !!((crm && crm <= end) || (when && when.value <= end)) };
  }
  function forecast(deals, entries, states, today, quarter, assume, D) {
    var order = { commit: 0, best: 1, pipeline: 2, omitted: 3 };
    var rows = Object.keys(deals).map(function (d) { return row(d, deals[d], entries.filter(function (e) { return e.call.deal === d; }), states[d] || {}, today, quarter.end, assume || [], D); });
    rows.sort(function (a, b) { return (a.closed ? 1 : 0) - (b.closed ? 1 : 0) || (a.in_quarter ? 0 : 1) - (b.in_quarter ? 0 : 1) || order[a.rep] - order[b.rep] || (b.crm_amount || 0) - (a.crm_amount || 0) || cmp(a.deal, b.deal); });
    var q = rows.filter(function (r) { return r.in_quarter; }), sum = function (f, k) { return q.filter(f).reduce(function (a, r) { return a + (r[k] || 0); }, 0); };
    var total = { rep: sum(function (r) { return r.rep === "commit"; }, "crm_amount"), manager: sum(function (r) { return ((r.manager || {}).call || r.rep) === "commit"; }, "crm_amount"),
                  backed: sum(function (r) { return r.backed === "commit"; }, "amount"), best: sum(function (r) { return r.backed === "best"; }, "amount"), won: quarter.won + rows.filter(function (r) { return r.closed === "won"; }).reduce(function (a, r) { return a + (r.crm_amount || 0); }, 0), target: quarter.target };
    total.short = Math.max(0, quarter.target - total.won - total.backed);
    var moves = q.filter(function (r) { return r.amount && has(["best", "pipeline"], r.backed); }).map(function (r) { return { deal: r.deal, amount: r.amount, missing: r.missing }; })
      .sort(function (a, b) { return a.missing.length - b.missing.length || b.amount - a.amount || cmp(a.deal, b.deal); });
    return { quarter: quarter.id, rows: rows, total: total, moves: moves };
  }
  return { usable: usable, days: days, CLOSED: CLOSED, view: view, gapTask: gapTask, forecast: forecast, ROLES: ROLES, CHECKS: CHECKS };
})();
if (typeof module !== "undefined") module.exports = DebriefDeals;
