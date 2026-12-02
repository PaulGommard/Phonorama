# Fonctionnement technique et développement

[Retour au guide de démarrage](../README.md) · [Guide utilisateur](UTILISATION.md)

Les commandes de cette page se lancent depuis la racine du dépôt. Elles sont
facultatives pour utiliser l’application avec le lanceur Mac.

Le lanceur cible macOS 15 ou plus récent : les versions figées de certaines
bibliothèques ont des prérequis système. Les versions antérieures et les autres
systèmes ne sont pas validés ; cette page décrit le code, sans garantir leur support.

## Installation manuelle

```sh
brew install python@3.11 ffmpeg espeak-ng
"$(brew --prefix python@3.11)/bin/python3.11" -m venv .venv
source .venv/bin/activate
python -m pip install -c constraints.txt -e '.[test]'
python app.py --open-browser
```

Les tests navigateur demandent aussi `python -m pip install -e '.[browser]'`
et `python -m playwright install chromium`.

Le lanceur peut être vérifié sans rien installer :

```sh
bash "Lancer Phonorama.command" --check
```

Il mémorise les dépendances installées dans `.venv/phonorama-installation.txt`.
Une modification de `pyproject.toml` ou `constraints.txt` déclenche leur mise à
jour au lancement suivant. `--open-browser` ouvre l’app et retrouve une instance
déjà active pour cette bibliothèque grâce au fichier local `data/server.json`.

## Structure du dépôt

| Emplacement | Rôle |
| --- | --- |
| `Lancer Phonorama.command` | Vérifie les outils, installe une fois et ouvre l’application sur Mac. |
| `app.py` | Point d’entrée manuel, délègue à `phonorama.app.main`. |
| `phonorama/app.py` | Interface française et actions des boutons. |
| `phonorama/service.py` | Import, doublons, préparation des sons et corrections. |
| `phonorama/store.py` | Conservation des sources, mots et sons dans SQLite. |
| `phonorama/text.py` | Normalisation des mots et apostrophes françaises. |
| `phonorama/matching.py` | Recherche des mots entiers, couverture et raccords. |
| `phonorama/phonetics.py` | Alignement audio et assemblage de syllabes ou phonèmes. |
| `phonorama/audio.py` | Écoutes, coupes, fondus et exports WAV/JSON. |
| `scripts/` | Création de démonstrations et vérifications reproductibles. |
| `tests/` | Tests automatiques et transcriptions fictives contrôlées. |
| `docs/` | Utilisation, détails techniques et résultats des vérifications. |
| `data/` | Données locales de l’utilisateur, jamais publiées sur GitHub. |

## Choisir un modèle de transcription

Le modèle français multilingue `base` est utilisé par défaut. Pour essayer `small` :

```sh
python app.py --model small
```

Il demande plus de temps et de mémoire et peut mieux reconnaître certains sons.
Les sources déjà prêtes ne sont pas retranscrites en changeant de modèle.
N’utilisez pas les modèles `.en`, destinés à l’anglais.

## Persistance et fonctionnement

Tout est conservé dans `data/` (ou `--data-dir CHEMIN`) :

```text
data/
  index.sqlite3                 # sources, état, transcription et mots horodatés
  sources/<sha256>/
    original.mp4                # copie du fichier importé, extension conservée
    audio.wav                   # piste complète normalisée par FFmpeg
    transcription.json          # mots ASR originaux et minutages
    phonetics.json              # alignements IPA et scores acoustiques (V2)
    phonetic16k.wav              # cache de travail du modèle phonétique
  models/                       # modèles Whisper et phonétique
  renders/                      # aperçus, écoutes de blocs et exports
  gradio-cache/                 # cache local de l’interface
```

Vous pouvez fermer l’application avec `Ctrl+C`, déplacer ou supprimer les fichiers
que vous aviez sélectionnés dans le Finder, puis relancer Phonorama : les copies
et l’index restent utilisables. Réimporter des octets identiques, même sous un autre
nom, réutilise la transcription. Un échec ou une interruption peut être repris en
réimportant le fichier. Les phrases et les réglages de montage sont propres à la
session ; **exportez le JSON avant de fermer** pour conserver leur provenance.
Cette version ne recharge pas un montage depuis son JSON. Un seul processus Phonorama
doit utiliser un même dossier de données à la fois.

La recherche compare des mots normalisés : casse et ponctuation ignorées,
apostrophes `'` et `’` équivalentes, accents conservés. Le texte saisi reste intact
à l’affichage. Une élision séparée en deux éléments par Whisper, comme `l’` puis
`école`, est réunie avec ses vrais minutages. La recherche de mots entiers ne
prélève pas « école » dans « l’école ». La V2 utilise un index acoustique distinct
pour ses fragments, au lieu de réinterpréter les minutages de mots comme des
minutages de syllabes. Les anciennes bases sont étendues automatiquement sans
effacer les sources ni retranscrire les fichiers prêts.

Un programme dynamique optimise d’abord **le nombre de mots couverts**, puis
**le nombre d’extraits**. À égalité, il favorise le groupe initial le plus long,
puis l’ordre d’import et le minutage. Tous les mots d’un bloc viennent d’un même
passage : aucun réarrangement interne, aucune compression des respirations.
Une pause de plus de **650 ms entre deux mots** empêche leur regroupement.
Les occurrences alternatives d’un bloc entier contiennent exactement les mêmes
mots. Pour les fragments reconstruits, elles portent exactement la même séquence
IPA. Leur recherche privilégie les syllabes complètes, puis réduit les raccords,
puis favorise les meilleurs scores acoustiques. Au plus 12 occurrences sont
conservées par fragment.

