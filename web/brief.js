/* Browser copy of debrief/brief.py, what to bring to the next call. tests/test_parity.py runs both on the
   same cases and requires the same result. */
var DebriefBrief = (function () {
  "use strict";
  var node = typeof module !== "undefined", V = node ? require("./deals.js") : DebriefDeals, R = node ? require("./rules.js") : DebriefRules;
  var MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");
  var SECTIONS = [["answer", "Answer first"], ["owe", "Deliver"], ["chase", "Ask them for"], ["confirm", "Confirm"], ["rival", "Be ready for"], ["meet", "Get in the room"], ["close", "Ask for the decision"]];
  function day(iso, today) { var p = iso.slice(0, 10).split("-"); return MONTHS[p[1] - 1] + " " + +p[2] + (p[0] === today.slice(0, 4) ? "" : ", " + p[0]); }
  function money(v) { return "$" + Number(v).toLocaleString("en-US"); }
  function putOff(e, team) {
    var out = [];
    e.lines.forEach(function (ln, i) {
      var asked = (ln.text.match(/[^.!?]+[.!?]?/g) || []).filter(function (s) { return /\?$/.test(s); });
      if (team[ln.who] || !asked.length) return;
      var reply = e.lines.slice(i + 1).filter(function (x) { return team[x.who]; })[0];
      if (!reply || R.HEDGE.test(reply.text.replace(/’/g, "'"))) out.push({ line: i, who: ln.who, text: asked[asked.length - 1].trim() });
    });
    return out;
  }
  function brief(id, deal, entries, state, today, D) {
    var v = V.view(id, deal, entries, state, today, D), used = V.usable(entries), points = [], last = used[used.length - 1];
    var first = function (w) { return (D.team[w] || D.contacts[w] || { name: w }).name.split(" ")[0]; };
    var out = { deal: id, company: deal.company, last: null, "with": [], points: points };
    if (last) {
      out.last = { call: last.call.id, title: last.call.title, at: last.call.at, days: V.days(last.call.at, today) };
      out["with"] = Object.keys(last.call.speakers).filter(function (w) { return !D.team[w]; }).map(function (w) { return last.call.speakers[w]; });
    }
    if (V.CLOSED[deal.stage] || !last) return out;
    var add = function (kind, text, note, ev) { points.push({ kind: kind, text: text, note: note || "", evidence: ev || null }); };
    putOff(last, D.team).forEach(function (q) { add("answer", q.text, first(q.who) + " asked, and we said we'd check.", { call: last.call.id, line: q.line }); });
    var rank = { broken: 0, overdue: 1, open: 2 }, seen = {}, cmp = function (a, b) { return a < b ? -1 : a > b ? 1 : 0; };
    v.promises.filter(function (p) { return rank[p.state] != null; }).sort(function (a, b) { return rank[a.state] - rank[b.state] || cmp(a.due || "9", b.due || "9") || cmp(a.id, b.id); }).forEach(function (p) {
      if (seen[p.ours + p.text]) return;
      seen[p.ours + p.text] = 1;
      var note = p.state === "broken" ? (p.ours && p.evidence ? "They asked again." : "Not kept.") : p.state === "overdue" ? p.late + " day" + (p.late !== 1 ? "s" : "") + " late." : p.due ? "Due " + day(p.due, today) + "." : "No date given.";
      add(p.ours ? "owe" : "chase", p.text, (p.ours ? "" : first(p.by) + " promised. ") + note, p.evidence || { call: p.call, line: p.line });
    });
    var now = {}; v.facts.forEach(function (f) { now[f.key] = f.values[f.values.length - 1]; });
    var price = now.price, sign = now.sign_by;
    if (price && price.value !== deal.amount) add("confirm", "The price, " + money(price.value), deal.amount ? "The CRM says " + money(deal.amount) + "." : "The CRM has no amount.", { call: price.call, line: price.line });
    if (sign && sign.value !== deal.close_date) add("confirm", "Signing by " + day(sign.value, today), deal.close_date ? "The CRM says " + day(deal.close_date, today) + "." : "The CRM has no close date.", { call: sign.call, line: sign.line });
    var names = {}, rival = null, yes = false;
    if (deal.competitor) names[deal.competitor] = 1;
    used.forEach(function (e) { e.items.forEach(function (i) { if (i.kind === "crm" && i.field === "competitor" && i.state !== "rejected" && !i.problems.length && i.to) names[i.to] = 1; }); });
    names = Object.keys(names).sort();
    used.forEach(function (e) {
      yes = false;
      e.lines.forEach(function (ln, i) {
        if (D.team[ln.who]) return;
        yes = yes || R.saysYes(ln.text);
        var named = names.filter(function (n) { return ln.text.toLowerCase().indexOf(n.toLowerCase()) >= 0; })[0];
        if (named || R.COMPETITOR_SAID.test(ln.text)) rival = { call: e.call.id, line: i, text: ln.text, name: named || "Another vendor" };
      });
    });
    if (rival) add("rival", rival.name, "“" + rival.text + "”", { call: rival.call, line: rival.line });
    v.gaps.forEach(function (g) { add("meet", V.gapTask(g, deal.company, D.contacts), "", g.evidence); });
    if ((deal.stage === "Proposal" || deal.stage === "Negotiation") && !yes) add("close", "Ask whether they are ready to sign", "Nobody on their side said yes on the last call.");
    var order = SECTIONS.map(function (s) { return s[0]; });
    points.sort(function (a, b) { return order.indexOf(a.kind) - order.indexOf(b.kind); });
    return out;
  }
  function text(b, today) {
    var out = [b.company + ": next call"].concat(b.last ? ["Last call " + day(b.last.at, today) + ": " + b.last.title] : []);
    SECTIONS.forEach(function (s) {
      var ps = b.points.filter(function (p) { return p.kind === s[0]; });
      if (ps.length) out = out.concat(["", s[1]], ps.map(function (p) { return "- " + p.text + (p.note ? " (" + p.note.replace(/\.+$/, "") + ")" : ""); }));
    });
    return out.join("\n") + "\n";
  }
  return { brief: brief, text: text, SECTIONS: SECTIONS };
})();
if (typeof module !== "undefined") module.exports = DebriefBrief;
