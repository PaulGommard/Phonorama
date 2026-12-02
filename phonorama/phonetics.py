"""Alignement acoustique IPA et reconstruction à partir de vrais fragments.

eSpeak NG est invoqué avec -q : il ne produit que du texte phonétique.
Wav2Vec2 ONNX repère les phonèmes dans l'audio ; aucun découpage proportionnel
des mots, aucune synthèse audio. Les résultats restent expérimentaux.
"""

import json
import os
import re
import shutil
import subprocess
import unicodedata
import wave
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL_REPO = "onnx-community/wav2vec2-lv-60-espeak-cv-ft-ONNX"
MODEL_REVISION = "0c57084ff1713c6ab2edd62ff710176c705f2a27"
VOCAB_REPO = "facebook/wav2vec2-lv-60-espeak-cv-ft"
VOCAB_REVISION = "ae45363bf3413b374fecd9dc8bc1df0e24c3b7f4"
INDEX_VERSION = "ipa-fr-ctc-v2"
PHONE_MIN_CONFIDENCE = 0.20
WORD_MIN_CONFIDENCE = 0.45
MAX_PHONE_GAP = 0.120
MAX_INTERNAL_PAUSE = 0.650
SAMPLE_RATE = 16_000
STRIDE = 320
RECEPTIVE_FIELD = 400
MAX_ALTERNATIVES = 12
VOWELS = set("aeiouyɑɛɔœøəɐɪʊæɜʌɒɨʉɯɵɶ")
ONSETS = {tuple(cluster) for cluster in (
    "pʁ", "bʁ", "tʁ", "dʁ", "kʁ", "ɡʁ", "fʁ", "vʁ", "pl", "bl", "kl", "ɡl", "fl",
    "sp", "st", "sk", "sʃ", "ʃʁ", "spl", "spʁ", "stʁ", "skʁ",
)}


class PhoneticUnavailable(ValueError):
    pass


def require_espeak() -> str:
    executable = shutil.which("espeak-ng")
    if not executable:
        raise PhoneticUnavailable("Pour préparer les sons, installez eSpeak NG : brew install espeak-ng")
    return executable


@lru_cache(maxsize=20_000)
def phonemize(word: str) -> tuple[str, ...]:
    """Prononciation isolée française. Les liaisons ne sont pas devinées."""
    executable = require_espeak()
    try:
        result = subprocess.run([executable, "-q", "-v", "fr-fr", "--ipa", "--sep=|", "--stdin"],
                                input=word.replace("’", "'") + "\n", text=True, capture_output=True, timeout=15)
    except subprocess.TimeoutExpired as exc:
        raise PhoneticUnavailable("Conversion phonétique trop longue pour ce mot.") from exc
    if result.returncode:
        raise PhoneticUnavailable("Impossible de convertir ce mot en sons français.")
    # Les marqueurs de changement de langue ne sont pas des phonèmes.
    ipa = re.sub(r"\([^)]*\)", "", result.stdout).replace("ˈ", "").replace("ˌ", "")
    ipa = ipa.replace("\u200d", "").replace("\u0361", "")
    phones = tuple(unicodedata.normalize("NFC", p.strip("-"))
                   for p in re.split(r"[|\s]+", ipa.strip()) if p.strip("-"))
    if not phones or len(phones) > 60 or any("<" in p or ">" in p for p in phones):
        raise PhoneticUnavailable("Prononciation indisponible pour ce mot.")
    return phones


def syllabify(phones: tuple[str, ...] | list[str]) -> list[tuple[int, int]]:
    """Syllabification heuristique IPA par noyaux vocaliques et attaques françaises.

    C'est une préférence de recherche, jamais une estimation des minutages.
    """
    nuclei = [i for i, phone in enumerate(phones) if phone and phone[0] in VOWELS]
    if not nuclei:
        return [(0, len(phones))] if phones else []
    boundaries = [0]
    for left, right in zip(nuclei, nuclei[1:]):
        onset = right
        for size in range(1, min(3, right - left - 1) + 1):
            cluster = tuple(phones[right - size:right])
            if size == 1 or cluster in ONSETS or (cluster[-1] in {"j", "w", "ɥ"} and size <= 2):
                onset = right - size
        boundaries.append(onset)
    boundaries.append(len(phones))
    return list(zip(boundaries, boundaries[1:]))


