# Sample Invoices for Testing

Twelve fictitious UAE tax invoices: four that should be auto-approved and eight that should pause for human review, each built to trigger one guardrail (the last one triggers all of them at once).
Every invoice is marked **"SAMPLE DOCUMENT - FOR SOFTWARE TESTING ONLY"**.

All amounts are computed by [`generate_invoices.py`](generate_invoices.py), and the expected outcome of each file has been checked against `backend/validators.py`.
The printed values and expected results are also in [`invoices/expected.json`](invoices/expected.json).

## Test cases

| File | Scenario | Expected status | Expected routing message |
|---|---|---|---|
| `01_dewa_compliant.md` | Compliant DEWA utility bill | `completed` | Auto-Approved |
| `02_etisalat_compliant.md` | Compliant Etisalat telecom bill | `completed` | Auto-Approved |
| `03_emirates_post_rounding.md` | VAT of 3.305 printed as 3.31 (within the 0.05 AED tolerance) | `completed` | Auto-Approved |
| `04_careem_multi_line.md` | Five line items, all consistent | `completed` | Auto-Approved |
| `05_unregistered_vendor.md` | Vendor not on the ERP allowlist | `paused_for_review` | Unregistered vendor 'Apex Gulf Consulting FZ-LLC' |
| `06_lookalike_vendor.md` | Name contains "dewa" (was auto-approved before the allowlist fix) | `paused_for_review` | Unregistered vendor 'Dewan Utilities Trading LLC' |
| `07_invalid_trn.md` | TRN starts with `200` instead of `100` | `paused_for_review` | Invalid TRN format '200987654321012' |
| `08_math_mismatch.md` | Subtotal is 100 AED more than the line items add up to | `paused_for_review` | Math mismatch (Items sum: 1265.80, Subtotal: 1365.80) |
| `09_vat_overcharged.md` | VAT charged at 10% | `paused_for_review` | VAT mismatch (Expected 5%: 33.75, Got: 67.50) |
| `10_total_mismatch.md` | Grand total doesn't equal subtotal + VAT | `paused_for_review` | Total mismatch (Subtotal + Tax: 1344.00, Got: 1434.00) |
| `11_line_item_mismatch.md` | One line's amount isn't quantity × unit price | `paused_for_review` | Line item mismatch 'Mobile Business Plan 100GB' |
| `12_multiple_violations.md` | Unknown vendor, bad TRN, and wrong subtotal, VAT and total | `paused_for_review` | All five reasons, separated by ` \| ` |

For the paused invoices, try both **Approve & Submit** (the banner should read "Manually Approved by AP Reviewer") and **Reject**.

## Convert to PDF

PDFs are gitignored (`*.pdf`), so the converted files stay local.

**Option A: md-to-pdf (no install needed).** The first run downloads a headless Chromium (~150 MB):

```bash
npx md-to-pdf samples/invoices/*.md
```

The PDFs are written next to the `.md` files.

**Option B: VS Code.** Install the "Markdown PDF" extension (yzane.markdown-pdf), open a file, then run **Markdown PDF: Export (pdf)** from the command palette.

## Reading the results

These invoices test the whole pipeline (Docling → Gemini → validators), not only the validators.
If an invoice doesn't produce the expected result, compare the extracted values shown in the UI with the PDF:

- **A wrong value was extracted:** that's an extraction issue. Gemini may "correct" a number it thinks is wrong. Case 11 is the most likely to show this, because the printed line amount disagrees with quantity × price.
- **The values are right but the routing is wrong:** that's a validator bug.

## Regenerate or add cases

Edit the `CASES` list in `generate_invoices.py`, then run:

```bash
python3 samples/generate_invoices.py
```
