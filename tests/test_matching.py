import copy
import random
from functools import lru_cache

import pytest

from phonorama.matching import search
from phonorama.text import index_words, tokenize


def corpus_of(*sentences):
    corpus = {}
    for i, sentence in enumerate(sentences):
        raw = [{"word": word, "start": j * .3, "end": j * .3 + .2}
               for j, word in enumerate(sentence.split())]
        _, words = index_words(raw, 100)
        corpus[i] = {"words": words}
    return corpus


def test_requested_example_in_two_continuous_clips(service):
    plan = service.search("Demain, nous parlerons de football.")
    assert plan["complete"]
    assert plan["covered_words"] == plan["total_words"] == 5
    assert len(plan["blocks"]) == 2
    assert [b["text"] for b in plan["blocks"]] == ["Demain, nous parlerons de", "football."]
    first = plan["blocks"][0]["occurrences"][0]
    assert (first["first_word"], first["last_word"]) == (0, 3)


def test_missing_word_is_explicit_and_original_punctuation_is_retained(service):
    plan = service.search("DEMAIN, licorne : football !")
    assert not plan["complete"]
    assert plan["covered_words"] == 2
    assert [(b["kind"], b["text"]) for b in plan["blocks"]] == [
        ("clip", "DEMAIN,"), ("missing", "licorne :"), ("clip", "football !")]


def test_whole_phrase_stays_one_clip_and_apostrophes_match(service):
    for phrase in ("demain nous parlerons de l'école", "DEMAIN, NOUS PARLERONS DE L’ÉCOLE."):
        plan = service.search(phrase)
        assert plan["complete"]
        assert len(plan["blocks"]) == 1
        assert plan["blocks"][0]["text"] == phrase
    assert service.search("école")["covered_words"] == 0


def test_long_pause_breaks_continuity():
    corpus = corpus_of("nous parlerons")
    corpus[0]["words"][1].update(start=2, end=2.5)
    plan = search("nous parlerons", corpus)
    assert plan["complete"]
    assert len(plan["blocks"]) == 2
    # Un autre enregistrement réellement continu prime sur ces deux extraits.
    corpus[1] = corpus_of("nous parlerons")[0]
    assert len(search("nous parlerons", corpus)["blocks"]) == 1


def test_no_partial_asr_word_or_phoneme_cut():
    corpus = corpus_of("peut-être demain")
    assert search("peut être demain", corpus)["complete"]
    assert search("être", corpus)["covered_words"] == 0
    assert search("peut", corpus)["covered_words"] == 0
    assert search("dem", corpus)["covered_words"] == 0


def test_empty_and_unreasonably_long_queries():
    with pytest.raises(ValueError, match="au moins un mot"):
        search("... !", {})
    with pytest.raises(ValueError, match="250 mots"):
        search("mot " * 251, {})
    assert len(tokenize("J’aime l'école, aujourd’hui.")) == 3


def test_decomposed_unicode_matches_without_changing_display():
    phrase = "L’e\u0301cole !"
    plan = search(phrase, corpus_of("l'école"))
    assert plan["complete"]
    assert plan["blocks"][0]["text"] == phrase


def test_alternative_occurrence_changes_source_times_and_resets_offsets(service):
    plan = service.search("Demain, nous parlerons de football.")
    block = plan["blocks"][-1]
    assert len(block["occurrences"]) == 2
    before = copy.deepcopy(block)
    service.adjust(plan, 1, -40, 20)
    service.choose(plan, 1, 1)
    assert block["occurrences"][1]["start"] != before["occurrences"][0]["start"]
    assert block["start_offset_ms"] == block["end_offset_ms"] == 0


def test_optimizer_against_independent_exhaustive_oracle():
    # Compare 60 petits corpus à l'énumération de toutes les partitions du texte.
    rng = random.Random(417)
    for _ in range(60):
        sentences = [[rng.choice("abcd") for _ in range(rng.randint(1, 6))] for _ in range(3)]
        target = [rng.choice("abcdx") for _ in range(rng.randint(1, 8))]

        @lru_cache(None)
        def oracle(i):
            if i == len(target):
                return 0, 0
            options = [oracle(i + 1)]
            for end in range(i + 1, len(target) + 1):
                group = target[i:end]
                if any(any(sentence[j:j + len(group)] == group for j in range(len(sentence)))
                       for sentence in sentences):
                    covered, cuts = oracle(end)
                    options.append((len(group) + covered, cuts - 1))
            return max(options)

        plan = search(" ".join(target), corpus_of(*(" ".join(s) for s in sentences)))
        actual = plan["covered_words"], -sum(b["kind"] == "clip" for b in plan["blocks"])
        assert actual == oracle(0)
