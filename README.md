# FlowPilot automation series

Seven business process automations built in **n8n**, each solving one problem a small or mid-sized company actually has: leads typed into a CRM by hand, support inboxes read one email at a time, invoices retyped from PDFs, overdue payments chased from a spreadsheet.

All seven run inside one fictional demo environment: **FlowPilot Solutions**, an automation agency, and its four fictional clients (ABC Consulting, XYZ Logistics, Bloom Studio, TechFlow SaaS). Every name, email, invoice and figure in this repository is invented. No real customer or employer data is used anywhere.

Built by [Julia Woźniak](https://julia-wozniak-portfolio.vercel.app). Each project folder has a README with the problem, the design decisions, the tests and a screenshot of the workflow. Each project also has a walkthrough video with voice-over.

## The projects

| # | Project | Business area | What it shows | Walkthrough |
|---|---|---|---|---|
| 01 | [Lead Management](projects/01-lead-management) | Sales | Webhook intake, CRM deduplication, AI lead scoring, routing | [Video](https://www.youtube.com/watch?v=UVhmXSPqZg0) |
| 02 | [AI Customer Support](projects/02-customer-support) | Customer service | Email classification, priority routing, FAQ-grounded reply drafts, human approval | [Video](https://www.youtube.com/watch?v=zw6JzPX_rp4) |
| 03 | [Invoice Processing](projects/03-invoice-processing) | Finance | PDF extraction with an LLM, rule-based validation, duplicate check, exception queue | [Video](https://www.youtube.com/watch?v=oI4jWeRH12Y) |
| 04 | [Payment Reminders](projects/04-payment-reminders) | Finance / AR | Scheduled checks, date logic, escalation stages, no duplicate reminders | [Video](https://www.youtube.com/watch?v=HrOiesRnCGo) |
| 05 | [Business Reporting](projects/05-business-reporting) | Operations | Multi-source merge, KPIs calculated in code, AI commentary, HTML report | [Video](https://www.youtube.com/watch?v=PEaNMPfcL7k) |
| 06 | [Employee Onboarding](projects/06-employee-onboarding) | HR | Multi-step orchestration across Sheets, Drive, Calendar, Gmail and Slack | [Video](https://www.youtube.com/watch?v=kRVmIVX0GG8) |
| 07 | [Content & Newsletter](projects/07-content-newsletter) | Marketing | RSS collection, deduplication, AI curation, HTML newsletter draft | [Video](https://www.youtube.com/watch?v=S0fQ084pPFc) |

## Design principles used in every project

- **AI only where it earns its place.** Classification, extraction and drafting use an LLM. Arithmetic, dates, validation and routing use plain code or IF/Switch nodes, because they must be exact and cheap.
- **Model per task.** Through OpenRouter: Claude Haiku 5.5 for short classification and drafting, Claude Sonnet 5.5 only for invoice extraction, where a wrong amount is expensive. The model is set in one field per workflow, so it can be swapped.
- **Structured output.** Every LLM step returns JSON against a schema, and the next node validates it before using it.
- **A human approves anything that leaves the company.** Customer emails and reminders are created as Gmail drafts, never sent automatically.
- **Failures are visible.** All workflows report to one shared error workflow that logs the failure in a sheet, emails the admin and posts a Slack alert.
- **No duplicates.** Every workflow that writes data checks first whether the record already exists.
- **Safe exports.** The `workflow.json` files are exported with credentials, IDs, webhook URLs and email addresses removed (`tools/export_sanitized_workflow.py`).

## Repository layout

```
projects/<nn-name>/
  README.md          business problem, architecture, design decisions, tests, limitations
  workflow.json      sanitized n8n export, importable into any n8n instance
  prompts/           the LLM prompts and JSON schemas
  sample-data/       fictional test inputs and expected outputs
  screenshots/       the workflow canvas and example results
shared/error-handler/  the shared error workflow
specs/               build specifications written before each workflow
tools/               Python scripts (export sanitizing, demo data generation)
workflows/           the standard operating procedures used to build and publish each project
```

## Importing a workflow

1. In n8n: **Workflows > Import from file**, pick `projects/<nn-name>/workflow.json`.
2. Create the credentials listed in that project's README and select them in the nodes marked with a warning.
3. Create the Google Sheet tabs described in `sample-data/` and paste their IDs into the Sheets nodes.
4. Run the test inputs from `sample-data/` and compare with the expected outputs.
