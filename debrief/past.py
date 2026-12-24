"""Earlier calls on the same deals, already reviewed and synced, and what the model read from every call
about the deal as a whole: promises, facts that can change, and people. All made up, like data.py."""


def L(t, who, text):
    return {"t": t, "who": who, "text": text}


PAST = [
    {"id": "C-094", "deal": "D-204", "title": "Check-in: Ferro Tools", "at": "2026-10-29T14:00", "duration": 1200, "source": "Fireflies",
     "speakers": {"maya": "Maya Chen", "c-marco": "Marco Ruiz"},
     "summary": "Dunning is in daily use at Ferro Tools; the reporting module is not. Maya offered a training session. The renewal stays at $30,000 and Marco decides by the end of November.",
     "lines": [
         L(7, "maya", "Marco, how is the team getting on with reporting?"),
         L(64, "c-marco", "Honestly, the reporting module is barely open. Nobody was trained on it."),
         L(212, "maya", "I'll set up a training session for your team by November 13th."),
         L(405, "c-marco", "That would help. I'll decide on the renewal by the end of November."),
         L(640, "maya", "The renewal stays at $30,000 for the year."),
         L(655, "c-marco", "Fine. Dunning alone is worth a good part of that."),
     ]},
    {"id": "C-095", "deal": "D-205", "title": "Demo: Lumen Dental", "at": "2026-11-06T10:00", "duration": 1500, "source": "Gong",
     "speakers": {"maya": "Maya Chen", "c-ivy": "Ivy Tran"},
     "summary": "Ivy Tran wants all six practices to start together. Maya quoted $21,600 a year. Ivy can sign for the group herself.",
     "lines": [
         L(9, "maya", "Ivy, would you start with one practice or with the whole group?"),
         L(48, "c-ivy", "All six practices at once. Two systems side by side would be worse than none."),
         L(510, "maya", "For six practices it's $21,600 a year."),
         L(530, "c-ivy", "That's inside what I planned. I can sign for the group myself."),
         L(980, "maya", "I'll have the order form ready by the 20th."),
     ]},
    {"id": "C-091", "deal": "D-201", "title": "Intro: Kestrel Freight", "at": "2026-11-10T11:00", "duration": 1080, "source": "Fireflies",
     "speakers": {"maya": "Maya Chen", "c-dana": "Dana Whitfield"},
     "summary": "Dana Whitfield runs collections for about 1,900 shippers by hand. DSO was 52 days last quarter. She has pencilled in about $40,000 for next year.",
     "lines": [
         L(8, "maya", "Thanks for taking the call, Dana. Why are you looking at this now?"),
         L(95, "c-dana", "Our DSO was 52 days last quarter and it keeps climbing."),
         L(240, "maya", "Is there money set aside for it?"),
         L(262, "c-dana", "I've pencilled in about $40,000 for next year."),
         L(410, "maya", "I'll send two freight customer stories by Friday."),
         L(520, "c-dana", "Good. I'll bring Raj from our AR team to the next call."),
     ]},
    {"id": "C-092", "deal": "D-202", "title": "Proposal walkthrough: Alder Health", "at": "2026-11-12T15:00", "duration": 1560, "source": "Gong",
     "speakers": {"maya": "Maya Chen", "c-elena": "Elena Brooks"},
     "summary": "The proposal covers three pilot clinics and a later rollout at $36,000 a year. Elena Brooks takes it to the board and aims to sign by December 31. Compliance needs the security questionnaire.",
     "lines": [
         L(6, "maya", "Elena, this covers the three pilot clinics first, then a rollout."),
         L(120, "c-elena", "I'd like it live soon, so let's aim to sign by December 31st."),
         L(300, "maya", "The pilot and the rollout come to $36,000 a year."),
         L(480, "c-elena", "I'll take the proposal to our board by the 20th."),
         L(660, "c-elena", "Our compliance team will want the security questionnaire filled in."),
         L(690, "maya", "I'll send the security questionnaire answers by Monday."),
     ]},
    {"id": "C-093", "deal": "D-203", "title": "Discovery: Brightline Schools", "at": "2026-11-13T10:00", "duration": 1380, "source": "Zoom",
     "speakers": {"maya": "Maya Chen", "c-sam": "Sam Okafor"},
     "summary": "Eleven schools bill families separately. Maya quoted $18,000 a year for all of them. Sam Okafor wants to see how the student system is read, and owes the data privacy form.",
     "lines": [
         L(5, "maya", "Sam, how do the eleven schools bill families today?"),
         L(88, "c-sam", "Each school sends its own emails, and the business office chases the rest."),
         L(230, "maya", "For all eleven schools the price is $18,000 a year."),
         L(395, "c-sam", "That fits. I'd want to see how it reads our student system."),
         L(520, "maya", "I'll bring Priya, our solutions engineer, to the next call."),
         L(610, "c-sam", "And I'll send our data privacy form by Wednesday."),
     ]},
]

