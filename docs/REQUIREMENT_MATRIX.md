# WorthWise Requirement Matrix

Legend:

- Existing: implemented in the current repository.
- Partial: some backend/frontend/design support exists but is not complete.
- Missing: not implemented.
- Deferred: intentionally later than foundation.

| Area | Status | Notes |
| --- | --- | --- |
| Auth delegated to AuthYantra | Partial | WorthWise verifies JWT/JWKS; production PKCE/BFF flow is missing. |
| Email/password auth | Existing | AuthYantra owns it. |
| Google login | Existing | AuthYantra owns it. |
| Facebook login | Existing | AuthYantra generic social provider. |
| Microsoft login | Existing | AuthYantra Entra ID. |
| GitHub login | Existing | AuthYantra generic social provider. |
| LinkedIn login | Existing | AuthYantra generic social provider. |
| Apple login | Missing | Not present in AuthYantra. |
| Mobile OTP | Missing | AuthYantra enhancement required. |
| MFA | Existing | AuthYantra TOTP exists. |
| Session/logout | Partial | AuthYantra refresh/logout exists; WorthWise BFF not implemented. |
| Device management | Partial | AuthYantra has session models; user-facing device admin needs review. |
| Account/Workspace/Project structure | Partial | Household and project exist; workspace naming needs product alignment. |
| Unlimited projects | Partial | Model supports many projects; quota/billing not implemented. |
| Default project/currency | Partial | User fields exist; UI/API validation can improve. |
| Shared chart of accounts | Existing | Household-level COA exists and is seeded. |
| Custom accounts | Partial | API can create accounts; edit/delete/system-lock workflows missing. |
| Tags/groups/categories | Missing | Not modeled yet. |
| Double-entry accounting | Partial | Balanced posted transactions exist; journals, ledger reports, reconciliation missing. |
| Primary/shadow split | Partial | Model, compute service, redaction tests exist. |
| Project security roles | Partial | Basic roles and project access exist; full permission matrix missing. |
| Multi-currency | Partial | Currency/rate models exist; conversion/reporting integration incomplete. |
| Dashboard | Missing | No real dashboard module yet. |
| Reports | Missing | No report APIs yet. |
| Vault | Missing | Encryption helper exists; vault module missing. |
| Instruments | Missing | Not modeled yet. |
| Budgets | Missing | Not modeled yet. |
| Documents/attachments | Missing | Only transaction attachment URL field exists. |
| Automation/reminders | Missing | Redis dependency exists; no workers/scheduler yet. |
| Global search | Missing | Not modeled yet. |
| Notifications | Missing | Not modeled yet. |
| Audit logs | Missing | AuthYantra has audit; WorthWise data audit missing. |
| Alembic migrations | Partial | Alembic configured; baseline migration added in foundation work. |
| Docker Compose | Partial | Local Postgres/Redis compose exists. |
| NGINX/HTTPS | Missing | Not implemented for WorthWise. |
| GitHub Actions | Missing | Not implemented for WorthWise. |
| Frontend production UX | Partial | Minimal app exists; target SaaS shell missing. |

