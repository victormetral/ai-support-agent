"""Small text helpers shared by triage, retrieval and guardrails."""

import re
import unicodedata

WORD_RE = re.compile(r"[a-z0-9]+")

# Words that carry no meaning for search (English and French, accent-free).
STOPWORDS = frozenset(
    """
    a an the and or but if of to in on at by for from with about into over is are was were be been
    am do does did done have has had i me my mine we our you your yours it its this that these those
    he she they them their there here what which who whom when where why how can could would should
    will shall may might must not no yes so too very just also than then please hello hi hey thanks
    thank dear regards best kind any some all as up out get got im ive dont cant
    offer provide want need know like tell ask question help possible wonder anything something
    way long take make use still one hear soon quick quickly sure guys team send back many
    once already another same again really keep hasn doesn don isn didn wasn won wouldn
    couldn aren haven t ll ve re until
    le la les un une des du de d l et ou mais si au aux ce cet cette ces je j me m mon ma mes nous
    notre nos vous votre vos tu te ton ta tes il elle ils elles leur leurs y en est sont etre
    ai as a
    avons avez ont fait faire pour par sur dans avec sans pas ne n plus que qui quoi quand comment
    pourquoi bonjour merci cordialement svp sil plait s qu c ca cela proposez proposer peux peut
    puis pouvez savoir quel quelle quels quelles combien voudrais voudrait aimerais suis tres
    vais voici apres encore deja aussi bien alors donc
    """.split()
)

# Query expansion: French words and English variants mapped to knowledge-base terms.
SYNONYMS = {
    # English variants
    "price": "cost",
    "fee": "cost",
    "much": "cost",
    "broken": "damaged",
    "cracked": "damaged",
    "chipped": "damaged",
    "package": "parcel",
    "britain": "uk",
    "england": "uk",
    "scotland": "uk",
    "wales": "uk",
    "bitcoin": "cryptocurrencies",
    "crypto": "cryptocurrencies",
    "money": "refund",
    # French -> English
    "remboursement": "refund",
    "rembourser": "refund",
    "rembourse": "refund",
    "retour": "return",
    "retourner": "return",
    "renvoyer": "return",
    "livraison": "delivery shipping",
    "livrer": "delivery",
    "livre": "delivery",
    "livrez": "delivery shipping",
    "expediez": "shipping",
    "assiette": "plate",
    "bol": "bowl",
    "gres": "stoneware",
    "micro": "microwave",
    "expedition": "shipping dispatched",
    "expedie": "shipping dispatched",
    "expedier": "shipping dispatched",
    "colis": "parcel",
    "commande": "order",
    "delai": "days",
    "jours": "days",
    "frais": "cost",
    "coute": "cost",
    "cout": "cost",
    "prix": "cost",
    "tarif": "cost",
    "port": "shipping",
    "gratuit": "free",
    "paiement": "payment",
    "payer": "pay payment",
    "carte": "card",
    "cadeau": "gift",
    "cadeaux": "gift",
    "facture": "invoice",
    "annuler": "cancel",
    "annulation": "cancel",
    "modifier": "change",
    "endommage": "damaged",
    "casse": "damaged broken",
    "abime": "damaged",
    "echange": "exchange",
    "echanger": "exchange",
    "horaire": "hours open",
    "ouvert": "open",
    "contacter": "contact",
    "douane": "customs duties",
    "royaume": "uk",
    "suivi": "tracking",
    "perdu": "lost",
    "retard": "late",
    "vaisselle": "dishwasher",
    "bougie": "candle",
    "lin": "linen",
    "laver": "wash",
    "lavage": "wash",
    "reclamation": "complaint",
    "suisse": "switzerland",
    "allemagne": "germany",
    "belgique": "belgium",
    "espagne": "spain",
    "italie": "italy",
    "compte": "account",
    "supprimer": "delete",
    "donnees": "data",
}


def fold(text: str) -> str:
    """Lowercase and strip accents, so "Délai" and "delai" compare equal."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def stem(word: str) -> str:
    """Tiny suffix stripper, so "exchanges"/"exchange" and "shipped"/"shipping" match."""
    if len(word) <= 3:
        return word
    if word.endswith("ies"):
        word = word[:-3] + "y"
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]
    for suffix in ("ing", "ed"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            # "shipp" -> "ship"
            if word[-1] == word[-2]:
                word = word[:-1]
            break
    # "damage"/"damag", "delivery"/"deliver": drop a final e or y on longer words.
    if len(word) > 4 and word[-1] in "ey":
        word = word[:-1]
    return word


def synonym(word: str) -> str | None:
    """Look a word up in SYNONYMS, also without French plural or feminine endings."""
    base = word.removesuffix("s")
    for candidate in (word, base, base.removesuffix("e")):
        if candidate in SYNONYMS:
            return SYNONYMS[candidate]
    return None


def tokenize(text: str, expand: bool = False) -> list[str]:
    """Split text into stemmed keywords; optionally add synonyms (query side only)."""
    tokens: list[str] = []
    for word in WORD_RE.findall(fold(text)):
        if word in STOPWORDS or len(word) < 2:
            continue
        mapped = synonym(word) if expand else None
        tokens.extend(stem(w) for w in (mapped or word).split())
    return tokens


FR_MARKERS = frozenset(
    "je j le la les un une des du de et est sont vous votre vos mon ma mes tes ton moi pour pas "
    "avec bonjour merci commande livraison colis toujours depuis quand ou suis c qu que qui "
    "ce cette sur dans".split()
)
EN_MARKERS = frozenset(
    "the i my is are you your to and of for not with hello thanks order where when what can "
    "have has it this please do does how me that will".split()
)


def detect_language(text: str) -> str:
    """Guess "fr" or "en" from common words; English wins ties."""
    words = WORD_RE.findall(fold(text))
    fr = sum(word in FR_MARKERS for word in words)
    en = sum(word in EN_MARKERS for word in words)
    # Accented letters are a strong French signal.
    fr += sum(ch in "éèêàçùâîôû" for ch in text.lower())
    return "fr" if fr > en else "en"
