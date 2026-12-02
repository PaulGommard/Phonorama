"""Extraction FFmpeg, coupes PCM à l'échantillon, fondus sans raccourcissement."""

import hashlib
import json
import shutil
import subprocess
import wave
from pathlib import Path

import numpy as np

from .phonetics import can_export, editable_clip, pending_approvals

RATE = 48_000
LABEL = "Montage audio recomposé"
PADDING = 0.020
FADE = 0.003
MISSING_PAUSE = 0.250


def require_ffmpeg():
    for command in ("ffmpeg", "ffprobe"):
        if not shutil.which(command):
            raise RuntimeError(f"{command} est introuvable. Sur macOS : brew install ffmpeg")


def ffmpeg(*args):
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                       check=True, capture_output=True)
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace")[-1200:]
        raise ValueError(f"FFmpeg n'a pas pu traiter le fichier : {detail}") from exc


def normalize(source: Path, output: Path) -> float:
    require_ffmpeg()
    temporary = output.with_name("audio.part.wav")
    ffmpeg("-i", source, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", RATE,
           "-c:a", "pcm_s16le", temporary)
    with wave.open(str(temporary), "rb") as audio:
        duration = audio.getnframes() / audio.getframerate()
    if duration <= 0:
        raise ValueError("Ce fichier ne contient aucun audio exploitable.")
    temporary.replace(output)
    return duration


def bounds(block: dict, source: dict) -> dict:
    occurrence = block["occurrences"][block["occurrence_index"]]
    duration = source["duration"]
    padding = block.get("padding_seconds", PADDING)
    base_start = max(0.0, occurrence["start"] - padding)
    base_end = min(duration, occurrence["end"] + padding)
    # Les offsets sont des entiers de 20 ms ; les limites physiques ont priorité.
    start_delta = round(float(block.get("start_offset_ms", 0)) / 20) * 20
    end_delta = round(float(block.get("end_offset_ms", 0)) / 20) * 20
    min_length = min(0.020, duration)
    end = min(duration, max(min_length, base_end + end_delta / 1000))
    start = min(max(0.0, base_start + start_delta / 1000), end - min_length)
    start_sample = max(0, round(start * RATE))
    end_sample = min(round(duration * RATE), max(start_sample + 1, round(end * RATE)))
    return {"start": start_sample / RATE, "end": end_sample / RATE,
            "start_sample": start_sample, "end_sample": end_sample,
            "base_start": base_start, "base_end": base_end,
            "requested_start_offset_ms": start_delta, "requested_end_offset_ms": end_delta,
            "effective_start_offset_ms": round((start_sample / RATE - base_start) * 1000, 3),
            "effective_end_offset_ms": round((end_sample / RATE - base_end) * 1000, 3)}


def read_slice(path: Path, first: int, last: int) -> np.ndarray:
    with wave.open(str(path), "rb") as audio:
        if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Le cache audio doit être un WAV PCM 48 kHz mono 16 bits.")
        audio.setpos(min(first, audio.getnframes()))
        return np.frombuffer(audio.readframes(last - first), dtype="<i2").copy()