# What the model returned for each call when asked about the deal. Three outputs are wrong on purpose:
# a budget nobody said, a person nobody named and a stance backed by someone else's words (see evals.py).
READ = {
    "C-094": {
        "promises": [
            {"text": "Set up a training session on reporting", "by": "maya", "due_phrase": "by November 13th", "about": ["training session"], "evidence": "I'll set up a training session for your team by November 13th."},
            {"text": "Decide on the renewal", "by": "c-marco", "due_phrase": "by the end of November", "about": ["decide"], "evidence": "I'll decide on the renewal by the end of November."}],
        "facts": [{"key": "price", "value": 30000, "evidence": "The renewal stays at $30,000 for the year."},
                  {"key": "sign_by", "phrase": "by the end of November", "evidence": "I'll decide on the renewal by the end of November."}],
        "people": [{"name": "Marco Ruiz", "role": "signer", "evidence": "I'll decide on the renewal by the end of November."}]},
    "C-095": {
        "promises": [{"text": "Have the order form ready", "by": "maya", "due_phrase": "by the 20th", "about": ["order form"], "evidence": "I'll have the order form ready by the 20th."}],
        "facts": [{"key": "price", "value": 21600, "evidence": "For six practices it's $21,600 a year."},
                  {"key": "sites", "value": 6, "evidence": "All six practices at once."}],
        "people": [{"name": "Ivy Tran", "role": "signer", "evidence": "I can sign for the group myself.", "stance": "for", "stance_evidence": "That's inside what I planned."}]},
    "C-091": {
        "promises": [
            {"text": "Send two freight customer stories", "by": "maya", "due_phrase": "by Friday", "about": ["customer stories"], "evidence": "I'll send two freight customer stories by Friday."},
            {"text": "Bring Raj to the next call", "by": "c-dana", "brings": "Raj", "about": ["Raj"], "evidence": "I'll bring Raj from our AR team to the next call."}],
        "facts": [{"key": "dso", "value": 52, "evidence": "Our DSO was 52 days last quarter"},
                  {"key": "budget", "value": 40000, "evidence": "I've pencilled in about $40,000 for next year."}],
        "people": [{"name": "Dana Whitfield", "role": "sponsor", "evidence": "I've pencilled in about $40,000 for next year."}]},
    "C-092": {
        "promises": [
            {"text": "Take the proposal to the board", "by": "c-elena", "due_phrase": "by the 20th", "about": ["board"], "evidence": "I'll take the proposal to our board by the 20th."},
            {"text": "Send the security questionnaire answers", "by": "maya", "due_phrase": "by Monday", "about": ["security questionnaire"], "evidence": "I'll send the security questionnaire answers by Monday."}],
        "facts": [{"key": "price", "value": 36000, "evidence": "The pilot and the rollout come to $36,000 a year."},
                  {"key": "sites", "value": 3, "evidence": "this covers the three pilot clinics first"},
                  {"key": "sign_by", "phrase": "by December 31st", "evidence": "let's aim to sign by December 31st."}],
        "people": [{"name": "Elena Brooks", "role": "signer", "evidence": "let's aim to sign by December 31st."},
                   {"name": "Compliance team", "role": "evaluator", "evidence": "Our compliance team will want the security questionnaire filled in."}]},
    "C-093": {
        "promises": [
            {"text": "Bring Priya to the next call", "by": "maya", "brings": "Priya", "about": ["Priya"], "evidence": "I'll bring Priya, our solutions engineer, to the next call."},
            {"text": "Send the data privacy form", "by": "c-sam", "due_phrase": "by Wednesday", "about": ["privacy form"], "evidence": "And I'll send our data privacy form by Wednesday."}],
        "facts": [{"key": "price", "value": 18000, "evidence": "For all eleven schools the price is $18,000 a year."},
                  {"key": "sites", "value": 11, "evidence": "For all eleven schools the price is $18,000 a year."}],
        "people": [{"name": "Sam Okafor", "role": "evaluator", "evidence": "I'd want to see how it reads our student system."}]},
    "C-101": {
        "promises": [
            {"text": "Send the recap and a two-week evaluation plan", "by": "maya", "due_phrase": "by Wednesday", "about": ["evaluation plan"], "evidence": "I'll send a short recap and a two-week evaluation plan by Wednesday."},
            {"text": "Send the invite for the technical session", "by": "maya", "due_phrase": "today", "about": ["invite"], "evidence": "Tuesday afternoon it is. I'll send the invite today."}],
        "facts": [{"key": "dso", "value": 58, "evidence": "We're at 58 days. The board wants us under 45"},
                  {"key": "budget", "value": 30000, "evidence": "We've put roughly $30,000 in the 2027 plan for collections tooling."}],
        "people": [{"name": "Dana Whitfield", "role": "sponsor", "evidence": "I'd sponsor it, but our CFO, Greg Moss, signs anything over twenty thousand.", "stance": "for", "stance_evidence": "I'd sponsor it, but our CFO, Greg Moss, signs"},
                   {"name": "Greg Moss", "role": "signer", "evidence": "our CFO, Greg Moss, signs anything over twenty thousand.", "stance": "against", "stance_evidence": "It felt heavy for a team our size."},
                   {"name": "Raj Patel", "role": "user", "evidence": "My team spends most of Monday building the aging report by hand."},
                   {"name": "IT", "role": "evaluator", "evidence": "And IT will ask about the NetSuite connector and single sign-on."}]},
    "C-102": {
        "promises": [
            {"text": "Update the order form for 14 clinics", "by": "maya", "about": ["order form"], "evidence": "I'll update the order form for 14 clinics."},
            {"text": "Send the security questionnaire answers", "by": "maya", "due_phrase": "by Friday", "about": ["security questionnaire"], "asked": "Please also send the security questionnaire answers.", "evidence": "I'll send those by Friday."},
            {"text": "Book the contract review with Alder legal", "by": "maya", "due_phrase": "the week of the 8th", "about": ["contract review"], "evidence": "Then the next step is a contract review with your legal team. I'll book it for the week of the 8th."}],
        "facts": [{"key": "price", "value": 48000, "evidence": "At 14 clinics the annual price is $48,000, including onboarding."},
                  {"key": "sites", "value": 14, "evidence": "They want all 14 clinics live, not just the pilot sites."},
                  {"key": "sign_by", "phrase": "before the end of January", "evidence": "That works if we can sign before the end of January."}],
        "people": [{"name": "Elena Brooks", "role": "signer", "evidence": "If that comes through, I can take it to signature.", "stance": "for", "stance_evidence": "That works if we can sign before the end of January."},
                   {"name": "Legal team", "role": "legal", "evidence": "the next step is a contract review with your legal team."}]},
    "C-103": {
        "promises": [
            {"text": "Send a sample export with fake student data", "by": "c-sam", "due_phrase": "by Monday", "about": ["sample export"], "evidence": "I'll send you a sample export with fake student data by Monday."},
            {"text": "Set up the sandbox and share a login", "by": "priya", "due_phrase": "by end of next week", "about": ["sandbox"], "evidence": "I'll set up a sandbox with that file and share a login by end of next week."}],
        "facts": [{"key": "budget", "value": 25000, "evidence": "And the price we discussed covers all eleven schools."},
                  {"key": "sites", "value": 11, "evidence": "And the price we discussed covers all eleven schools."}],
        "people": [{"name": "Dr. Hale", "role": "signer", "evidence": "I'll need to get our superintendent, Dr. Hale, to approve any new vendor."},
                   {"name": "Lena Varga", "role": "user", "evidence": "Our biggest issue is lunch balances.", "stance": "for", "stance_evidence": "Yes, very much. If you need me"},
                   {"name": "Paul Reed", "role": "legal", "evidence": "Exports go out nightly as CSV over SFTP."}]},
    "C-104": {
        "promises": [
            {"text": "Send a revised quote", "by": "maya", "due_phrase": "tomorrow", "about": ["revised quote"], "evidence": "I'll send a revised quote tomorrow."},
            {"text": "Decide on the renewal", "by": "c-marco", "due_phrase": "by the 10th of December", "about": ["decide"], "evidence": "Send it over. I'll decide by the 10th of December."}],
        "facts": [{"key": "price", "value": 27000, "evidence": "If we drop the reporting module, the renewal comes to $27,000."},
                  {"key": "sign_by", "phrase": "by the 10th of December", "evidence": "Send it over. I'll decide by the 10th of December."}],
        "people": [{"name": "Marco Ruiz", "role": "signer", "evidence": "I'll decide by the 10th of December.", "stance": "unsure", "stance_evidence": "Corvid Pay offered us a year at a lower price"}]},
    "C-105": {
        "promises": [
            {"text": "Send the order form", "by": "maya", "due_phrase": "this afternoon", "about": ["order form"], "asked": "Send it today and I'll have it signed", "evidence": "I'll send it this afternoon."},
            {"text": "Have the order form signed", "by": "c-ivy", "due_phrase": "before the 19th of December", "about": ["signed"], "evidence": "Send it today and I'll have it signed before the 19th of December."}],
        "facts": [{"key": "price", "value": 21600, "evidence": "The order form shows $21,600 a year, billed annually."},
                  {"key": "sites", "value": 6, "evidence": "We're ready to move forward for all six practices."},
                  {"key": "sign_by", "phrase": "before the 19th of December", "evidence": "I'll have it signed before the 19th of December."}],
        "people": [{"name": "Ivy Tran", "role": "signer", "evidence": "I'll have it signed before the 19th of December.", "stance": "for", "stance_evidence": "We're ready to move forward for all six practices."}]},
}

# Each rep's own forecast call, and a promise someone marked by hand.
REP_CALLS = {"D-201": "pipeline", "D-202": "commit", "D-203": "pipeline", "D-204": "commit", "D-205": "commit", "D-206": "pipeline"}
MARKS = {"C-105-p1": {"state": "kept", "by": "maya", "at": "2026-11-20T15:40"}}
QUARTER = {"id": "2026-Q4", "name": "Q4 2026", "end": "2026-12-31", "target": 130000, "won": 45000}
