# 04 Payment Reminders

**Client (fictional):** FlowPilot Studio, a B2B service company.
**Business area:** accounts receivable.

[![Walkthrough video: one morning's run node by node, a reminder letter, the finance summary and a second run on the same day](video/thumbnail.png)](https://www.youtube.com/watch?v=HrOiesRnCGo)

Walkthrough video (2 min): one morning's run over eight invoices, how the stage is set, one reminder letter, the finance summary, and the same morning started twice.

## The problem

Finance keeps a list of issued invoices and checks it by hand to see which ones are overdue, then writes the reminders. Reminders get forgotten, the same reminder goes out twice, or one goes out after the customer has already paid. Nobody has a quick view of how much money is overdue.

## What the workflow does

![The workflow in n8n](screenshots/workflow-canvas.png)

1. Runs every weekday at 08:00 Europe/Warsaw. It can also be started by hand, optionally with a `run_date` to replay a given day.
2. Reads the `Receivables` sheet and works out for each invoice how many days it is overdue and which stage it has reached:

   | Days overdue | Stage |
   |---|---|
   | 1 to 7 | Friendly reminder |
   | 8 to 14 | Payment reminder |
   | 15 or more | Final notice |

3. **Skips** an invoice when:
   - it is Paid
   - it is not due yet
   - a reminder already went out today
   - this stage (or a later one) was already sent

   It **flags** a row with a missing or invalid email, amount or currency as a data problem and writes no letter for it.
4. For each invoice that needs a reminder, Claude Haiku 5.5 writes a two- or three-sentence opening paragraph in the tone of the stage. Everything with a number in it is added by a template: invoice number, amount, due date, days overdue, bank account, payment reference and the 7-day escalation line of the final notice.
5. Creates a **Gmail draft** to the customer. Nothing is sent automatically.
6. Once the draft exists, writes the stage and the date back to the sheet (`last_reminder_stage`, `last_reminder_sent`), so the next run does not repeat it.
7. Emails finance one summary with four parts:
   - what was drafted
   - what needs a person: final notices to check and escalate, data problems, failed drafts
   - the total overdue per currency
   - what was skipped and why

## Design decisions

| Decision | Why |
|---|---|
| Stages, dates and amounts are rules in code. AI only sets the tone. | Rules are exact and auditable. A model never writes a number, so a wrong amount in a reminder is impossible. |
| The AI paragraph is checked in code before use | If the model returns nothing, writes a digit, or is too short or too long, a fixed template paragraph for that stage is used and the summary says so. |
| The template adds the greeting, the signature and the "already paid?" line | The tone stays flexible, but the structure of every letter is the same. The code also removes a greeting the model added anyway and keeps only one "already paid" line. |
| Drafts, not sent emails | A person reads every reminder before it goes out. For a final notice this is a must. |
| The row is updated only after the draft is created | If Gmail fails, the reminder is not marked as done and is retried on the next run. |
| "Never twice" uses both the stage and the date | The same stage is never repeated, and no invoice gets two reminders on one day, even if the workflow is run again. |
| One path for all stages instead of a Switch | Each stage differs only in tone, subject and one extra line. One AI node with the stage in the prompt is simpler to maintain than four branches. |
| Final notices are listed under "needs a person" | Escalation to collections is a business decision, not an automatic step. |
| `run_date` in Config | The tests replay a fixed date. In production it is today in Europe/Warsaw. |
| Haiku with low reasoning effort | Three sentences of tone need no larger model. |

## Nodes

`Every Weekday 08:00` / `Run Manually` → `Config` → `Load Receivables` → `Work Out Reminder Stage`, which feeds two branches:

- **Reminders:**
  1. `Needs a Reminder?`
  2. `Write Reminder (AI)` (Haiku 5.5 + `Reminder Paragraph Schema`)
  3. `Assemble Reminder`
  4. `Create Gmail Draft`
  5. `Draft Created?`
  6. `Update Row`
- **Summary:** `Build Finance Summary` → `Email Finance Summary` (once per run)

The summary branch sits below the reminder branch on the canvas. n8n (execution order v1) runs branches top to bottom, so the summary is built after all drafts exist and can report which of them failed.

A failed model call does not stop the run: the template paragraph is used. A failed Gmail draft does not stop the run either: the invoice is listed as "Gmail draft failed" and its row is left unchanged. Any other failure goes to the shared `FlowPilot – Error Handler`.

## Tests

Run on 2026-12-21, using `sample-data/sheet-receivables-seed.csv` as the starting sheet and `run_date` 2026-12-22. The model (OpenRouter, Claude Haiku 5.5), Google Sheets and Gmail were real: only the manual trigger was pinned.

| Invoice | Expected | Result |
|---|---|---|
| FP/2026/11/031 (due 12-04, 18 days) | Final notice, escalated in summary | Pass: Final notice drafted, listed under "needs a person" |
| FP/2026/11/034 (due 12-10, 12 days) | Payment reminder | Pass |
| FP/2026/12/002 (due 12-15, 7 days) | Friendly reminder | Pass |
| FP/2026/12/005 (due 12-17, 5 days) | Friendly reminder | Pass |
| FP/2026/12/007 (Paid) | Skipped | Pass: "Paid" |
| FP/2026/12/009 (no email) | Data problem in summary, no draft | Pass: "Data problem, no draft: Contact email missing" |
| FP/2026/12/012 (due 12-28) | Not due, skipped | Pass: "Not due yet (due in 6 days)" |
| FP/2026/11/029 (EUR, Payment reminder sent 12-08) | Final notice (new stage) | Pass: Final notice, and the letter refers to the earlier reminder |
| Second run the same day | Nothing new drafted | Pass: 0 drafted, every reminder skipped with "A reminder already went out today" |

Summary subject of the first run: "Payment reminders 2026-12-22: 5 drafted, 3 need a person". Total overdue: 17 350.00 PLN and 7 800.00 EUR. The full email is in `sample-data/example-finance-summary.html`, and the five letters are in `sample-data/example-reminders.json`.

The first test run showed three wording problems in the AI paragraphs:

- a second greeting
- a second "already paid" line
- a final notice that spoke of "our previous attempts to reach you" although no reminder had been sent

The prompt now says whether earlier reminders were sent, and the code removes the duplicates. The rerun produced clean letters.

## Setup

1. Import `workflow.json`.
2. Credentials: Google Sheets OAuth2, Gmail OAuth2, OpenRouter.
3. Create the `Receivables` tab with the columns of `sample-data/sheet-receivables-seed.csv` and set the sheet ID in `Load Receivables` and `Update Row`.
4. In `Config`, set:
   - `company_name`
   - `bank_account`
   - `finance_email`
   - `ai_model`, optionally
5. Leave `run_date` empty in production. To replay a day, start the workflow by hand with `{ "run_date": "2026-12-22" }`.

## Limitations

- One reminder per invoice per stage. A customer with several overdue invoices gets several drafts, not one combined statement.
- Letters are in English only. A `language` column and one line in the prompt would add Polish.
- Payments are not matched automatically: `payment_status` must be set to Paid in the sheet, by a person or by a bank or accounting integration.
- Business days are not counted: "days overdue" are calendar days, and holidays are not skipped.
- After the Final notice there is no further stage. The summary keeps listing the total, and escalation is up to finance.
