"""Crée une démo reproductible, sans vidéo tierce ni modèle de transcription.

Les sons sont des tonalités, volontairement pas de la parole. Les minutages sont
injectés uniquement par cet outil de test, jamais par le parcours utilisateur.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from phonorama.audio import RATE, write_wav
from phonorama.service import Phonorama


class FixtureTranscriber:
    def __init__(self, words):
        self.words = words
        self.calls = 0

    def transcribe(self, path, duration, progress):
        self.calls += 1
        progress(1, "Fixture : transcription contrôlée")
        return self.words


def populate(root: Path) -> Phonorama:
    spec = json.loads((Path(__file__).resolve().parent.parent / "tests/fixtures/transcripts.json").read_text())
    inputs = root / "fixture-inputs"
    inputs.mkdir(parents=True, exist_ok=True)
    service = Phonorama(root, model_name="fixture-controlled")
    for item in spec["sources"]:
        path = inputs / f"{item['name']}.wav"
        t = np.arange(round(item["duration"] * RATE)) / RATE
        # Le changement de fréquence aide à distinguer les occurrences dans les tests.
        frequency = item["frequency"] + np.where(t > 4, 110, 0)
        samples = np.rint(3000 * np.sin(2 * np.pi * frequency * t)).astype("<i2")
        write_wav(path, [samples])
        service.transcriber = FixtureTranscriber(item["words"])
        service.index_file(path, item["name"])
    return service


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path(".checks/fixture"))
    args = parser.parse_args()
    app = populate(args.data_dir)
    print(f"Fixture créée dans {app.store.root} — tonalités, pas de parole.")
    print(f"python app.py --data-dir '{args.data_dir}'")
