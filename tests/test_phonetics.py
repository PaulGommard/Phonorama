import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from phonorama.audio import FADE, RATE, read_slice
from phonorama.matching import search
from phonorama.phonetics import (PhoneMatcher, apply_fallback, can_export,
                                 ctc_align, phonemize, syllabify)
from phonorama.service import Phonorama
from scripts.create_phonetic_fixture import populate
from test_matching import corpus_of


@pytest.fixture
def phonetic_app(tmp_path, monkeypatch):
    app = populate(tmp_path)
    pronunciations = {"château": ("ʃ", "a", "t", "o"), "chatte": ("ʃ", "a", "t"),
                      "fête": ("f", "ɛ", "t"), "licorne": ("l", "i", "k", "ɔ", "ʁ", "n")}
    monkeypatch.setattr("phonorama.phonetics.phonemize", lambda word: pronunciations[word])
    return app


def test_ctc_respects_blanks_repeated_phones_and_non_uniform_positions():
    probabilities = np.full((8, 3), .01)
    path = [0, 0, 1, 0, 0, 1, 0, 0]
    probabilities[np.arange(8), path] = .98
    aligned = ctc_align(np.log(probabilities), [1, 1])
    assert [(p["first_frame"], p["last_frame"]) for p in aligned] == [(2, 2), (5, 5)]
    assert aligned[0]["confidence"] == pytest.approx(.98)
    with pytest.raises(ValueError, match="Aucun alignement"):
        ctc_align(np.log(np.array([[.1, .9], [.1, .9]])), [1, 1])
    with pytest.raises(ValueError, match="trop court"):
        ctc_align(np.zeros((0, 3)), [1])


def test_french_syllabification_keeps_onsets_and_nasal_vowels():
    assert syllabify(["ʃ", "a", "t", "o"]) == [(0, 2), (2, 4)]
    assert syllabify(["b", "ɔ̃", "ʒ", "u", "ʁ"]) == [(0, 2), (2, 5)]
    assert syllabify(["a", "p", "ʁ", "ɛ"]) == [(0, 1), (1, 4)]
    assert syllabify(["s"]) == [(0, 1)]


@pytest.mark.skipif(not shutil.which("espeak-ng"), reason="eSpeak NG facultatif pour les tests unitaires")
def test_real_french_phonemization_does_not_drop_the_last_letter():
    # Régression : eSpeak --stdin requiert le saut de ligne terminal.
    assert phonemize("château") == ("ʃ", "a", "t", "o")
    assert phonemize("bateau") == ("b", "a", "t", "o")
    assert phonemize("bonjour")[-1] == "ʁ"
    assert phonemize("le") == ("l", "ə")


def test_chateau_is_two_real_syllables_not_a_proportional_word_cut(phonetic_app):
    app = phonetic_app
    original = app.search("Le château est joli.", allow_reconstruction=False)
    plan = app.search("Le château est joli.")
    assert original["covered_words"] == 3 and not original["complete"]
    assert plan["covered_words"] == 4 and plan["complete"]
    rebuilt = plan["blocks"][1]
    assert rebuilt["kind"] == "reconstructed" and rebuilt["method"] == "syllables"
    assert [f["ipa"] for f in rebuilt["fragments"]] == [["ʃ", "a"], ["t", "o"]]
    assert [f["occurrences"][0]["source_word"] for f in rebuilt["fragments"]] == ["chapeau", "bateau"]
    assert all(f["unit"] == "syllable" for f in rebuilt["fragments"])
    assert rebuilt["text"] == "château" and not rebuilt["approved"]
    assert not can_export(plan)


def test_whole_words_win_even_when_phonetic_units_exist(phonetic_app):
    matcher = PhoneMatcher(phonetic_app.store.phone_corpus())
    original = search("Le château est joli.", corpus_of("Le château est joli"))
    plan = apply_fallback(original, matcher)
    assert len(plan["blocks"]) == 1 and plan["blocks"][0]["kind"] == "clip"
    assert plan["complete"] and plan["reconstructed_words"] == 0 and can_export(plan)


def test_phoneme_fallback_and_honest_failure_if_one_sound_is_missing(phonetic_app):
    plan = phonetic_app.search("chatte")
    assert plan["complete"]
    assert plan["blocks"][0]["method"] == "phonemes"
    assert any(f["unit"] == "phoneme" for f in plan["blocks"][0]["fragments"])
    missing = phonetic_app.search("fête")
    assert not missing["complete"] and missing["blocks"][0]["kind"] == "missing"


def test_reconstruction_can_be_disabled(phonetic_app):
    plan = phonetic_app.search("château", allow_reconstruction=False)
    assert not plan["complete"]
    assert plan["blocks"][0]["kind"] == "missing"


def test_low_confidence_incomplete_sequences_and_large_gaps_are_rejected(phonetic_app):
    phones = phonetic_app.store.phone_corpus()
    for phone in phones:
        if phone["ipa"] == "t":
            phone["confidence"] = .01
    assert PhoneMatcher(phones).reconstruct("château") is None
    phones = phonetic_app.store.phone_corpus()
    matcher = PhoneMatcher(phones)
    for word in matcher.words.values():
        for phone in word:
            if phone["ipa"] == "o":
                phone["start"] += 1
                phone["end"] += 1
    plan = matcher.reconstruct("château")
    # Les sons peuvent encore être prélevés individuellement, mais pas en un faux bloc continu /to/.
    assert plan and not any(f["ipa"] == ["t", "o"] for f in plan["fragments"])


