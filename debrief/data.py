"""Synthetic data: a made-up seller (Ledgerline, accounts-receivable software), its team,
a HubSpot-style CRM, and six recorded sales calls. No real people or companies."""

COMPANY = "Ledgerline"
DOMAIN = "ledgerline.example"
TODAY = "2026-11-27"

TEAM = {
    "maya": {"name": "Maya Chen", "title": "Account Executive", "role": "ae", "email": "maya@ledgerline.example"},
    "tom": {"name": "Tom Reyes", "title": "Sales Manager", "role": "manager", "email": "tom@ledgerline.example"},
    "priya": {"name": "Priya Nair", "title": "Solutions Engineer", "role": "se", "email": "priya@ledgerline.example"},
}

STAGES = ["Discovery", "Evaluation", "Proposal", "Negotiation", "Closed Won", "Closed Lost"]

# Rules a deal must follow. Code applies them to every proposed change.
RULES = {
    "needs_for_stage": {"Proposal": ["amount", "close_date"], "Negotiation": ["amount", "close_date", "decision_maker"]},
    "manager_for_stage": ["Closed Won", "Closed Lost"],
    "manager_amount_change_pct": 20,
    "max_forward_steps": 1,
}

CONTACTS = {
    "c-dana": {"name": "Dana Whitfield", "title": "Controller", "company": "Kestrel Freight", "email": "dana@kestrelfreight.example"},
    "c-raj": {"name": "Raj Patel", "title": "AR Manager", "company": "Kestrel Freight", "email": "raj@kestrelfreight.example"},
    "c-elena": {"name": "Elena Brooks", "title": "CFO", "company": "Alder Health Clinics", "email": "elena@alderhealth.example"},
    "c-sam": {"name": "Sam Okafor", "title": "IT Director", "company": "Brightline Schools", "email": "sam@brightline.example"},
    "c-lena": {"name": "Lena Varga", "title": "Business Office Lead", "company": "Brightline Schools", "email": "lena@brightline.example"},
    "c-marco": {"name": "Marco Ruiz", "title": "Finance Director", "company": "Ferro Tools", "email": "marco@ferrotools.example"},
    "c-ivy": {"name": "Ivy Tran", "title": "Practice Manager", "company": "Lumen Dental Group", "email": "ivy@lumendental.example"},
}

# The CRM as it is now. `history` is who changed what and when, used to catch edits made after a call.
DEALS = {
    "D-201": {"name": "Kestrel Freight · AR automation", "company": "Kestrel Freight", "owner": "maya", "stage": "Discovery", "amount": None,
              "close_date": None, "next_step": "Discovery call", "competitor": None, "decision_maker": None, "contacts": ["c-dana", "c-raj"], "history": []},
    "D-202": {"name": "Alder Health · 14 clinics", "company": "Alder Health Clinics", "owner": "maya", "stage": "Proposal", "amount": 40000,
              "close_date": "2026-12-31", "next_step": "Pricing review", "competitor": None, "decision_maker": "Elena Brooks", "contacts": ["c-elena"],
              "history": [{"field": "amount", "from": 36000, "to": 40000, "by": "tom", "at": "2026-11-25T16:40"}]},
    "D-203": {"name": "Brightline Schools · district rollout", "company": "Brightline Schools", "owner": "maya", "stage": "Evaluation", "amount": 18000,
              "close_date": "2027-03-31", "next_step": "Technical deep dive", "competitor": None, "decision_maker": None, "contacts": ["c-sam", "c-lena"], "history": []},
    "D-204": {"name": "Ferro Tools · renewal 2027", "company": "Ferro Tools", "owner": "maya", "stage": "Negotiation", "amount": 30000,
              "close_date": "2026-12-15", "next_step": "Renewal call", "competitor": None, "decision_maker": "Marco Ruiz", "contacts": ["c-marco"], "history": []},
    "D-205": {"name": "Lumen Dental · 6 practices", "company": "Lumen Dental Group", "owner": "maya", "stage": "Negotiation", "amount": 21600,
              "close_date": "2026-12-19", "next_step": "Send order form", "competitor": None, "decision_maker": "Ivy Tran", "contacts": ["c-ivy"], "history": []},
    "D-206": {"name": "Pine Street Bakery · pilot", "company": "Pine Street Bakery", "owner": "maya", "stage": "Discovery", "amount": None,
              "close_date": None, "next_step": "Intro call", "competitor": None, "decision_maker": None, "contacts": [], "history": []},
}


def L(t, who, text):
    return {"t": t, "who": who, "text": text}


