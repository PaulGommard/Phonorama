# Vérifications effectuées

Le compte rendu V2 (syllabes et phonèmes) figure après l’historique V1 ci-dessous.

Session du **18 novembre 2026**, sur ce Mac : macOS 26.6.2, Apple Silicon arm64,
Python 3.11.18, Gradio 6.32.0, faster-whisper 1.2.1, CTranslate2 4.9.0,
FFmpeg/ffprobe 9.0.2. Les versions Python installées sont figées dans
`constraints.txt`. `pip check` ne détecte aucune dépendance cassée.

## 1. Fixture contrôlée — logique et traitement audio

Commande :

```sh
.venv/bin/python -m pytest -q
```

**21 tests réussis.** La fixture est `tests/fixtures/transcripts.json`. Les WAV
sont des **tonalités générées localement**, et les transcriptions sont injectées
par un double de test. Aucun modèle de transcription n’est utilisé par ces tests.

Résultats contrôlés :

- Source A : « Demain, nous parlerons de l’école. » ; source B : « Je suis
  passionné de football. », avec une deuxième occurrence. La demande « Demain,
  nous parlerons de football. » couvre **5/5 mots en deux extraits** :
  « Demain, nous parlerons de » dans A et « football. » dans B.
- Une demande contenant « licorne » marque ce mot absent, conserve les autres
  extraits, insère exactement 250 ms de silence et refuse l’export final côté métier.
  Un texte entièrement absent produit également un aperçu silencieux honnête.
- Une phrase complète déjà présente reste un seul bloc. Une longue pause
  empêche le regroupement. Casse, ponctuation, apostrophes droites/typographiques
  et accents Unicode décomposés sont pris en charge sans modifier l’affichage.
- Les mots ASR indivisibles restent entiers ; aucun prélèvement de « école »
  dans « l’école » ou de fragments de « peut-être ».
- L’optimisation couverture/nombre de blocs est comparée à un oracle exhaustif
  sur 60 petits corpus reproductibles.
- Changer d’occurrence modifie le minutage, les octets du WAV et la provenance
  JSON ; les ajustements précédents sont remis à zéro.
- Les réglages sont arrondis à 20 ms, bornés au fichier et ne peuvent inverser
  une coupe. Les échantillons internes du montage sont identiques à ceux du WAV
  source normalisé. Seuls les bords de 3 ms reçoivent un fondu ; la durée des
  passages n’est pas raccourcie.
- Le WAV exporté est bien PCM 16 bits / mono / 48 kHz ; ffprobe confirme la mention
  « Montage audio recomposé » dans les métadonnées. Le JSON contient les positions
  source et montage effectivement utilisées, ajustements compris.
- Un **nouveau processus Python** rouvre l’index et exporte la phrase après
  suppression des fichiers d’entrée de la fixture. Les copies conservées suffisent.
  La réimportation d’octets identiques, renommés, ne lance aucune transcription.
- Une indexation interrompue peut être reprise. FFmpeg importe aussi des MP3,
  MP4 et MOV fabriqués localement pour le test, avec transcription contrôlée.

## 2. Navigateur — parcours de la fixture

Le serveur est lancé avec :

```sh
.venv/bin/python scripts/create_fixture.py
.venv/bin/python app.py --data-dir .checks/fixture --port 7861
```

Dans un second Terminal :

```sh
.venv/bin/python scripts/check_ui.py
```

Parcours automatisé avec Chromium / Playwright, navigateur en français :
import des deux WAV, déduplication, recherche de l’exemple en deux blocs,
décodage et lancement des **trois lecteurs distincts**, téléchargements WAV/JSON,
choix de la seconde occurrence de « football », déplacement du début de **−40 ms**
et contrôle du JSON téléchargé, puis recherche contenant « licorne » et contrôle
du bouton d’export désactivé. Aucune erreur JavaScript détectée.
Les trois zones et les téléchargements tiennent dans une fenêtre de **1440 × 900**
pixels ; le test contrôle aussi leurs positions à l’écran.

Les captures et le résultat sont dans `.checks/browser/` :
`complete.png`, `incomplete.png`, `result.json` et les JSON effectivement téléchargés.
Ces fichiers sont locaux et ignorés par Git. Ce contrôle prouve le chargement et
la progression des lecteurs ; il ne constitue pas une appréciation auditive humaine.

