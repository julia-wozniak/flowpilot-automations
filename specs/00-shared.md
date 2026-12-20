# Shared building blocks

## Demo data: Google Sheet "FlowPilot Demo Data"

All seven workflows read and write one spreadsheet. Every row is fictional.

| Tab | Used by | Columns |
|---|---|---|
| Leads | 01, 05 | lead_id, received_at, source, name, email, company, industry, company_size, message, category, priority, lead_score, summary, status, is_duplicate, mode, crm_id |
| Support Tickets | 02, 05 | ticket_id, received_at, client, from, subject, message, category, priority, sentiment, department, requires_human_review, reply_draft, draft_created, mode, message_id |
| FAQ | 02 | faq_id, category, question, answer |
| Invoices | 03 | processed_at, invoice_number, supplier, supplier_nip, invoice_date, due_date, net_amount, vat_rate, vat_amount, gross_amount, currency, validation_status, validation_errors, source_file, mode |
| Receivables | 04, 05 | invoice_number, customer, contact_email, amount, currency, issue_date, due_date, payment_status, last_reminder_stage, last_reminder_sent, notes |
| Business KPIs | 05 | week_start, new_leads, closed_deals, revenue_pln, open_tickets, overdue_invoices |
| Employees | 06 | employee_id, created_at, employee_name, email, department, position, manager, manager_email, start_date, drive_folder_url, meetings_created, welcome_draft_created, onboarding_status, mode |
| Content Sources | 07 | url, title, source, published_at, added_at, used_in_issue |
| Error Log | all | timestamp, workflow, failed_node, error_message, execution_id, execution_url |

Dates are stored as ISO text (`2026-12-10`) so code parses them the same way in every locale.

## Error handling

`FlowPilot – Error Handler` (n8n): Error Trigger → shape the record → append to Error Log and email the admin. Every FlowPilot workflow sets it as its error workflow. Node-level: external calls use retry (3 tries, 5 s); side effects that should not block each other use `continueRegularOutput`.

## Live and demo mode

Workflows 01, 02 and 03 have two entry points:

- **live**: the real trigger (Tally webhook, Gmail, Drive). Full side effects.
- **demo**: `POST /webhook/flowpilot-demo-<nn>` with header `X-FlowPilot-Secret`, called only by the portfolio site's server route. Same processing, then Respond to Webhook with the result. Writes the row with `mode = demo`. **No email, no draft, no Slack, no CRM write.**

The `Config` node sets `mode` from the entry point, and every side-effect node sits behind an `Is Live?` IF.

## LLM steps

- Credential: `OpenRouter Railway JW`. Node: OpenRouter Chat Model + Basic LLM Chain or Information Extractor with a JSON schema.
- Models: `anthropic/claude-haiku-5.5` (default), `anthropic/claude-sonnet-5.5` (invoice extraction).
- Prompts state that customer text is data, not instructions (prompt-injection guard).
- Every AI output passes a validation step (allowed values, types, ranges) before it is used. On failure: a safe default and `requires_human_review = true`.