CALLS = [
    {"id": "C-101", "deal": "D-201", "title": "Discovery: Kestrel Freight", "at": "2026-11-23T10:00", "duration": 1860, "source": "Fireflies",
     "speakers": {"maya": "Maya Chen", "c-dana": "Dana Whitfield", "c-raj": "Raj Patel"},
     "lines": [
         L(5, "maya", "Thanks for making time, Dana, Raj. I'd love to hear how collections work today before I show anything."),
         L(22, "c-dana", "Sure. We invoice about 1,900 shippers a month and chase payments with a spreadsheet and Outlook reminders."),
         L(41, "c-raj", "My team spends most of Monday building the aging report by hand. It's out of date by Tuesday."),
         L(63, "maya", "What does that cost you, roughly, in days sales outstanding?"),
         L(75, "c-dana", "We're at 58 days. The board wants us under 45 by the middle of next year."),
         L(102, "maya", "Who else would weigh in on a decision like this?"),
         L(110, "c-dana", "I'd sponsor it, but our CFO, Greg Moss, signs anything over twenty thousand."),
         L(131, "c-raj", "And IT will ask about the NetSuite connector and single sign-on."),
         L(150, "maya", "Understood. Are you looking at anything else at the moment?"),
         L(158, "c-dana", "We had a demo from Corvid Pay last month. It felt heavy for a team our size."),
         L(185, "maya", "That's helpful. Is there budget set aside for this year or next?"),
         L(193, "c-dana", "Next year. We've put roughly $30,000 in the 2027 plan for collections tooling."),
         L(224, "maya", "Great. I'll send a short recap and a two-week evaluation plan by Wednesday."),
         L(240, "c-raj", "Could you include how the NetSuite sync handles partial payments? That's our biggest headache."),
         L(255, "maya", "Yes, I'll ask Priya, our solutions engineer, to write that up and join the next call."),
         L(270, "c-dana", "Let's do the technical session next week. Tuesday afternoon works for us."),
         L(284, "maya", "Tuesday afternoon it is. I'll send the invite today."),
     ]},
    {"id": "C-102", "deal": "D-202", "title": "Pricing review: Alder Health", "at": "2026-11-24T14:00", "duration": 2280, "source": "Gong",
     "speakers": {"maya": "Maya Chen", "c-elena": "Elena Brooks"},
     "lines": [
         L(4, "maya", "Elena, thanks for coming back to us after the board meeting."),
         L(15, "c-elena", "The board liked it. They want all 14 clinics live, not just the pilot sites."),
         L(32, "maya", "That changes the scope. At 14 clinics the annual price is $48,000, including onboarding."),
         L(51, "c-elena", "That works if we can sign before the end of January. Our fiscal year starts February first."),
         L(70, "maya", "We can do that. I'll update the order form for 14 clinics."),
         L(86, "c-elena", "Please also send the security questionnaire answers. Our compliance team needs them."),
         L(101, "maya", "I'll send those by Friday."),
         L(118, "c-elena", "One more thing: can you hold the 2026 rate for the second year?"),
         L(130, "maya", "I'll need to check that with my manager before I promise anything."),
         L(148, "c-elena", "Fair. If that comes through, I can take it to signature."),
         L(165, "maya", "Then the next step is a contract review with your legal team. I'll book it for the week of the 8th."),
     ]},
    {"id": "C-103", "deal": "D-203", "title": "Technical deep dive: Brightline Schools", "at": "2026-11-25T11:00", "duration": 2640, "source": "Zoom",
     "speakers": {"maya": "Maya Chen", "priya": "Priya Nair", "c-sam": "Sam Okafor", "c-lena": "Lena Varga"},
     "lines": [
         L(6, "priya", "I'll walk through the SIS export and how invoices map to families."),
         L(30, "c-sam", "We run PowerSchool. Exports go out nightly as CSV over SFTP."),
         L(52, "priya", "That's supported. The matcher keys on family ID, so siblings land on one statement."),
         L(80, "c-lena", "Our biggest issue is lunch balances. Parents get three different emails a week."),
         L(101, "maya", "The digest setting sends one weekly summary per family. Would that help?"),
         L(110, "c-lena", "Yes, very much. If you need me, my cell is 555-0142, the office line rarely gets answered."),
         L(134, "c-sam", "I'll send you a sample export with fake student data by Monday."),
         L(150, "priya", "Thanks. I'll set up a sandbox with that file and share a login by end of next week."),
         L(172, "c-lena", "I'll need to get our superintendent, Dr. Hale, to approve any new vendor."),
         L(190, "maya", "Should we plan a short demo for Dr. Hale?"),
         L(198, "c-lena", "Yes, in two weeks, once the sandbox works."),
         L(215, "maya", "I'll set that up. And the price we discussed covers all eleven schools."),
     ]},
    {"id": "C-104", "deal": "D-204", "title": "Renewal call: Ferro Tools", "at": "2026-11-26T09:30", "duration": 1500, "source": "Fireflies",
     "speakers": {"maya": "Maya Chen", "c-marco": "Marco Ruiz"},
     "lines": [
         L(5, "maya", "Marco, your renewal is coming up on December 15th. How has the year been?"),
         L(18, "c-marco", "Mixed. Dunning works well, but the reporting module never really got used."),
         L(40, "c-marco", "Corvid Pay offered us a year at a lower price, so I have to take that seriously."),
         L(61, "maya", "I understand. If we drop the reporting module, the renewal comes to $27,000."),
         L(80, "c-marco", "That's closer. I'd want a training session for the two new AR clerks too."),
         L(97, "maya", "We can include a training session. I'll send a revised quote tomorrow."),
         L(115, "c-marco", "Send it over. I'll decide by the 10th of December."),
     ]},
    {"id": "C-105", "deal": "D-205", "title": "Order form walkthrough: Lumen Dental", "at": "2026-11-20T15:00", "duration": 1320, "source": "Gong",
     "speakers": {"maya": "Maya Chen", "c-ivy": "Ivy Tran"},
     "lines": [
         L(8, "c-ivy", "We're ready to move forward for all six practices."),
         L(20, "maya", "Wonderful. The order form shows $21,600 a year, billed annually."),
         L(38, "c-ivy", "Send it today and I'll have it signed before the 19th of December."),
         L(52, "maya", "I'll send it this afternoon."),
     ]},
    {"id": "C-106", "deal": "D-206", "title": "Intro call: Pine Street Bakery", "at": "2026-11-27T09:00", "duration": 0, "source": "Google Meet",
     "speakers": {}, "lines": [], "failed": "The recorder joined but captured no audio. The call may have moved to a phone line."},
]


# The transcripts above are the parts of each call that matter; spread their timestamps
# over the real length of the call so the timeline reads like the whole meeting.
for _c in CALLS:
    if _c["lines"]:
        _f = _c["duration"] / (_c["lines"][-1]["t"] + 30)
        for _l in _c["lines"]:
            _l["t"] = int(_l["t"] * _f)
