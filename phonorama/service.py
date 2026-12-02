"""Parcours métier partagé par l'interface et les vérifications."""

import hashlib
import os
import shutil
import threading
from pathlib import Path

from .audio import Renderer, normalize
from .matching import choose_occurrence, search
from .phonetics import (INDEX_VERSION, AcousticAligner, PhoneMatcher, apply_fallback, editable_clip)
from .store import Store

FORMATS = {".mp4", ".mov", ".wav", ".mp3"}


class WhisperTranscriber:
    def __init__(self, root: Path, model_name="base"):
        self.root, self.model_name = root, model_name
        self._model = None

    def transcribe(self, path: Path, duration: float, progress):
        if self._model is None:
            progress(0, "Chargement du modèle français (téléchargement au premier usage)…")
            from faster_whisper import WhisperModel
            from huggingface_hub.errors import LocalEntryNotFoundError
            options = {"device": "cpu", "compute_type": "int8",
                       "cpu_threads": max(1, min(4, os.cpu_count() or 1)),
                       "download_root": str(self.root / "models")}
            try:
                self._model = WhisperModel(self.model_name, local_files_only=True, **options)
            except LocalEntryNotFoundError:
                self._model = WhisperModel(self.model_name, **options)
        progress(0.02, "Transcription française sur CPU…")
        segments, _ = self._model.transcribe(str(path), language="fr", word_timestamps=True,
                                             beam_size=5, vad_filter=True,
                                             condition_on_previous_text=False)
        words = []
        for segment in segments:
            words.extend({"word": w.word, "start": w.start, "end": w.end,
                          "probability": w.probability} for w in segment.words or [])
            progress(min(0.99, segment.end / duration), "Transcription française sur CPU…")
        return words


class Phonorama:
    def __init__(self, root: str | Path, model_name="base", transcriber=None, aligner=None):
        self.store = Store(root)
        self.renderer = Renderer(self.store)
        self.transcriber = transcriber or WhisperTranscriber(self.store.root, model_name)
        self.model_name = model_name
        self.aligner = aligner or AcousticAligner(self.store.root / "models" / "phonetics")
        self._index_lock = threading.Lock()

    def index_file(self, path: str | Path, name="", progress=lambda ratio, message: None) -> tuple[dict, bool]:
        path = Path(path)
        if path.suffix.lower() not in FORMATS:
            raise ValueError("Formats acceptés : MP4, MOV, WAV et MP3.")
        if not path.is_file():
            raise ValueError("Le fichier importé est introuvable.")
        with self._index_lock:
            progress(0, "Vérification du fichier…")
            digest = hashlib.sha256()
            with path.open("rb") as file:
                for chunk in iter(lambda: file.read(1024 * 1024), b""):
                    digest.update(chunk)
            sha = digest.hexdigest()
            existing = self.store.by_hash(sha)
            display_name = name.strip()[:160] or (existing["name"] if existing else path.stem)
            if existing and existing["status"] == "ready":
                self.store.rename(existing["id"], display_name)
                progress(1, "Déjà indexé : transcription conservée.")
                return self.store.source(existing["id"]), True
            directory = self.store.root / "sources" / sha
            directory.mkdir(parents=True, exist_ok=True)
            original = directory / ("original" + path.suffix.lower())
            audio = directory / "audio.wav"
            if existing:
                original = Path(existing["original_path"])
            if not original.exists():
                temporary = original.with_suffix(".part")
                shutil.copyfile(path, temporary)
                temporary.replace(original)
            source = self.store.register(sha, display_name, existing["original_name"] if existing else path.name,
                                         original, audio)
            self.store.set_status(source["id"], "indexing")
            try:
                progress(0.01, "Extraction de la piste audio…")
                duration = normalize(original, audio)
                words = self.transcriber.transcribe(audio, duration, progress)
                self.store.save_transcription(source["id"], duration, words, self.model_name)
            except Exception as exc:
                self.store.set_status(source["id"], "error", str(exc))
                raise
            progress(1, "Indexation terminée.")
            return self.store.source(source["id"]), False

    def prepare_phonetics(self, source_id: int, progress=lambda ratio, message: None) -> tuple[dict, bool]:
        with self._index_lock:
            source = self.store.source(source_id)
            if source["status"] != "ready":
                raise ValueError("Indexez d’abord les mots de cette source.")
            existing = self.store.phonetic_status().get(source_id)
            if existing and existing["status"] == "ready" and existing["version"] == INDEX_VERSION:
                progress(1, "Sons déjà préparés : alignement conservé.")
                return existing["diagnostics"], True
            self.store.set_phonetic_status(source_id, "indexing")
            try:
                result = self.aligner.align_source(source, self.store.words(source_id), progress)
                self.store.save_phones(source_id, result)
            except Exception as exc:
                self.store.set_phonetic_status(source_id, "error", str(exc))
                raise
            progress(1, "Syllabes et sons préparés.")
            return self.store.phonetic_status()[source_id]["diagnostics"], False

    def search(self, phrase: str, allow_reconstruction=True) -> dict:
        plan = search(phrase, self.store.corpus())
        phones = self.store.phone_corpus() if allow_reconstruction and not plan["complete"] else []
        if phones:
            apply_fallback(plan, PhoneMatcher(phones))
        statuses = self.store.phonetic_status()
        plan["phonetic_sources_ready"] = sum(item["status"] == "ready" and item["version"] == INDEX_VERSION
                                             for item in statuses.values())
        plan["reconstruction_enabled"] = allow_reconstruction
        return plan

    def choose(self, plan: dict, block_index: int, occurrence_index: int):
        block = plan["blocks"][block_index]
        if block["kind"] == "reconstructed":
            clip = editable_clip(block)
            choose_occurrence({"blocks": [clip]}, 0, occurrence_index)
            block["approved"] = False
        else:
            choose_occurrence(plan, block_index, occurrence_index)

    def adjust(self, plan: dict, block_index: int, start_ms: float, end_ms: float):
        parent = plan["blocks"][block_index]
        block = editable_clip(parent)
        if block["kind"] != "clip":
            raise ValueError("Un mot manquant n'a pas de coupe à ajuster.")
        block["start_offset_ms"] = round(float(start_ms or 0) / 20) * 20
        block["end_offset_ms"] = round(float(end_ms or 0) / 20) * 20
        if parent["kind"] == "reconstructed":
            parent["approved"] = False

    def approve(self, plan: dict, block_index: int, approved: bool):
        block = plan["blocks"][block_index]
        if block["kind"] != "reconstructed":
            raise ValueError("Ce bloc n'est pas un mot reconstruit.")
        block["approved"] = bool(approved)