def ctc_align(log_probs: np.ndarray, targets: list[int], blank=0) -> list[dict]:
    """Viterbi CTC complet : répétitions, blancs et transitions de deux états.

    Retourne les vraies trames d'émission, avec un score par phonème. Un chemin
    impossible est rejeté ; aucun minutage artificiel n'est fabriqué.
    """
    frames = len(log_probs)
    if not targets or frames < len(targets):
        raise ValueError("Audio trop court pour aligner ces phonèmes.")
    labels = np.full(2 * len(targets) + 1, blank, dtype=int)
    labels[1::2] = targets
    size = len(labels)
    previous = np.full(size, -np.inf)
    previous[0] = log_probs[0, blank]
    previous[1] = log_probs[0, targets[0]]
    back = np.zeros((frames, size), dtype=np.uint8)
    skip_allowed = np.zeros(size, dtype=bool)
    skip_allowed[2:] = (labels[2:] != blank) & (labels[2:] != labels[:-2])
    for frame in range(1, frames):
        stay = previous
        step = np.concatenate(([-np.inf], previous[:-1]))
        skip = np.concatenate(([-np.inf, -np.inf], previous[:-2]))
        skip[~skip_allowed] = -np.inf
        options = np.stack((stay, step, skip))
        back[frame] = np.argmax(options, axis=0)
        previous = np.max(options, axis=0) + log_probs[frame, labels]
    state = size - 1 if previous[-1] >= previous[-2] else size - 2
    if not np.isfinite(previous[state]):
        raise ValueError("Aucun alignement acoustique possible.")
    assigned = [[] for _ in targets]
    for frame in range(frames - 1, -1, -1):
        if state % 2:
            assigned[state // 2].append(frame)
        state -= int(back[frame, state])
    result = []
    for phone_id, positions in zip(targets, assigned):
        if not positions:
            raise ValueError("Phonème sans trame acoustique.")
        result.append({"first_frame": min(positions), "last_frame": max(positions),
                       "confidence": float(np.exp(np.max(log_probs[positions, phone_id])))})
    return result


class AcousticAligner:
    def __init__(self, cache: Path):
        self.cache = Path(cache)
        self.session = None
        self.vocab = None

    def load(self, progress=lambda ratio, message: None):
        if self.session is not None:
            return
        require_espeak()
        from huggingface_hub import hf_hub_download
        from huggingface_hub.errors import LocalEntryNotFoundError
        import onnxruntime as ort

        progress(0, "Chargement du modèle de sons (318 Mo au premier usage)…")
        options = {"repo_id": MODEL_REPO, "revision": MODEL_REVISION,
                   "filename": "onnx/model_quantized.onnx",
                   "cache_dir": str(self.cache)}
        try:
            model_path = hf_hub_download(local_files_only=True, **options)
        except LocalEntryNotFoundError:
            model_path = hf_hub_download(**options)
        vocab_options = {"repo_id": VOCAB_REPO, "revision": VOCAB_REVISION,
                         "filename": "vocab.json", "cache_dir": str(self.cache)}
        try:
            vocab_path = hf_hub_download(local_files_only=True, **vocab_options)
        except LocalEntryNotFoundError:
            vocab_path = hf_hub_download(**vocab_options)
        self.vocab = json.loads(Path(vocab_path).read_text())
        session_options = ort.SessionOptions()
        session_options.intra_op_num_threads = max(1, min(4, os.cpu_count() or 1))
        session_options.inter_op_num_threads = 1
        session_options.log_severity_level = 3
        session = ort.InferenceSession(str(model_path), session_options,
                                       providers=["CPUExecutionProvider"])
        # Publier la session seulement une fois son vocabulaire et son graphe prêts.
        self.session = session

    def emissions(self, samples: np.ndarray) -> np.ndarray:
        if self.session is None:
            self.load()
        audio = samples.astype(np.float32) / 32768
        audio = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)
        logits = self.session.run(["logits"], {"input_values": audio[None, :]})[0][0]
        logits -= np.max(logits, axis=-1, keepdims=True)
        return logits - np.log(np.exp(logits).sum(axis=-1, keepdims=True))

    def align_source(self, source: dict, words: list[dict], progress=lambda ratio, message: None) -> dict:
        """Inférence par fenêtres de 12 s, alignement de chaque mot dans sa plage ASR."""
        self.load(progress)
        from .audio import ffmpeg

        path = Path(source["audio_path"]).with_name("phonetic16k.wav")
        if not path.exists():
            temporary = path.with_name("phonetic16k.part.wav")
            ffmpeg("-i", source["audio_path"], "-ar", SAMPLE_RATE, "-ac", "1", "-c:a", "pcm_s16le", temporary)
            temporary.replace(path)
        phones, skipped, attempted = [], 0, 0
        # On ne coupe pas une unité ASR indivisible (« peut-être ») en mots fictifs.
        eligible = [w for w in words if w["can_start"] and w["can_end"]]
        groups, group = [], []
        for word in eligible:
            if group and word["end"] - group[0]["start"] > 12:
                groups.append(group)
                group = []
            group.append(word)
        if group:
            groups.append(group)
        with wave.open(str(path), "rb") as audio:
            for number, group in enumerate(groups):
                start = max(0, group[0]["start"] - .16)
                end = min(source["duration"], group[-1]["end"] + .16)
                # Un mot hallucinant de plusieurs secondes ne doit pas provoquer une grosse inférence.
                if end - start > 15:
                    skipped += len(group)
                    continue
                audio.setpos(min(round(start * SAMPLE_RATE), audio.getnframes()))
                samples = np.frombuffer(audio.readframes(round((end - start) * SAMPLE_RATE)), dtype="<i2")
                if len(samples) < RECEPTIVE_FIELD:
                    skipped += len(group)
                    continue
                emissions = self.emissions(samples)
                for word in group:
                    attempted += 1
                    try:
                        sequence = phonemize(word["norm"])
                        if any(phone not in self.vocab for phone in sequence):
                            raise ValueError("Phonème non pris en charge par le modèle.")
                        first = max(0, int((word["start"] - .12 - start) * SAMPLE_RATE / STRIDE))
                        last = min(len(emissions), int(np.ceil((word["end"] + .12 - start) * SAMPLE_RATE / STRIDE)))
                        aligned = ctc_align(emissions[first:last], [self.vocab[p] for p in sequence])
                        scores = [p["confidence"] for p in aligned]
                        if min(scores) < PHONE_MIN_CONFIDENCE or float(np.mean(scores)) < WORD_MIN_CONFIDENCE:
                            raise ValueError("Alignement acoustique trop incertain.")
                        cores = [(start + (first + p["first_frame"]) * STRIDE / SAMPLE_RATE + .0025,
                                  start + (first + p["last_frame"] + 1) * STRIDE / SAMPLE_RATE + .0025)
                                 for p in aligned]
                        if cores[0][0] < word["start"] - .10 or cores[-1][1] > word["end"] + .10:
                            raise ValueError("Alignement hors de la plage du mot.")
                        syllables = syllabify(sequence)
                        for i, (phone, core, score) in enumerate(zip(sequence, cores, scores)):
                            left = max(0, core[0] - .02)
                            right = min(source["duration"], core[1] + .02)
                            if i and core[0] - cores[i - 1][1] <= MAX_INTERNAL_PAUSE:
                                left = (cores[i - 1][1] + core[0]) / 2
                            if i + 1 < len(cores) and cores[i + 1][0] - core[1] <= MAX_INTERNAL_PAUSE:
                                right = (core[1] + cores[i + 1][0]) / 2
                            syllable = next(j for j, (a, b) in enumerate(syllables) if a <= i < b)
                            a, b = syllables[syllable]
                            phones.append({"position": len(phones), "word_position": word["position"],
                                           "word_text": word["text"], "phone_index": i, "ipa": phone,
                                           "syllable": syllable, "syllable_start": i == a, "syllable_end": i + 1 == b,
                                           "start": left, "end": right, "confidence": score})
                    except (ValueError, PhoneticUnavailable):
                        skipped += 1
                progress((number + 1) / max(1, len(groups)),
                         f"Sons : {number + 1}/{len(groups)} passages · {len(phones)} phonèmes · {skipped} mots écartés")
        return {"phones": phones, "attempted_words": attempted, "skipped_words": skipped,
                "model": MODEL_REPO, "model_revision": MODEL_REVISION, "vocab_revision": VOCAB_REVISION,
                "version": INDEX_VERSION}


