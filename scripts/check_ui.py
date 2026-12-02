"""Test navigateur de la fixture, serveur déjà lancé sur le port 7861.

Installer séparément : pip install playwright && python -m playwright install chromium
"""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run(url: str, root: Path):
    output = Path(".checks/browser")
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        page = browser.new_page(viewport={"width": 1440, "height": 900}, locale="fr-FR")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url, wait_until="domcontentloaded")
        phrase = page.get_by_label("La phrase à recomposer", exact=True)
        expect(phrase).to_be_visible()

        # Parcours import réel par le navigateur, puis déduplication des WAV de la fixture.
        page.locator('input[type="file"]').first.set_input_files([
            str((root / "fixture-inputs/Source A.wav").resolve()),
            str((root / "fixture-inputs/Source B.wav").resolve()),
        ])
        expect(page.get_by_text("Source A.wav", exact=True).first).to_be_visible()
        page.get_by_role("button", name="Préparer mes fichiers", exact=True).click()
        expect(page.get_by_text("déjà prêt, texte reconnu conservé.", exact=False).last).to_be_visible(timeout=30000)

        phrase.fill("Demain, nous parlerons de football.")
        page.get_by_role("button", name="Chercher les extraits", exact=True).click()
        expect(page.get_by_text("Phrase complète · 5/5 mots · 2 extrait(s).", exact=False)).to_be_visible(timeout=30000)
        expect(page.locator(".phrase-block")).to_have_count(2)

        def download_json(filename):
            with page.expect_download() as pending:
                page.get_by_text("Détails du montage (JSON)", exact=True).click()
            target = output / filename
            pending.value.save_as(target)
            return json.loads(target.read_text())

        before = download_json("before.json")
        with page.expect_download() as pending:
            page.get_by_text("Télécharger l’audio (WAV)", exact=True).click()
        pending.value.save_as(output / "montage.wav")
        assert before["complete"] and len(before["blocks"]) == 2
        # Les lecteurs WaveSurfer sont dans leurs propres Shadow DOM. Les
        # locators Playwright les traversent ; document.querySelectorAll non.
        players = page.locator("#block-player audio[src], #context-player audio[src], #montage-player audio[src]")
        expect(players).to_have_count(3)
        for player in players.all():
            expect(player).to_have_js_property("readyState", 4)
        played = players.evaluate_all("""async (players) => {
            for (const player of players) {
                await player.play();
                await new Promise(resolve=>setTimeout(resolve, 160));
                if (player.currentTime <= 0) throw new Error('Le lecteur ne progresse pas');
                player.pause();
            }
            return players.length;
        }""")
        assert played == 3

        page.get_by_role("combobox", name="Passage à écouter ou corriger", exact=True).click()
        page.get_by_role("option", name="2 · football.", exact=True).click()
        expect(page.get_by_role("combobox", name="Passage à écouter ou corriger", exact=True)).to_have_value("2 · football.")
        page.get_by_role("combobox", name="Autre passage disponible", exact=True).click()
        page.get_by_role("option", name="2 · Source B · 00:05,650 → 00:06,350", exact=True).click()
        expect(page.locator(".phrase-block").last).to_contain_text("00:05,630")
        after = download_json("after-occurrence.json")
        assert after["blocks"][1]["used"]["start"] != before["blocks"][1]["used"]["start"]
        assert after["blocks"][1]["occurrence_index"] == 1

        start = page.get_by_label("Début · décalage en ms", exact=True)
        start.fill("-40")
        start.press("Tab")
        expect(page.locator(".phrase-block").last).to_contain_text("00:05,590")
        adjusted = download_json("after-adjustment.json")
        assert adjusted["blocks"][1]["used"]["requested_start_offset_ms"] == -40
        page.screenshot(path=str(output / "complete.png"), full_page=True)
        download_button = page.get_by_text("Télécharger l’audio (WAV)", exact=True)
        box = download_button.bounding_box()
        assert box and box["y"] + box["height"] <= 900, "Le montage déborde de l'écran de test"
        for zone in page.locator(".zone").all():
            box = zone.bounding_box()
            assert box and box["y"] + box["height"] <= 900, "Une zone déborde de l'écran de test"

        phrase.fill("Demain licorne football")
        page.get_by_role("button", name="Chercher les extraits", exact=True).click()
        expect(page.get_by_text("Aperçu incomplet · 2/3 mots.", exact=False)).to_be_visible(timeout=30000)
        expect(page.locator(".phrase-block.missing")).to_contain_text("licorne")
        wav = page.get_by_text("Télécharger l’audio (WAV)", exact=True)
        assert wav.get_attribute("disabled") is not None or wav.get_attribute("aria-disabled") == "true"
        page.screenshot(path=str(output / "incomplete.png"), full_page=True)
        assert not errors, errors
        browser.close()
    result = {"url": url, "viewport": "1440×900", "fixture": "tonalités + transcription contrôlée",
              "upload_and_duplicate": True, "example_two_clips": True,
              "three_players_decoded_and_played": True, "wav_json_downloads": True,
              "occurrence_change": True, "adjustment_40ms": True,
              "missing_preview_and_disabled_export": True, "page_errors": errors}
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:7861")
    parser.add_argument("--fixture-dir", type=Path, default=Path(".checks/fixture"))
    args = parser.parse_args()
    run(args.url, args.fixture_dir)
