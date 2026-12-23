# 03 Invoice Processing: spec

**Base.** The existing "Invoice Workflow" (Drive trigger → PDF text → Information Extractor → Sheet → email). Rebuilt as a new FlowPilot workflow; the original is not changed. What it adds: validation, duplicate check, scanned PDFs, an exception path, and a demo entry point.

**Problem.** Domestic invoices reach Polish companies through KSeF as XML (receiving since 1 February 2026). Invoices outside KSeF still arrive as PDFs or scans: foreign suppliers with no seat or fixed establishment in Poland, and until the end of 2026 the smallest domestic suppliers. Accounts payable retype number, supplier, dates, net, VAT and gross into a register. Typos, missed duplicates, and wrong totals are found late. KSeF intake (FA(3) XML via the KSeF API) is out of scope here; see the README limitations.

**Example client.** XYZ Logistics, accounting office, e-commerce.

**Trigger.** New PDF in the Drive folder `FlowPilot / Invoices Inbox` (live). Demo webhook with one of three sample invoice names (demo).

## Nodes

| # | Node | Type | Why |
|---|---|---|---|
| 1 | New Invoice in Drive / Demo Request | Drive Trigger, Webhook | |
| 2 | Config | Edit Fields | |
| 3 | Download PDF | Google Drive download | Demo: download one of the 3 sample PDFs from the `Samples` folder by name (allow-list) |
| 4 | Extract Invoice Data (AI) | OpenRouter, Sonnet 5.5, PDF sent as a file | Works for text PDFs and scans in one path, so no separate OCR service. Returns JSON. |
| 5 | Validate Invoice | Code | Required fields; dates valid and due ≥ invoice date; `net + vat = gross` within 0.02; `net × rate = vat` within 0.02; VAT rate in {0, 5, 8, 23}; NIP is 10 digits with a valid checksum; currency in {PLN, EUR, USD}. |
| 6 | Check Duplicate | Google Sheets lookup (invoice_number + supplier_nip) | |
| 7 | Valid and New? | IF | |
| 8a | Register Invoice | Google Sheets append, status Valid | |
| 8b | Send to Review | Sheets append, status Needs review, with error list + email to AP | A person decides. |
| 9 | Respond (demo) | Respond to Webhook | Extracted fields, each check pass/fail, final status |

The LLM only reads. Every number it returns is checked by code. A model that misreads a total is caught by the sum check instead of entering the register.

## Sample PDFs (fictional)

1. `sample-valid.pdf`: correct invoice, ABC Transport.
2. `sample-wrong-total.pdf`: gross does not equal net + VAT.
3. `sample-scan.pdf`: image-only scan of a valid invoice.

## Tests

| # | Input | Expected |
|---|---|---|
| 1 | sample-valid | Valid, registered |
| 2 | sample-wrong-total | Needs review: "gross ≠ net + VAT (difference …)" |
| 3 | sample-scan | Extracted from the image, Valid |
| 4 | Same valid invoice twice | Second one: Needs review, "duplicate of row …" |
| 5 | Non-invoice PDF | Needs review: required fields missing |
