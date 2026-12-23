# SOP: Publish a project on the portfolio site

**Objective:** present a finished FlowPilot project on https://julia-wozniak-portfolio.vercel.app so a recruiter understands the business problem in 30 seconds and can see it work.

**Inputs:** a project that passed the Definition of Done, its README, screenshot and video.

**Site repo:** `julia-wozniak-portfolio` (cloned to `Projekty_do_przeniesienia/portfolio-site`). TanStack Start + React + Tailwind, deployed by Vercel from `main`. Read its `CLAUDE.md`, `AGENTS.md` and `docs/BRIEF.md` before any change, and follow them (frontend-design skill, EN and PL in step, design tokens, no invented numbers, no em dashes).

## Case study page (one per project)

1. Name and one-sentence business problem.
2. Who it is for (example client type).
3. Workflow diagram (trigger, data, AI step, action, human check).
4. Screenshot of the real n8n canvas.
5. Tools used.
6. Example input and output.
7. Live demo (projects 01, 02, 03) or video (all projects).
8. Business value, stated as what changes, never as invented percentages.
9. "Demo on fictional data" note.
10. Link to the project folder in `flowpilot-automations`.

**Check the business problem against current Polish rules before writing it.** A Polish reviewer will. 03 first said "supplier invoices arrive as PDFs", which stopped being true for domestic B2B invoices once KSeF receiving started (1 February 2026). The first fix, written from memory, then wrongly said offline24 invoices reach Polish buyers as PDFs: they arrive through KSeF too. Verify on the official source (for KSeF: ksef.podatki.gov.pl), cite it in the README, and keep the README, spec, site text (EN and PL) and video storyboard saying the same thing.

## Live demo architecture

- Browser → site server route `/api/demo/<project>` → n8n Webhook (header `X-FlowPilot-Secret`).
- The n8n webhook URL and secret live only in Vercel environment variables (`FLOWPILOT_N8N_BASE_URL`, `FLOWPILOT_DEMO_SECRET`), never in the browser bundle (no `VITE_` prefix).
- The server route enforces: input length limits, a honeypot field, a per-IP rate limit, a 30 second timeout, and a friendly error message.
- The n8n workflow receives `mode: "demo"`: it returns the result through Respond to Webhook, logs to the Sheet, and sends no email or Slack message to anyone.
- Never send a visitor's own email to n8n. The demo path still runs the duplicate lookup against the real sheet, so a visitor could type someone's address and learn whether they ever wrote. The server route sends a random `visitor-xxxx@demo.example.com` instead, and the page does not ask for an email.
- Pass on only what the page shows (score, priority, category, summary, review flag). Next-step texts and lead IDs from n8n stay on the server; the page writes its own steps in EN and PL.
- The secret in `.env`, in the n8n credential `X-FlowPilot-Secret` and in Vercel must be the same value. n8n answers 403 "Authorization data is wrong!" when they differ; this happened on the first 01 demo (2026-12-22). n8n cannot show a credential's value, so set it from `.env` rather than guess.
- First implementation: `src/routes/api/demo/lead-management.ts` and `src/components/portfolio/LeadDemo.tsx` in the site repo. Copy them for 02 and 03.
- The n8n workflow must be **active** before the production webhook exists: an inactive workflow answers 404 "webhook not registered". 03 was still inactive when its site page was built (2026-12-23). Activating also starts the live trigger (Drive, Gmail), so check what it watches first.
- Test the page against a local mock of the webhook before spending model calls: run the dev server with `FLOWPILOT_N8N_BASE_URL` pointing at a small server that replays `sample-data/example-demo-response.json`. Check real run times in the n8n executions list before changing the 30 s timeout (03: 5 to 6 s, PDF reading included).
- 03 takes no visitor input at all: the page sends one of four sample names from an allow-list, and the PDFs are served from the site's `public/assets/invoice-samples/` so visitors can open what the model reads.

## Publish the walkthrough on YouTube

1. Write the title and description in `.tmp/video/youtube-upload.md`. YouTube allows 100 characters in a title: count them, including "| FlowPilot <nn>".
2. The browser upload tool takes files up to 10 MB. `python tools/check_walkthrough.py <nn> --upload-copy` writes a smaller copy to `.tmp/video/upload/`. Use a copy only at SSIM 0.995 or higher.
3. Julia signs in to YouTube Studio. Upload, set the title, description and thumbnail, choose "not made for kids" and Public.
4. The question about AI use is Julia's declaration. Ask, never answer it for her.
5. Replacing a video gives a new link. Set the old one to Unlisted, not deleted, so links already shared keep working.
6. Put the new link in the main README, the project README and the site (`src/content/en.ts` and `pl.ts`), then search both repos for the old video ID.
7. After the push, check that the live site serves the new ID and no longer the old one.

## Before pushing

`npx tsc --noEmit -p .` and `npm run build` pass. Screenshots at desktop, mobile and reduced motion, in EN and PL. After the push, check the live site and run each live demo once.
