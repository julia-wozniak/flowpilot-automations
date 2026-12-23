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
   10. Screenshot and a walkthrough video of about 2 minutes, at most 3, exist.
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
- The Google OAuth credentials in n8n (Gmail, Sheets, Drive) expire ("needs to be reconnected"). Check them before a real run: Credentials > Reconnect. On 03 both Drive credentials had expired; "Google Drive account 2" is the one in use.
- The Workflow SDK parser allows no native methods (`.map()`, `Object.assign`) and no helper functions in builder code. Write column schemas and repeated mappings out in full. Runtime code inside `jsCode` strings is not affected.
- A node group must have one entry and one exit. An IF whose branches leave the group (for example `Known Sample?` → `Config` / 400 response) cannot be grouped with its targets. `create_workflow_from_code` fails on an invalid group, while `update_workflow` `addNodeGroup` only skips it.
- To send a PDF (or any file) to a model, build the OpenRouter request in a Code node (`this.helpers.getBinaryDataBuffer`, then a `type: file` content part with a base64 data URL, plugin `file-parser` engine `native`, and `response_format: json_schema` strict) and send it with an HTTP Request node, `authentication: predefinedCredentialType`, `nodeCredentialType: openRouterApi`. The existing OpenRouter credential works there. LLM chain nodes accept images, not PDFs. Claude Sonnet 5.5 read text PDFs and an image-only scan correctly for about 0.008–0.009 USD each. Auto-assignment skips HTTP Request nodes, so set the credential with `setNodeCredential`.
- A Drive Trigger can be tested like the Gmail Trigger: pin only the trigger with a real file's `id`, `name`, `mimeType`, `webViewLink`, and everything after it runs for real.
- The sanitizer replaces every Google ID, including Drive file and folder IDs (`REPLACE_WITH_YOUR_ID`). The README setup must say where to put them back.
- `tools/extract_prompts.py` also reads prompts built in a Code node (needs `const system = ...;`, `const schema = {...};` and `response_format` in the code). The prompt file is named after the HTTP node that sends the request.
- Sample PDFs for demos come from `tools/generate_invoice_samples.py` (reportlab + Pillow, Arial from Windows fonts for Polish characters). Upload them to Drive with the Drive connector (`create_file` with a `sha256:<hash>:<path>` file reference).
- Demo runs never change anything, so their `next_steps` say "In live mode: ..." instead of claiming a record was updated.
- **Run a summary after the main branch by its canvas position.** With execution order v1, a node with two outgoing branches runs the upper branch (smaller y) fully first. On 04 the summary branch sits below the drafts branch, so `Build Finance Summary` can read `$('Create Gmail Draft').all()`. Guard with `.isExecuted` in case the upper branch got no items.
- **Scheduled workflows get a `run_date` override.** Config uses `{{ $json.run_date || $now.setZone("Europe/Warsaw").toISODate() }}`, and the manual trigger is pinned with `{ "run_date": "2026-12-22" }`. The spec's test dates then work on any day. Reset the sheet from `sample-data/*-seed.csv` (Sheets connector `update_values`) before each full rerun, and restore it at the end.
- **A model asked only for "tone" still adds structure.** On 04 Haiku added a greeting, an "if you already paid" line, and "despite our previous attempts" on a first reminder, all against the prompt. Tell the model the facts it would otherwise invent (here: whether earlier reminders were sent), and remove duplicates in code, because a prompt rule alone did not hold for the "already paid" line.
- Each real test of 04 creates Gmail drafts in Julia's account (to `*.example.com` addresses) and sends a summary to `+flowpilot-finance`. Tell Julia so she can delete them.
- **A Code node can produce a file for Drive directly.** `await this.helpers.prepareBinaryData(Buffer.from(html, 'utf8'), name, 'text/html')` in the `binary.data` of the returned item, then Drive `upload` with `inputDataFieldName: 'data'`. The file keeps its MIME type (`createFromText` would store plain text or convert to a Google Doc).
- **Check AI numbers against the computed table.** On 05 the Code node that calculates the KPIs also returns `allowed_numbers`: every value, change, average and range, plus the date parts. The check pulls every number out of the AI text (including `68 900` and `68,900`) and rejects the text if one is not in the list, within 0.05. Test it by pinning the AI node with a made-up number.
- **Label weekly and live figures separately.** When a prompt holds both an end-of-week figure and a live one for the same thing (overdue invoices 8 vs 6), the model treats them as a contradiction. Name the time point in the label ("end of week", "live").
- In inline HTML, do not put two `style` attributes on one tag. Browsers keep the first one, so the second (the colour) was silently lost. Merge them into one attribute.
- **Google Calendar node: use the calendar's email as its ID, not `primary`.** On 06 `primary` failed with "Calendar parameter's value is invalid". The Calendar OAuth credential also expires like the others; check it before a real run.
- **Slack reads `HH:mm:` as an emoji.** "09:30: welcome" became the `:30:` emoji. Put a dash or other separator after times in Slack text, never a colon.
- **Partial failure pattern.** Steps that touch outside services (Drive, Calendar, Gmail, Slack) use `onError: continueRegularOutput`. A summary Code node checks each step (`id` present, no `error`), lists what is missing, and sets the status `Ready` only when nothing is. A filter then sends HR a "finish by hand" email. On 06 this was tested for real when the Calendar credential had expired.
- Two rejection branches (invalid form, duplicate) can share one email node when each branch puts its own `reject_subject` and `reject_body` on the item.
- A model told "no greeting" may still start with the person's name ("Ewa, we are delighted…") after the template's "Hi Ewa,". Say "do not start with their name" in the prompt and strip it in code too.
- Each real test of 06 creates a Drive folder in Onboarding, 3 calendar events in January 2027, a Gmail draft, a Slack message, an Employees row and HR emails to `+flowpilot-hr`. Tell Julia so she can delete them.
- **`pairedItem` can be an array.** In a Code node after a node that reads one input item into many output items (RSS Read), `item.pairedItem` was `[{ item: 0 }]`, not `{ item: 0 }`. Read both: `const pi = Array.isArray(p) ? p[0] : p`.
- **The Code node sandbox has no `URL` class.** `new URL(...)` threw, and a `try/catch` around it hid the error, so every article was dropped on 07. Normalise links with string work: strip `?…` and `#…`, a trailing `/`, lowercase.
- **Raise `maxTokens` for long structured output.** On 07 Haiku used 2129 of 2500 output tokens (reasoning included) and the JSON was cut off: "Model output doesn't fit required format". 4000 tokens plus `retryOnFail` (2 tries) on the chain fixed it. Keep `onError: continueRegularOutput` and a fallback, so a bad answer never stops the run.
- **Never take a link from model text.** Give the model a numbered list with URLs, match its URLs against the list (normalised), and put the feed's own URL in the output. Test it by pinning the AI node with an invented URL, a duplicate and a `?utm_` variant.
- A model will put "Week 52:" in a title even when the subject adds "#52". Say so in the prompt and strip it in code.
- On Windows, Python's `open(p, 'w')` writes CRLF. Then `.tmp/jscode.js` cannot find `jsCode: \`...\`\n` and fails with "Cannot read properties of null". Write with `newline=''`, or run `sed -i 's/\r$//'` on the SDK file before extracting.
- Each real test of 07 creates a Gmail draft to `+flowpilot-marketing`, Content Sources rows, and a "not enough" email when the window is empty. Tell Julia so she can delete them.
- **Screenshots: use `tools/screenshot_n8n_workflows.py --headless`** (the login is kept in `.tmp/n8n-browser-profile`; without `--headless` a window opens for the first sign-in). A plain "zoom to fit" at 1920x1080 left the n8n sidebar, header and a third of empty background in the image, and a long flow (06) shrank to an unreadable strip. The tool now resizes the window so the workflow fits at about 100% zoom, crops to the nodes **including their labels** (labels overflow the node box, so a crop to `.vue-flow__node` cut them off), and splits flows wider than 4x their height into `workflow-canvas-part1/2.png` at the gap nearest the middle. Look at every image before committing.
- **Walkthrough values from a workflow with many items.** `{{Node::field}}` in a storyboard reads only the first item. For batch workflows (04: 8 invoices per run) use `{{Node[3]::field}}` for item 3 and `{{Node[1:0]::field}}` for item 0 of output 1; a list field is indexed in the path, `{{Calculate KPIs::metrics.3.current}}` (05). Panel row labels are filled too, so one invoice per row works. Values print raw (`3200`, not `3 200.00`): take formatted figures from a text field the workflow built (the letter body, the summary subject), or write them out after checking them against the execution.
- **Voice-over.** Each card or canvas shot in `storyboard.json` can carry a `voice` line (`id`, `text`). Order of work:
  1. Write the lines. One idea per line, and say only what that shot shows.
  2. `python tools/generate_voice_elevenlabs.py --credits`, then `<nn> --dry-run`. Generating costs credits: compare the two numbers first.
  3. `python tools/generate_voice_elevenlabs.py <nn>`, then `python tools/record_walkthrough.py <nn>`.
  4. `python tools/check_walkthrough.py <nn>`, then compare each line with its frame on the contact sheet.
- **A changed line is not regenerated by itself.** The tool skips every line that already has an mp3, so after editing a text run it with `--only <id>`. Otherwise the video keeps the old wording.
- **Voice makes a video longer.** The recorder extends a shot until its line ends. If the video passes 2 minutes, shorten the lines before generating them (01 came out at 2:44, 06 at 3:06).
- **The check does not hear pronunciation.** It finds missing, overlapping and cut-off lines, and the contact sheet shows a line on the wrong shot. A person still listens to names, numbers and Polish words once.
- **Pinned-data tests do not prove a webhook works when published.** In 01 the Tally trigger (respond immediately) and the demo trigger shared a pipeline that holds Respond to Webhook nodes. Every test with pinData passed, but the first real submission to the published workflow failed at once with "Unused Respond to Webhook node found in the workflow": n8n rejects a trigger in "Immediately" mode when any Respond node is reachable downstream. This error stops the run before it starts, so the error handler never sees it. Fix: set the trigger to "Using Respond to Webhook node" and put a Respond node (no data, 200) straight after it. Before calling a webhook workflow done, publish it and send one real request to the production URL.
