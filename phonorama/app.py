"""Interface locale française, trois zones sur un seul écran."""

import argparse
import copy
import html
import os
import json
import socket
import urllib.request
import webbrowser
from pathlib import Path

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import gradio as gr

from .audio import bounds, require_ffmpeg
from .phonetics import INDEX_VERSION, can_export, editable_clip, pending_approvals
from .service import Phonorama

PROJECT = Path(__file__).resolve().parent.parent
CSS = """
.gradio-container {max-width: 1500px !important; margin: auto;}
#title {margin-bottom: 10px;}
#title h1 {font-size: 30px; letter-spacing: -.8px; margin-bottom: 2px;}
#title p {color: #64746c; margin-top: 0;}
.zone {padding: 14px !important; border-radius: 14px !important; background:#fff !important;
 border:1px solid #dce5df !important; max-height:calc(100vh - 130px); overflow-y:auto;}
.zone > .styler {display:block !important; overflow:visible !important;}
.zone > .styler > button {width:100%;}
.zone h2 {font-size: 19px !important; margin: 0 0 8px !important;}
.phrase-blocks {display:flex; flex-wrap:wrap; gap:8px; padding:4px 0; max-height:260px; overflow:auto;}
.phrase-block {padding:9px 12px; border:1px solid #bdcfc5; border-radius:9px;
 background:#f2f7f4; color:#153c2b; min-width:90px;}
.phrase-block.active {border:2px solid #22764f; padding:8px 11px;}
.phrase-block.missing {border:1px dashed #b94e43; background:#fff1ee; color:#9d3028;}
.phrase-block.reconstructed {border-color:#b17c24; background:#fff8e8; color:#76521b;}
.phrase-block.reconstructed.active {border:2px solid #b17c24;}
.phrase-block b {display:block; font-size:15px; margin-bottom:4px; white-space:pre-wrap;}
.phrase-block small {display:block; font-size:11px;}
#sources-table {font-size:12px;}
#sources-table td, #sources-table th {font-family:system-ui,sans-serif; font-size:12px;}
#import-status {max-height:80px; overflow:auto; font-size:12px;}
#source-upload {max-height:165px; overflow:auto;}
#phonetic-status {max-height:140px; overflow:auto; font-size:12px;}
footer {display:none !important;}
"""


def timestamp(seconds: float) -> str:
    milliseconds = round(seconds * 1000)
    minutes, remainder = divmod(milliseconds, 60_000)
    sec, ms = divmod(remainder, 1000)
    return f"{minutes:02d}:{sec:02d},{ms:03d}"


def source_rows(service):
    states = {"pending": "En attente", "indexing": "Indexation…", "ready": "Prête", "error": "Erreur"}
    return [[s["name"], timestamp(s["duration"]).split(",")[0], states[s["status"]]] for s in service.store.sources()]


def transcript_text(service):
    rows = []
    for source in service.store.sources():
        rows.append(f"{source['name']} — {source['original_name']}\n" + (source["transcript"] or source["error"] or "En attente…"))
    return "\n\n".join(rows)


def phonetic_status_text(service):
    statuses = service.store.phonetic_status()
    lines = ["Étape facultative : permet d’assembler un mot absent avec les sons de vos fichiers. "
             "À faire une seule fois par fichier ; cela peut prendre plusieurs minutes."]
    for source in service.store.sources(ready_only=True):
        record = statuses.get(source["id"])
        name = html.escape(source["name"])
        if not record:
            lines.append(f"**{name}** : sons à préparer.")
        elif record["status"] == "ready" and record["version"] != INDEX_VERSION:
            lines.append(f"**{name}** : sons à repréparer pour cette version.")
        elif record["status"] == "ready":
            info = record["diagnostics"]
            lines.append(f"**{name}** : {info.get('phone_count', 0)} sons prêts · "
                         f"{info.get('skipped_words', 0)} mots inutilisables pour cette étape.")
        else:
            lines.append(f"**{name}** : " + (html.escape(record["error"]) or "préparation en cours…"))
    return "\n\n".join(lines)


