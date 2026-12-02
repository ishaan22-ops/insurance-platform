# policy-service: Acceptance Criteria

## Quote and purchase (FR-04)

| ID | Given | When | Then |
|---|---|---|---|
| AC-POL-01 | a logged-in customer and a valid vehicle | I request a quote | 200 with a premium breakdown that follows BR-POL-16 exactly |
| AC-POL-02 | the same input | I purchase | 201 ACTIVE policy, `MOT-YYYY-NNNNNN` number, one term of 12 months, premium equal to the quote, `policy.purchased` published |
| AC-POL-03 | a vehicle already covered by a live policy (mine or someone else's) | I purchase | 409 `VEHICLE_ALREADY_INSURED` |
| AC-POL-04 | a vehicle older than 15 years, or made after the start year | I quote or purchase | 422 `VEHICLE_AGE_NOT_INSURABLE` |
| AC-POL-05 | a start date in the past or > 30 days ahead | I quote or purchase | 422 `INVALID_START_DATE` |
| AC-POL-06 | I am an ADJUSTER | I quote or purchase | 403 `FORBIDDEN` |
| AC-POL-07 | THIRD_PARTY_ONLY coverage | I quote | IDV, OD and NCB are 0; only TP + GST charged |

## View (FR-05)

| ID | Given | When | Then |
|---|---|---|---|
| AC-POL-08 | I own several policies, one expired | I list with `status=ACTIVE` | only my live policies, newest first |
| AC-POL-09 | a policy whose end date has passed | I fetch it | status `EXPIRED` |
| AC-POL-10 | another customer's policy id | I fetch, cancel or renew it | 404 `POLICY_NOT_FOUND` |
| AC-POL-11 | I am an ADJUSTER or SYSTEM | I fetch any policy | 200 |

## Cancel and renew (FR-06)

| ID | Given | When | Then |
|---|---|---|---|
| AC-POL-12 | my ACTIVE policy | I cancel with a reason | 200 CANCELLED, `policy.cancelled` published |
| AC-POL-13 | a CANCELLED or EXPIRED policy | I cancel | 422 `POLICY_NOT_CANCELLABLE` |
| AC-POL-14 | a CANCELLED policy | I renew | 422 `POLICY_CANCELLED_NOT_RENEWABLE` |
| AC-POL-15 | an ACTIVE policy ending in ≤ 30 days | I renew | 200, term 2 starts the day after term 1 ends, `policy.renewed` published |
| AC-POL-16 | an ACTIVE policy ending in > 30 days | I renew | 422 `RENEWAL_WINDOW_CLOSED` |
| AC-POL-17 | an EXPIRED policy ≤ 90 days past end | I renew | 200 ACTIVE, new term starts today |
| AC-POL-18 | an EXPIRED policy > 90 days past end | I renew | 422 `RENEWAL_WINDOW_CLOSED` |
| AC-POL-19 | my policy expired and the vehicle was insured elsewhere since | I renew | 409 `VEHICLE_ALREADY_INSURED` |
