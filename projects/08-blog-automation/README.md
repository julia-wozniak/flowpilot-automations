# 08 Weekly blog post for an accounting office

**Client (fictional):** Klar Księgowość, a small online accounting office. Demo site: https://karolina-lis.vercel.app
**Business area:** content marketing, tax and accounting updates.

## The problem

Clients of an accounting office want to know what is changing: KSeF, ZUS contributions, tax forms, new deadlines. A blog is a good place for that, but someone has to follow official sites every week, choose one topic that matters to small companies, write it in plain Polish and add it to the website. A wrong amount or date in such a post is worse than no post, so an AI that writes and publishes on its own is not an option.

## What the workflow does

![The workflow in n8n](screenshots/workflow-canvas.png)

1. Runs every Monday at 07:00 Europe/Warsaw, or by hand.
2. **Searches for recent changes** with six Tavily queries limited to the last month. Three of them search only official sites (gov.pl, podatki.gov.pl, biznes.gov.pl, zus.pl, sejm.gov.pl).
3. Drops sources already used in earlier posts (n8n data table) and lists official ones first.
4. **AI picks one topic** with at least two sources, or none. A rule change that already has a post does not qualify.
5. If nothing qualifies, no post is made. The owner gets a short email with the reason.
6. Downloads the full text of the chosen sources. **AI writes the post** from those texts only.
7. **Code checks the facts:** every number and date in the post is compared with the source texts. Anything that is missing there is listed for the reviewer.
8. Builds the post page from the site's own template, a card for the homepage and a sitemap entry.
9. Creates a branch and a **pull request** in the website repository, and saves the topic.
10. **Emails the owner the whole post** with the result of the check and a button. The button opens a short form: accept or reject.
11. **Accepted:** the workflow merges the pull request, Vercel publishes the site and the owner gets an email with the link. **Rejected, or no answer in 6 days:** the pull request is closed and nothing is published.

## Design decisions

| Decision | Why |
|---|---|
| Nothing is published without a person's answer | The owner reads the whole post in the email and decides there, without opening GitHub or n8n. |
| The button opens a form instead of publishing at once | Mail scanners open links on their own. A one-click link could publish a post nobody read. |
| Pull request behind the email | Every change to the site is recorded and can be undone. |
| Six days to answer | An unanswered post is closed before the next Monday run. |
| Numbers and dates checked in code | Amounts and deadlines are the most harmful mistakes in tax content. Comparing them is exact and costs nothing. |
| `10 000`, `10.000` and `10 tys.` treated as the same number, `1 stycznia` and `01.01.2027` as the same date | Otherwise correct facts would be reported because they are written differently. |
| A missing number is reported, not removed | The reviewer sees the sentence and decides. Silent edits could change the meaning. |
| Links come from the search results, never from the model | The model returns only source IDs. An unknown ID is dropped. |
| Reading time counted from the words | It is arithmetic, so the model is not asked for it. |
| "No post this week" is a valid result | A weak topic every Monday would hurt the blog more than a gap. |
| Small model picks the topic, larger one writes | gpt-4.1-mini is enough to choose from a list. gpt-5.1 writes the text. |

## Tests

Run on 2026-12-24.

