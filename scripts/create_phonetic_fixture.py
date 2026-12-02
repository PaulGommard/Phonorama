"""Fixture V2 : tonalités et alignements IPA contrôlés, aucun modèle téléchargé."""

import argparse
from pathlib import Path

import numpy as np

from phonorama.audio import RATE, write_wav
from phonorama.phonetics import INDEX_VERSION, syllabify
from phonorama.service import Phonorama


class FixtureTranscriber:
    def __init__(self, words):
        self.words = words

    def transcribe(self, path, duration, progress):
        return self.words


def populate(root: Path) -> Phonorama:
    app = Phonorama(root, model_name="fixture-controlled-words")
    for name, noun, ipa, frequency in [
        ("Source chapeau", "chapeau", ["ʃ", "a", "p", "o"], 260),
        ("Source bateau", "bateau", ["b", "a", "t", "o"], 390),
    ]:
        inputs = root / "fixture-inputs"
        inputs.mkdir(parents=True, exist_ok=True)
        path = inputs / f"{name}.wav"
        t = np.arange(4 * RATE) / RATE
        signal = np.rint(3000 * np.sin(2 * np.pi * (frequency + np.where(t > 2, 100, 0)) * t)).astype("<i2")
        write_wav(path, [signal])
        last = "joli." if noun == "chapeau" else "rouge."
        raw = [{"word": "Le", "start": .1, "end": .25},
               {"word": noun, "start": .3, "end": .9},
               {"word": "est", "start": 1., "end": 1.1},
               {"word": last, "start": 1.2, "end": 1.7},
               {"word": noun, "start": 2.3, "end": 2.9}]
        app.transcriber = FixtureTranscriber(raw)
        source, _ = app.index_file(path, name)
        phones = []
        syllables = syllabify(ipa)
        for word_position, start in [(1, .3), (4, 2.3)]:
            for i, phone in enumerate(ipa):
                syllable = next(j for j, (a, b) in enumerate(syllables) if a <= i < b)
                a, b = syllables[syllable]
                phones.append({"position": len(phones), "word_position": word_position, "word_text": noun,
                               "phone_index": i, "ipa": phone, "syllable": syllable,
                               "syllable_start": i == a, "syllable_end": i + 1 == b,
                               "start": start + .15 * i, "end": start + .15 * (i + 1), "confidence": .95})
        app.store.save_phones(source["id"], {"phones": phones, "version": INDEX_VERSION,
                                            "model": "fixture-controlled-phones", "attempted_words": 2,
                                            "skipped_words": 0})
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path(".checks/phonetic-fixture"))
    args = parser.parse_args()
    app = populate(args.data_dir)
    print(f"Fixture phonétique : {app.store.root} — tonalités, pas de parole.")
    print("Phrase : Le château est joli.")
