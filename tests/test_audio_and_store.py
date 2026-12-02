import hashlib
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

from phonorama.audio import FADE, MISSING_PAUSE, RATE, bounds, ffmpeg, read_slice
from phonorama.service import Phonorama


def frame_count(path):
    with wave.open(str(path), "rb") as file:
        return file.getnframes()


def test_real_wav_render_and_json_match_adjusted_sample_ranges(service):
    plan = service.search("Demain, nous parlerons de football.")
    service.adjust(plan, 0, -40, 60)
    rendered = service.renderer.export(plan)
    manifest = json.loads(Path(rendered["json"]).read_text())
    assert manifest["label"] == "Montage audio recomposé"
    assert manifest["complete"]
    with wave.open(rendered["wav"], "rb") as output:
        assert (output.getnchannels(), output.getframerate(), output.getsampwidth()) == (1, RATE, 2)
        samples = np.frombuffer(output.readframes(output.getnframes()), dtype="<i2")
    assert manifest["blocks"][0]["used"]["requested_start_offset_ms"] == -40
    assert manifest["blocks"][0]["used"]["requested_end_offset_ms"] == 60
    assert len(samples) == manifest["blocks"][-1]["output_end_sample"]
    for block in manifest["blocks"]:
        used = block["used"]
        source = service.store.source(block["source"]["id"])
        original = read_slice(Path(source["audio_path"]), used["start_sample"], used["end_sample"])
        actual = samples[block["output_start_sample"]:block["output_end_sample"]]
        assert len(original) == len(actual)
        # Le rythme et les respirations internes sont inchangés ; seuls les 3 ms aux bords sont fondus.
        edge = round(FADE * RATE)
        np.testing.assert_array_equal(actual[edge:-edge], original[edge:-edge])
        assert actual[0] == actual[-1] == 0
    metadata = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", rendered["wav"]]))
    assert metadata["format"]["tags"]["title"] == "Montage audio recomposé"
    assert metadata["format"]["tags"]["comment"] == "Montage audio recomposé"


def test_missing_preview_inserts_silence_and_blocks_final_export(service):
    plan = service.search("Demain licorne football")
    rendered = service.renderer.render(plan)
    assert rendered["wav"] is None and rendered["json"] is None
    assert Path(rendered["preview"]).exists()
    with pytest.raises(ValueError, match="Export final désactivé"):
        service.renderer.export(plan)
    manifest = json.loads(Path(rendered["preview"]).with_name("montage.json").read_text())
    missing = manifest["blocks"][1]
    assert missing["type"] == "missing"
    assert missing["output_end_sample"] - missing["output_start_sample"] == round(MISSING_PAUSE * RATE)
    samples = read_slice(Path(rendered["preview"]), missing["output_start_sample"], missing["output_end_sample"])
    assert np.count_nonzero(samples) == 0


def test_every_word_missing_still_has_an_honest_preview(service):
    plan = service.search("licorne astronaute")
    assert len(plan["blocks"]) == 1
    rendered = service.renderer.render(plan)
    assert frame_count(rendered["preview"]) == round(MISSING_PAUSE * RATE)
    assert service.renderer.audition(plan["blocks"][0]) is None


def test_occurrence_switch_changes_audio_and_manifest(service):
    plan = service.search("football")
    first = service.renderer.export(plan)
    service.choose(plan, 0, 1)
    second = service.renderer.export(plan)
    assert first["wav"] != second["wav"]
    assert hashlib.sha256(Path(first["wav"]).read_bytes()).digest() != hashlib.sha256(Path(second["wav"]).read_bytes()).digest()
    first_block = json.loads(Path(first["json"]).read_text())["blocks"][0]
    second_block = json.loads(Path(second["json"]).read_text())["blocks"][0]
    assert first_block["used"]["start"] < second_block["used"]["start"]
    assert second_block["occurrence_index"] == 1


def test_isolated_and_context_are_separate_and_bounded(service):
    block = service.search("Demain")["blocks"][0]
    isolated = service.renderer.audition(block)
    context = service.renderer.audition(block, .6)
    assert isolated != context
    assert frame_count(context) > frame_count(isolated)
    assert frame_count(context) <= round(service.store.sources()[0]["duration"] * RATE)


def test_adjustment_steps_clamp_both_file_edges_and_never_invert(service):
    plan = service.search("football")
    block = plan["blocks"][0]
    source = service.store.source(block["occurrences"][0]["source_id"])
    service.adjust(plan, 0, 21, -21)
    assert block["start_offset_ms"] == 20 and block["end_offset_ms"] == -20
    service.adjust(plan, 0, -100_000, 100_000)
    used = bounds(block, source)
    assert used["start"] == 0 and used["end"] == source["duration"]
    service.adjust(plan, 0, 100_000, -100_000)
    used = bounds(block, source)
    assert 0 <= used["start"] < used["end"] <= source["duration"]
    assert used["end"] - used["start"] >= .019


def test_index_survives_a_fresh_python_process_and_original_deletion(service):
    for input_path in (service.store.root / "fixture-inputs").glob("*.wav"):
        input_path.unlink()
    command = [sys.executable, "-c", """
import json, sys
from phonorama.service import Phonorama
app = Phonorama(sys.argv[1])
plan = app.search('Demain, nous parlerons de football.')
print(json.dumps({'complete': plan['complete'], 'blocks': len(plan['blocks']),
                  'sources': len(app.store.sources()),
                  'transcript': app.store.sources()[0]['transcript'],
                  'preview': app.renderer.export(plan)['wav']}))
""", str(service.store.root)]
    result = json.loads(subprocess.check_output(command, text=True))
    assert result["complete"] and result["blocks"] == 2 and result["sources"] == 2
    assert "l’école" in result["transcript"]
    assert Path(result["preview"]).exists()


def test_byte_identical_reimport_skips_transcription_after_reopen(service, tmp_path):
    class MustNotRun:
        def transcribe(self, *args):
            raise AssertionError("La transcription d'un doublon ne doit pas être lancée")

    restarted = Phonorama(service.store.root, transcriber=MustNotRun())
    source = restarted.store.sources()[0]
    different_name = tmp_path / "renomme.wav"
    different_name.write_bytes(Path(source["original_path"]).read_bytes())
    duplicate, reused = restarted.index_file(different_name, "Entretien renommé")
    assert reused and duplicate["id"] == source["id"]
    assert duplicate["name"] == "Entretien renommé"
    assert len(restarted.store.sources()) == 2


def test_failed_transcription_can_be_retried(service):
    source = service.store.sources()[0]
    service.store.set_status(source["id"], "indexing")
    service.store.recover_interrupted()
    assert service.store.source(source["id"])["status"] == "error"
    _, reused = service.index_file(source["original_path"], source["name"])
    assert not reused
    assert service.store.source(source["id"])["status"] == "ready"


@pytest.mark.parametrize("extension", ["mp3", "mp4", "mov"])
def test_import_formats_with_local_media_and_controlled_transcription(service, tmp_path, extension):
    source = service.store.sources()[0]
    media = tmp_path / f"petit test.{extension}"
    if extension == "mp3":
        ffmpeg("-i", source["audio_path"], "-c:a", "libmp3lame", media)
    else:
        ffmpeg("-f", "lavfi", "-i", "color=c=gray:s=64x64:r=5", "-i", source["audio_path"],
               "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", media)
    imported, reused = service.index_file(media, f"Essai {extension}")
    assert not reused and imported["status"] == "ready"
    assert Path(imported["original_path"]).suffix == f".{extension}"
    assert Path(imported["audio_path"]).exists()
    assert imported["duration"] > 4