| # | Case | Expected | Result |
|---|---|---|---|
| 1 | GitHub access: create and delete a branch | Both work | Pass (3524) |
| 2 | Live search and topic choice; the topic came back with one source | No post, email with the reason | Pass (3528). The topic was new for the blog. The rule about two sources was then made clearer in the prompt. |
| 3 | AI, search, pull request, topic table and email pinned; GitHub files real | Branch with the post, homepage card and sitemap entry | Pass (3534): three commits, page and card checked on desktop and phone |
| 4 | Made-up amount in the post (`4 750 zł`) | Reported to the reviewer | Pass (3534): 1 of 5 numbers and dates reported, with the sentence |
| 5 | Made-up source ID (`S99`) | Dropped | Pass (3534) |
| 6 | Full live run | Pull request with a preview, topic saved, email | Pass (3540): [pull request #1](https://github.com/julia-wozniak/karolina-lis/pull/1) in about 75 seconds, Vercel preview built, 743 words from two official sources. The text itself was not ready to publish, see below. |
| 7 | Review email and form; answer "accept"; pull request number that does not exist | Email with the whole post, the run waits, GitHub refuses, email about the failure | Pass (3542) |
| 8 | Form link without its signature; form sent without an answer | Refused | Pass (3542, 3550): status 401, form not accepted |
| 9 | Answer "reject" in the form | The run goes to `Close pull request` | Pass for the route (3550). The test pull request did not exist, so GitHub answered 404. |
| 10 | "Accept" with a simulated merge | Email with the link to the post | Pass (3553) |
| 11 | No answer (simulated) | Goes the same way as a rejection | Pass (3552) |
| 12 | Second full live run, after the prompt changes | A post with correct punctuation, email with the whole post | Pass (3555): [pull request #2](https://github.com/julia-wozniak/karolina-lis/pull/2), all 10 numbers and dates found in the sources, two official sources, commas in place. 1169 words, over the target of 1000. |
| 13 | "Accept" in the form for the post from test 12 | Pull request merged, post on the live site, status `published`, email with the link | Pass (3555): [the post](https://karolina-lis.vercel.app/blog-ostatni-etap-wdrozenia-ksef-2027-obowiazki-platnicze-odrocze.html), its homepage card and its sitemap entry are live |

Not tested yet: closing a real pull request after a rejection, together with the status change in the topic table.

Problems found and fixed:

- **No branch was ever created.** `Create branch` sent its request to the repository's web address instead of the GitHub API. GitHub answered with an HTML page and status 200, so the node looked fine and the next one failed with "Branch not found".
- **The topic repeated an existing post** (KSeF from 1 January 2027), because a new angle counted as a new topic.
- **The post had 1462 words** with a limit of 1000. The prompt is stricter now, and the check reports the length.
- **Only 1 of 30 search results was official.** Three queries now search official sites only (18 of 30 in test 2).
- **The first full post had no commas at all.** The prompt banned dashes "inside sentences" and the model most likely took it too far. The prompt now asks for correct punctuation, and the check reports a text with almost no commas.
- **A false alarm:** the post said `0,55 zł`, the source said "55 groszy". The check now treats them as the same amount.
- **A wrong start date that the check could not catch:** the post used the date the notice was published as the date the change started. The date is in the source, so the check passed it. The prompt now separates the two, and it stays a reason for a human review.

- **A long post address was cut in the middle of a word** (run 3555). The models now get a limit of 45 characters for it. Not tested with a new post yet.

The two changes in the check were tested on the saved data of run 3540. Run 3555 was the first post written with the new prompts.

## Setup

1. Import `workflow.json`.
2. Credentials: Tavily, OpenAI, Gmail OAuth2, and a GitHub fine-grained token for the website repository only (Contents and Pull requests, read and write).
3. Create a data table with the text columns `topic`, `slug`, `title`, `source_urls`, `pr_url`, `status`, add the existing posts, and select it in the four data table nodes.
4. Set the repository in the GitHub nodes and in the four HTTP Request nodes, and the recipient in the four email nodes.
5. `Render post files` holds the page template and looks for the blog list in `index.html`. Adapt both to your site.

## Limitations

- The check covers numbers and dates, not meaning. A correct number in a wrong sentence passes, which is why a person reads every post.
- A rejected topic is remembered too, so it does not come back.
- The branch of a rejected post stays in the repository.
- Anyone who has the link from the email can answer, so the email should not be forwarded.
- The owner can accept or reject, but not edit the text in the form. Edits are made in the pull request before accepting.
- The n8n form has a fixed "Submit" button, so its label is not in Polish.
- Two open pull requests edit the same place in `index.html`. Merge or close one before the next Monday.
- New posts use the site's general image until someone adds a photo.
- If GitHub fails halfway, a branch without a pull request can stay behind.
