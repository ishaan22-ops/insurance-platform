# policy-service: Test Scenarios

Names: `test_ps_tc_NN_<behaviour>`. Level: U unit, I integration, C contract.

| ID | Scenario | Covers | Level |
|---|---|---|---|
| PS-TC-01 | Premium for a 2-year-old 1197 cc car, ₹7,00,000, 1 claim-free year matches hand calculation | BR-POL-16, AC-POL-01 | U |
| PS-TC-02 | Depreciation table: each vehicle age 0–5+ gives the documented IDV | BR-POL-16 | U |
| PS-TC-03 | OD and TP slabs at every engine_cc boundary (1000/1001, 1500/1501; 75/76, 150/151, 350/351) | BR-POL-16 | U |
| PS-TC-04 | NCB table for 0–5 and 50 claim-free years | BR-POL-16 | U |
| PS-TC-05 | THIRD_PARTY_ONLY: IDV/OD/NCB zero | AC-POL-07 | U, I |
| PS-TC-06 | Term end = start + 1y − 1d; 29 Feb start ends 28 Feb | BR-POL-03 | U |
| PS-TC-07 | Vehicle age 15 accepted, 16 and −1 rejected | BR-POL-14, AC-POL-04 | U, I |
| PS-TC-08 | Start date today and today+30 accepted; yesterday and today+31 rejected | BR-POL-05, AC-POL-05 | U, I |
| PS-TC-09 | Registration normalisation and BH series; invalid formats → 422 | BR-POL-13 | U, I |
| PS-TC-10 | Purchase → 201, policy number format, premium equals quote, event | AC-POL-02 | I, C |
| PS-TC-11 | Same vehicle purchase by another customer → 409 | BR-POL-02, AC-POL-03 | U, I |
| PS-TC-12 | Same vehicle allowed after previous policy cancelled | BR-POL-02 | U |
| PS-TC-13 | Adjuster quote/purchase → 403 | BR-POL-11, AC-POL-06 | I |
| PS-TC-14 | List own policies, status filter uses effective status, newest first | AC-POL-08 | I |
| PS-TC-15 | Policy past end date reads as EXPIRED | BR-POL-04, AC-POL-09 | U, I |
| PS-TC-16 | Other customer's policy: get/cancel/renew → 404 | BR-POL-12, AC-POL-10 | I |
| PS-TC-17 | Adjuster/SYSTEM can read any policy; staff list filters by customer_id | AC-POL-11 | I |
| PS-TC-18 | Cancel ACTIVE → CANCELLED + event; reason required | BR-POL-09, AC-POL-12 | U, I |
| PS-TC-19 | Cancel CANCELLED / EXPIRED → 422 | BR-POL-09, AC-POL-13 | U |
| PS-TC-20 | Renew CANCELLED → `POLICY_CANCELLED_NOT_RENEWABLE` | BR-POL-01, AC-POL-14 | U, I |
| PS-TC-21 | Renew ACTIVE at exactly 30 days before end → continuous term 2 + event | BR-POL-06, AC-POL-15 | U, I |
| PS-TC-22 | Renew ACTIVE at 31 days before end → window closed | BR-POL-06, AC-POL-16 | U |
| PS-TC-23 | Renew EXPIRED at 90 days after end → new term from today; 91 days → closed | BR-POL-07, AC-POL-17/18 | U |
| PS-TC-24 | Renew EXPIRED when vehicle insured elsewhere → 409 | BR-POL-02, AC-POL-19 | U |
| PS-TC-25 | Renewal premium recalculated with older vehicle age | BR-POL-08 | U |
| PS-TC-26 | Admin can cancel any policy; adjuster cannot | BR-POL-09 | I |
| PS-TC-27 | Events contain no PII and money as strings | BR-POL-17 | U |
| PS-TC-28 | Money serialised as 2-dp strings; stored exactly (paise round trip) | api-spec | I |
| PS-TC-29 | Health endpoint | api-spec | I, C |
