"""The same approved changes, written to HubSpot, Pipedrive or Salesforce.

Debrief's fields (stage, amount, close date, next step, competitor, decision maker) are mapped to
each CRM's API names and each pipeline's stage ids in one table per CRM. A field a CRM has no
mapping for is refused before the sync starts, so a sync never half-writes a deal. After the
write, the deal is read back through the same mapping and compared field by field.
"""
from __future__ import annotations

CRMS = {
    "hubspot": {
        "name": "HubSpot",
        "fields": {"stage": "dealstage", "amount": "amount", "close_date": "closedate", "next_step": "hs_next_step",
                   "competitor": "competitor", "decision_maker": "decision_maker"},
        "stages": {"Discovery": "appointmentscheduled", "Evaluation": "qualifiedtobuy", "Proposal": "presentationscheduled",
                   "Negotiation": "contractsent", "Closed Won": "closedwon", "Closed Lost": "closedlost"},
        "custom": ["competitor", "decision_maker"],
    },
    "pipedrive": {
        "name": "Pipedrive",
        "fields": {"stage": "stage_id", "amount": "value", "close_date": "expected_close_date", "next_step": "next_step_text",
                   "competitor": "3f1b2c_competitor", "decision_maker": "9a4e7d_decision_maker"},
        "stages": {"Discovery": 1, "Evaluation": 2, "Proposal": 3, "Negotiation": 4, "Closed Won": "won", "Closed Lost": "lost"},
        "custom": ["next_step", "competitor", "decision_maker"],
    },
    "salesforce": {
        "name": "Salesforce",
        "fields": {"stage": "StageName", "amount": "Amount", "close_date": "CloseDate", "next_step": "NextStep",
                   "competitor": "Competitor__c", "decision_maker": "Decision_Maker__c"},
        "stages": {"Discovery": "Prospecting", "Evaluation": "Needs Analysis", "Proposal": "Proposal/Price Quote",
                   "Negotiation": "Negotiation/Review", "Closed Won": "Closed Won", "Closed Lost": "Closed Lost"},
        "custom": ["competitor", "decision_maker"],
    },
}


def to_crm(crm: str, fields: dict) -> dict:
    m = CRMS[crm]
    missing = [f for f in fields if f not in m["fields"]]
    if missing:
        raise ValueError(f"{m['name']} has no mapping for {', '.join(missing)}")
    out = {}
    for f, v in fields.items():
        if f == "stage":
            v = m["stages"][v]
        if crm == "pipedrive" and f == "stage" and v in ("won", "lost"):
            out["status"] = v
            continue
        out[m["fields"][f]] = v
    return out


def from_crm(crm: str, record: dict) -> dict:
    m = CRMS[crm]
    back = {v: k for k, v in m["fields"].items()}
    stage_back = {str(v): k for k, v in m["stages"].items()}
    out = {}
    for k, v in record.items():
        if k == "status" and crm == "pipedrive" and v in ("won", "lost"):
            out["stage"] = stage_back[v]
        elif k in back:
            out[back[k]] = stage_back[str(v)] if back[k] == "stage" else v
    return out


def requests(crm: str, deal_id: str, fields: dict, note: str, tasks: list, key: str) -> list:
    """The HTTP requests one sync makes, in order, each with the idempotency key it carries."""
    body = to_crm(crm, fields)
    if crm == "hubspot":
        out = [("PATCH", f"https://api.hubapi.com/crm/v3/objects/deals/{deal_id}", {"properties": body}),
               ("GET", f"https://api.hubapi.com/crm/v3/objects/deals/{deal_id}?properties={','.join(body)}", None),
               ("POST", "https://api.hubapi.com/crm/v3/objects/notes", {"properties": {"hs_note_body": note, "hs_timestamp": "{call time}"},
                                                                       "associations": [{"to": {"id": deal_id}, "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 214}]}]})]
        out += [("POST", "https://api.hubapi.com/crm/v3/objects/tasks", {"properties": {"hs_task_subject": t["text"], "hs_timestamp": t["due"],
                                                                                         "hubspot_owner_id": "{" + t["owner"] + "}", "hs_task_status": "NOT_STARTED"}}) for t in tasks]
    elif crm == "pipedrive":
        out = [("PATCH", f"https://api.pipedrive.com/api/v2/deals/{deal_id}", body),
               ("GET", f"https://api.pipedrive.com/api/v2/deals/{deal_id}", None),
               ("POST", "https://api.pipedrive.com/v1/notes", {"content": note, "deal_id": deal_id})]
        out += [("POST", "https://api.pipedrive.com/api/v2/activities", {"subject": t["text"], "type": "task", "due_date": t["due"],
                                                                          "owner_id": "{" + t["owner"] + "}", "deal_id": deal_id}) for t in tasks]
    else:
        out = [("PATCH", f"https://{{instance}}.my.salesforce.com/services/data/v62.0/sobjects/Opportunity/{deal_id}", body),
               ("GET", f"https://{{instance}}.my.salesforce.com/services/data/v62.0/sobjects/Opportunity/{deal_id}?fields={','.join(body)}", None),
               ("POST", "https://{instance}.my.salesforce.com/services/data/v62.0/sobjects/Note", {"ParentId": deal_id, "Title": "Call note", "Body": note})]
        out += [("POST", "https://{instance}.my.salesforce.com/services/data/v62.0/sobjects/Task",
                 {"Subject": t["text"], "ActivityDate": t["due"], "OwnerId": "{" + t["owner"] + "}", "WhatId": deal_id, "Status": "Not Started"}) for t in tasks]
    return [{"method": m, "url": u, "body": b, "key": f"{key}-{i}"} for i, (m, u, b) in enumerate(out)]
