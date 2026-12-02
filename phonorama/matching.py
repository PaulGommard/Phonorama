"""Couverture exacte, puis nombre minimal d'extraits : programmation dynamique."""

from collections import defaultdict
from datetime import datetime, timezone
from uuid import uuid4

from .text import tokenize

MAX_PAUSE = 0.65  # seconde : une pause plus longue interrompt un groupe continu
MAX_QUERY_WORDS = 250


def search(phrase: str, corpus: dict[int, dict], max_pause=MAX_PAUSE) -> dict:
    tokens = tokenize(phrase)
    if not tokens:
        raise ValueError("Écrivez une phrase contenant au moins un mot.")
    if len(tokens) > MAX_QUERY_WORDS:
        raise ValueError(f"Limitez la phrase à {MAX_QUERY_WORDS} mots pour ce prototype.")
    starts = defaultdict(list)
    for source_id, source in corpus.items():
        for i, word in enumerate(source["words"]):
            if word["can_start"]:
                starts[word["norm"]].append((source_id, i))

    # candidates[i][n] : toutes les occurrences du groupe de n mots à la position i.
    candidates = []
    for i, token in enumerate(tokens):
        lengths = defaultdict(list)
        for source_id, first in starts[token.norm]:
            words = corpus[source_id]["words"]
            for offset in range(min(len(tokens) - i, len(words) - first)):
                word = words[first + offset]
                if word["norm"] != tokens[i + offset].norm:
                    break
                if offset and word["start"] - words[first + offset - 1]["end"] > max_pause:
                    break
                if word["can_end"]:
                    lengths[offset + 1].append({
                        "source_id": source_id, "first_word": first, "last_word": first + offset,
                        "start": words[first]["start"], "end": word["end"],
                    })
        candidates.append(lengths)

    count = len(tokens)
    scores = [(0, 0)] * (count + 1)
    choices = [0] * count
    for i in range(count - 1, -1, -1):
        best = scores[i + 1]  # mot manquant : couverture nulle, aucun extrait audio
        choice = 0
        for length in sorted(candidates[i], reverse=True):
            tail = scores[i + length]
            score = (length + tail[0], tail[1] - 1)
            if score > best or (score == best and length > choice):
                best, choice = score, length
        scores[i], choices[i] = best, choice

    blocks = []
    i = 0
    while i < count:
        length = choices[i]
        end = i + max(1, length)
        if not length:
            while end < count and choices[end] == 0:
                end += 1
        char_start = 0 if i == 0 else tokens[i].char_start
        char_end = tokens[end].char_start if end < count else len(phrase)
        block = {"kind": "clip" if length else "missing", "text": phrase[char_start:char_end].strip(),
                 "token_start": i, "token_end": end}
        if length:
            block.update(occurrences=candidates[i][length], occurrence_index=0,
                         start_offset_ms=0, end_offset_ms=0)
        blocks.append(block)
        i = end
    return {"id": uuid4().hex, "created_at": datetime.now(timezone.utc).isoformat(),
            "phrase": phrase, "total_words": count, "covered_words": scores[0][0],
            "complete": scores[0][0] == count, "max_pause_seconds": max_pause,
            "selected": next((i for i, b in enumerate(blocks) if b["kind"] == "clip"), 0),
            "blocks": blocks}


def choose_occurrence(plan: dict, block_index: int, occurrence_index: int):
    block = plan["blocks"][block_index]
    if block["kind"] != "clip" or not 0 <= occurrence_index < len(block["occurrences"]):
        raise ValueError("Occurrence indisponible pour ce bloc.")
    block["occurrence_index"] = occurrence_index
    block["start_offset_ms"] = block["end_offset_ms"] = 0
