"""Indexation réelle CPU d'un fichier local, avec le modèle faster-whisper."""

import argparse
import json
from pathlib import Path

from phonorama.service import Phonorama


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--data-dir", type=Path, default=Path(".checks/transcription"))
    parser.add_argument("--model", default="base")
    parser.add_argument("--phrase", help="Phrase à recomposer après transcription ; sinon toute la transcription.")
    args = parser.parse_args()
    service = Phonorama(args.data_dir, model_name=args.model)
    source, reused = service.index_file(args.audio, args.audio.stem,
                                        lambda ratio, message: print(f"{ratio:.0%} {message}", flush=True))
    plan = service.search(args.phrase or source["transcript"])
    rendered = service.renderer.render(plan)
    restarted = Phonorama(args.data_dir, model_name=args.model)
    persisted = restarted.search(plan["phrase"])
    _, duplicate = restarted.index_file(args.audio)
    result = {"input": str(args.audio), "model": args.model, "device": "cpu", "compute_type": "int8",
              "transcript": source["transcript"], "phrase": plan["phrase"],
              "covered_words": plan["covered_words"], "total_words": plan["total_words"],
              "complete": plan["complete"], "reused_initial": reused,
              "duplicate_skipped": duplicate,
              "persisted_after_reopen": persisted["covered_words"] == plan["covered_words"],
              "rendered": rendered}
    output = service.store.root / "smoke-result.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2))
