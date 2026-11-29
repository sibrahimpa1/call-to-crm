/* Browser copy of the checks in debrief/rules.py that run again when someone edits a
   proposal. tests/test_parity.py runs both on the same cases and requires the same result. */
var DebriefRules = (function () {
  "use strict";
  var MONEY = /\$\s?(\d[\d,]*(?:\.\d+)?)\s?(k|K|thousand)?/g;
  var HEDGE = /\b(check|confirm|before i promise|can't promise|not sure)\b/i;
  var SIGNED = /\b(signed|sign it|go ahead|we agree|let's do it|ready to move forward)\b/i;

  function money(text) {
    var out = [], m; MONEY.lastIndex = 0;
    while ((m = MONEY.exec(text))) { var v = parseFloat(m[1].replace(/,/g, "")); if (m[2]) v *= 1000; out.push(v); }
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
        var step = value === "Closed Lost" ? 1 : S.indexOf(value) - S.indexOf(current);
        if (step > R.max_forward_steps) problems.push({ level: "block", text: "Skips " + (step - 1) + " stage" + (step > 2 ? "s" : "") + ": " + current + " can only move to " + S[S.indexOf(current) + 1] + "." });
        if (R.manager_for_stage.indexOf(value) >= 0) {
          needs = "manager";
          if (value === "Closed Won" && !(line !== null && line !== undefined && SIGNED.test(lines[line].text)))
            problems.push({ level: "block", text: "Closed Won needs the customer agreeing on the call. The quoted line doesn't show a decision." });
        }
        (R.needs_for_stage[value] || []).forEach(function (f) { if (!deal[f]) problems.push({ level: "warn", text: value + " needs " + f.replace(/_/g, " ") + " on the deal." }); });
      }
    } else if (field === "amount") {
      var said = moneySaid(lines), keys = Object.keys(said).map(Number).sort(function (a, b) { return a - b; });
      if (!said[value]) problems.push({ level: "block", text: "$" + fmt(value) + " was never said on the call" + (keys.length ? " (amounts said: " + keys.map(function (s) { return "$" + fmt(s); }).join(", ") + ")." : ".") });
      else if (current) {
        var pct = pyRound(100 * (value - current) / current);
        if (Math.abs(pct) >= R.manager_amount_change_pct) {
          needs = "manager";
          problems.push({ level: "info", text: (pct > 0 ? "+" : "") + pct + "% against the deal: " + D.team.tom.name + " approves changes of " + R.manager_amount_change_pct + "% or more." });
        }
      }
    } else if (field === "close_date") {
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
    email.to.forEach(function (c) {
      if (deal.contacts.indexOf(c) < 0) problems.push({ level: "block", text: nameOf(c, D) + " isn't a contact on this deal." });
      else if (!call.speakers[c]) problems.push({ level: "warn", text: nameOf(c, D) + " wasn't on the call." });
    });
    return problems;
  }

  function blocked(item) { return item.problems.some(function (p) { return p.level === "block" || p.level === "conflict"; }); }
  return { money: money, checkCrm: checkCrm, checkEmail: checkEmail, blocked: blocked, nameOf: nameOf };
})();
if (typeof module !== "undefined") module.exports = DebriefRules;
