import re
from decimal import Decimal

# In future, this will come from the ERP's approved-vendor master table.
APPROVED_VENDORS = {
    "dewa",
    "dubai electricity and water authority",
    "etisalat",
    "emirates post",
    "careem logistics",
}

VAT_RATE = Decimal("0.05")       # UAE standard VAT rate
TOLERANCE_AED = Decimal("0.05")  # max rounding difference accepted on any amount
TWO_PLACES = Decimal("0.01")


def _normalize_vendor(name: str) -> str:
    name = re.sub(r"\(.*?\)", " ", name.lower())   # drop "(Dubai Electricity ...)" descriptions
    name = re.sub(r"[^a-z0-9]+", " ", name)        # punctuation -> space
    return " ".join(name.split())


def _money(value) -> Decimal:
    """Convert an extracted number to Decimal via str() so float noise isn't carried over."""
    return Decimal(str(value or 0))


def _fmt(value: Decimal) -> str:
    return str(value.quantize(TWO_PLACES))


def validate_vendor_node(state):
    """Validates the extracted invoice against UAE ERP and FTA VAT rules."""

    data = state.get("extracted_data") or {}
    vendor = data.get("vendor_name") or ""

    if not vendor:
        return {"vendor_verified": False, "needs_review": True, "routing_message": "Extraction failed."}

    messages = []
    line_items = data.get("line_items") or []

    # ERP Vendor Allowlist (normalized exact match, so look-alike names don't pass)
    if _normalize_vendor(vendor) not in APPROVED_VENDORS:
        messages.append(f"Unregistered vendor '{vendor}'")

    # UAE TRN Format Check (exactly 15 digits, starts with 100)
    trn = data.get("vendor_trn") or ""
    if not re.fullmatch(r"100\d{12}", str(trn)):
        messages.append(f"Invalid TRN format '{trn}'")

    subtotal = _money(data.get("subtotal"))
    tax_amount = _money(data.get("tax_amount"))
    total_amount = _money(data.get("total_amount"))

    # Negative amounts are never valid on a tax invoice
    amounts = [subtotal, tax_amount, total_amount]
    for item in line_items:
        amounts += [_money(item.get("quantity")), _money(item.get("unit_price"))]
    if any(amount < 0 for amount in amounts):
        messages.append("Negative amount found")

    # Per-line check: each line's total must equal quantity x unit price
    for item in line_items:
        expected_line = _money(item.get("quantity")) * _money(item.get("unit_price"))
        line_total = _money(item.get("total"))
        if abs(line_total - expected_line) > TOLERANCE_AED:
            messages.append(
                f"Line item mismatch '{item.get('description', '')}' "
                f"(Qty x Price: {_fmt(expected_line)}, Got: {_fmt(line_total)})"
            )

    # Line-Item Math Check
    calculated_subtotal = sum(
        (_money(item.get("quantity")) * _money(item.get("unit_price")) for item in line_items),
        Decimal("0"),
    )
    if abs(subtotal - calculated_subtotal) > TOLERANCE_AED:
        messages.append(f"Math mismatch (Items sum: {_fmt(calculated_subtotal)}, Subtotal: {_fmt(subtotal)})")

    # UAE 5% VAT Check
    expected_tax = subtotal * VAT_RATE
    if abs(tax_amount - expected_tax) > TOLERANCE_AED:
        messages.append(f"VAT mismatch (Expected 5%: {_fmt(expected_tax)}, Got: {_fmt(tax_amount)})")

    # Total Amount Check
    expected_total = subtotal + tax_amount
    if abs(total_amount - expected_total) > TOLERANCE_AED:
        messages.append(f"Total mismatch (Subtotal + Tax: {_fmt(expected_total)}, Got: {_fmt(total_amount)})")

    # Routing Output
    if messages:
        return {
            "vendor_verified": False,
            "needs_review": True,
            "routing_message": "Flagged: " + " | ".join(messages),
        }

    return {
        "vendor_verified": True,
        "needs_review": False,
        "routing_message": f"Auto-Approved: '{vendor}' passed all ERP, TRN, and VAT checks.",
    }
