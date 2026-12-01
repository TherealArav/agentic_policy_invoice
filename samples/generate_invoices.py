"""Generate sample invoice markdown files + a JSON of the values printed on each.

Usage: python3 samples/generate_invoices.py [out_dir]   (default: samples/invoices)
Every number printed on an invoice is computed here (or deliberately overridden
to create a specific defect), so the expected validator outcome is exact.
"""
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

D = Decimal
C = D("0.01")


def r(x):  # round to fils
    return D(x).quantize(C, rounding=ROUND_HALF_UP)


VENDORS = {
    "dewa": ("DEWA (Dubai Electricity and Water Authority)", "Al Hudaiba Building, Al Satwa, Dubai, UAE"),
    "etisalat": ("Etisalat", "Intersection of Zayed The First Street & Sheikh Rashid Street, Abu Dhabi, UAE"),
    "post": ("Emirates Post", "Al Karama Central Post Office, Dubai, UAE"),
    "careem": ("Careem Logistics", "Building 9, Dubai Internet City, Dubai, UAE"),
    "apex": ("Apex Gulf Consulting FZ-LLC", "Office 1204, Fortune Tower, JLT, Dubai, UAE"),
    "dewan": ("Dewan Utilities Trading LLC", "Shop 7, Al Qusais Industrial Area 2, Dubai, UAE"),
    "nova": ("Nova Desert Supplies Est.", "Warehouse 3, Mussafah M-12, Abu Dhabi, UAE"),
}

BILL_TO = ("Falcon Ridge Trading LLC", "Office 402, Business Bay Tower B, Dubai, UAE", "100555666777888")


def case(slug, title, vendor, trn, inv_no, date, items, expected, reasons,
         subtotal=None, vat=None, total=None, line_overrides=None, note=""):
    """items: list of (description, qty, unit_price). Overrides inject defects."""
    lines = []
    for i, (desc, qty, price) in enumerate(items):
        amount = r(D(str(qty)) * D(price))
        if line_overrides and i in line_overrides:
            amount = D(line_overrides[i])
        lines.append((desc, D(str(qty)), D(price), amount))
    true_sub = sum((r(q * p) for _, q, p, _ in lines), D("0"))
    sub = D(subtotal) if subtotal is not None else true_sub
    tax = D(vat) if vat is not None else r(sub * D("0.05"))
    tot = D(total) if total is not None else sub + tax
    return dict(slug=slug, title=title, vendor=vendor, trn=trn, inv_no=inv_no, date=date,
                lines=lines, subtotal=sub, vat=tax, total=tot,
                expected=expected, reasons=reasons, note=note)