class PhoneMatcher:
    def __init__(self, phones: list[dict]):
        self.starts = defaultdict(list)
        self.words = defaultdict(list)
        for phone in phones:
            self.words[(phone["source_id"], phone["word_position"])].append(phone)
        for word in self.words.values():
            word.sort(key=lambda p: p["phone_index"])
            for i, phone in enumerate(word):
                if phone["confidence"] >= PHONE_MIN_CONFIDENCE:
                    self.starts[phone["ipa"]].append((word, i))

    def reconstruct(self, text: str, sequence=None) -> dict | None:
        try:
            target = tuple(sequence) if sequence is not None else phonemize(text)
        except PhoneticUnavailable:
            return None
        syllables = syllabify(target)
        target_starts = {a for a, _ in syllables}
        target_ends = {b for _, b in syllables}
        candidates = []
        for i, phone in enumerate(target):
            choices = defaultdict(list)
            for word, first in self.starts[phone]:
                for offset in range(min(len(target) - i, len(word) - first)):
                    current = word[first + offset]
                    if current["ipa"] != target[i + offset] or current["confidence"] < PHONE_MIN_CONFIDENCE:
                        break
                    if offset and (current["phone_index"] != word[first + offset - 1]["phone_index"] + 1 or
                                   current["start"] - word[first + offset - 1]["end"] > MAX_PHONE_GAP):
                        break
                    length = offset + 1
                    kind = ("syllable" if i in target_starts and i + length in target_ends
                            and word[first]["syllable_start"] and current["syllable_end"] else "phoneme")
                    selected = word[first:first + length]
                    confidence = min(p["confidence"] for p in selected)
                    choices[(length, kind)].append({
                        "source_id": current["source_id"], "first_word": current["word_position"],
                        "last_word": current["word_position"], "source_word": current["word_text"],
                        "start": selected[0]["start"], "end": current["end"],
                        "first_phone": selected[0]["position"], "last_phone": current["position"],
                        "ipa": list(target[i:i + length]), "confidence": confidence,
                    })
            for occurrences in choices.values():
                occurrences.sort(key=lambda p: (-p["confidence"], p["source_id"], p["start"]))
                del occurrences[MAX_ALTERNATIVES:]
            candidates.append(choices)
        # Coût : sons isolés de secours, nombre de coupes, incertitude acoustique.
        count = len(target)
        scores = [None] * (count + 1)
        scores[count] = (0, 0, 0.0)
        selected = [None] * count
        for i in range(count - 1, -1, -1):
            for (length, kind), occurrences in sorted(candidates[i].items(), key=lambda item: -item[0][0]):
                tail = scores[i + length]
                if tail is None:
                    continue
                score = (tail[0] + (length if kind == "phoneme" else 0), tail[1] + 1,
                         tail[2] + 1 - occurrences[0]["confidence"])
                if scores[i] is None or score < scores[i]:
                    scores[i], selected[i] = score, (length, kind, occurrences)
        if scores[0] is None:
            return None
        fragments, i = [], 0
        while i < count:
            length, kind, occurrences = selected[i]
            fragments.append({"kind": "clip", "unit": kind, "ipa": list(target[i:i + length]),
                              "phone_start": i, "phone_end": i + length, "padding_seconds": 0,
                              "occurrences": occurrences, "occurrence_index": 0,
                              "start_offset_ms": 0, "end_offset_ms": 0})
            i += length
        return {"kind": "reconstructed", "text": text, "ipa": list(target),
                "syllables": [list(target[a:b]) for a, b in syllables],
                "fragments": fragments, "selected_fragment": 0, "approved": False,
                "method": "syllables" if not scores[0][0] else "phonemes",
                "alignment_version": INDEX_VERSION}