def test_export_requires_approval_and_records_every_real_adjusted_fragment(phonetic_app):
    app = phonetic_app
    plan = app.search("Le château est joli.")
    preview = app.renderer.render(plan)
    assert preview["wav"] is None and preview["json"] is None
    with pytest.raises(ValueError, match="validez chaque mot"):
        app.renderer.export(plan)
    app.adjust(plan, 1, -20, 20)
    app.approve(plan, 1, True)
    rendered = app.renderer.export(plan)
    manifest = json.loads(Path(rendered["json"]).read_text())
    word = manifest["blocks"][1]
    assert manifest["format_version"] == 2 and manifest["contains_reconstructed_words"]
    assert manifest["export_ready"] and word["approved_by_user"]
    assert word["fragments"][0]["used"]["requested_start_offset_ms"] == -20
    assert word["fragments"][0]["used"]["requested_end_offset_ms"] == 20
    samples = read_slice(Path(rendered["wav"]), 0, manifest["blocks"][-1]["output_end_sample"])
    for fragment in word["fragments"]:
        used = fragment["used"]
        source = app.store.source(fragment["source"]["id"])
        expected = read_slice(Path(source["audio_path"]), used["start_sample"], used["end_sample"])
        actual = samples[fragment["output_start_sample"]:fragment["output_end_sample"]]
        edge = round(FADE * RATE)
        np.testing.assert_array_equal(actual[edge:-edge], expected[edge:-edge])
    tags = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format_tags",
                                               "-of", "json", rendered["wav"]]))["format"]["tags"]
    assert "mots reconstruits" in tags["comment"]


def test_changing_a_fragment_occurrence_or_bounds_revokes_approval(phonetic_app):
    app = phonetic_app
    plan = app.search("château")
    block = plan["blocks"][0]
    app.approve(plan, 0, True)
    before = app.renderer.export(plan)
    assert len(block["fragments"][0]["occurrences"]) == 2
    app.choose(plan, 0, 1)
    assert not block["approved"] and not can_export(plan)
    app.approve(plan, 0, True)
    after = app.renderer.export(plan)
    assert Path(before["wav"]).read_bytes() != Path(after["wav"]).read_bytes()
    block["selected_fragment"] = 1
    app.adjust(plan, 0, -20, 20)
    assert not block["approved"]
    assert block["fragments"][0]["start_offset_ms"] == 0
    assert block["fragments"][1]["start_offset_ms"] == -20


def test_missing_words_still_block_export_after_other_words_are_approved(phonetic_app):
    plan = phonetic_app.search("château fête")
    phonetic_app.approve(plan, 0, True)
    assert not plan["complete"] and not can_export(plan)
    with pytest.raises(ValueError, match="mots manquants"):
        phonetic_app.renderer.export(plan)


def test_rebuilt_word_and_selected_fragment_have_separate_auditions(phonetic_app):
    block = phonetic_app.search("château")["blocks"][0]
    renderer = phonetic_app.renderer
    word = renderer.audition(block)
    isolated = renderer.audition(block["fragments"][0])
    context = renderer.audition(block, .6)
    assert len({word, isolated, context}) == 3
    assert all(Path(path).is_file() for path in (word, isolated, context))


def test_phone_index_persists_in_new_process_and_preparation_is_deduplicated(phonetic_app):
    app = phonetic_app
    command = [sys.executable, "-c", """
import json,sys
from phonorama.service import Phonorama
app=Phonorama(sys.argv[1])
print(json.dumps({'phones':len(app.store.phone_corpus()),'indexes':len(app.store.phonetic_status())}))
""", str(app.store.root)]
    persisted = json.loads(subprocess.check_output(command, text=True))
    assert persisted == {"phones": 16, "indexes": 2}

    class MustNotAlign:
        def align_source(self, *args):
            raise AssertionError("Le modèle ne doit pas être relancé")

    reopened = Phonorama(app.store.root, aligner=MustNotAlign())
    diagnostics, reused = reopened.prepare_phonetics(app.store.sources()[0]["id"])
    assert reused and diagnostics["phone_count"] == 8


def test_failed_old_or_changed_indexes_are_not_reused(phonetic_app):
    app = phonetic_app
    first = app.store.sources()[0]
    app.store.set_phonetic_status(first["id"], "indexing")
    app.store.recover_interrupted()
    assert app.store.phonetic_status()[first["id"]]["status"] == "error"
    assert all(p["source_id"] != first["id"] for p in app.store.phone_corpus())
    second = app.store.sources()[1]
    with app.store.connect() as db:
        db.execute("UPDATE phonetic_indexes SET version='old' WHERE source_id=?", (second["id"],))
    assert not app.store.phone_corpus()
    app.store.save_transcription(second["id"], second["duration"],
                                 [{"word": "Bonjour", "start": .1, "end": .9}], "fixture")
    assert second["id"] not in app.store.phonetic_status()