## 3. Fichiers de parole — FFmpeg et vrai modèle de transcription

Un fichier d’environ **7,28 secondes** a été créé avec la voix française macOS
**Thomas**, puis converti en WAV. Une vidéo MP4 locale à image unie a été créée
avec cette même piste. **Cette source de test est une voix synthétique macOS,
pas un enregistrement humain ni une vidéo tierce.** La synthèse a uniquement
servi à fabriquer l’entrée de ce contrôle ; elle n’existe pas dans l’application
et ne remplit jamais un mot manquant.

Commandes réellement exécutées :

```sh
say -v Thomas -r 145 -o .checks/spoken/francais.aiff \
  'Demain, nous parlerons de l’école. Je suis passionné de football. Demain, nous parlerons de football.'
ffmpeg -nostdin -hide_banner -loglevel error -y \
  -i .checks/spoken/francais.aiff -ac 1 -ar 48000 -c:a pcm_s16le .checks/spoken/francais.wav
.venv/bin/python scripts/smoke_transcription.py .checks/spoken/francais.wav \
  --phrase 'Demain, nous parlerons de football.'
ffmpeg -nostdin -hide_banner -loglevel error -y \
  -f lavfi -i color=c=gray:s=320x240:r=10 -i .checks/spoken/francais.wav \
  -shortest -c:v libx264 -pix_fmt yuv420p -c:a aac .checks/spoken/francais.mp4
.venv/bin/python scripts/smoke_transcription.py .checks/spoken/francais.mp4 \
  --phrase 'Demain, nous parlerons de football.'
```

Le modèle public multilingual **`base` a réellement été téléchargé et exécuté
sur CPU en `int8`, sans clé API**, avec les horodatages par mot et le VAD.
Pour le WAV et le MP4, la transcription obtenue est :

> Demain, nous parlerons de l'école, je suis passionné de football, demain, nous
> parlerons de football.

Les deux essais couvrent **5/5 mots** de la phrase demandée et produisent un WAV
et un JSON. Les rapports indiquent `duplicate_skipped: true` et
`persisted_after_reopen: true`. Le chargement depuis le cache a aussi fonctionné
pour l’essai MP4 dans l’environnement sans accès réseau.

Rapports locaux : `.checks/spoken/wav-result.json` et
`.checks/transcription/smoke-result.json`. Les médias et le modèle de ces essais
sont dans `.checks/`, séparés de la bibliothèque utilisateur `data/`.

## Limites des vérifications V1

Aucun enregistrement de votre voix, aucune vidéo humaine réelle, aucune vidéo
longue et aucun Mac Intel n’ont été testés. La qualité perceptive des raccords,
la robustesse face à la musique, aux accents ou à un son bruité et la précision
des consonnes doivent être évaluées avec vos propres fichiers. Les corrections
de coupe sont disponibles précisément pour les limites de l’horodatage automatique.
Le navigateur vérifié est Chromium ; Safari n’a pas été testé.

---

# V2 — syllabes et phonèmes

Vérification du **18 novembre 2026**. Phonorama 0.2.0, eSpeak NG 1.52.0 et
ONNX Runtime 1.32.0 sur ce même Mac. Les deux modèles restent sur CPU ; le
modèle phonétique public quantifié a réellement été téléchargé (318 Mo).

## Fixture et tests de logique

```sh
.venv/bin/python -m pytest -q
```

**35 tests réussis**, dont les 21 tests de la V1. La fixture V2 utilise des
tonalités locales et des alignements IPA contrôlés, sans modèle acoustique :
`scripts/create_phonetic_fixture.py`. Le test eSpeak réel est ignoré si ce
programme facultatif n’est pas installé ; il a bien été exécuté ici.

Les nouveaux tests vérifient :

- Le chemin CTC, les blancs, les phonèmes répétés, les trames non uniformes et
  le rejet d’un alignement impossible.
- La conversion réelle française de « château », « bateau », « bonjour » et
  « le ». Le saut de ligne final de l’entrée standard eSpeak est contrôlé pour
  éviter une perte de caractères en fin de mot.