def blocks_html(service, plan):
    cards = []
    for i, block in enumerate(plan["blocks"]):
        text = html.escape(block["text"])
        if block["kind"] == "missing":
            cards.append(f'<div class="phrase-block missing"><b>{text}</b><small>Mot(s) absent(s) · pause dans l’aperçu</small></div>')
        elif block["kind"] == "reconstructed":
            active = " active" if i == plan["selected"] else ""
            sources = []
            for fragment in block["fragments"]:
                item = fragment["occurrences"][fragment["occurrence_index"]]
                source = service.store.source(item["source_id"])
                used = bounds(fragment, source)
                sources.append(f'<small>/{html.escape("".join(fragment["ipa"]))}/ · '
                               f'{html.escape(source["name"])} · {timestamp(used["start"])} → {timestamp(used["end"])}</small>')
            label = "validé à l’écoute" if block.get("approved") else "à écouter et valider"
            unit = "syllabes" if block["method"] == "syllables" else "syllabes / phonèmes"
            cards.append(f'<div class="phrase-block reconstructed{active}"><b>{text}</b>'
                         f'<small>Mot reconstruit · {unit} · {label}</small>' + "".join(sources) + '</div>')
        else:
            occurrence = block["occurrences"][block["occurrence_index"]]
            source = service.store.source(occurrence["source_id"])
            used = bounds(block, source)
            active = " active" if i == plan["selected"] else ""
            cards.append(f'<div class="phrase-block{active}"><b>{text}</b>'
                         f'<small>{i + 1} · {html.escape(source["name"])}</small>'
                         f'<small>{timestamp(used["start"])} → {timestamp(used["end"])}</small></div>')
    return '<div class="phrase-blocks">' + "".join(cards) + "</div>"