CASES = [
    case("01_dewa_compliant", "Compliant DEWA utility bill", "dewa", "100123456789012", "DEWA-2026-118402", "05 Nov 2026",
         [("Electricity consumption - 4,250 kWh", 1, "1615.00"), ("Water consumption - 38 m3", 1, "296.40"),
          ("Sewerage charges", 1, "88.60")],
         "completed", ["Auto-approved: all checks pass"]),
    case("02_etisalat_compliant", "Compliant Etisalat telecom bill", "etisalat", "100987654321012", "ETI-2026-1103", "03 Nov 2026",
         [("Business Fibre 1 Gbps - monthly", 1, "899.00"), ("Mobile Business Plan 50GB", 6, "175.00"),
          ("Static IP address", 2, "50.00")],
         "completed", ["Auto-approved: all checks pass"]),
    case("03_emirates_post_rounding", "Compliant, VAT rounded to the nearest fils", "post", "100246813579024", "EP-77120", "10 Nov 2026",
         [("Registered mail - local", 3, "12.35"), ("Courier envelope - GCC", 7, "4.15")],
         "completed", ["Auto-approved: VAT 3.305 printed as 3.31 is within the 0.05 AED tolerance"]),
    case("04_careem_multi_line", "Compliant multi-line logistics invoice", "careem", "100369258147036", "CRM-LOG-50931", "12 Nov 2026",
         [("Same-day delivery - Dubai", 42, "18.50"), ("Next-day delivery - Abu Dhabi", 15, "27.00"),
          ("Bulky item surcharge", 4, "35.00"), ("Cash-on-delivery handling", 20, "3.25"),
          ("Fuel surcharge", 1, "96.75")],
         "completed", ["Auto-approved: all checks pass"]),
    case("05_unregistered_vendor", "Vendor not in the ERP allowlist", "apex", "100777888999000", "AGC-INV-0042", "14 Nov 2026",
         [("Strategy consulting - October", 40, "450.00"), ("Travel and accommodation", 1, "2350.00")],
         "paused_for_review", ["Unregistered vendor 'Apex Gulf Consulting FZ-LLC'"]),
    case("06_lookalike_vendor", "Look-alike name that contains 'dewa'", "dewan", "100111222333444", "DUT-2026-311", "15 Nov 2026",
         [("Electrical maintenance visit", 2, "380.00"), ("Replacement circuit breakers", 6, "64.50")],
         "paused_for_review", ["Unregistered vendor 'Dewan Utilities Trading LLC'"],
         note="Before the allowlist fix, this name was auto-approved because it contains 'dewa'."),
    case("07_invalid_trn", "Approved vendor, TRN does not start with 100", "etisalat", "200987654321012", "ETI-2026-1187", "16 Nov 2026",
         [("Business Fibre 500 Mbps - monthly", 1, "649.00"), ("Cloud PBX seats", 12, "29.00")],
         "paused_for_review", ["Invalid TRN format '200987654321012'"]),
    case("08_math_mismatch", "Subtotal does not equal the sum of the line items", "dewa", "100123456789012", "DEWA-2026-118977", "17 Nov 2026",
         [("Electricity consumption - 2,900 kWh", 1, "1102.00"), ("Water consumption - 21 m3", 1, "163.80")],
         "paused_for_review", ["Math mismatch (Items sum: 1265.80, Subtotal: 1365.80)"],
         subtotal="1365.80"),
    case("09_vat_overcharged", "VAT charged at 10% instead of 5%", "careem", "100369258147036", "CRM-LOG-51200", "18 Nov 2026",
         [("Same-day delivery - Dubai", 30, "18.50"), ("Return pickups", 10, "12.00")],
         "paused_for_review", ["VAT mismatch (Expected 5%: 33.75, Got: 67.50)"],
         vat="67.50"),
    case("10_total_mismatch", "Grand total does not equal subtotal + VAT", "post", "100246813579024", "EP-77391", "19 Nov 2026",
         [("PO Box annual rental - business", 1, "1100.00"), ("Parcel lockers - monthly", 3, "60.00")],
         "paused_for_review", ["Total mismatch (Subtotal + Tax: 1344.00, Got: 1434.00)"],
         total="1434.00"),
    case("11_line_item_mismatch", "One line's amount is not quantity x unit price", "etisalat", "100987654321012", "ETI-2026-1215", "20 Nov 2026",
         [("Mobile Business Plan 100GB", 8, "225.00"), ("Device protection add-on", 8, "25.00")],
         "paused_for_review", ["Line item mismatch 'Mobile Business Plan 100GB' (Qty x Price: 1800.00, Got: 1850.00)"],
         line_overrides={0: "1850.00"},
         note="Subtotal is the correct sum (2000.00), so only the per-line check fires. "
              "Gemini may report the subtotal or line amount differently; see the README."),
    case("12_multiple_violations", "Everything wrong at once", "nova", "99988877", "NDS-0099", "21 Nov 2026",
         [("Office water dispensers", 4, "320.00"), ("Bottled water - 5 gal", 60, "7.50")],
         "paused_for_review",
         ["Unregistered vendor 'Nova Desert Supplies Est.'", "Invalid TRN format '99988877'",
          "Math mismatch (Items sum: 1730.00, Subtotal: 1830.00)",
          "VAT mismatch (Expected 5%: 91.50, Got: 183.00)", "Total mismatch (Subtotal + Tax: 2013.00, Got: 1913.00)"],
         subtotal="1830.00", vat="183.00", total="1913.00"),
]


def money(x: Decimal) -> str:
    return f"{x:,.2f}"


def render(c) -> str:
    name, addr = VENDORS[c["vendor"]]
    bname, baddr, btrn = BILL_TO
    rows = "\n".join(
        f"| {i} | {d} | {q.normalize():f} | {money(p)} | {money(a)} |"
        for i, (d, q, p, a) in enumerate(c["lines"], 1)
    )
    return f"""# TAX INVOICE

> **SAMPLE DOCUMENT - FOR SOFTWARE TESTING ONLY.** Not a real invoice. All amounts and numbers are fictitious.

## Vendor

| | |
|---|---|
| **Vendor Name** | {name} |
| **Address** | {addr} |
| **UAE TRN** | {c["trn"]} |

## Invoice Details

| | |
|---|---|
| **Invoice Number** | {c["inv_no"]} |
| **Invoice Date** | {c["date"]} |
| **Currency** | AED (United Arab Emirates Dirham) |
| **Bill To** | {bname}, {baddr} |
| **Customer TRN** | {btrn} |

## Line Items

| # | Description | Quantity | Unit Price (AED) | Amount (AED) |
|---|---|---:|---:|---:|
{rows}

## Summary

| | AED |
|---|---:|
| Subtotal (excl. VAT) | {money(c["subtotal"])} |
| VAT @ 5% | {money(c["vat"])} |
| **Total Amount Due** | **{money(c["total"])}** |

Payment terms: 30 days from invoice date.
"""


def main(out_dir: str):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for c in CASES:
        (out / f"{c['slug']}.md").write_text(render(c))
        manifest.append({
            "file": f"{c['slug']}.md", "title": c["title"], "expected": c["expected"],
            "reasons": c["reasons"], "note": c["note"],
            "extracted_data": {
                "vendor_name": VENDORS[c["vendor"]][0], "vendor_trn": c["trn"], "invoice_number": c["inv_no"],
                "subtotal": float(c["subtotal"]), "tax_amount": float(c["vat"]), "total_amount": float(c["total"]),
                "line_items": [{"description": d, "quantity": float(q), "unit_price": float(p), "total": float(a)}
                               for d, q, p, a in c["lines"]],
            },
        })
    (out / "expected.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {len(CASES)} invoices to {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent / "invoices"))
