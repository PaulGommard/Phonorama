"""Parcours navigateur V2 sur la fixture de scripts/create_phonetic_fixture.py."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run(url):
    output = Path(".checks/phonetic-browser")
    output.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        page = browser.new_page(viewport={"width": 1440, "height": 900}, locale="fr-FR")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url, wait_until="domcontentloaded")
        phrase = page.get_by_label("La phrase à recomposer", exact=True)
        phrase.fill("Le château est joli.")
        page.get_by_role("button", name="Chercher les extraits", exact=True).click()
        expect(page.get_by_text("Couverture complète · 4/4 mots.", exact=False)).to_be_visible(timeout=30000)
        expect(page.locator(".phrase-block.reconstructed")).to_have_count(1)
        expect(page.locator(".phrase-block.reconstructed")).to_contain_text("château")
        expect(page.locator(".phrase-block.reconstructed")).to_contain_text("/ʃa/")
        expect(page.locator(".phrase-block.reconstructed")).to_contain_text("/to/")
        wav = page.get_by_text("Télécharger l’audio (WAV)", exact=True)

        def disabled():
            return wav.get_attribute("disabled") is not None or wav.get_attribute("aria-disabled") == "true"

        assert disabled()
        approval = page.get_by_label("Ce mot s’entend correctement", exact=True)
        expect(approval).not_to_be_checked()
        players = page.locator("#block-player audio[src], #context-player audio[src], #montage-player audio[src]")
        expect(players).to_have_count(3)
        for player in players.all():
            expect(player).to_have_js_property("readyState", 4)
            assert player.evaluate("""async a => {
                await a.play(); await new Promise(r=>setTimeout(r,120));
                const progressed=a.currentTime>0; a.pause(); return progressed;
            }""")
        fragment_only = page.get_by_label("Écouter seulement ce fragment", exact=True)
        fragment_only.check()
        expect(page.get_by_text("Fragment choisi isolé", exact=True)).to_be_visible()
        fragment_only.uncheck()
        expect(page.get_by_text("Mot reconstruit isolé", exact=True)).to_be_visible()
        approval.check()
        expect(page.get_by_text("Export disponible.", exact=False)).to_be_visible()

        def download(name):
            with page.expect_download() as pending:
                page.get_by_text("Détails du montage (JSON)", exact=True).click()
            path = output / name
            pending.value.save_as(path)
            return json.loads(path.read_text())

        before = download("approved.json")
        assert before["contains_reconstructed_words"] and before["blocks"][1]["approved_by_user"]
        page.get_by_role("combobox", name="Autre passage disponible", exact=True).click()
        page.get_by_role("option", name="2 · Source chapeau · « chapeau » · 00:02,300 → 00:02,600", exact=True).click()
        expect(approval).not_to_be_checked()
        expect(page.locator(".phrase-block.reconstructed")).to_contain_text("00:02,300")
        assert disabled()
        page.get_by_role("combobox", name="Fragment du mot reconstruit", exact=True).click()
        page.get_by_role("option", name="2 · /to/ · syllabe(s)", exact=True).click()
        end = page.get_by_label("Fin · décalage en ms", exact=True)
        end.fill("20")
        end.press("Tab")
        expect(page.locator(".phrase-block.reconstructed")).to_contain_text("00:00,920")
        approval.check()
        expect(page.get_by_text("Export disponible.", exact=False)).to_be_visible()
        after = download("adjusted.json")
        fragments = after["blocks"][1]["fragments"]
        assert fragments[0]["occurrence_index"] == 1
        assert fragments[1]["used"]["requested_end_offset_ms"] == 20
        page.screenshot(path=str(output / "reconstructed.png"), full_page=True)

        phrase.fill("Le château fête.")
        page.get_by_role("button", name="Chercher les extraits", exact=True).click()
        expect(page.get_by_text("Aperçu incomplet · 2/3 mots.", exact=False)).to_be_visible()
        expect(page.locator(".phrase-block.missing")).to_contain_text("fête.")
        approval.check()
        expect(approval).to_be_checked()
        assert disabled()
        page.screenshot(path=str(output / "missing.png"), full_page=True)

        page.get_by_label("Reconstruire les mots absents", exact=True).uncheck()
        page.get_by_role("button", name="Chercher les extraits", exact=True).click()
        expect(page.get_by_text("Aperçu incomplet · 1/3 mots.", exact=False)).to_be_visible()
        expect(page.locator(".phrase-block.reconstructed")).to_have_count(0)

        page.get_by_text("Mots absents : préparer les sons", exact=True).click()
        page.get_by_role("button", name="Préparer les syllabes et sons", exact=True).click()
        expect(page.get_by_text("8 sons prêts", exact=False).first).to_be_visible()
        assert not errors, errors
        browser.close()
    result = {"url": url, "fixture": "tonalités et alignements IPA contrôlés", "reconstruction": "chapeau + bateau → château",
              "three_players_played_and_fragment_mode": True, "approval_required": True,
              "fragment_alternative_and_20ms_adjustment": True, "approval_revoked_after_change": True,
              "json_provenance": True, "unavailable_sound_stays_missing": True,
              "word_only_mode": True, "preparation_reused": True, "page_errors": errors}
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:7862")
    run(parser.parse_args().url)