def create_app(service: Phonorama) -> gr.Blocks:
    with gr.Blocks(title="Phonorama", analytics_enabled=False) as demo:
        state = gr.State(None)
        gr.Markdown("# Phonorama\nAjoutez vos fichiers → écrivez une phrase → écoutez et téléchargez.", elem_id="title")
        with gr.Row(equal_height=False):
            with gr.Column(scale=1, min_width=270):
                with gr.Group(elem_classes="zone"):
                    gr.Markdown("## 1 · Mes sources")
                    uploads = gr.File(label="Ajouter des vidéos ou audios", file_count="multiple",
                                      file_types=[".mp4", ".mov", ".wav", ".mp3"], type="filepath", height=120,
                                      elem_id="source-upload")
                    names = gr.Dataframe(headers=["Fichier", "Nom"], datatype=["str", "str"],
                                         type="array", value=[], interactive=True, column_count=2,
                                         row_count=0, static_columns=[0],
                                         max_height=130, label="Noms des fichiers (facultatif)", buttons=[], visible=False)
                    index = gr.Button("Préparer mes fichiers", variant="primary")
                    import_status = gr.Markdown("Une même personne, en français. Préparez les fichiers avant de chercher.",
                                                elem_id="import-status")
                    library = gr.Dataframe(headers=["Source", "Durée", "État"], value=source_rows(service),
                                           interactive=False, max_height=150, elem_id="sources-table", label="Sources conservées",
                                           buttons=[], column_widths=["40%", "35%", "25%"], wrap=True)
                    with gr.Accordion("Voir le texte reconnu et les erreurs", open=False):
                        transcripts = gr.Textbox(value=transcript_text(service), show_label=False,
                                                lines=7, interactive=False, max_lines=12)
                    with gr.Accordion("Mots absents : préparer les sons", open=False):
                        prepare_sounds = gr.Button("Préparer les syllabes et sons")
                        sound_status = gr.Markdown(phonetic_status_text(service), elem_id="phonetic-status")
            with gr.Column(scale=1, min_width=270):
                with gr.Group(elem_classes="zone"):
                    gr.Markdown("## 2 · Ma phrase")
                    phrase = gr.Textbox(label="La phrase à recomposer", lines=2, max_lines=3,
                                        placeholder="Demain, nous parlerons de football.")
                    phonetic_enabled = gr.Checkbox(label="Reconstruire les mots absents", value=True)
                    search_button = gr.Button("Chercher les extraits", variant="primary")
                    coverage = gr.Markdown("Pour commencer, reprenez quelques mots du texte reconnu dans vos fichiers.")
                    phrase_view = gr.HTML()
                    with gr.Group(visible=False) as reconstruction_controls:
                        fragment_selector = gr.Dropdown(label="Fragment du mot reconstruit", choices=[], interactive=True)
                        approval = gr.Checkbox(label="Ce mot s’entend correctement", value=False,
                                               info="Écoutez-le puis cochez pour autoriser le téléchargement. Cela ne change pas le son.")
                        fragment_only = gr.Checkbox(label="Écouter seulement ce fragment", value=False)
            with gr.Column(scale=2, min_width=480):
                with gr.Group(elem_classes="zone"):
                    gr.Markdown("## 3 · Mon montage")
                    with gr.Row():
                        selection = gr.Dropdown(label="Passage à écouter ou corriger", choices=[], interactive=True)
                        occurrence = gr.Dropdown(label="Autre passage disponible", choices=[], interactive=True)
                    with gr.Row():
                        start = gr.Number(label="Début · décalage en ms", value=0, step=20,
                                          precision=0, interactive=False)
                        end = gr.Number(label="Fin · décalage en ms", value=0, step=20,
                                        precision=0, interactive=False)
                    cut_info = gr.Markdown("Une consonne coupée ? Début : −20 ajoute du son avant. Fin : +20 ajoute du son après.")
                    with gr.Row():
                        isolated = gr.Audio(label="Bloc isolé", type="filepath", interactive=False,
                                            buttons=[], elem_id="block-player")
                        context = gr.Audio(label="Bloc avec contexte (± 0,6 s)", type="filepath", interactive=False,
                                           buttons=[], elem_id="context-player")
                    montage = gr.Audio(label="Montage audio recomposé", type="filepath", interactive=False,
                                       buttons=[], elem_id="montage-player")
                    with gr.Row():
                        wav = gr.DownloadButton("Télécharger l’audio (WAV)", interactive=False)
                        manifest = gr.DownloadButton("Détails du montage (JSON)", interactive=False)

        outputs = [state, phrase_view, coverage, selection, occurrence, start, end, cut_info,
                   isolated, context, montage, wav, manifest, reconstruction_controls,
                   fragment_selector, approval, fragment_only]

        def view(plan):
            selected = plan["selected"]
            block = plan["blocks"][selected]
            choices = [(f"{i + 1} · {b['text']}" + (" · absent" if b["kind"] == "missing" else ""), i)
                       for i, b in enumerate(plan["blocks"])]
            covered, total = plan["covered_words"], plan["total_words"]
            clips = sum(len(b["fragments"]) if b["kind"] == "reconstructed" else b["kind"] == "clip"
                        for b in plan["blocks"])
            pending = pending_approvals(plan)
            rebuilt = sum(b["kind"] == "reconstructed" for b in plan["blocks"])
            ready = can_export(plan)
            if ready:
                status = f"**Phrase complète · {covered}/{total} mots · {clips} extrait(s).** Export disponible."
                if rebuilt:
                    status = (f"**Phrase complète · {covered}/{total} mots.** {rebuilt} mot(s) reconstruit(s) "
                              "validé(s). Export disponible.")
            elif plan["complete"]:
                status = (f"**Couverture complète · {covered}/{total} mots.** Écoutez les {pending} mot(s) orange "
                          "puis cochez « Ce mot s’entend correctement » pour télécharger.")
            else:
                status = (f"**Aperçu incomplet · {covered}/{total} mots.** Les mots en rouge sont absents : "
                          "pause de 250 ms par groupe manquant. Export final désactivé.")
                if plan.get("reconstruction_enabled") and not plan.get("phonetic_sources_ready"):
                    status += " Dans « Mes sources → Mots absents : préparer les sons », cliquez sur "
                    status += "« Préparer les syllabes et sons », puis relancez la recherche."
                if pending:
                    status += f" {pending} mot(s) reconstruit(s) restent à valider."
            rendered = service.renderer.render(plan)
            clip = editable_clip(block)
            if clip["kind"] == "clip":
                occurrences = []
                for i, item in enumerate(clip["occurrences"]):
                    source = service.store.source(item["source_id"])
                    word = f" · « {item['source_word']} »" if "source_word" in item else ""
                    occurrences.append((f"{i + 1} · {source['name']}{word} · {timestamp(item['start'])} → {timestamp(item['end'])}", i))
                selected_occurrence = clip["occurrences"][clip["occurrence_index"]]
                source = service.store.source(selected_occurrence["source_id"])
                used = bounds(clip, source)
                note = (f"Coupe : **{timestamp(used['start'])} → {timestamp(used['end'])}**. "
                        f"Déplacements effectifs : {used['effective_start_offset_ms']:+g} / "
                        f"{used['effective_end_offset_ms']:+g} ms. "
                        "Pas de 20 ms ; − avance, + retarde la borne.")
                if block["kind"] == "reconstructed":
                    note = f"Fragment /{''.join(clip['ipa'])}/ du mot reconstruit. " + note
                occurrence_update = gr.Dropdown(choices=occurrences, value=clip["occurrence_index"], interactive=True)
                start_update = gr.Number(value=clip["start_offset_ms"], interactive=True)
                end_update = gr.Number(value=clip["end_offset_ms"], interactive=True)
            else:
                occurrence_update = gr.Dropdown(choices=[], value=None, interactive=False)
                start_update = gr.Number(value=0, interactive=False)
                end_update = gr.Number(value=0, interactive=False)
                note = "**Passage absent.** Ni mot entier ni assemblage de sons disponible. Ajoutez une source ou préparez ses sons."
            reconstructed = block["kind"] == "reconstructed"
            fragments = [(f"{i + 1} · /{''.join(f['ipa'])}/ · " + ("syllabe(s)" if f["unit"] == "syllable" else "phonème(s)"), i)
                         for i, f in enumerate(block["fragments"])] if reconstructed else []
            listen_fragment = reconstructed and block.get("listen_fragment_only", False)
            isolated_path = service.renderer.audition(clip if listen_fragment else block)
            isolated_label = "Fragment choisi isolé" if listen_fragment else ("Mot reconstruit isolé" if reconstructed else "Bloc isolé")
            return (plan, blocks_html(service, plan), status,
                    gr.Dropdown(choices=choices, value=selected), occurrence_update,
                    start_update, end_update, note,
                    gr.Audio(value=isolated_path, label=isolated_label), service.renderer.audition(block, context=0.6),
                    rendered["preview"], gr.DownloadButton(value=rendered["wav"], interactive=ready),
                    gr.DownloadButton(value=rendered["json"], interactive=ready),
                    gr.Group(visible=reconstructed),
                    gr.Dropdown(choices=fragments, value=block["selected_fragment"] if reconstructed else None),
                    gr.Checkbox(value=block.get("approved", False) if reconstructed else False),
                    gr.Checkbox(value=listen_fragment))

        def prepare_names(files):
            return gr.Dataframe(value=[[Path(path).name, Path(path).stem] for path in files or []], visible=bool(files))

        def index_files(files, rows, progress=gr.Progress()):
            if not files:
                raise gr.Error("Ajoutez au moins un fichier à indexer.")
            results = []
            for i, path in enumerate(files):
                display = Path(path).name
                name = str(rows[i][1] or "").strip() if rows and i < len(rows) and len(rows[i]) > 1 else ""
                yield source_rows(service), f"**Fichier {i + 1}/{len(files)} · {display}** — préparation…\n\n" + "\n\n".join(results), transcript_text(service)

                def report(ratio, message):
                    progress((i + ratio) / len(files), desc=f"{i + 1}/{len(files)} · {display} · {message}")

                try:
                    source, reused = service.index_file(path, name, report)
                    results.append(f"✓ **{html.escape(source['name'])}** — " +
                                   ("déjà prêt, texte reconnu conservé." if reused else "prêt. Vous pouvez écrire votre phrase."))
                except Exception as exc:
                    results.append(f"✗ **{html.escape(display)}** — {html.escape(str(exc))}")
                yield source_rows(service), "\n\n".join(results), transcript_text(service)
            progress(1, "Import terminé")

        def find(text, enable_phonetics):
            try:
                if not service.store.sources(ready_only=True):
                    empty = list(invalidate())
                    empty[2] = "Ajoutez un fichier dans « Mes sources », puis cliquez sur « Préparer mes fichiers » avant de chercher."
                    return tuple(empty)
                return view(service.search(text, allow_reconstruction=enable_phonetics))
            except (ValueError, RuntimeError) as exc:
                raise gr.Error(str(exc)) from exc

        def prepare_all(progress=gr.Progress()):
            sources = service.store.sources(ready_only=True)
            if not sources:
                raise gr.Error("Cliquez d’abord sur « Préparer mes fichiers » pour reconnaître le texte d’au moins un fichier.")
            for i, source in enumerate(sources):
                def report(ratio, message):
                    progress((i + ratio) / len(sources), desc=f"{i + 1}/{len(sources)} · {source['name']} · {message}")
                try:
                    service.prepare_phonetics(source["id"], report)
                except Exception as exc:
                    yield phonetic_status_text(service) + f"\n\n{html.escape(str(exc))}"
                    continue
                yield phonetic_status_text(service)
            progress(1, "Préparation des sons terminée")

        def select_fragment(plan, selected_fragment):
            if plan is None or selected_fragment is None:
                return [gr.skip()] * len(outputs)
            plan = copy.deepcopy(plan)
            block = plan["blocks"][plan["selected"]]
            if block["kind"] != "reconstructed" or not 0 <= int(selected_fragment) < len(block["fragments"]):
                raise gr.Error("Fragment indisponible.")
            block["selected_fragment"] = int(selected_fragment)
            return view(plan)

        def approve_word(plan, approved):
            if plan is None:
                return [gr.skip()] * len(outputs)
            plan = copy.deepcopy(plan)
            service.approve(plan, plan["selected"], approved)
            return view(plan)

        def audition_mode(plan, fragment_only_value):
            if plan is None:
                return [gr.skip()] * len(outputs)
            plan = copy.deepcopy(plan)
            block = plan["blocks"][plan["selected"]]
            if block["kind"] != "reconstructed":
                return [gr.skip()] * len(outputs)
            block["listen_fragment_only"] = bool(fragment_only_value)
            return view(plan)

        def select(plan, selected):
            if plan is None or selected is None:
                return [gr.skip()] * len(outputs)
            plan = copy.deepcopy(plan)
            plan["selected"] = int(selected)
            return view(plan)

        def change_occurrence(plan, selected_occurrence):
            if plan is None or selected_occurrence is None:
                return [gr.skip()] * len(outputs)
            plan = copy.deepcopy(plan)
            service.choose(plan, plan["selected"], int(selected_occurrence))
            return view(plan)

        def change_bounds(plan, start_ms, end_ms):
            if plan is None:
                return [gr.skip()] * len(outputs)
            plan = copy.deepcopy(plan)
            service.adjust(plan, plan["selected"], start_ms, end_ms)
            return view(plan)

        # .input n'est déclenché que par une action utilisateur, pas par nos mises à jour.
        uploads.change(prepare_names, [uploads], [names], api_name="prepare_sources")
        index.click(index_files, [uploads, names], [library, import_status, transcripts],
                    api_name="index_sources", concurrency_limit=1, concurrency_id="indexing")
        prepare_sounds.click(prepare_all, [], [sound_status], api_name="prepare_phonetics",
                             concurrency_limit=1, concurrency_id="indexing")
        search_button.click(find, [phrase, phonetic_enabled], outputs, api_name="search", concurrency_limit=1,
                            concurrency_id="editing")
        selection.input(select, [state, selection], outputs, api_name="select_block",
                        concurrency_limit=1, concurrency_id="editing")
        occurrence.input(change_occurrence, [state, occurrence], outputs, api_name="choose_occurrence",
                         concurrency_limit=1, concurrency_id="editing")
        start.input(change_bounds, [state, start, end], outputs, api_name="adjust_start",
                    concurrency_limit=1, concurrency_id="editing")
        end.input(change_bounds, [state, start, end], outputs, api_name="adjust_end",
                  concurrency_limit=1, concurrency_id="editing")
        fragment_selector.input(select_fragment, [state, fragment_selector], outputs, api_name="select_fragment",
                                concurrency_limit=1, concurrency_id="editing")
        approval.input(approve_word, [state, approval], outputs, api_name="approve_reconstruction",
                       concurrency_limit=1, concurrency_id="editing")
        fragment_only.input(audition_mode, [state, fragment_only], outputs, api_name="audition_fragment",
                            concurrency_limit=1, concurrency_id="editing")

        def invalidate():
            # Une phrase modifiée ne doit jamais laisser exporter l'ancienne sous son nouveau texte.
            return (None, "", "Phrase modifiée : cliquez sur « Chercher les extraits ».",
                    gr.Dropdown(choices=[], value=None), gr.Dropdown(choices=[], value=None),
                    gr.Number(value=0, interactive=False), gr.Number(value=0, interactive=False),
                    "Relancez la recherche.", None, None, None,
                    gr.DownloadButton(value=None, interactive=False),
                    gr.DownloadButton(value=None, interactive=False), gr.Group(visible=False),
                    gr.Dropdown(choices=[], value=None), gr.Checkbox(value=False), gr.Checkbox(value=False))

        phrase.input(invalidate, [], outputs, queue=False, api_name=False)
        phonetic_enabled.input(invalidate, [], outputs, queue=False, api_name=False)
        demo.load(lambda: (source_rows(service), transcript_text(service), phonetic_status_text(service)),
                  [], [library, transcripts, sound_status], api_name=False)
    return demo


