"""Keyword search over the Markdown knowledge base (BM25 scoring, no vector database)."""

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from brain.schemas import Passage
from brain.text import fold, tokenize

HEADING_RE = re.compile(r"^(#{2,6})\s+(.+?)\s*$")


def slugify(title: str) -> str:
    """Turn "Refund window" into "refund-window" (used in source references)."""
    return re.sub(r"[^a-z0-9]+", "-", fold(title)).strip("-")


def split_markdown(name: str, content: str) -> list[Passage]:
    """Cut one Markdown file into sections at each "##" (or deeper) heading."""
    passages: list[Passage] = []
    title: str | None = None
    lines: list[str] = []

    def flush() -> None:
        body = "\n".join(lines).strip()
        if title and body:
            passages.append(Passage(ref=f"{name}#{slugify(title)}", title=title, text=body))

    for line in content.splitlines():
        match = HEADING_RE.match(line)
        if match:
            flush()
            title, lines = match.group(2), []
        elif title is not None:
            lines.append(line)
    flush()
    return passages


def load_passages(kb_dir: Path) -> list[Passage]:
    """Read every .md file of the knowledge base, in a stable order."""
    passages: list[Passage] = []
    for path in sorted(kb_dir.glob("*.md")):
        passages.extend(split_markdown(path.name, path.read_text(encoding="utf-8")))
    return passages


@dataclass
class KnowledgeBase:
    """BM25 index over knowledge-base sections."""

    passages: list[Passage]
    k1: float = 1.5
    b: float = 0.75
    # Coverage thresholds, calibrated on the evaluation set (re-check when the kb changes).
    min_score: float = 3.0
    full_match: float = 0.9
    _docs: list[Counter[str]] = field(init=False, repr=False)
    _idf: dict[str, float] = field(init=False, repr=False)
    _avg_len: float = field(init=False, repr=False)

    def __post_init__(self) -> None:
        # The title is indexed twice: headings are the best summary of a section.
        self._docs = [Counter(tokenize(f"{p.title} {p.title} {p.text}")) for p in self.passages]
        total = len(self._docs) or 1
        self._avg_len = sum(sum(d.values()) for d in self._docs) / total
        doc_freq = Counter(term for doc in self._docs for term in doc)
        self._idf = {
            term: math.log((total - df + 0.5) / (df + 0.5) + 1) for term, df in doc_freq.items()
        }

    @classmethod
    def from_dir(cls, kb_dir: Path) -> KnowledgeBase:
        return cls(load_passages(kb_dir))

    def score(self, query_terms: list[str], index: int) -> float:
        """Okapi BM25 score of one section for the query."""
        doc = self._docs[index]
        length = sum(doc.values())
        total = 0.0
        for term in set(query_terms):
            tf = doc.get(term, 0)
            if not tf:
                continue
            norm = tf + self.k1 * (1 - self.b + self.b * length / self._avg_len)
            total += self._idf[term] * tf * (self.k1 + 1) / norm
        return total

    def search(self, query: str, k: int = 3) -> list[Passage]:
        """Return the k best sections with a positive score, best first."""
        terms = tokenize(query, expand=True)
        scored = [(self.score(terms, i), i) for i in range(len(self.passages))]
        scored = [(s, i) for s, i in scored if s > 0]
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [self.passages[i].model_copy(update={"score": round(s, 3)}) for s, i in scored[:k]]

    def match_ratio(self, query: str, passage: Passage) -> float:
        """Share of the question's weight (IDF) found in one section, between 0 and 1."""
        terms = set(tokenize(query, expand=True))
        index = next((i for i, p in enumerate(self.passages) if p.ref == passage.ref), None)
        if not terms or index is None:
            return 0.0
        # A word the knowledge base has never seen counts as rare, so it weighs a lot.
        unknown = max(self._idf.values(), default=1.0)
        total = sum(self._idf.get(t, unknown) for t in terms)
        found = sum(self._idf[t] for t in terms if t in self._docs[index])
        return found / total

    def covers(self, query: str, passages: list[Passage]) -> bool:
        """True when the best section is strong enough, or matches the whole question."""
        if not passages:
            return False
        best = passages[0]
        return best.score >= self.min_score or self.match_ratio(query, best) >= self.full_match

    def get(self, ref: str) -> Passage | None:
        return next((p for p in self.passages if p.ref == ref), None)
