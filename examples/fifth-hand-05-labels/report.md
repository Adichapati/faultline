# fifth-hand-05-labels: Real incident

**Signal:** alert=label-sync failed job=label-sync fired_at=2026-12-10T04:20:00Z severity=high [E1]

**Root cause (low confidence, 43%):** A change caused this. google.iam.admin.v1.DisableServiceAccountKey on projects/-/serviceAccounts/label-sync@acme-ops.iam.gserviceaccount.com/keys/9f3c by [EMAIL_1 [E3]

| Question | Answer |
|---|---|
| Real or false alarm | Real incident (92%) |
| Failure domain | Authentication, permissions or connectivity |
| Severity | SEV3: Work stopped: a step failed outright. |
| Trouble starts at | label-sync |
| Also affected | nothing found |

## Causal chain

1. 2026-12-09T16:20:00Z google.iam.admin.v1.DisableServiceAccountKey on projects/-/serviceAccounts/label-sync@acme-ops.iam.gserviceaccount.com/keys/9f3c by [EMAIL_1 [E3]
2. 2026-12-10T04:15:00Z label-sync logged: label-sync: google.auth.exceptions.RefreshError: ('invalid_grant: Invalid JWT Signature.', {'error': 'invalid_grant'}) for label-sync@acme-ops.iam.gserviceaccount.com [E2]  
   *It shares acme-ops with the cause.*
3. 2026-12-10T04:20:00Z The alert fired: alert=label-sync failed job=label-sync fired_at=2026-12-10T04:20:00Z severity=high [E1]  
   *This is the signal that started the investigation.*

## Why this verdict

- (+2.5, for a real incident) 1 new kind(s) of failure message appeared, starting with: label-sync logged: label-sync: google.auth.exceptions.RefreshError: ('invalid_grant: Invalid JWT Signature.', {'error': 'invalid_grant'}) for label-sync@acme-ops.iam.gserviceaccount.com [E2]

## What is missing

- No configuration, SQL or lineage that shows what depends on what.

## Causes considered

| | Cause | Share | For | Against |
|---|---|---|---|---|
| H1 | google.iam.admin.v1.DisableServiceAccountKey on projects/-/serviceAccounts/label-sync@acme-ops.iam.gserviceaccount.co... [E3] | 45% | It falls between the last healthy run (2026-12-09 04:15Z) and the first failure (2026-12-10 04:15Z).; It touches label-sync, which feeds or is the place the trouble starts (label-sync).; The change and the failure both mention acme-ops.; What changed and what failed are both about credentials and permissions. | - |
| H2 | google.iam.admin.v1.ListServiceAccountKeys on projects/-/serviceAccounts/label-sync@acme-ops.iam.gserviceaccount.com ... [E5] | 45% | It falls between the last healthy run (2026-12-09 04:15Z) and the first failure (2026-12-10 04:15Z).; It touches label-sync, which feeds or is the place the trouble starts (label-sync).; The change and the failure both mention acme-ops.; What changed and what failed are both about credentials and permissions. | - |
| H3 | google.iam.admin.v1.DisableServiceAccountKey on projects/-/serviceAccounts/old-reports@acme-ops.iam.gserviceaccount.c... [E4] | 10% | It falls between the last healthy run (2026-12-09 04:15Z) and the first failure (2026-12-10 04:15Z).; The change and the failure both mention acme-ops.; What changed and what failed are both about credentials and permissions. | - |
| H4 | label-sync logged: label-sync: google.auth.exceptions.RefreshError: ('invalid_grant: Invalid JWT Signature.', {'error... [E2] | 0% | - | An earlier change explains this: google.iam.admin.v1.DisableServiceAccountKey on projects/-/serviceAccounts/label-sync@acme-ops.iam.gserviceaccount.com/keys/9f3c by [EMAIL_1 |

## Timeline (UTC)

| Time | What happened |
|---|---|
| 2026-12-09T04:15:00Z | Last healthy run before the failure |
| 2026-12-09T16:20:00Z | google.iam.admin.v1.DisableServiceAccountKey on projects/-/serviceAccounts/label-sync@acme-ops.iam.gserviceaccount.com/keys/9f3c by [EMAIL_1 [E3] |
| 2026-12-09T16:21:00Z | google.iam.admin.v1.DisableServiceAccountKey on projects/-/serviceAccounts/old-reports@acme-ops.iam.gserviceaccount.com/keys/11aa by [EMAIL_ [E4] |
| 2026-12-09T17:00:00Z | google.iam.admin.v1.ListServiceAccountKeys on projects/-/serviceAccounts/label-sync@acme-ops.iam.gserviceaccount.com by [EMAIL_2] [E5] |
| 2026-12-10T04:15:00Z | label-sync logged: label-sync: google.auth.exceptions.RefreshError: ('invalid_grant: Invalid JWT Signature.', {'error': 'invalid_grant'}) for label-sync@acme-ops.iam.gserviceaccount.com [E2] |
| 2026-12-10T04:20:00Z | Signal: label-sync failed [E1] |

## Evidence

- **[E1]** `alert.json` #: `{"alert": "label-sync failed", "job": "label-sync", "fired_at": "2026-12-10T04:20:00Z", "severity": "high"}`
- **[E2]** `label-sync.log` L10: `2026-12-10 04:15:00,120 [ERROR] label-sync: google.auth.exceptions.RefreshError: ('invalid_grant: Invalid JWT Signature.', {'error': 'invalid_grant'}) for label-sync@acme-ops.iam.gserviceaccount.com`
- **[E3]** `cloudaudit.json` #/0: `{"timestamp": "2026-12-09T16:20:00Z", "protoPayload": {"@type": "type.googleapis.com/google.cloud.audit.AuditLog", "methodName": "google.iam.admin.v1.DisableServiceAccountKey", "authenticationInfo": {"principalEmail": "[EMAIL_1]"}, "resourceName": "projects...`
- **[E4]** `cloudaudit.json` #/1: `{"timestamp": "2026-12-09T16:21:00Z", "protoPayload": {"@type": "type.googleapis.com/google.cloud.audit.AuditLog", "methodName": "google.iam.admin.v1.DisableServiceAccountKey", "authenticationInfo": {"principalEmail": "[EMAIL_1]"}, "resourceName": "projects...`
- **[E5]** `cloudaudit.json` #/2: `{"timestamp": "2026-12-09T17:00:00Z", "protoPayload": {"@type": "type.googleapis.com/google.cloud.audit.AuditLog", "methodName": "google.iam.admin.v1.ListServiceAccountKeys", "authenticationInfo": {"principalEmail": "[EMAIL_2]"}, "resourceName": "projects/-...`

## Human decision

**Pending.** No action has been taken and none will be. Options: approve, reject, or send back for more evidence.

---
rules only, no language model. 17 tool calls, 0 model calls, 0 tokens in, 0 out, 0.03 s. faultline 0.1.0.
