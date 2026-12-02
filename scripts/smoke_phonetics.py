"""Vérification réelle des modèles sur un enregistrement local, sans vidéo tierce."""

import argparse
import json
import time
from pathlib import Path

from phonorama.phonetics import AcousticAligner, can_export
from phonorama.service import Phonorama, WhisperTranscriber


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path)
    parser.add_argument("--data-dir", type=Path, default=Path(".checks/phonetic-spoken/index"))
    parser.add_argument("--cache-root", type=Path, default=Path("data"))
    parser.add_argument("--phrase", default="Le château est joli.")
    args = parser.parse_args()
    app = Phonorama(args.data_dir, transcriber=WhisperTranscriber(args.cache_root),
                    aligner=AcousticAligner(args.cache_root / "models/phonetics"))
    report_progress = lambda value, message: print(f"{value:.0%} {message}", flush=True)
    source, reused = app.index_file(args.audio, "Parole de test V2", report_progress)
    original = app.search(args.phrase, allow_reconstruction=False)
    started = time.perf_counter()
    diagnostics, cached = app.prepare_phonetics(source["id"], report_progress)
    elapsed = time.perf_counter() - started
    plan = app.search(args.phrase)
    rebuilt = [b for b in plan["blocks"] if b["kind"] == "reconstructed"]
    preview = app.renderer.render(plan)
    result = {"input": str(args.audio), "transcript": source["transcript"], "phrase": args.phrase,
              "cpu": True, "source_reused": reused, "phonetic_index_reused": cached,
              "alignment_seconds": round(elapsed, 3), "diagnostics": diagnostics,
              "whole_word_coverage": original["covered_words"], "coverage_with_reconstruction": plan["covered_words"],
              "total_words": plan["total_words"], "complete": plan["complete"],
              "reconstructed": [{"text": b["text"], "ipa": b["ipa"], "method": b["method"],
                                 "fragments": [{"ipa": f["ipa"], "unit": f["unit"],
                                                "occurrence": f["occurrences"][0]} for f in b["fragments"]]}
                                for b in rebuilt],
              "export_blocked_until_approval": not can_export(plan), "preview": preview["preview"]}
    if rebuilt and plan["complete"]:
        for i, block in enumerate(plan["blocks"]):
            if block["kind"] == "reconstructed":
                app.approve(plan, i, True)
        result["approval_simulated_for_test"] = True
        result["export_after_simulated_approval"] = app.renderer.export(plan)
    reopened = Phonorama(args.data_dir)
    persisted = reopened.search(args.phrase)
    result["phonetic_index_persisted"] = persisted["covered_words"] == plan["covered_words"]
    output = app.store.root / "phonetic-smoke-result.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not rebuilt or not plan["complete"]:
        raise SystemExit("Le corpus ne suffit pas à reconstruire toute la phrase ; consultez le rapport.")
