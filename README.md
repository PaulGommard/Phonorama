# Phonorama

Prototype local sur CPU : importez des enregistrements français d’une même personne,
écrivez une phrase et recomposez-la avec de **vrais extraits des fichiers**.
La V2 privilégie les groupes et mots entiers, puis tente de reconstruire les mots
absents avec des syllabes et des phonèmes. Ces mots sont signalés et restent à
valider à l’écoute. Interface française en trois zones, sans clé API ni génération
de voix dans l’application.

Le dépôt public contient le code et les fixtures textuelles. Chacun lance
l’application sur son ordinateur : ses médias, transcriptions et montages y
restent. GitHub héberge ici le projet ; aucune instance web de Phonorama n’est
hébergée par GitHub Pages.

## Démarrer sur macOS

Prérequis : [Homebrew](https://brew.sh), puis dans Terminal :

```sh
brew install python@3.11 ffmpeg espeak-ng
git clone https://github.com/PaulGommard/Phonorama.git
cd Phonorama
"$(brew --prefix python@3.11)/bin/python3.11" -m venv .venv
source .venv/bin/activate
python -m pip install -c constraints.txt -e '.[test]'
python app.py
```

Ouvrez **http://127.0.0.1:7860** dans Safari ou Chrome. Pour les lancements suivants :

```sh
cd Phonorama
source .venv/bin/activate
python app.py
```

La commande `cd Phonorama` suppose que le Terminal se trouve dans le dossier où
le dépôt a été cloné. Pour arrêter l’application, utilisez `Ctrl+C`.

Le modèle multilingual `base` est téléchargé au premier clic sur « Indexer les
sources ». Cette étape nécessite Internet ; les enregistrements restent locaux.
Le modèle est ensuite conservé dans `data/models/`. L’inférence utilise
`device="cpu", compute_type="int8"`, avec au plus quatre threads. Un autre modèle
multilingual peut être choisi au lancement :

```sh
python app.py --model small
```

`small` demande plus de temps et de mémoire, et peut mieux reconnaître certains
enregistrements. Changer de modèle ne retranscrit pas les sources déjà indexées.
N’utilisez pas un modèle suffixé `.en` pour le français.

## Premier essai avec votre vidéo

1. Dans **Mes sources**, ajoutez votre MP4, MOV, WAV ou MP3. Vous pouvez ajouter
   plusieurs enregistrements de la même personne. Dans le tableau, modifiez la
   cellule « Nom » de chaque fichier dans « Noms des fichiers », puis cliquez sur **Indexer les
   sources**. La progression indique le fichier en cours ; les erreurs sont
   affichées sans bloquer les autres fichiers.
2. Consultez « Voir les transcriptions et les erreurs ». Pour un premier essai,
   choisissez une phrase courte composée de mots qui figurent dans ces textes,
   puis saisissez-la dans **Ma phrase** et cliquez sur **Chercher les extraits**.
3. Dans **Mon montage**, écoutez « Montage audio recomposé ». Les blocs indiquent
   le texte demandé, le nom de la source et la coupe réellement utilisée.
4. Choisissez un bloc dans « Bloc à corriger », puis une autre occurrence si elle
   existe. Écoutez séparément le bloc isolé et le bloc avec 600 ms de contexte de
   chaque côté. Les deux décalages déplacent les bornes par pas de **20 ms** :
   début négatif = plus de son avant ; fin positive = plus de son après. Revenez à
   zéro pour retrouver les coupes automatiques. Les bornes restent dans le fichier
   et gardent au moins 20 ms de son. Les décalages effectifs sont affichés.
5. Les mots absents apparaissent en rouge. L’aperçu les remplace par une pause de
   **250 ms par groupe manquant**, et porte la mention « Aperçu incomplet ».
   Ajoutez une source qui contient ces mots puis relancez la recherche. Les deux
   téléchargements restent désactivés jusqu’à couverture complète.
6. Téléchargez le **WAV** et le **JSON**. Le WAV est mono, PCM 16 bits, 48 kHz. Le
   JSON indique, pour chaque bloc, le fichier original, son SHA-256, les bornes
   transcrites, les décalages demandés et effectifs, les coupes utilisées en
   secondes **et en échantillons**, ainsi que leur position dans le montage.

## Reconstruire un mot absent — V2

1. Ouvrez **Mes sources → Syllabes et sons · V2**, puis cliquez sur **Préparer les
   syllabes et sons**. Cette préparation s’applique aussi aux sources déjà
   importées : leurs transcriptions Whisper sont réutilisées. La progression
   indique le fichier et les passages traités ; les sons sont conservés dans
   SQLite. Les alignements trop incertains sont écartés, avec un compte affiché.
2. Laissez **Reconstruire les mots absents** coché et relancez **Chercher les
   extraits**. Les groupes et mots présents sont toujours utilisés en priorité.
   Un mot absent peut être assemblé à partir de syllabes disponibles, puis de
   phonèmes si les syllabes ne suffisent pas. Un mot dont les sons nécessaires
   manquent reste rouge, avec une pause dans l’aperçu.
3. Les mots reconstruits apparaissent **en ocre**, avec les fragments, leurs
   sources et les minutages utilisés. Sélectionnez le mot dans **Bloc à corriger**.
   Dans **Ma phrase**, choisissez son **Fragment du mot reconstruit** ; dans
   **Mon montage**, changez son occurrence ou ses bornes par pas de 20 ms.
4. Le lecteur isolé joue le **mot reconstruit complet**. Cochez **Écouter seulement
   ce fragment** pour écouter le fragment choisi. Le lecteur avec contexte joue
   ce fragment dans sa source, avec 600 ms de part et d’autre. Le lecteur du
   montage joue toujours toute la phrase disponible.
5. Après écoute, cochez **J’ai écouté et validé ce mot reconstruit** pour chacun
   des mots reconstruits. Modifier une occurrence ou une coupe retire sa
   validation. L’export exige à la fois la couverture complète et la validation
   de tous ces mots. Vous pouvez décocher la reconstruction pour retrouver le
   fonctionnement avec mots entiers uniquement.

La première préparation télécharge un second modèle public, Wav2Vec2 phonétique
ONNX quantifié, d’environ **318 Mo**, dans `data/models/phonetics/`. Il utilise
uniquement `CPUExecutionProvider`, sans PyTorch ni GPU. Les révisions du modèle
et de son vocabulaire sont figées dans `phonorama/phonetics.py`. Une fois ces
fichiers en cache, la préparation fonctionne sans réseau.

**eSpeak NG ne génère aucun audio** : l’option `-q` l’utilise uniquement pour
convertir le texte français en symboles IPA. Le modèle acoustique repère ensuite
ces sons dans les fichiers, avec un alignement CTC dans les plages des mots
Whisper. Les coupes ne sont pas calculées en divisant la durée d’un mot selon
ses lettres. La syllabification IPA est une heuristique de recherche ; les
minutages proviennent toujours de l’audio.

Exemple : si les sources contiennent **chapeau** et **bateau**, mais pas **château**,
le moteur peut assembler /ʃa/ du premier et /to/ du second. Cet exemple a été
vérifié avec un vrai fichier de parole de test et les deux modèles, voir
[VERIFICATION.md](VERIFICATION.md).

Cette reconstruction reste **expérimentale** : prononciation isolée, liaisons,
variantes régionales, coarticulation et alignements courts peuvent donner un
résultat peu naturel ou incorrect. L’application ne garantit pas de reconstruire
tous les mots. Les sons les moins fiables sont exclus, et l’écoute reste nécessaire.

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
[`tests/fixtures/transcripts.json`](tests/fixtures/transcripts.json), des WAV de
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
