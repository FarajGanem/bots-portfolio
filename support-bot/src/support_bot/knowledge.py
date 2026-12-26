"""Load Markdown documents and find the sections that match a question."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

STOPWORDS = frozenset(
    """
    a about after all also am an and any are as at be been but by can could d did do does doing for
    from get give got had has have having he her here hers him his how i if in into is it its just
    like ll long m many may me much my need no not now of off on one or our out please re s she
    should so some such t take than that the their them then there these they thing this to too up
    us use ve want was we were what when where which who whom why will with work would you your
    """.split()  # noqa: SIM905
)


@dataclass(frozen=True)
class Section:
    id: str
    document: str
    title: str
    text: str

    @property
    def label(self) -> str:
        return f"{self.document} > {self.title}"


@dataclass(frozen=True)
class Match:
    section: Section
    score: float
    coverage: float
    """Share of the question's meaningful words, weighted by rarity, found in the section."""


def slug(text: str) -> str:
    return re.sub(r"[^\w]+", "-", text.lower()).strip("-")


def stem(word: str) -> str:
    """Strip common English endings so that 'returns' and 'returned' match 'return'."""
    for ending in ("ation", "ing", "ies", "ed", "es", "s", "e", "y"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            word = word[: -len(ending)]
            break
    if len(word) > 3 and word[-1] == word[-2]:
        word = word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"\w+", text.lower()) if w not in STOPWORDS]


def parse_document(path: Path) -> list[Section]:
    """Split one Markdown file into a section per '## ' heading."""
    text = path.read_text(encoding="utf-8")
    first = re.search(r"^# (.+)$", text, re.MULTILINE)
    document = first.group(1).strip() if first else path.stem.replace("-", " ").capitalize()
    body = re.sub(r"^# .+$", "", text, count=1, flags=re.MULTILINE)

    intro, *parts = re.split(r"^## (.+)$", body, flags=re.MULTILINE)
    pairs = [(document, intro), *zip(parts[::2], parts[1::2], strict=True)]
    return [
        Section(f"{path.stem}#{slug(title)}", document, title.strip(), content.strip())
        for title, content in pairs
        if content.strip()
    ]


def load_sections(folder: Path) -> list[Section]:
    sections = [s for path in sorted(folder.glob("*.md")) for s in parse_document(path)]
    if not sections:
        raise ValueError(f"No Markdown content found in {folder}")
    ids = Counter(s.id for s in sections)
    repeated = [i for i, count in ids.items() if count > 1]
    if repeated:
        raise ValueError(f"Headings must be unique within a file. Repeated: {', '.join(repeated)}")
    return sections


class KnowledgeBase:
    """BM25 search over the sections. No embeddings, no external service."""

    K1 = 1.4
    B = 0.6
    TITLE_WEIGHT = 3

    def __init__(self, sections: list[Section], synonyms: dict[str, str] | None = None):
        self.sections = sections
        self.synonyms = {stem(k.lower()): v for k, v in (synonyms or {}).items()}
        self.by_id = {s.id: s for s in sections}
        self._terms = [
            Counter(tokenize(s.title) * self.TITLE_WEIGHT + tokenize(s.document) + tokenize(s.text))
            for s in sections
        ]
        self._lengths = [sum(t.values()) for t in self._terms]
        self._average = sum(self._lengths) / len(self._lengths)
        self._frequency = Counter(term for terms in self._terms for term in terms)

    @classmethod
    def from_folder(cls, folder: Path, synonyms: dict[str, str] | None = None) -> KnowledgeBase:
        return cls(load_sections(folder), synonyms)

    @property
    def size(self) -> int:
        return sum(len(s.text) + len(s.label) for s in self.sections)

    def _idf(self, term: str) -> float:
        found = self._frequency.get(term, 0)
        return math.log(1 + (len(self.sections) - found + 0.5) / (found + 0.5))

    def search(self, question: str, limit: int = 5) -> list[Match]:
        words = (self.synonyms.get(word, word) for word in tokenize(question))
        query = set(tokenize(" ".join(words)))
        total = sum(self._idf(t) for t in query)
        if not total:
            return []
        matches = []
        for section, terms, length in zip(self.sections, self._terms, self._lengths, strict=True):
            hits = query & terms.keys()
            if not hits:
                continue
            norm = self.K1 * (1 - self.B + self.B * length / self._average)
            score = sum(
                self._idf(t) * terms[t] * (self.K1 + 1) / (terms[t] + norm) for t in sorted(hits)
            )
            coverage = sum(self._idf(t) for t in hits) / total
            matches.append(Match(section, score, coverage))
        matches.sort(key=lambda m: (-m.score, m.section.id))
        return matches[:limit]