- « Le château est joli. » : 3/4 mots avec mots entiers, puis 4/4 avec /ʃa/ de
  « chapeau » et /to/ de « bateau ». Les mots entiers restent prioritaires.
- Le secours par phonèmes quand les syllabes complètes ne suffisent pas, le
  maintien d’un mot manquant si un son nécessaire manque, les scores trop faibles
  et le refus de traiter une longue pause comme un fragment continu.
- L’export bloqué tant que le mot reconstruit n’est pas validé, le retrait de la
  validation après changement de coupe ou d’occurrence, et le blocage persistant
  s’il reste un autre mot absent.
- Le JSON au format 2, les minutages ajustés de chaque fragment, les échantillons
  source conservés entre les fondus et la mention des mots reconstruits dans le WAV.
- La réouverture de l’index phonétique dans un nouveau processus Python, la
  préparation déjà faite sans relancer le modèle, les index interrompus ou
  obsolètes et l’invalidation après changement de transcription.

## Parcours navigateur

```sh
.venv/bin/python scripts/create_phonetic_fixture.py
.venv/bin/python app.py --data-dir .checks/phonetic-fixture --port 7862
# Dans un autre Terminal :
.venv/bin/python scripts/check_phonetic_ui.py
```

Le parcours V2 passe dans Chromium en français : reconstruction en deux syllabes,
lecture du mot et du fragment choisi, contexte et montage, validation, seconde
occurrence, correction de **+20 ms** et contrôle du JSON effectivement téléchargé.
Le test confirme le retrait de la validation après modification, le maintien des
mots impossibles en rouge et le fonctionnement du mode mots entiers uniquement.
Les trois lecteurs sont réellement décodés et démarrés ; aucune erreur JavaScript.
La validation à l’écoute est simulée par l’automate et ne mesure pas la qualité sonore.

Les résultats et captures sont dans `.checks/phonetic-browser/`. Le parcours V1 a
aussi été rejoué avec succès sur la V2, avec `scripts/check_ui.py` ; son résultat
reste dans `.checks/browser/`.

## Parole de test avec les vrais modèles

Une voix macOS **Thomas** a enregistré, comme fixture locale :
« Le bateau est joli. Le chapeau est rouge. Le bateau avance. Le chapeau est petit. »
Il s’agit d’une source de test synthétique, distincte de la reconstruction :
l’application ne génère jamais de voix pour remplacer un mot absent.

```sh
mkdir -p .checks/phonetic-spoken
say -v Thomas -r 140 -o .checks/phonetic-spoken/syllabes.aiff \
  'Le bateau est joli. Le chapeau est rouge. Le bateau avance. Le chapeau est petit.'
ffmpeg -nostdin -hide_banner -loglevel error -y \
  -i .checks/phonetic-spoken/syllabes.aiff -ac 1 -ar 48000 -c:a pcm_s16le \
  .checks/phonetic-spoken/syllabes.wav
.venv/bin/python scripts/smoke_phonetics.py .checks/phonetic-spoken/syllabes.wav
```

Résultat réel : Whisper `base` reconnaît la phrase et ses mots ; le modèle
Wav2Vec2 ONNX aligne **35 phonèmes** sur 15 mots, avec 4 mots écartés. Le mot
**château**, absent de l’enregistrement, est reconstruit en **deux syllabes** :
/ʃa/ prélevé dans « chapeau » et /to/ dans « bateau ». La phrase demandée passe
de **3/4 à 4/4 mots** et produit un aperçu WAV. L’export est bloqué avant
validation, puis fonctionne après validation simulée pour le test. Le nouvel
index est réutilisable après réouverture. L’exécution a utilisé le cache local,
dans l’environnement sans accès réseau.

Le rapport détaillé et les coupes réellement utilisées sont dans
`.checks/phonetic-spoken/index/phonetic-smoke-result.json`. Le script signale
explicitement `approval_simulated_for_test: true` : aucune qualité perceptive
humaine n’est attestée par ce test.

## Source déjà importée dans la bibliothèque utilisateur

