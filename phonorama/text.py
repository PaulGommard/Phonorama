"""Lexèmes français et correspondance avec les mots entiers de l'ASR."""

import re
import unicodedata
from dataclasses import dataclass


# Une apostrophe interne appartient au mot : « école » ne découpe pas « l'école ».
LETTER_GROUP = r"[^\W_](?:[^\W_]|[\u0300-\u036f])*"
LEXEME = re.compile(rf"{LETTER_GROUP}(?:['’]{LETTER_GROUP})*", re.UNICODE)


@dataclass(frozen=True)
class Token:
    text: str
    norm: str
    char_start: int
    char_end: int


def tokenize(text: str) -> list[Token]:
    return [
        Token(m.group(), unicodedata.normalize("NFC", m.group()).casefold().replace("’", "'"),
              m.start(), m.end())
        for m in LEXEME.finditer(text)
    ]


def index_words(raw_words: list[dict], duration: float) -> tuple[str, list[dict]]:
    """Joint les élisions séparées par Whisper, sans inventer de sous-minutages.

    Si un mot ASR contient plusieurs lexèmes (« peut-être »), ses bornes restent
    indivisibles. On peut utiliser « peut être », mais pas découper « peut » seul.
    """
    text = ""
    spans = []
    for raw in raw_words:
        word = str(raw["word"]).strip()
        start, end = max(0.0, float(raw["start"])), min(duration, float(raw["end"]))
        if not word or end <= start:
            continue
        separator = "" if not text or text.endswith(("'", "’")) or word.startswith(("'", "’")) else " "
        text += separator
        left = len(text)
        text += word
        spans.append((left, len(text), start, end))
    tokens = tokenize(text)
    # Balayage linéaire des plages de caractères plutôt que tokens × mots ASR.
    overlaps = []
    first = 0
    for token in tokens:
        while first < len(spans) and spans[first][1] <= token.char_start:
            first += 1
        last = first
        while last < len(spans) and spans[last][0] < token.char_end:
            last += 1
        overlaps.append(list(range(first, last)))
    first_token, last_token = {}, {}
    for i, units in enumerate(overlaps):
        for unit in units:
            first_token.setdefault(unit, i)
            last_token[unit] = i
    result = []
    for i, (token, units) in enumerate(zip(tokens, overlaps)):
        if not units:
            continue
        result.append({
            "position": len(result), "text": token.text, "norm": token.norm,
            "start": min(spans[u][2] for u in units),
            "end": max(spans[u][3] for u in units),
            "can_start": first_token[units[0]] == i,
            "can_end": last_token[units[-1]] == i,
        })
    return text, result
