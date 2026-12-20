# SOP: Interview preparation for one project

**Objective:** Julia can explain, in English and in her own words, why each project is built the way it is, including questions she has not practised.

**Output:** a "How I designed it" section in the project README, and a scored mock interview saved to `.tmp/interviews/<nn-name>.md` (private, not committed).

## 1. "How I designed it" (written into the project README)

- The business problem and who pays for solving it.
- Why this trigger (webhook, Gmail, schedule) and not another.
- Each place AI is used, why, and what would break without it.
- Each place AI is deliberately **not** used, and why plain logic is better there.
- How duplicates, bad input and API failures are handled.
- Limitations of the demo and what a real client deployment would add (auth, monitoring, volume, GDPR, approvals).
- How it would scale or be adapted to another client.

## 2. Walkthrough (15 minutes)

Claude walks Julia through the workflow node by node in n8n. For each node: what comes in, what goes out, what happens if it fails. Julia then explains it back without notes.

## 3. Mock interview

Claude plays a recruiter at an automation agency and asks 6 to 8 questions in English, one at a time, mixing:

- Concepts: webhook, API, JSON, idempotency, structured output, rate limit.
- Design choices: "Why n8n?", "Why AI here?", "Why a draft and not an automatic send?"
- Failure: "What happens if OpenRouter is down?", "What if the PDF is a scan?"
- Business: "How would you sell this to a 20-person logistics company?", "How would you measure success?"

After each answer, Claude scores 1 to 5 on: technical accuracy, workflow logic, explaining decisions, English, business thinking. Then gives one concrete improvement and a model answer. The session ends with the two weakest areas to review.

Rule: no memorised answers. If an answer sounds memorised, Claude asks a follow-up that requires understanding.
