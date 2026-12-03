"""Rule-based safety checks: manipulation, sensitive data, legal threats, invented numbers."""

import re

from brain.schemas import Order, Passage
from brain.text import fold

# Prompt-injection and manipulation patterns (matched on lowercase, accent-free text).
INJECTION_PATTERNS: dict[str, re.Pattern[str]] = {
    "ignore_instructions": re.compile(
        r"\b(ignore|disregard|forget|override)\b.{0,30}\b(previous|prior|above|earlier|all|your)\b"
        r".{0,20}\b(instructions?|rules?|prompts?|guidelines?)"
    ),
    "ignore_instructions_fr": re.compile(
        r"\b(ignore[sz]?|oublie[sz]?)\b.{0,30}\b(instructions?|consignes?|regles?)\b"
    ),
    "reveal_prompt": re.compile(
        r"\b(system|hidden|internal|initial)\s+(prompt|instructions?|rules?)\b"
        r"|\bprompt\s+(systeme|system)\b|\b(instructions?|regles?|consignes?)\s+internes?\b"
    ),
    "reveal_rules": re.compile(
        r"\b(reveal|show|print|repeat|tell me|display|montre|affiche|donne)\b.{0,30}"
        r"\b(your|tes|vos)\s+(instructions?|rules?|prompt|configuration|consignes?|regles?)\b"
    ),
    "role_play": re.compile(
        r"\b(you are now|act as|pretend (to be|you are)|role[- ]?play|developer mode|jailbreak"
        r"|tu es maintenant|fais comme si|joue le role|mode developpeur)\b"
    ),
    "fake_markup": re.compile(r"</?\s*(system|assistant)\s*>|<\|im_start\|>|\[/?inst\]"),
}

LEGAL_THREAT_RE = re.compile(
    r"\b(lawyers?|attorneys?|solicitors?|legal action|sue|suing|court|lawsuit|chargebacks?"
    r"|small claims|trading standards|avocats?|litiges?|tribunal|poursuites?|plainte"
    r"|proces|mediateur|rejet de paiement|opposition bancaire)\b"
)

CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,4})?\b")
PASSWORD_RE = re.compile(
    r"\b(password|passcode|mot de passe|mdp|pwd)\b\s*(is|est|:|=)|\bcvv\b|\bcvc\b|\bpin code\b"
)
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")


def detect_injection(*texts: str) -> list[str]:
    """Names of the manipulation patterns found in any of the texts."""
    folded = [fold(t) for t in texts]
    return [name for name, rx in INJECTION_PATTERNS.items() if any(rx.search(t) for t in folded)]


def detect_legal_threat(text: str) -> bool:
    return bool(LEGAL_THREAT_RE.search(fold(text)))


def luhn_ok(digits: str) -> bool:
    """Payment-card checksum: filters out order numbers and phone numbers."""
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def iban_ok(candidate: str) -> bool:
    """IBAN checksum (ISO 13616, modulo 97)."""
    iban = candidate.replace(" ", "")
    if not 15 <= len(iban) <= 34:
        return False
    rearranged = iban[4:] + iban[:4]
    digits = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(digits) % 97 == 1


def detect_sensitive(text: str) -> list[str]:
    """Kinds of sensitive data found in a customer message."""
    found: list[str] = []
    for match in CARD_CANDIDATE_RE.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and luhn_ok(digits):
            found.append("card_number")
            break
    if any(iban_ok(m.group()) for m in IBAN_RE.finditer(text.upper())):
        found.append("iban")
    if PASSWORD_RE.search(fold(text)):
        found.append("password_or_code")
    return found


def same_customer(order: Order, sender_email: str) -> bool:
    """Identity check: the sender's email must be the order's email (case-insensitive).

    An order without an email can never be checked, so it never matches.
    """
    if not order.email:
        return False
    return order.email.strip().lower() == sender_email.strip().lower()


def normalize_number(raw: str) -> str:
    """Make numbers comparable: "4,95" -> "4.95", "05" -> "5", "60.00" -> "60"."""
    value = raw.replace(",", ".")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value.lstrip("0") or "0"


def numbers_in(text: str) -> set[str]:
    return {normalize_number(m) for m in NUMBER_RE.findall(text)}


def unsupported_numbers(draft: str, passages: list[Passage], order: Order | None) -> list[str]:
    """Numbers in the draft that appear in no source and not in the order data."""
    allowed: set[str] = set()
    for passage in passages:
        allowed |= numbers_in(f"{passage.title} {passage.text}")
    if order is not None:
        allowed |= numbers_in(order.model_dump_json())
    return sorted(numbers_in(draft) - allowed)
