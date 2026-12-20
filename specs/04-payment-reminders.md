# 04 Payment Reminders: spec

**Base.** The stage logic of "PakTech – Compliance Alerts" (one message per stage, never twice).

**Problem.** Finance checks a list of issued invoices by hand, works out which are overdue, and writes reminders. Reminders are forgotten, sent twice, or sent after the customer has paid.

**Trigger.** Schedule, weekdays 08:00 Europe/Warsaw. Manual trigger for testing.

## Nodes

| # | Node | Type | Why |
|---|---|---|---|
| 1 | Every Weekday 08:00 | Schedule | |
| 2 | Load Receivables | Google Sheets | |
| 3 | Work Out Reminder Stage | Code | days_overdue from due_date; stage: not due / Friendly reminder (1 to 7) / Payment reminder (8 to 14) / Final notice (15+). Skip if Paid, if the stage was already sent, or if a reminder went out today. Flag missing or invalid email. |
| 4 | Needs Action? | Filter | |
| 5 | Route by Stage | Switch | friendly / reminder / final / data problem |
| 6 | Write Reminder (AI, optional) | Basic LLM Chain + Haiku 5.5 | Personalised tone per stage. Amounts and dates are inserted by template, not written by the model. |
| 7 | Create Gmail Draft | Gmail | Draft only |
| 8 | Update Row | Google Sheets update (by invoice_number) | last_reminder_stage, last_reminder_sent |
| 9 | Finance Summary | Gmail to finance, executeOnce | Table: what was drafted, what needs a person (final notices, missing email), total overdue per currency |

AI is optional here: the stages, dates and amounts are rules. The model only adjusts tone. This is a deliberate interview point.

## Tests (on the seeded Receivables tab, run date 2026-12-22)

| Invoice | Expected |
|---|---|
| FP/2026/11/031 (due 12-04, 18 days) | Final notice, escalated in summary |
| FP/2026/11/034 (due 12-10, 12 days) | Payment reminder |
| FP/2026/12/002 (due 12-15, 7 days) | Friendly reminder |
| FP/2026/12/005 (due 12-17, 5 days) | Friendly reminder |
| FP/2026/12/007 (Paid) | Skipped |
| FP/2026/12/009 (no email) | Data problem in summary, no draft |
| FP/2026/12/012 (due 12-28) | Not due, skipped |
| FP/2026/11/029 (EUR, payment reminder already sent) | Final notice (new stage) |
| Second run the same day | Nothing new drafted |