def apply_fallback(plan: dict, matcher: PhoneMatcher, enabled=True) -> dict:
    from .text import tokenize
    if not enabled:
        return plan
    tokens = tokenize(plan["phrase"])
    blocks = []
    rebuilt = 0
    for block in plan["blocks"]:
        if block["kind"] != "missing":
            blocks.append(block)
            continue
        for i in range(block["token_start"], block["token_end"]):
            first = 0 if i == 0 else tokens[i].char_start
            last = tokens[i + 1].char_start if i + 1 < len(tokens) else len(plan["phrase"])
            text = plan["phrase"][first:last].strip()
            reconstructed = matcher.reconstruct(tokens[i].norm)
            if reconstructed:
                reconstructed.update(text=text, token_start=i, token_end=i + 1)
                blocks.append(reconstructed)
                rebuilt += 1
            elif blocks and blocks[-1]["kind"] == "missing" and blocks[-1]["token_end"] == i:
                previous = blocks[-1]
                previous["token_end"] = i + 1
                char_start = 0 if previous["token_start"] == 0 else tokens[previous["token_start"]].char_start
                previous["text"] = plan["phrase"][char_start:last].strip()
            else:
                blocks.append({"kind": "missing", "text": text, "token_start": i, "token_end": i + 1})
    plan["blocks"] = blocks
    plan["covered_words"] += rebuilt
    plan["reconstructed_words"] = rebuilt
    plan["complete"] = plan["covered_words"] == plan["total_words"]
    plan["selected"] = next((i for i, b in enumerate(blocks) if b["kind"] == "reconstructed"), plan["selected"])
    return plan


def editable_clip(block: dict) -> dict:
    return block["fragments"][block["selected_fragment"]] if block["kind"] == "reconstructed" else block


def pending_approvals(plan: dict) -> int:
    return sum(b["kind"] == "reconstructed" and not b.get("approved", False) for b in plan["blocks"])


def can_export(plan: dict) -> bool:
    return plan["complete"] and pending_approvals(plan) == 0
