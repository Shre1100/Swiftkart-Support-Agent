"""Optional query booster: add plain-English hints for the predicted category.
Helps Hinglish and very short messages, which the embedding model reads poorly."""

CATEGORY_HINTS = {
    "delivery_delay": "delivery time, delayed shipment, tracking",
    "lost_parcel": "lost parcel, no tracking movement, investigation",
    "damaged_item": "damaged item, report damage within 48 hours, photo",
    "refund_status": "refund, refund timeline, prepaid and cash on delivery refund",
    "address_change": "change delivery address, before dispatch",
    "cancellation": "cancel order, cancellation rules",
    "cod_payment": "cash on delivery payment, overcharge",
    "other": "",
    "not_a_complaint": "",
}


def boost_query(text: str, category: str | None) -> str:
    hint = CATEGORY_HINTS.get(category or "", "")
    return f"{hint}. {text}" if hint else text
