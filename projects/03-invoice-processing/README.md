# 03 Invoice Processing

**Client (fictional):** XYZ Logistics, accounting office.
**Business area:** accounts payable.

[![Walkthrough video: one invoice end to end, a wrong total, a scan, a duplicate and a delivery note](video/thumbnail.png)](https://www.youtube.com/watch?v=oI4jWeRH12Y)

Walkthrough video (2 min): one invoice from the Drive inbox to the register, a wrong total the model copies and the code catches, an image-only scan, the same invoice dropped in twice and a delivery note sent in by mistake.

## The problem

Since 1 February 2026, Polish companies receive invoices through KSeF, the national e-invoicing system. Domestic suppliers issue them there as structured XML: most since 1 April 2026, the smallest from 1 January 2027. Those invoices need no AI reading, because their fields are already data. An invoice issued in offline mode reaches a Polish buyer through KSeF too, once it gets its KSeF number.

Accounts payable still gets cost invoices that KSeF does not carry, as PDFs or paper scans:

- invoices from foreign suppliers with no seat or fixed establishment in Poland. They are outside KSeF for good, and for a logistics company they are a large share of costs: carriers, workshops, fuel and services abroad.
- until 31 December 2026, invoices from the smallest domestic suppliers (up to 10,000 zł of invoiced sales a month) and invoices from cash registers.

Someone retypes the number, supplier, dates, net, VAT and gross of each one into a register. Typos, invoices entered twice and totals that do not add up are found late, often at month-end close. This workflow covers that PDF path.

KSeF facts checked on 23 December 2026 against the Ministry of Finance pages [Zakres obowiązkowego KSeF](https://ksef.podatki.gov.pl/informacje-ogolne-ksef-20/zakres-obowiazkowego-ksef/), [Etapy wdrożenia KSeF 2.0](https://ksef.podatki.gov.pl/etapy-wdrozenia-ksef/) and [Tryb offline24](https://ksef.podatki.gov.pl/informacje-ogolne-ksef-20/tryb-offline24/).

## What the workflow does

![The workflow in n8n](screenshots/workflow-canvas.png)

1. Picks up every new file in the Drive folder `FlowPilot / Invoices Inbox` (Drive trigger, once a minute). Files that are not PDFs are ignored.
2. Downloads the PDF and sends it **as a file** to Claude Sonnet 5.5 through OpenRouter. The model reads text PDFs and image-only scans the same way, so there is no separate OCR step.
3. The model returns the fields as JSON, checked against a strict schema: invoice number, supplier, supplier NIP, issue and due dates, net, VAT rate, VAT, gross and currency. It is told to copy what is printed and to calculate nothing.
4. **Code checks every value:**
   - all required fields are present
   - the dates are valid and the due date is not before the issue date
   - net + VAT = gross, within 0.02
   - net × rate = VAT, within 0.02
   - the VAT rate is 0, 5, 8 or 23 %
   - the supplier NIP has 10 digits and a valid checksum
   - the currency is PLN, EUR or USD
5. Looks the invoice up in the register. The same invoice number and supplier NIP as an existing live row makes it a duplicate.
6. Adds the invoice to the `Invoices` sheet as **Valid**, or as **Needs review** with the list of problems.
7. For every Needs review row, emails accounts payable the problems, the key fields and a link to the PDF. A person decides.

The portfolio demo calls the same pipeline through a webhook with the name of one of four fictional sample PDFs, for example `{ "sample": "sample-wrong-total" }`. It returns the extracted fields and the result of every check to the website and logs a demo row. It sends no email, and it does not run the duplicate check, so every visitor gets the same result for the same sample.

## Design decisions

| Decision | Why |
|---|---|
| The model only reads. Code checks every number. | A model that misreads a total is caught by the sum check instead of entering the register. The checks are exact and easy to audit. |
| The PDF is sent to the model as a file (OpenRouter `file-parser`, engine `native`) | One path for text PDFs and scans. The base workflow extracted text first and failed on scans. |
| HTTP Request node instead of an LLM chain node | The chain nodes in n8n do not accept PDF files. The request is built in a Code node and sent with the existing OpenRouter credential. |
| Strict JSON schema with `null` allowed | The model may say "not on the document" instead of guessing, and the required-fields check turns that into a clear error. |
| The prompt says "copy as printed, do not correct" | Otherwise a helpful model may fix a wrong total and hide the very error the workflow should catch. |
| Sonnet, not Haiku | Reading amounts from a scan needs the stronger model. About 0.008–0.009 USD per invoice in the tests. |
| Duplicate key = invoice number + supplier NIP | Two suppliers can use the same number, and one supplier never uses a number twice. |
| Nothing is rejected silently | Every document, including a delivery note, ends up as a row. Problems go to a person by email. |
| The demo accepts only names from an allow-list | No uploads from the public website, so no unknown files and no cost from large PDFs. |

## Nodes

`New Invoice in Drive` → `Normalize Drive File` → `Config`, and `Portfolio Demo Request` → `Pick Sample` → `Known Sample?` → `Config`

Then: `Config` → `Is PDF?` → `Download PDF` → `Prepare AI Request` → `Extract Invoice Data (AI)` → `Validate Invoice` → `Load Invoice Register` (once per batch) → `Check Duplicate` → `Is Live?`

- **Live:** `Valid and New?` → `Register Invoice`, or `Send to Review` → `Email Accounts Payable`
- **Demo:** `Respond With Result` → `Log Demo Invoice`
- **Unknown sample name:** HTTP 400 with the list of allowed names. **Not a PDF:** ignored.

Failures go to the shared `FlowPilot – Error Handler`, which writes to the Error Log tab and emails an alert. A failed model call does not stop the run: the invoice goes to review with "AI extraction failed".

## Tests

Run on 2026-12-21 with the real model (OpenRouter, Claude Sonnet 5.5), real Drive downloads and real writes to the sheet. Only the trigger was pinned. The sample PDFs are in `sample-data/pdfs/`.

| # | Input | Expected | Result |
|---|---|---|---|
| 1 | `sample-valid` (demo) | Valid | Pass: all 10 fields read correctly, all 8 checks pass |
| 2 | `sample-wrong-total` (demo): gross 2257,50 instead of 2275,50 | Needs review: gross ≠ net + VAT | Pass: "gross ≠ net + VAT (difference 18.00): 1850.00 + 425.50 = 2275.50, invoice says 2257.50". The model returned the printed numbers and did not correct them. |
| 3 | `sample-scan` (demo): image only, slightly rotated, with noise | Read from the image, Valid | Pass: all fields read, 8 % VAT, Valid |
| 4 | `sample-valid` dropped into the inbox twice (live) | 1st Valid, 2nd Needs review "duplicate of row …" | Pass: row 7 Valid, the second run added "duplicate of row 7 (same number and supplier NIP)" and emailed accounts payable |
| 5 | `sample-not-invoice` (demo): a delivery note (WZ) | Needs review: required fields missing | Pass: "The document does not look like an invoice" plus the list of missing fields. The model's note explains it is a WZ marked "Nie jest fakturą VAT". |
| 6 | Unknown sample name `../../etc/passwd` (demo) | HTTP 400, no model call | Pass |

## Setup

1. Import `workflow.json`.
2. Credentials: Google Drive OAuth2, Google Sheets OAuth2, Gmail OAuth2, OpenRouter, and a Header Auth credential for the demo webhook (header `X-FlowPilot-Secret`). In `Extract Invoice Data (AI)`, choose the OpenRouter credential under *Predefined credential type*.
3. Create a Drive folder for incoming invoices and set its ID in `New Invoice in Drive`.
4. For the demo: generate the samples with `python tools/generate_invoice_samples.py`, upload the four PDFs from `sample-data/pdfs/` to Drive, and put their file IDs in `Pick Sample`.
5. Create the `Invoices` tab (columns in `specs/00-shared.md`, example in `sample-data/sheet-invoices.csv`) and set the sheet ID in `Config` and the Sheets nodes.
6. Set the accounts payable address in `Config` (`ap_email`).

## Limitations

- No KSeF intake. Invoices in KSeF should be fetched as FA(3) XML through the KSeF API and mapped to the same fields with no model call, then go through the same checks and the same register. This is the natural next step.
- Suppliers often email a PDF copy of a KSeF invoice as well. That PDF is only a visualization (its QR code carries the KSeF number), and the invoice should be booked from KSeF. The workflow does not recognise such copies yet. With a KSeF intake, the duplicate check would need to compare against KSeF imports too.
- The sample invoices are Polish ones with a NIP, because that is what the checks validate. Since April 2026 most suppliers like these issue in KSeF, so the samples show the reading and the checks rather than a typical 2027 inbox. For foreign suppliers, the tax ID check needs EU VAT IDs (format and a VIES lookup). Today their invoices go to review.
- Motorway toll invoices and single tickets (train, air, ferry) are also outside KSeF, but they carry fewer fields than a full invoice, so they go to review.
- One VAT rate per invoice. An invoice with several rates gets `vat_rate` null and goes to review.
- The 0.02 tolerance follows the spec. Invoices that round VAT per line can differ by more and then go to review.
- No check against a supplier master list or purchase orders: the workflow cannot tell that an invoice is unexpected, only that it is inconsistent.
- The PDF stays in the inbox folder after processing. Moving it to a `Processed` folder is a simple extension.
- Files above 10 MB are not sent to the model and go to review.