Chaque coupe de mots entiers reçoit une garde de 20 ms avant et après, dans les limites du fichier.
Des fondus d’amplitude de **3 ms**, sans chevauchement ni suppression
d’échantillons, réduisent les clics. Les décalages manuels s’appliquent à ces bornes
avec garde. Le JSON distingue minutages ASR, gardes, ajustements et bornes finales.
Les fragments phonétiques n’ajoutent pas cette garde, pour éviter de reprendre
le son voisin. Ils gardent les fondus de 3 ms et les ajustements manuels.
La mention **« Montage audio recomposé »** accompagne le lecteur et figure dans
le titre et le commentaire du WAV ainsi que dans le JSON.

Le JSON d’export est au **format 2** : un bloc `reconstructed` contient ses
`fragments`, chacun avec son fichier, le mot dont il provient, la séquence IPA,
le modèle et la révision d’alignement, le score et les bornes réellement utilisées.
Il indique également la validation du mot et les positions de chaque fragment
dans le montage. Le commentaire du WAV signale la présence de mots reconstruits.

L’alignement Whisper reste approximatif : une écoute et de petits réglages peuvent
être nécessaires. L’application ne corrige pas la transcription, n’effectue pas de
diarisation, n’harmonise pas l’intonation entre extraits et ne nettoie pas les
bruits ou la musique. Préférez une voix seule et un son clair. La phrase est
limitée à 250 mots ; une grande bibliothèque peut ralentir la recherche.
Les caches de rendu sont conservés ; ils ne sont pas purgés automatiquement.

## Vérifications reproductibles

```sh
source .venv/bin/activate
python -m pytest -q
```

Les tests utilisent une petite fixture locale
[`tests/fixtures/transcripts.json`](../tests/fixtures/transcripts.json), des WAV de
tonalités générés localement et FFmpeg. Ils ne téléchargent aucun modèle et aucune
vidéo tierce. Ils couvrent notamment l’exemple en deux extraits, les mots absents,
les apostrophes, les longues pauses, le changement d’occurrence, les ajustements,
les métadonnées WAV/JSON, la réimportation et la persistance dans un nouveau
processus Python. Les échantillons internes des blocs sont comparés aux sources.
Un oracle exhaustif contrôle également l’optimum sur 60 petits corpus.

Pour explorer cette fixture dans l’interface, **les sons sont des tonalités et non
de la parole** :

```sh
python scripts/create_fixture.py
python app.py --data-dir .checks/fixture --port 7861
```

Le parcours navigateur peut aussi être rejoué pendant que ce serveur tourne,
dans un second Terminal :

```sh
source .venv/bin/activate
python -m pip install -e '.[browser]'
python -m playwright install chromium
python scripts/check_ui.py
```

Ce test importe les deux WAV de la fixture, vérifie leur déduplication, lance les
trois lecteurs, télécharge les deux exports, change d’occurrence, déplace le début
de 40 ms et vérifie le blocage de l’export incomplet. Captures et résultats sont
écrits dans `.checks/browser/`.

La fixture phonétique est également locale : **tonalités et alignements IPA
contrôlés**, sans téléchargement de modèle :

```sh
python scripts/create_phonetic_fixture.py
python app.py --data-dir .checks/phonetic-fixture --port 7862
```

Essayez **Le château est joli.** Le fichier « Source chapeau » contient « Le chapeau
est joli », et « Source bateau » contient « Le bateau est rouge ». Les sons de la
fixture sont déjà indexés. Dans un second Terminal, le parcours V2 peut être vérifié :

```sh
python scripts/check_phonetic_ui.py
```

Il contrôle la reconstruction, les trois lecteurs, le mode fragment seul, les
occurrences, une correction de 20 ms, la validation et le JSON. Résultats et
captures : `.checks/phonetic-browser/`.

Pour un test réel d’alignement et de reconstruction avec un fichier local :

```sh
python scripts/smoke_phonetics.py '/chemin/vers/mon-audio.wav' \
  --data-dir .checks/mon-test-phonétique --cache-root data \
  --phrase 'Le château est joli.'
```

Ce script exige un corpus suffisant pour la phrase et simule la validation à
l’écoute uniquement pour vérifier techniquement l’export. Son rapport distingue
cette simulation d’une validation humaine. La bibliothèque utilisateur n’est
pas modifiée par ce test : seuls les modèles peuvent être partagés via le cache.

Pour vérifier réellement FFmpeg et le modèle de transcription sur votre propre
audio ou vidéo, dans un dossier distinct :

```sh
python scripts/smoke_transcription.py '/chemin/vers/ma-video.mov' \
  --data-dir .checks/mon-audio --model base
```

Le script écrit `smoke-result.json`, recompose le texte reconnu, rouvre l’index et
contrôle le saut de transcription au second import. Ajoutez `--phrase 'Ma phrase'`
pour essayer une autre combinaison. Voir [VERIFICATION.md](VERIFICATION.md) pour
les vérifications effectivement réalisées et leurs limites.

Documentation des composants : [Gradio](https://www.gradio.app/docs),
[faster-whisper](https://github.com/SYSTRAN/faster-whisper),
[FFmpeg](https://ffmpeg.org/ffmpeg.html).

Documentation phonétique : [modèle original](https://huggingface.co/facebook/wav2vec2-lv-60-espeak-cv-ft),
[export ONNX quantifié](https://huggingface.co/onnx-community/wav2vec2-lv-60-espeak-cv-ft-ONNX),
[eSpeak NG et l’option silencieuse `-q`](https://github.com/espeak-ng/espeak-ng/blob/master/src/speak-ng.1.ronn).