def fade(samples: np.ndarray) -> np.ndarray:
    size = min(round(FADE * RATE), len(samples) // 2)
    if size:
        samples[:size] = np.rint(samples[:size] * np.linspace(0, 1, size)).astype("<i2")
        samples[-size:] = np.rint(samples[-size:] * np.linspace(1, 0, size)).astype("<i2")
    return samples


def write_wav(path: Path, parts):
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(RATE)
        for samples in parts:
            output.writeframes(samples.astype("<i2", copy=False).tobytes())


class Renderer:
    def __init__(self, store):
        self.store = store
        self.root = store.root / "renders"
        self.root.mkdir(exist_ok=True)

    def clip(self, block: dict) -> tuple[np.ndarray, dict]:
        occurrence = block["occurrences"][block["occurrence_index"]]
        source = self.store.source(occurrence["source_id"])
        used = bounds(block, source)
        samples = fade(read_slice(Path(source["audio_path"]), used["start_sample"], used["end_sample"]))
        entry = {"type": "clip", "text": block.get("text", ""),
                 "source": {"id": source["id"], "name": source["name"],
                            "original_filename": source["original_name"], "sha256": source["sha256"],
                            "stored_original": str(Path(source["original_path"]).relative_to(self.store.root))},
                 "transcription_start": occurrence["start"], "transcription_end": occurrence["end"],
                 "source_first_word": occurrence["first_word"], "source_last_word": occurrence["last_word"],
                 "occurrence_index": block["occurrence_index"], "used": used}
        if "unit" in block:
            index = self.store.phonetic_status().get(source["id"], {}).get("diagnostics", {})
            entry.update(unit=block["unit"], ipa=block["ipa"], source_word=occurrence["source_word"],
                         source_first_phone=occurrence["first_phone"], source_last_phone=occurrence["last_phone"],
                         alignment_confidence=occurrence["confidence"], padding_seconds=0,
                         alignment_start=occurrence["start"], alignment_end=occurrence["end"])
            entry["alignment"] = {key: index[key] for key in ("model", "model_revision", "vocab_revision", "version")
                                  if key in index}
        return samples, entry

    def block_audio(self, block: dict, cursor=0) -> tuple[np.ndarray, dict]:
        if block["kind"] == "missing":
            samples = np.zeros(round(MISSING_PAUSE * RATE), dtype="<i2")
            entry = {"type": "missing", "text": block["text"],
                     "replacement": "silence", "pause_seconds": MISSING_PAUSE}
        elif block["kind"] == "reconstructed":
            parts, fragments, position = [], [], cursor
            for fragment in block["fragments"]:
                samples, metadata = self.clip(fragment)
                metadata.update(output_start_sample=position, output_end_sample=position + len(samples),
                                output_start_seconds=position / RATE,
                                output_end_seconds=(position + len(samples)) / RATE)
                position += len(samples)
                parts.append(samples)
                fragments.append(metadata)
            samples = np.concatenate(parts)
            entry = {"type": "reconstructed", "text": block["text"], "ipa": block["ipa"],
                     "syllables": block["syllables"], "method": block["method"],
                     "approved_by_user": block.get("approved", False), "experimental": True,
                     "alignment_version": block["alignment_version"], "fragments": fragments}
        else:
            samples, entry = self.clip(block)
        return samples, entry

    def render(self, plan: dict) -> dict:
        # L'occurrence et les offsets entrent dans l'identité : aucun ancien lecteur réutilisé.
        render_plan = {key: value for key, value in plan.items() if key != "selected"}
        export_ready = can_export(plan)
        signature = hashlib.sha256(json.dumps(render_plan, sort_keys=True).encode()).hexdigest()[:20]
        directory = self.root / plan["id"] / signature
        directory.mkdir(parents=True, exist_ok=True)
        filename = "montage.wav" if export_ready else ("apercu-a-valider.wav" if plan["complete"] else "apercu-incomplet.wav")
        preview = directory / filename
        manifest = directory / "montage.json"
        if not preview.exists() or not manifest.exists():
            parts, entries, cursor = [], [], 0
            for block in plan["blocks"]:
                samples, entry = self.block_audio(block, cursor)
                entry.update(token_start=block["token_start"], token_end=block["token_end"],
                             output_start_sample=cursor, output_end_sample=cursor + len(samples),
                             output_start_seconds=cursor / RATE,
                             output_end_seconds=(cursor + len(samples)) / RATE)
                parts.append(samples)
                entries.append(entry)
                cursor += len(samples)
            raw = directory / "pcm.wav"
            write_wav(raw, parts)
            comment = LABEL
            if not plan["complete"]:
                comment += " — aperçu incomplet ; mots absents remplacés par du silence"
            elif not export_ready:
                comment += " — reconstruction expérimentale à valider"
            if any(b["kind"] == "reconstructed" for b in plan["blocks"]):
                comment += " ; contient des mots reconstruits par syllabes ou phonèmes"
            temporary = directory / "tagged.part.wav"
            ffmpeg("-i", raw, "-c:a", "copy", "-metadata", f"title={LABEL}",
                   "-metadata", f"comment={comment}", "-metadata", "artist=Phonorama", temporary)
            temporary.replace(preview)
            raw.unlink()
            manifest.write_text(json.dumps({
                "format_version": 2, "label": LABEL, "phrase": plan["phrase"],
                "complete": plan["complete"], "created_at": plan["created_at"],
                "export_ready": export_ready, "pending_reconstruction_approvals": pending_approvals(plan),
                "contains_reconstructed_words": any(b["kind"] == "reconstructed" for b in plan["blocks"]),
                "audio": {"sample_rate": RATE, "channels": 1, "codec": "pcm_s16le",
                          "duration_seconds": cursor / RATE},
                "cut_fade_seconds": FADE, "automatic_padding_seconds": PADDING,
                "max_continuous_pause_seconds": plan["max_pause_seconds"],
                "missing_pause_seconds": MISSING_PAUSE, "blocks": entries,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"preview": str(preview), "wav": str(preview) if export_ready else None,
                "json": str(manifest) if export_ready else None}

    def export(self, plan: dict) -> dict:
        if not plan["complete"]:
            raise ValueError("Export final désactivé : la phrase contient des mots manquants.")
        if pending_approvals(plan):
            raise ValueError("Écoutez et validez chaque mot reconstruit avant l’export final.")
        return self.render(plan)

    def audition(self, block: dict, context=0.0) -> str | None:
        if block["kind"] == "missing":
            return None
        if block["kind"] == "reconstructed":
            if context:
                return self.audition(editable_clip(block), context)
            signature = hashlib.sha256(json.dumps(block, sort_keys=True).encode()).hexdigest()[:24]
            directory = self.root / "auditions"
            directory.mkdir(exist_ok=True)
            path = directory / f"word-{signature}.wav"
            if not path.exists():
                samples, _ = self.block_audio(block)
                write_wav(path, [samples])
            return str(path)
        occurrence = block["occurrences"][block["occurrence_index"]]
        source = self.store.source(occurrence["source_id"])
        used = bounds(block, source)
        first = max(0, used["start_sample"] - round(context * RATE))
        last = min(round(source["duration"] * RATE), used["end_sample"] + round(context * RATE))
        key = hashlib.sha256(f"{source['sha256']}:{first}:{last}".encode()).hexdigest()[:24]
        directory = self.root / "auditions"
        directory.mkdir(exist_ok=True)
        path = directory / f"{key}.wav"
        if not path.exists():
            write_wav(path, [fade(read_slice(Path(source["audio_path"]), first, last))])
        return str(path)
