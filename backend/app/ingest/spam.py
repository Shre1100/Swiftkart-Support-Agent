"""Rule-based detection of empty, spam and 'thanks' messages (no LLM call needed)."""
import re

SPAM_WORDS = re.compile(r"\b(win|free|prize|claim|earn|offer)\b", re.I)
URL = re.compile(r"https?://|www\.|bit\.ly", re.I)
SPAM_PHRASES = re.compile(r"seo services|no investment|per week from home|lottery|click here", re.I)
GREETINGS = {"hello", "hi", "hey", "test", "ok", "okay"}
THANKS = re.compile(
    r"^(ok(ay)?[ ,]*)?(thanks|thank you)( so much| a lot)?[ ,!.]*(got it|received)?[ ,!.]*$", re.I
)


def detect_noise(clean_text: str) -> str | None:
    """Return 'empty', 'spam', 'acknowledgement', or None for a real message."""
    text = re.sub(r"[^\w\s.,!?:/@'#%&+-]", "", clean_text).strip()   # drop emojis and symbols
    if len(text) < 2:
        return "empty"
    if SPAM_PHRASES.search(text) or (URL.search(text) and SPAM_WORDS.search(text)):
        return "spam"
    bare = re.sub(r"[^a-z ]", "", text.lower()).strip()
    if bare in GREETINGS or THANKS.match(text):
        return "acknowledgement"
    return None
