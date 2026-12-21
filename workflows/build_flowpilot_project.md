# SOP: Build one FlowPilot project

**Objective:** take one project from idea to a tested n8n workflow that meets the Definition of Done.

**Inputs:** the project row in the root README, the spec in `specs/<nn-name>.md`, the FlowPilot demo Google Sheet, the n8n credentials listed below.

**Outputs:** a saved workflow in the n8n folder "FlowPilot", a sanitized `projects/<nn-name>/workflow.json`, the project README, prompts, sample data, and a test log.

## Conventions

- Workflow name: `FlowPilot 0N – <Project name>`. Tag: `flowpilot`.
- Error workflow setting: `FlowPilot – Error Handler`.
- Timezone: Europe/Warsaw.
- The first node after the trigger is `Config` (Edit Fields): model ID, Sheet ID, tab names, Slack channel, mode (`live` or `demo`). Nothing else in the workflow hard-codes these values.
- LLM calls: OpenRouter credential `OpenRouter Railway JW`, through the Basic LLM Chain with a Structured Output Parser. Models:
  - `anthropic/claude-haiku-5.5` for classification, scoring and drafting.
  - `anthropic/claude-sonnet-5.5` for document extraction only.
- Emails to customers are always created as **Gmail drafts**, never sent.
- Test and demo email addresses: plus-addresses of the demo inbox (`<inbox>+flowpilot-<role>@...`), set in each Config node. Customer addresses in sample data use `example.com`.
- Never edit the original Łapka.pl or Invoice Workflow: duplicate them into a new FlowPilot workflow first.

## Steps

1. **Spec.** Write or update `specs/<nn-name>.md`: problem, trigger, node-by-node table, where AI is used and why, where plain logic is used instead, prompts with JSON schema, test cases (at least 3, one negative, one duplicate where it applies).
2. **Read the n8n references** before writing code: `get_workflow_sdk_reference`, and `get_workflow_best_practices` for each technique involved.
3. **Build** with `create_workflow_from_code` (or `update_workflow`), then `validate_workflow`. Fix every error and warning.
4. **Test** with `prepare_workflow_pin_data` and `test_workflow` for every test case. Check the side effects (Sheet rows, Gmail drafts, Slack messages), not just the node output. Write the results into `projects/<nn-name>/README.md` under "Tests".
5. **Definition of Done** (all 10 must be true):
   1. Runs end to end on the sample data.
   2. All credentials configured.
   3. Input validated before processing.
   4. Invalid input and API errors handled (error branch or error workflow).
   5. No accidental duplicates.
   6. Important steps logged; failures identifiable from the Error Log tab.
   7. At least 3 test cases pass, including one negative.
   8. Export contains no secrets (run the sanitizer, then grep).
   9. README explains the business problem and the solution.
   10. Screenshot and a 1 to 2 minute video exist.
6. **Julia's check.** Julia opens the workflow, runs it once on real credentials and approves.
7. **Export:** `python tools/export_sanitized_workflow.py <workflowId> projects/<nn-name>/workflow.json`, then `python tools/extract_prompts.py projects/<nn-name>` to refresh `prompts/` from the export. Put the test inputs (in the demo webhook format, with expected results), one real demo request/response, and the sheet tabs as CSV in `sample-data/`.
8. **Interview prep:** follow `workflows/interview_prep.md`.
9. **Commit** to `flowpilot-automations` with a message describing what the workflow does.

## Known constraints and lessons

- Error Trigger workflows cannot be executed through MCP. Test them by making a test workflow fail on purpose.
- Python and Node.js were not installed on the build machine on day 1 (Python launcher is the Windows Store stub). Install before running `tools/`. Python is at `%LOCALAPPDATA%\Programs\Python\Python313\python.exe`; shells opened before the install need the full path.
- **Claude Haiku 5.5 thinks by default, and reasoning tokens count toward `maxTokens`.** With `maxTokens: 400` a prompt-injection test ran out of tokens before the JSON, and the Structured Output Parser failed ("Model output doesn't fit required format"). Set `reasoningEffort: 'low'` and `maxTokens: 1000` on the OpenRouter Chat Model for classification steps.
- `test_workflow` pins every node with credentials, including the OpenRouter model. To test the real model, leave both the model node and the chain node out of `pinData`.
- A webhook with header auth and `newCredential(...)` can get an unrelated existing `httpHeaderAuth` credential auto-assigned on creation. Check the response's `autoAssignedCredentials` and fix it before publishing.
- The auto-assigned credential problem happened on both 01 and 02: the demo webhook got the **Firecrawl** credential. A dedicated `FlowPilot Demo – Webhook Secret` credential (Header Auth, name `X-FlowPilot-Secret`, value from `.env`) must exist in n8n and be selected on every demo webhook. MCP cannot create it, because it holds a secret: it is created in the n8n UI.
- When two IF branches end in the same node, n8n runs everything after it once per branch, as separate runs. An `executeOnce` node after that point (for example `Load Gmail Labels`) runs once per run, and a Code node that reads `$('X').all(0)` gets the items of the current run. This works, but expect one extra API call.
- To pass one-time data (FAQ, Gmail labels) to every item, use an `executeOnce` node followed by a Code node in "Run Once for All Items" mode that reads the items from the earlier IF with `$('Is Input Valid?').all(0)` and attaches the data. Downstream nodes should reference that Code node, not nodes before it, because item pairing ends there.
- Pinned nodes do not evaluate their parameters, so a test with pin data does not check the column mapping of Sheets, Gmail or Slack nodes. Check those on Julia's real run.
- The SDK validator flags `labelIds: expr(...)` on Gmail `addLabels` as "expected array, got string". The expression works at runtime (same as in Łapka.pl Inbox Triage), so the warning can be ignored.
- MCP cannot execute a Gmail Trigger. For a real end-to-end run, send a real email, then use `test_workflow` and pin **only the trigger** with that email's id, threadId, from, subject, text and date. Every node left out of `pinData` runs for real: Sheets, Gmail, Slack, the model.
- The Google OAuth credentials in n8n (Gmail, Sheets) expire ("needs to be reconnected"). Check them before a real run: Credentials > Reconnect.
- Demo runs never change anything, so their `next_steps` say "In live mode: ..." instead of claiming a record was updated.
