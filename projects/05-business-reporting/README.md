# 05 Business Reporting

**Client (fictional):** FlowPilot Studio, a small B2B automation agency.
**Business area:** management reporting.

[![Walkthrough video: one weekly report node by node, an invented number and a week with no data](video/thumbnail.png)](https://www.youtube.com/watch?v=PEaNMPfcL7k)

Walkthrough video (2 min): one weekly report node by node, the check of every number in the AI commentary, an invented number caught, and a week with no data.

## The problem

Every Monday a manager collects numbers from the CRM, the support log and the finance sheet and pastes them into a report. Then they write a few comments. This takes time, and the comments depend on who writes them. A comment written by hand, or by an AI, can also quote a number that is not in the data.

## What the workflow does

![The workflow in n8n](screenshots/workflow-canvas.png)

1. Runs every Monday at 07:30 Europe/Warsaw. It can also be started by hand, optionally with a `run_date` to replay a given Monday.
2. Reads three tabs of the demo sheet:
   - **Business KPIs:** weekly totals for leads, deals, revenue, open tickets and overdue invoices.
   - **Receivables:** what is overdue right now.
   - **Leads:** leads still waiting for a first contact.
3. **Calculates everything in code** for the last complete week (Monday to Sunday):
   - this week vs last week, and the % change
   - the average and the range of the 4 weeks before
   - a **flag** when the change is above 20 %, or the value is outside the 4-week range
   - for each KPI, whether the change is good or bad: more tickets or overdue invoices is worse
   - a zero last week is shown as "new" and never divided by
4. Claude Haiku 5.5 writes the commentary from the finished table: a summary, highlights, warnings and recommended next steps. It is told not to calculate anything.
5. **Code checks the commentary.** Every number in the AI text must be one of the numbers in the table. If one is not, or the AI call failed, a plain summary built from the table is used instead, and the report says why.
6. Builds an HTML report: the KPI table with arrows (green = better, red = worse), the flagged rows highlighted, the commentary, the right-now numbers, and a footer with the data sources.
7. Archives the report as an HTML file in **Drive / FlowPilot / Reports**, then emails it to the manager with a link to the archived copy.

If the Business KPIs tab has no complete row for the week, no AI is called. The manager gets a short "KPI data missing" email that says which week to fill in.

## Design decisions

| Decision | Why |
|---|---|
| Arithmetic in code, interpretation by the model | Percentages and averages must be exact and repeatable. The model is good at saying what matters and what to do next, not at arithmetic. |
| Numbers check on the AI text | A report that quotes a wrong number does more harm than one with no comment. The check is cheap and exact: it compares every number in the text with the numbers in the table. |
| Fallback summary instead of a failed run | The manager always gets the figures on Monday. Only the commentary is replaced, and the report says so. |
| "Better when" per KPI | Twelve more tickets is bad news, twelve more deals is good news. Arrows and colours follow this, and so does the model. |
| Two flag rules: change above 20 %, or outside the 4-week range | The first catches sudden jumps. The second also catches slow drifts that move a value out of its normal band. |
| Zero last week = "new" | Avoids division by zero and the meaningless "+∞ %". |
| Weekly totals vs right now are labelled separately | The first version mixed them up: the model asked why there were 8 overdue invoices at the end of the week and 6 today. The labels and the prompt now make the difference clear. |
| Archive first, then email | The email links to the archived copy. If Drive fails, the email still goes out and says that the archive failed. |
| `run_date` in Config | The tests replay a fixed Monday. In production it is today in Europe/Warsaw. |

## Nodes

`Every Monday 07:30` / `Run Manually` → `Config` → `Load KPI History` → `Load Leads` → `Load Receivables` → `Calculate KPIs` → `KPI Data Complete?`

- **Data complete:**
  1. `Write Commentary (AI)` (Haiku 5.5 + `Commentary Schema`)
  2. `Check Commentary`
  3. `Build HTML Report`
- **Data missing:** `Build HTML Report` directly (a "KPI data missing" report)

Then: `Build HTML Report` → `Archive Report` (Drive) → `Email Manager` (Gmail).

The spec has a separate `Combine Sources` step. Here the three Sheets nodes run one after another (`executeOnce`), and `Calculate KPIs` reads each one by name, so no Merge node is needed.

A failed model call or a failed Drive upload does not stop the run. Any other failure goes to the shared `FlowPilot – Error Handler`.

## Tests

Run on 2026-12-21 with the real model (OpenRouter, Claude Haiku 5.5), real Sheets, real Drive and real Gmail. Only the trigger was pinned, plus the nodes listed for cases 2 and 3. The inputs are in `sample-data/test-cases.json`.

| # | Case | Expected | Result |
|---|---|---|---|
| 1 | Seeded data (`run_date` 2026-12-21, week 2026-12-14) | Leads +18.4 %, deals +33.3 %, tickets +42.1 % flagged, overdue 5→8 flagged | Pass: leads 45 (+18.4 %), deals 12 (+33.3 %), revenue 68 900 (+20 %), tickets 27 (+42.1 %), overdue 8 (+60 %), all 5 flagged. Tickets and overdue are red. The AI commentary passed the numbers check. |
| 2 | Zero last week (`Load KPI History` pinned: closed deals 0 → 4, overdue 0 → 0) | No division by zero; shown as "new" | Pass: deals "new" and flagged "new: it was 0 last week", overdue "0 %" and not flagged |
| 3 | AI returns a number not in the table (`Write Commentary (AI)` pinned with "about 25 % above the November average") | Fallback summary used | Pass: `ai_unknown_numbers: [25]`, plain summary used, the report notes that the AI commentary was not used |
| 4 | No KPI row for the week (`run_date` 2026-12-28) | Clear message, no AI call | Pass: "Weekly report 2026-12-21: KPI data missing", the model was not called |

The final report of test 1 is in `sample-data/example-report.html`.

## Setup

1. Import `workflow.json`.
2. Credentials: Google Sheets OAuth2, Google Drive OAuth2, Gmail OAuth2, OpenRouter.
3. Create the `Business KPIs` tab (example in `sample-data/sheet-business-kpis.csv`, `week_start` is the Monday of the week as `YYYY-MM-DD`). Set the sheet ID in the three Sheets nodes. `Receivables` and `Leads` are the tabs of projects 04 and 01.
4. Create a Drive folder for the reports and set its ID in `Archive Report`.
5. In `Config`, set:
   - `manager_email`
   - `company_name`
   - optionally `change_threshold_pct` (default 20) and `ai_model`
6. Leave `run_date` empty in production. To replay a week, start by hand with `{ "run_date": "2026-12-21" }`: the report covers the Monday-to-Sunday week before that date.

## Limitations

- The weekly totals come from the `Business KPIs` tab, which someone or something has to fill in. In a real setup a small step at the end of each week would write that row from the CRM, the support tool and the accounting system.
- The numbers check catches invented numbers, not wrong words. A sentence such as "revenue fell" next to the right figure would pass. The arrows and colours in the table are always correct, because they come from code.
- Numbers written as words ("twelve") are not checked.
- Revenue is in PLN only.
- One report per week. Running it twice for the same week sends the email twice and adds a second file to the archive.
