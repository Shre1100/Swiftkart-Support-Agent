"""Helpers that make clean complaint text look like real, messy customer messages."""
import random
from datetime import datetime

EMOJIS = ["😡", "🙏", "😤", "😞", "🤦", "😭"]
ID_VARIANTS = ["{n}", "{n}", "{n}", "SK{d}", "sk {d}", "sk-{d}", "SK {d}", "#{n}"]  # all still extractable
MISSING_PHRASES_EN = ["my order", "my parcel", "the order I placed", "my package"]
MISSING_PHRASES_HI = ["mera order", "mera parcel", "mera saaman"]


def messy_order_id(order_id: str, rng: random.Random) -> str:
    """order_id like 'SK-100001' -> 'SK100001', 'sk 100001', ..."""
    digits = order_id.split("-")[1]
    return rng.choice(ID_VARIANTS).format(n=order_id, d=digits)


def malformed_order_id(rng: random.Random) -> str:
    """Wrong length, so it can NOT be recovered (cleaning should flag it)."""
    return rng.choice(["SK-%d" % rng.randint(1000, 9999), "SK-%d" % rng.randint(10000000, 99999999)])


def add_typos(text: str, rng: random.Random, p: float = 0.05) -> str:
    words = text.split(" ")
    out = []
    for w in words:
        if len(w) > 4 and w.isalpha() and rng.random() < p:
            i = rng.randint(1, len(w) - 3)
            w = w[:i] + w[i + 1] + w[i] + w[i + 2:]  # swap two adjacent letters
        out.append(w)
    return " ".join(out)


def fmt_date(dt: datetime, rng: random.Random) -> str:
    style = rng.choice(["iso", "iso", "dmy_ampm", "long", "short"])
    if style == "iso":
        return dt.strftime("%Y-%m-%d %H:%M")
    if style == "dmy_ampm":
        return dt.strftime("%d/%m/%Y %I:%M %p")
    if style == "long":
        return dt.strftime("%b %d, %Y")
    return dt.strftime("%d-%m-%y")


def apply_noise(text: str, name: str, channel: str, rng: random.Random) -> str:
    if not text:
        return text
    roll = rng.random()
    if roll < 0.08:
        text = text.upper()
    elif roll < 0.30:
        text = text.lower()
    if rng.random() < 0.6:
        text = add_typos(text, rng)
    if rng.random() < 0.15:
        text = text.replace(".", "...").replace("?", "???")
    if rng.random() < 0.12:
        text += " " + rng.choice(EMOJIS)
    # signatures and junk
    s = rng.random()
    if channel == "email" and s < 0.45:
        text += f"\n\nRegards,\n{name}\nMob: 98{rng.randint(10000000, 99999999)}"
    elif s < 0.20:
        text += "\n\nSent from my iPhone"
    elif s < 0.30:
        text += "\n\nGet Outlook for Android"
    return text
