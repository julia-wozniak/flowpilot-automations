# 07 Content & Newsletter

**Client (fictional):** Bloom Studio, a small branding and digital marketing agency.
**Business area:** marketing, weekly industry newsletter.

[![Walkthrough video: one newsletter issue node by node, an invented article and a feed that fails](video/thumbnail.png)](https://www.youtube.com/watch?v=S0fQ084pPFc)

Walkthrough video (2 min): one issue from six blogs to a Gmail draft, a made-up article dropped by the link check, and a feed that does not answer.

## The problem

The marketing team wants to send a weekly newsletter about their industry: social media, content, SEO and marketing automation. Each issue takes hours. Someone has to go through several blogs, pick the useful articles and write short summaries. Articles get repeated from one week to the next. An AI writing the issue on its own can also get links wrong, or invent them.

## What the workflow does

![The workflow in n8n](screenshots/workflow-canvas.png)

1. Runs every Thursday at 09:00 Europe/Warsaw. It can also be started by hand, optionally with a `run_date` to replay a given week.
2. Reads 6 public RSS feeds:
   - marketing: HubSpot Marketing Blog, Buffer, Social Media Examiner, Ahrefs
   - automation: Zapier, n8n

   A feed that does not answer is skipped and reported, and the issue is built from the others.
3. **Selects candidates with rules, not AI:**
   - published in the last 7 days
   - not used in an earlier issue (checked against the **Content Sources** tab)
   - no duplicates, at most 6 per source, at most 25 in total
4. If there are fewer than 3 candidates, no issue is made. Marketing gets a short email with the count and the feeds that failed.
5. **Claude Haiku 5.5 picks 3 to 5 articles** and writes the issue: a title, an intro, and for each article a headline, a summary and "why it matters", plus one takeaway. It may only use the titles and snippets it was given.
6. **Check Links** compares every URL from the model with the candidate list:
   - an invented URL is dropped
   - a second item for the same article is dropped
   - the link in the newsletter always comes from the feed, never from the model text

   If fewer than 3 valid items are left, or the AI call failed, the newest unused candidates are added with their own title and snippet.
7. An HTML template builds the newsletter. The text from the model is escaped. If something needs a look, a yellow **note for the editor** goes at the top:
   - a feed failed
   - items were dropped
   - the AI summary was not used
8. Saves the newsletter as a **Gmail draft** for the marketing team. They review it and send it from their newsletter tool.
9. After the draft exists, writes one row per article to **Content Sources** (`used_in_issue` = ISO week). These articles are never offered again.

## Design decisions

| Decision | Why |
|---|---|
| Date window, duplicates and "already used" in code | These are exact rules. The model only gets articles that may be used. |
| URLs checked against the feed list, links taken from the feed | A newsletter with a dead or invented link looks bad and cannot be taken back. The check is cheap and exact. |
| Matching ignores the query string, `#` and a trailing slash | `?utm_source=...` or a missing `/` must not make the same article look new. |
| Model sees title and snippet, not the full article | It is enough to choose and summarise. The prompt forbids facts that are not in the snippet. Reading the full articles would cost more and invite longer, riskier summaries. |
| Draft, not sent | Marketing approves every issue. The editor note tells them what to check. |
| Archive only after the draft exists | If the draft fails, the articles stay available for the next run. |
| A broken feed does not stop the issue | `Read Feeds` continues on error. `Select Candidates` lists each feed's status, and the editor note names the failed ones. |
| Fallback items instead of an empty issue | If the AI fails, the team still gets a draft with real links and the feeds' own text, clearly marked. |
| At most 6 articles per source | HubSpot publishes about 10 articles a week and Zapier about 25. Without a cap they would crowd out the smaller blogs. |
| `run_date` in Config | The tests replay a fixed week. In production it is today in Europe/Warsaw. |

## Nodes

`Every Thursday 09:00` / `Run Manually` → `Config` → `Feed List` → `Read Feeds` → `Load Used Articles` → `Select Candidates` → `Enough Articles?`

- **Enough:**
  1. `Pick and Summarise (AI)` (Haiku 5.5 + `Newsletter Schema`)
  2. `Check Links`
  3. `Build Newsletter HTML`
  4. `Create Gmail Draft`
  5. `Prepare Archive Rows`
  6. `Archive Used Articles`
- **Not enough:** `Email Marketing: No Issue`

The spec lists `Keep Last 7 Days` (Filter) and `Remove Already Used` (Sheets lookup and Code) as separate steps. Here `Select Candidates` does both, because the same pass also maps each article to its feed and counts what each feed returned. That count goes into the editor note.

`Read Feeds` is one RSS node that reads each item from `Feed List`. Each article keeps a link (`pairedItem`) to the feed it came from. A failed AI call or a failed feed does not stop the run. Any other failure goes to the shared `FlowPilot – Error Handler`.

## Tests

Run on 2026-12-21 with the live feeds, the real model (OpenRouter, Claude Haiku 5.5), real Sheets and real Gmail. The manual trigger was pinned with `run_date`, plus the nodes listed for cases 2 and 4. The inputs are in `sample-data/test-cases.json`.

| # | Case | Expected | Result |
|---|---|---|---|
| 1 | Normal week | 3 to 5 items, valid links, draft, rows archived | Pass (2995): 25 candidates from 6 feeds, 4 items, draft "Bloom Weekly #52: Getting Found in Search, AI Answers and Social", 4 rows archived |
| 2 | One feed URL broken (7th feed with an invalid host) | Issue still built from the others | Pass (2992): 5 items, the editor note names the broken feed |
| 3 | Second run the same week | Already used articles excluded | Pass (2991): none of the 4 articles of the first issue came back |
| 4 | AI invents a URL (AI output pinned) | Item dropped by Check Links | Pass (2993): the invented URL and a duplicate were dropped and listed in the editor note. A link with `?utm_...` was accepted and stored without it. |
| 5 | Not enough new articles (`run_date` 2026-10-01) | No draft, marketing told | Pass (2996): 0 articles in the window, email "Bloom Weekly 2026-W40: not enough new articles" |

The first runs found four problems, all fixed:
- **Every article was dropped, twice for different reasons:**
  - n8n stores `pairedItem` as a one-element array, so no article was linked to its feed.
  - The Code node sandbox has no `URL` class, so URL matching now uses plain string work.
- **The model output was cut off** at the 2500-token limit, so the AI step returned "Model output doesn't fit required format". The fallback worked (test 3 has that draft). The limit is now 4000, and the AI step gets one retry.
- **The title repeated the week number:** "Bloom Weekly #52: Week 52: …". The prompt now forbids it, and code removes it.
- **Snippets were cut in the middle of a word.** They are now cut at a word boundary.

Examples:
- `sample-data/example-newsletter.html`: the draft of test 1
- `sample-data/example-editor-notes.txt`: the editor notes and the "not enough" email
- `sample-data/sheet-content-sources.csv`: the archive rows

## Setup

1. Import `workflow.json`.
2. Credentials: Google Sheets OAuth2, Gmail OAuth2, OpenRouter.
3. Create a `Content Sources` tab with the header from `sample-data/sheet-content-sources.csv`. Set the sheet ID in `Load Used Articles` and `Archive Used Articles`.
4. In `Config`, set:
   - `marketing_email` (who gets the draft)
   - `company_name` and `newsletter_name`
   - optionally `days_back` (7), `min_items` (3), `max_items` (5) and `ai_model`
5. Edit the feeds in `Feed List`. Any RSS or Atom feed works. Keep 4 to 8, so one issue has a choice of sources.
6. Leave `run_date` empty in production. To replay a week, start by hand with `{ "run_date": "2026-12-21" }`.

## Limitations

- The model sees only the title and snippet, not the full article. Summaries are as good as the snippet. Some feeds, such as Social Media Examiner, put event ads in their snippets, and the model has to skip them.
- Check Links checks the URLs, not the wording. A summary that overstates the article would pass. That is what the editor's review is for.
- The draft goes to a Gmail address. Sending to subscribers happens in the team's newsletter tool (Mailchimp, Brevo and so on), not here.
- Running it twice in one week makes a second issue from the articles that are left. That is intended, so a failed issue can be redone, but the team should send only one.
- Feeds that publish dozens of articles a week only offer their 6 newest.
