/* Browser copy of the checks in debrief/rules.py that run again when someone edits a
   proposal. tests/test_parity.py runs both on the same cases and requires the same result. */
var DebriefRules = (function () {
  "use strict";
  var MONEY = /\$\s?(\d[\d,]*(?:\.\d+)?)(?:\s?(k|thousand|m|mm|million|bn|billion)\b)?/gi, TIMES = { k: 1e3, t: 1e3, m: 1e6, b: 1e9 };
  var HEDGE = /\b(check|confirm|before i promise|can't promise|not sure)\b/i;
  var SIGNED = /\b(signed|sign it|go ahead|we agree|let's do it|ready to move forward)\b/i;
  var NOT_YET = /(\b(not|never|before|until|once|if|unless|when|whether|without|cannot)|n't)\b/i;
  function saysYes(text) {
    return (text.replace(/’/g, "'").match(/[^.!?]+[.!?]?/g) || []).some(function (part) { var m = SIGNED.exec(part); return !!m && !/\?$/.test(part) && !NOT_YET.test(part.slice(0, m.index)); });
  }

  function money(text) {
    var out = [], m; MONEY.lastIndex = 0;
    while ((m = MONEY.exec(text))) { var v = parseFloat(m[1].replace(/,/g, "")); if (m[2]) v = Math.round(v * TIMES[m[2].charAt(0).toLowerCase()] * 100) / 100; out.push(v); }
    return out;
  }
  function moneySaid(lines) { var s = {}; lines.forEach(function (l) { money(l.text).forEach(function (v) { s[v] = 1; }); }); return s; }
  function fmt(v) { return Number(v).toLocaleString("en-US"); }
  function nameOf(who, D) { return D.team[who] ? D.team[who].name : (D.contacts[who] || {}).name || who; }
  function pyRound(x) { var r = Math.round(x); return (Math.abs(x % 1) === 0.5 && r % 2 !== 0) ? r - 1 : r; }

  // field, value, line (index of the evidence line or null), call {at, lines}, deal, D (team, contacts, stages, rules)
  function checkCrm(field, value, line, call, deal, D) {
    var problems = [], needs = "ae", lines = call.lines, current = deal[field], S = D.stages, R = D.rules;
    if (line === null || line === undefined) problems.push({ level: "block", text: "Quote not found in the call. The model may have made it up." });
    if (field === "stage") {
      if (S.indexOf(value) < 0) problems.push({ level: "block", text: "“" + value + "” isn't a stage in this pipeline." });
      else {
        if ((current === "Closed Won" || current === "Closed Lost") && value !== current) problems.push({ level: "block", text: "This deal is already " + current + ". Reopen it in the CRM first." });
        var step = value === "Closed Lost" ? 1 : S.indexOf(value) - S.indexOf(current);
        if (step > R.max_forward_steps) problems.push({ level: "block", text: "Skips " + (step - 1) + " stage" + (step > 2 ? "s" : "") + ": " + current + " can only move to " + S[S.indexOf(current) + 1] + "." });
        if (R.manager_for_stage.indexOf(value) >= 0) {
          needs = "manager";
          if (value === "Closed Won" && !(line !== null && line !== undefined && !D.team[lines[line].who] && saysYes(lines[line].text)))
            problems.push({ level: "block", text: "Closed Won needs the customer agreeing on the call. The quoted line doesn't show a decision." });
        }
        (R.needs_for_stage[value] || []).forEach(function (f) { if (!deal[f]) problems.push({ level: "warn", text: value + " needs " + f.replace(/_/g, " ") + " on the deal." }); });
      }
    } else if (field === "amount") {
      var said = moneySaid(lines), keys = Object.keys(said).map(Number).sort(function (a, b) { return a - b; });
      if (typeof value !== "number") problems.push({ level: "block", text: "No amount yet. Enter one that was said on the call." });
      else if (!said[value]) problems.push({ level: "block", text: "$" + fmt(value) + " was never said on the call" + (keys.length ? " (amounts said: " + keys.map(function (s) { return "$" + fmt(s); }).join(", ") + ")." : ".") });
      else if (current) {
        var pct = pyRound(100 * (value - current) / current);
        if (Math.abs(pct) >= R.manager_amount_change_pct) {
          needs = "manager";
          problems.push({ level: "info", text: (pct > 0 ? "+" : "") + pct + "% against the deal: " + D.team.tom.name + " approves changes of " + R.manager_amount_change_pct + "% or more." });
        }
      }
    } else if (field === "close_date") {
      if (!value) problems.push({ level: "block", text: "No close date yet. Pick a date." });
      if (value && value < call.at.slice(0, 10)) problems.push({ level: "block", text: "Close date is before the call." });
    } else if (field === "decision_maker") {
      if (!lines.some(function (l) { return value && l.text.toLowerCase().indexOf(String(value).toLowerCase()) >= 0; }))
        problems.push({ level: "block", text: value + " isn't named on the call." });
    }
    return { problems: problems, needs: needs };
  }

  function checkEmail(email, call, deal, D) {
    var problems = [], lines = call.lines, said = moneySaid(lines), low = email.body.toLowerCase();
    money(email.body).forEach(function (v) { if (!said[v]) problems.push({ level: "block", text: "$" + fmt(v) + " is in the email but was never said on the call." }); });
    D.gated.forEach(function (term) {
      if (low.indexOf(term) < 0) return;
      var j = -1; lines.some(function (l, k) { if (l.text.toLowerCase().indexOf(term) >= 0) { j = k; return true; } });
      var hedged = j >= 0 && lines.slice(j, j + 3).some(function (l) { return D.team[l.who] && HEDGE.test(l.text); });
      if (j < 0 || hedged) problems.push({ level: "block", text: "Promises “" + term + "”, which " + (j >= 0 ? "was asked for but not agreed on the call." : "nobody discussed on the call.") });
    });
    (email.body.match(/(?:https?:\/\/|www\.)[^\s<>]+/gi) || []).forEach(function (link) {
      problems.push({ level: "block", text: "The email has a link, " + link.slice(0, 60) + ". Add links yourself in the mailbox." });
    });
    email.to.forEach(function (c) {
      if (deal.contacts.indexOf(c) < 0) problems.push({ level: "block", text: nameOf(c, D) + " isn't a contact on this deal." });
      else if (!call.speakers[c]) problems.push({ level: "warn", text: nameOf(c, D) + " wasn't on the call." });
    });
    return problems;
  }


  /* Ask the calls: the same search as debrief/search.py (tests/test_parity.py checks they agree). */
  var STOP = {}; "a an and are at be but by did do for from has have how i in is it me my of on or our said say says the their them they this to was we what when where which who why with you your about any did does".split(" ").forEach(function (w) { STOP[w] = 1; });
  var WIDEN = {
    "price": ["price", "pricing", "cost", "rate", "budget", "discount", "$"],
    "pricing": ["price", "pricing", "cost", "rate", "budget", "discount", "$"],
    "competitor": ["competitor", "corvid", "vendor", "demo from", "offered us"],
    "competitors": ["competitor", "corvid", "vendor", "demo from", "offered us"],
    "security": ["security", "sso", "single sign-on", "soc 2", "questionnaire", "compliance"],
    "timeline": ["january", "february", "quarter", "deadline", "before the", "by the", "fiscal", "next year"],
    "decision": ["decide", "signs", "sign", "approve", "approves", "board", "cfo", "superintendent"],
    "integration": ["netsuite", "connector", "integration", "export", "api", "powerschool"],
    "budget": ["budget", "plan", "$", "price", "cost"],
    "decides": ["decide", "signs", "sign", "approve", "approves", "board", "cfo", "superintendent"],
};
  function stem(w) { var s = ["ing", "ed", "es", "s", "e"]; for (var k = 0; k < s.length; k++) { if (w.length > 4 && w.slice(-s[k].length) === s[k]) return w.slice(0, -s[k].length); } return w; }
  function parseQ(q) {
    var phrases = [], m, re = /"([^"]+)"/g;
    while ((m = re.exec(q))) phrases.push(m[1].toLowerCase());
    var rest = q.replace(/"[^"]+"/g, " ").toLowerCase();
    var words = (rest.match(/[a-z0-9$][a-z0-9'$-]*/g) || []).filter(function (w) { return !STOP[w]; });
    return { phrases: phrases, ideas: words.map(function (w) { return [w, WIDEN[w] || [w]]; }) };
  }
  function hitsIdea(text, alts) {
    var low = text.toLowerCase(), toks = {};
    (low.match(/[a-z0-9]+/g) || []).forEach(function (t) { toks[stem(t)] = 1; });
    for (var k = 0; k < alts.length; k++) {
      var a = alts[k];
      if (a.indexOf(" ") >= 0 || !/^[a-z0-9]+$/i.test(a)) { if (low.indexOf(a) >= 0) return a; }
      else if (toks[stem(a)]) return a;
    }
    return null;
  }
  function search(entries, q, who, deal, team, limit) {
    var P = parseQ(q), hits = [];
    if (!P.phrases.length && !P.ideas.length) return { query: q, total: 0, hits: [] };
    entries.forEach(function (e) {
      var c = e.call;
      if (c.failed || (deal && c.deal !== deal)) return;
      (e.lines || []).forEach(function (ln, i) {
        var ours = !!team[ln.who];
        if ((who === "customer" && ours) || (who === "team" && !ours)) return;
        var low = ln.text.toLowerCase();
        if (P.phrases.some(function (p) { return low.indexOf(p) < 0; })) return;
        var found = P.ideas.map(function (x) { return [x[0], hitsIdea(ln.text, x[1])]; });
        var matched = found.filter(function (f) { return f[1]; }).map(function (f) { return f[1]; });
        if (P.ideas.length && !matched.length) return;
        var exact = found.filter(function (f) { return f[1] && stem(f[1]) === stem(f[0]); }).length;
        var score = 3 * P.phrases.length + matched.length + exact + (matched.length === P.ideas.length ? 2 : 0);
        var u = {}; matched.concat(P.phrases).forEach(function (m) { u[m] = 1; });
        hits.push({ call: c.id, deal: c.deal, title: c.title, at: c.at, line: i, t: ln.t, who: c.speakers[ln.who] || ln.who, customer: !ours, text: ln.text,
                    matched: Object.keys(u).sort(), score: score, items: e.items.filter(function (it) { return it.line === i; }).map(function (it) { return it.id; }) });
      });
    });
    hits.sort(function (a, b) { return b.score - a.score || (a.at < b.at ? -1 : a.at > b.at ? 1 : a.t - b.t); });
    return { query: q, total: hits.length, hits: hits.slice(0, limit || 30) };
  }

  /* Deal risk: the same signals as debrief/risk.py, so the board moves as calls are reviewed (parity-tested). */
  var RISK_W = {"competitor": 15, "price_pressure": 10, "close_slipped": 20, "amount_down": 15, "approver_absent": 20,
           "single_threaded": 10, "customer_promise_due": 10, "followups_overdue": 10, "quiet": 15, "rep_talked": 5, "flagged": 5};
  var RISK_NEXT = {
    "competitor": "Ask what they liked in the other demo and send a side-by-side on the points they named.",
    "price_pressure": "Hold price; trade on term or scope, and bring the manager in before offering anything.",
    "close_slipped": "Agree a dated plan back to signature with the customer, in writing.",
    "amount_down": "Check whether scope shrank or the price moved, and note which in the CRM.",
    "approver_absent": "Get the person who signs onto the next call, even for ten minutes.",
    "single_threaded": "Meet a second person on their side: finance, IT or the user team.",
    "customer_promise_due": "Nudge the customer today; their promise gates the next step.",
    "followups_overdue": "Review and sync the call so the tasks reach the task tool.",
    "quiet": "Book the next meeting; a deal with no date set tends to slide.",
    "rep_talked": "Next call, ask more and talk less: aim for under half.",
    "flagged": "Plan an answer for this before the next call.",
};
  var COMPETITOR_SAID = /\b(demo from|offered us|also (looking at|talking to)|another vendor|switch(ing)? to)\b/i;
  var PRICE_PRESSURE = /\b(lower price|cheaper|discount|match (their|that) price)\b/i;
  function days(a, b) { return Math.round((Date.parse(b.slice(0, 10) + "T00:00:00Z") - Date.parse(a.slice(0, 10) + "T00:00:00Z")) / 86400000); }
  function fmtMoney(v) { return "$" + Number(v).toLocaleString("en-US"); }
  function assess(dealId, deal, entries, today, D) {
    var closed = deal.stage === "Closed Won" || deal.stage === "Closed Lost";
    var calls = closed ? [] : entries.filter(function (e) { return !e.call.failed && e.lines && e.lines.length; })
      .sort(function (a, b) { return a.call.at < b.call.at ? -1 : a.call.at > b.call.at ? 1 : 0; });
    var sig = [];
    function add(kind, text, ev, weight) { sig.push({ kind: kind, text: text, evidence: ev || null, weight: weight == null ? RISK_W[kind] : weight, next: RISK_NEXT[kind] }); }
    function ev(e, idx) {
      if (idx == null || !e.lines || !e.lines.length || idx >= e.lines.length) return null;
      var ln = e.lines[idx], c = e.call;
      return { call: c.id, line: idx, t: ln.t, who: c.speakers[ln.who] || ln.who, text: ln.text };
    }
    var clean = function (it) { return !it.problems.length; };
    var named = {}; if (deal.competitor) named[deal.competitor] = 1;
    calls.forEach(function (e) { e.items.forEach(function (it) { if (it.kind === "crm" && it.field === "competitor" && it.state !== "rejected" && clean(it)) named[it.to] = 1; }); });
    var names = Object.keys(named).sort(), seen = {};
    calls.forEach(function (e) {
      e.lines.forEach(function (ln, i) {
        if (D.team[ln.who]) return;
        var low = ln.text.toLowerCase(), hit = null;
        for (var k = 0; k < names.length; k++) { if (names[k] && low.indexOf(names[k].toLowerCase()) >= 0) { hit = names[k]; break; } }
        if ((hit || COMPETITOR_SAID.test(ln.text)) && !seen.competitor) { seen.competitor = 1; add("competitor", (hit || "Another vendor") + " came up on the call.", ev(e, i)); }
        if (PRICE_PRESSURE.test(ln.text) && !seen.price) { seen.price = 1; add("price_pressure", "The customer is pushing on price.", ev(e, i)); }
      });
    });
    calls.forEach(function (e) {
      e.items.forEach(function (it) {
        if (it.kind !== "crm" || it.state === "rejected" || it.problems.some(function (p) { return p.level === "block"; })) return;
        if (it.field === "close_date" && deal.close_date && it.to && it.to > deal.close_date) {
          var d = days(deal.close_date, it.to);
          if (d >= 14) add("close_slipped", "Close date moves " + d + " days, from " + deal.close_date + " to " + it.to + ".", ev(e, it.line));
        }
        if (it.field === "amount" && deal.amount && it.to && it.to < deal.amount) {
          var pct = Math.floor(100 * (deal.amount - it.to) / deal.amount + 0.5);
          add("amount_down", "Amount drops " + pct + "%, from " + fmtMoney(deal.amount) + " to " + fmtMoney(it.to) + ".", ev(e, it.line));
        }
      });
    });
    var speakers = {}, spoken = {};
    calls.forEach(function (e) { Object.keys(e.call.speakers).forEach(function (w) { if (!D.team[w]) { speakers[w] = 1; spoken[e.call.speakers[w]] = 1; } }); });
    var signer = deal.decision_maker, src = null;
    calls.forEach(function (e) { e.items.forEach(function (it) { if (it.kind === "crm" && it.field === "decision_maker" && it.state !== "rejected" && clean(it)) { signer = it.to; src = [e, it.line]; } }); });
    if (signer && calls.length && !spoken[signer]) add("approver_absent", signer + " signs, and hasn't been on a call.", src ? ev(src[0], src[1]) : null);
    var sp = Object.keys(speakers);
    if (calls.length && sp.length === 1 && (deal.amount || 0) >= 20000) add("single_threaded", "Only " + ((D.contacts[sp[0]] || {}).name || sp[0]) + " has spoken for the customer on a " + fmtMoney(deal.amount) + " deal.");
    var dueC = [], late = [];
    calls.forEach(function (e) {
      e.items.forEach(function (it) {
        if (it.kind === "action" && it.waiting_on && it.due && it.due <= today && it.state !== "rejected") dueC.push([e, it]);
        if (it.kind === "action" && it.owner && it.due && it.due < today && e.status !== "synced" && it.state !== "rejected") late.push(it);
      });
    });
    dueC.slice(0, 2).forEach(function (x) { add("customer_promise_due", ((D.contacts[x[1].waiting_on] || {}).name || x[1].waiting_on) + " promised: " + x[1].text + " (due " + x[1].due + ").", ev(x[0], x[1].line)); });
    if (late.length) add("followups_overdue", late.length + " follow-up" + (late.length > 1 ? "s" : "") + " from the call " + (late.length > 1 ? "are" : "is") + " past due and not in the task tool yet.", null, Math.min(20, RISK_W.followups_overdue * late.length));
    if (calls.length) {
      var last = calls[calls.length - 1], gap = days(last.call.at, today);
      if (gap > 7) add("quiet", "No call for " + gap + " days (last: " + last.call.title + ").");
      var share = (last.stats || {}).our_share;
      if (share && share > 60) add("rep_talked", "We talked " + share + "% of the last call.");
      calls.forEach(function (e) { e.items.forEach(function (it) { if (it.kind === "risk" && it.line != null && clean(it)) add("flagged", "Flagged on the call: " + it.text, ev(e, it.line)); }); });
    }
    var score = Math.min(100, sig.reduce(function (a, s) { return a + s.weight; }, 0));
    sig.sort(function (a, b) { return b.weight - a.weight; });
    return { deal: dealId, name: deal.name, company: deal.company, owner: deal.owner, stage: deal.stage, amount: deal.amount == null ? null : deal.amount,
             score: score, level: score >= 45 ? "high" : score >= 25 ? "medium" : "low", calls: calls.map(function (e) { return e.call.id; }), signals: sig, as_of: today };
  }

  function blocked(item) { return item.problems.some(function (p) { return p.level === "block" || p.level === "conflict"; }); }
  return { money: money, checkCrm: checkCrm, checkEmail: checkEmail, saysYes: saysYes, HEDGE: HEDGE, COMPETITOR_SAID: COMPETITOR_SAID, blocked: blocked, nameOf: nameOf, search: search, assess: assess };
})();
if (typeof module !== "undefined") module.exports = DebriefRules;
