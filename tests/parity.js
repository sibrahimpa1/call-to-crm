// node tests/parity.js cases.json out.json: runs web/rules.js and web/deals.js on the cases tests/test_parity.py writes.
const fs = require("fs");
const R = require("../web/rules.js");
const V = require("../web/deals.js");
const B = require("../web/brief.js");
const [cin, cout] = process.argv.slice(2);
const { D, cases } = JSON.parse(fs.readFileSync(cin, "utf8"));
const out = cases.map((c) => c.kind === "search" ? R.search(c.entries, c.q, c.who, c.deal, D.team, 30)
  : c.kind === "deal" ? V.view(c.dealId, c.deal, c.entries, c.state, c.today, D)
  : c.kind === "brief" ? ((b) => Object.assign(b, { plain: B.text(b, c.today) }))(B.brief(c.dealId, c.deal, c.entries, c.state, c.today, D))
  : c.kind === "forecast" ? V.forecast(c.deals, c.entries, c.states, c.today, c.quarter, c.assume, D)
  : c.kind === "task" ? V.gapTask(c.gap, c.company, D.contacts)
  : c.kind === "risk" ? R.assess(c.dealId, c.deal, c.entries, c.today, D)
  : c.kind === "crm"
  ? R.checkCrm(c.field, c.value, c.line, c.call, c.deal, D)
  : { problems: R.checkEmail(c.email, c.call, c.deal, D) });
fs.writeFileSync(cout, JSON.stringify(out));
