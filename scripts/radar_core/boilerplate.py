"""Company-level JD boilerplate stripping for Chinese and English job descriptions.

Any sentence appearing across >= BOILERPLATE_MIN_ROLES distinct (title, department)
groups within the same company is treated as shared company/org template text and
stripped before keyword or semantic scoring.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Iterable

BOILERPLATE_MIN_ROLES = 3

_SENTENCE_SPLIT = re.compile(r"(?<=[。！？；;])\s*|(?<=[.!?])\s+(?=[A-Z0-9\"“(])")
_LEAD_NUM = re.compile(r"^[\d一二三四五六七八九十]+[、.．)\]]\s*|^[•·\-–—\*]\s*")


def norm_key(text: str) -> str:
    cleaned = _LEAD_NUM.sub("", str(text or "").strip())
    return " ".join(cleaned.lower().split())


def split_sentences(text: str) -> list[str]:
    out: list[str] = []
    for line in str(text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        for seg in _SENTENCE_SPLIT.split(line):
            seg = " ".join(seg.split()).strip()
            if seg:
                out.append(seg)
    return out


def shared_sentence_counts(roles: Iterable[tuple[str, str, str]]) -> Counter[str]:
    """Count how many distinct (title, department) roles within a company carry each sentence."""
    by_group: dict[tuple[str, str], set[str]] = {}
    for title, department, text in roles:
        group = (norm_key(title), norm_key(department))
        bucket = by_group.setdefault(group, set())
        for s in split_sentences(text):
            k = norm_key(s)
            if len(k) >= 6:
                bucket.add(k)
    shared: Counter[str] = Counter()
    for group_sents in by_group.values():
        shared.update(group_sents)
    return shared


def strip_boilerplate(text: str, shared: Counter[str], total_groups: int) -> tuple[str, int]:
    """Return (role_unique_text, dropped_sentence_count).

    Only strips when a company has enough distinct roles (>= 4) to reliably separate
    template text from shared domain vocabulary.
    """
    sents = split_sentences(text)
    if total_groups < 4 or not sents:
        return "\n".join(sents), 0
    kept: list[str] = []
    dropped = 0
    for s in sents:
        k = norm_key(s)
        if len(k) >= 6 and shared[k] >= BOILERPLATE_MIN_ROLES:
            dropped += 1
        else:
            kept.append(s)
    if not kept:
        return "\n".join(sents), 0
    return "\n".join(kept), dropped