L’index phonétique a également été préparé sur la source déjà importée,
d’une durée d’environ **44 minutes**, sans relancer Whisper ni modifier sa
transcription : **5 126 mots examinés, 11 980 phonèmes indexés, 1 682 mots écartés**
pour alignement insuffisant ou sons non pris en charge. Traitement de 222 passages
sur CPU. Les fichiers et leurs noms restent dans la bibliothèque locale.

Sur cette source, « Le château est joli. » couvre aussi **4/4 mots** : « château »
est assemblé avec 2 fragments et « joli » avec 3 fragments. L’aperçu est généré
et l’export reste bloqué jusqu’à validation des deux mots. Le rapport technique
local est `.checks/real-source-phonetic-result.json`. Ce contrôle atteste
l’indexation et le rendu sur une source longue, pas l’intelligibilité
ni le naturel des raccords.

Après redémarrage, l’instance principale sur `127.0.0.1:7860` a aussi été vérifiée
dans le navigateur : 4/4 mots couverts, deux mots reconstruits signalés, lecteur
du montage chargé et export bloqué avant validation. Les trois zones tiennent
dans la fenêtre de 1440 × 900 pixels. Résultat : `.checks/main-v2-result.json`.

## Limites V2

Les découpes acoustiques et la syllabification restent approximatives. La
prononciation est calculée mot par mot ; les liaisons, variantes de prononciation,
mots étrangers, sons absents du vocabulaire ou erreurs Whisper peuvent empêcher
ou dégrader un assemblage. Les résultats doivent être écoutés et corrigés.
Les navigateurs Safari et les Mac Intel n’ont pas été testés.

---

# Simplification du démarrage — 2 décembre 2026

Le README a été raccourci pour présenter l’installation et le premier montage.
Le guide utilisateur et la documentation technique sont dans `docs/`, avec la
carte des fichiers du projet. Les résultats précédents ci-dessus restent un
historique : leurs anciens libellés de boutons ont depuis été simplifiés.

Vérifications effectuées sur ce Mac :

- Copie propre du code, sans `data/`, modèle ni environnement Python. Le lanceur
  a réellement créé un environnement Python et installé les dépendances, depuis
  un autre dossier, avec des espaces dans le chemin du projet.
- Python 3.11, FFmpeg, eSpeak NG et Homebrew étaient déjà installés sur le Mac.
  Leur installation sur un Mac neuf n’a donc pas été rejouée. Le lanceur les
  détecte et n’installe que les outils manquants.
- Second lancement sans réinstallation : l’instance active est retrouvée.
  Pour ce contrôle, l’ouverture du navigateur a été remplacée par une commande
  neutre ; le double-clic dans Finder et le contrôle de sécurité macOS n’ont
  pas été automatisés. Les tests exécutent le même fichier avec Bash.
- **35 tests réussis dans l’environnement installé par le lanceur**, et
  `pip check` sans dépendance cassée. PyAV est passé à **18.1.1**, la correction
  recommandée après le retrait de 18.1.0 par ses mainteneurs.
- Parcours navigateur classique réussi sur cette copie : import, déduplication,
  recherche, trois lecteurs, changement de passage, ajustements et téléchargements.
- Parcours navigateur avec mots reconstruits réussi : nouveaux libellés,
  case « Ce mot s’entend correctement », lecture des fragments, corrections et
  maintien du téléchargement bloqué quand un mot manque.
- Bibliothèque vide : l’application indique directement de préparer les
  fichiers avant de chercher et conserve les téléchargements désactivés.
- Transcription réelle sur CPU avec le modèle `base` déjà en cache, dans le
  nouvel environnement : le WAV local de test macOS décrit plus haut a donné
  **15/15 mots couverts**, puis un WAV et un JSON. Ce test n’est pas une nouvelle
  appréciation auditive humaine du montage.
- Liens relatifs du README et des guides vérifiés. La capture publiée dans
  `docs/images/` provient uniquement des données de démonstration à tonalités.

Le lancement automatique cible macOS 15 ou plus récent. La machine de test est
un Mac Apple Silicon. Le système de fichiers, l’audio et les modèles réels ont
été vérifiés localement ; cela ne garantit pas une installation sur tous les Mac.
L’application demande encore l’installation initiale de Homebrew et ne constitue
pas une application `.app` signée autonome.
