# 05 Business Reporting: spec

**Problem.** Every Monday a manager collects numbers from the CRM, the support log and the finance sheet, pastes them into a report, and writes a few comments. It takes time and the comments depend on who writes them.

**Trigger.** Schedule, Monday 07:30 Europe/Warsaw. Manual trigger for testing.

## Nodes

| # | Node | Type | Why |
|---|---|---|---|
| 1 | Every Monday 07:30 | Schedule | |
| 2a | Load KPI History | Google Sheets (Business KPIs) | Weekly totals |
| 2b | Load Leads | Google Sheets (Leads) | Live count of last week's leads (or HubSpot) |
| 2c | Load Receivables | Google Sheets | Overdue count and amount right now |
| 3 | Combine Sources | Merge / Code | |
| 4 | Calculate KPIs | Code | This week vs last week vs 4-week average; % change; flags where change > 20% or the value is outside the 4-week range. |
| 5 | Write Commentary (AI) | Basic LLM Chain + Haiku 5.5, JSON: summary, highlights[], warnings[], recommendations[] | Receives the computed numbers only. Instruction: do not calculate, quote the figures given. |
| 6 | Check Commentary | Code | Every number in the AI text must appear in the KPI table; otherwise use a plain fallback summary. |
| 7 | Build HTML Report | Code (HTML template) | KPI table with arrows, the comments, a footer with data sources |
| 8 | Email Manager | Gmail | |
| 9 | Archive Report | Google Drive (HTML file) | |

Interview point: arithmetic in code, interpretation by the model, and a check that the model did not invent a number.

## Tests

| # | Case | Expected |
|---|---|---|
| 1 | Seeded data | Leads +18.4%, deals +33.3%, tickets +42.1% flagged, overdue 5→8 flagged |
| 2 | Week with a zero last week | No division by zero; shown as "new" |
| 3 | AI returns a number not in the table | Fallback summary used |