def main():
    parser = argparse.ArgumentParser(description="Phonorama — montage audio local en français")
    parser.add_argument("--data-dir", type=Path, default=Path(os.environ.get("PHONORAMA_DATA_DIR", PROJECT / "data")))
    parser.add_argument("--model", default=os.environ.get("PHONORAMA_MODEL", "base"),
                        help="Modèle multilingual faster-whisper : tiny, base (défaut), small…")
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--open-browser", action=argparse.BooleanOptionalAction, default=False,
                        help="Ouvre automatiquement Phonorama dans le navigateur")
    args = parser.parse_args()
    args.data_dir = args.data_dir.expanduser().resolve()
    if not 1 <= args.port <= 65535:
        parser.error("Le port doit être compris entre 1 et 65535.")
    address = f"http://127.0.0.1:{args.port}"
    # Un second double-clic retrouve l'app ouverte au lieu de créer un second indexeur.
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", args.port))
        except OSError:
            try:
                with urllib.request.urlopen(address + "/config", timeout=2) as response:
                    config = json.load(response)
                record = json.loads((args.data_dir / "server.json").read_text())
                existing = (config.get("title") == "Phonorama" and record.get("app_id") == config.get("app_id")
                            and record.get("port") == args.port)
            except (OSError, ValueError):
                existing = False
            if existing and args.open_browser:
                print(f"Phonorama est déjà ouvert : {address}", flush=True)
                webbrowser.open(address)
                return
            parser.exit(1, f"\nLe port {args.port} est déjà utilisé. Si Phonorama est ouvert, retrouvez-le à {address}.\n"
                           "Pour ouvrir une autre instance, choisissez un autre port : python app.py --port 7861\n")
    try:
        require_ffmpeg()
    except RuntimeError as exc:
        parser.exit(1, f"\n{exc}\nRelancez « Lancer Phonorama.command » pour installer les outils manquants.\n")
    os.environ.setdefault("GRADIO_TEMP_DIR", str(args.data_dir / "gradio-cache"))
    service = Phonorama(args.data_dir, args.model)
    service.store.recover_interrupted()
    demo = create_app(service)
    record_path = args.data_dir / "server.json"
    temporary_record = record_path.with_suffix(".tmp")
    temporary_record.write_text(json.dumps({"app_id": demo.app_id, "port": args.port}))
    temporary_record.replace(record_path)
    print(f"Sources et index : {service.store.root}", flush=True)
    print(f"Ouvrez {address} dans votre navigateur. Gardez cette fenêtre ouverte ; Ctrl+C pour arrêter.", flush=True)
    demo.queue().launch(server_name="127.0.0.1", server_port=args.port, share=False, inbrowser=args.open_browser,
                        allowed_paths=[str(service.renderer.root)], css=CSS,
                        theme=gr.themes.Base(primary_hue="green", neutral_hue="slate", spacing_size="sm",
                                             font=["system-ui", "sans-serif"], font_mono=["ui-monospace", "monospace"])
                        .set(block_label_background_fill="transparent", block_label_text_color="#496252",
                             button_primary_background_fill="#286344", button_primary_background_fill_hover="#21573a",
                             button_primary_text_color="white", body_background_fill="#f6f8f7",
                             block_background_fill="white", background_fill_secondary="#f4f7f5"),
                        footer_links=[])


if __name__ == "__main__":
    main()
