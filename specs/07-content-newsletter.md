# 07 Content & Newsletter: spec

**Base.** The pattern of "AI Intelligence Brief – Daily" (sources → AI selection → email), turned into a client deliverable: a weekly newsletter draft for Bloom Studio's marketing team.

**Problem.** A small marketing team wants a weekly newsletter on their industry but spends hours collecting links and writing summaries.

**Trigger.** Schedule, Thursday 09:00 Europe/Warsaw. Manual trigger for testing.

## Nodes

| # | Node | Type | Why |
|---|---|---|---|
| 1 | Every Thursday 09:00 | Schedule | |
| 2 | Feed List | Code | 4 to 6 public RSS feeds (marketing and automation blogs) |
| 3 | Read Feeds | RSS Read, one per feed, `onError: continue` | One broken feed must not stop the issue |
| 4 | Keep Last 7 Days | Filter | |
| 5 | Remove Already Used | Google Sheets lookup (Content Sources) + Code | No article appears in two issues |
| 6 | Pick and Summarise (AI) | Basic LLM Chain + Haiku 5.5, JSON: title, intro, items[{url, headline, summary, why_it_matters}], takeaway | The model may only use URLs from the input list; checked in the next node |
| 7 | Check Links | Code | Drop any item whose URL was not in the input |
| 8 | Build Newsletter HTML | Code (template) | |
| 9 | Create Gmail Draft | Gmail draft to the marketing address | Marketing approves and sends |
| 10 | Archive Used Articles | Sheets append (Content Sources) | |

## Tests

| # | Case | Expected |
|---|---|---|
| 1 | Normal week | 3 to 5 items, valid links, draft created, rows archived |
| 2 | One feed URL broken | Issue still built from the others |
| 3 | Second run the same week | Already used articles excluded |
| 4 | AI invents a URL | Item dropped by Check Links |
