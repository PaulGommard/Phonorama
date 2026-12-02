# Utiliser Phonorama

[← Installation et premier montage](../README.md)

## Ce qu’il vous faut

Un Mac avec macOS 15 ou plus récent pour le lanceur automatique, Internet pour
l’installation et les premiers téléchargements, puis vos
propres fichiers MP4, MOV, WAV ou MP3. Pour chaque bibliothèque de sources,
utilisez une même personne parlant français. Un son clair avec peu de bruit et
de musique donne de meilleurs résultats.

Commencez avec un fichier court. Phonorama traite tout sur votre Mac et une vidéo
longue peut prendre du temps. Le prototype a été vérifié sur Mac Apple Silicon ;
Safari est proposé mais les vérifications automatiques utilisent Chromium.
Windows, Linux et les Mac Intel n’ont pas été vérifiés.

## Les trois zones de l’application

| Zone | Ce que vous y faites |
| --- | --- |
| **Mes sources** | Ajouter vos fichiers, les nommer et reconnaître leur texte. |
| **Ma phrase** | Écrire le texte demandé et repérer ce qui est disponible ou manquant. |
| **Mon montage** | Écouter, choisir un autre passage, corriger une coupe et télécharger. |

Après **Préparer mes fichiers**, ouvrez **Voir le texte reconnu et les erreurs**.
Cela montre ce que l’application a compris. La reconnaissance peut se tromper ;
la correction du texte reconnu n’est pas encore disponible.

## Un exemple simple

Votre fichier A contient « Demain, nous parlerons de l’école. » et votre fichier B
contient « Je suis passionné de football. ».

Écrivez **Demain, nous parlerons de football.** Le montage peut réunir « Demain,
nous parlerons de » du fichier A et « football » du fichier B.

Vous pouvez écrire avec des majuscules, de la ponctuation et des apostrophes
droites ou courbes : la recherche les gère. Les accents restent pris en compte.

## Pourquoi un mot est-il orange ?

Ce mot n’a pas été trouvé entier. Phonorama a utilisé des bouts d’autres mots.
Par exemple : « cha » de **chapeau** et « teau » de **bateau** pour construire
**château**. La voix vient toujours de vos fichiers.

Pour préparer cette possibilité, ouvrez **Mes sources → Mots absents : préparer
les sons**, puis cliquez sur **Préparer les syllabes et sons**. Attendez la fin,
puis cliquez de nouveau sur **Chercher les extraits**. Laissez **Reconstruire les
mots absents** coché. Cette préparation est conservée pour la prochaine utilisation.

Pour chaque mot orange :

1. Choisissez-le dans **Passage à écouter ou corriger**.
2. Lancez le lecteur **Mot reconstruit isolé**, puis le montage complet.
3. Si vous entendez bien le mot voulu, cochez **Ce mot s’entend correctement**.

**Cette case ne corrige rien et ne change aucun son.** Elle autorise le
téléchargement. Si le mot sonne mal, essayez un autre passage ou corrigez ses
coupes avant de cocher. Une modification de coupe ou d’enregistrement décoche
le mot : il faut réécouter la nouvelle version.

## Écouter ou corriger un passage

Dans **Mon montage**, choisissez un **Passage à écouter ou corriger**. Il peut
s’agir d’un mot ou d’un groupe de mots.

- Le lecteur isolé joue seulement ce passage.
- Le lecteur avec contexte joue aussi un peu de ce qui précède et suit dans
  l’enregistrement d’origine. Ce contexte ne sera pas ajouté au montage.
- **Autre passage disponible** permet d’utiliser un autre endroit où les
  mêmes mots ou sons ont été trouvés, y compris dans le même fichier.

Si une consonne est coupée, utilisez les deux nombres :

| Réglage | Exemple | Effet |
| --- | --- | --- |
| Début | `−20` | Reprend 20 millisecondes de plus avant le passage. |
| Début | `+20` | Commence 20 millisecondes plus tard. |
| Fin | `+20` | Garde 20 millisecondes de plus après le passage. |
| Fin | `−20` | Termine 20 millisecondes plus tôt. |

Une milliseconde est un millième de seconde ; ces petits pas servent à ajuster
une consonne sans déplacer tout le mot. Remettez `0` pour revenir à la coupe
automatique. Les limites du fichier sont respectées.

Pour un mot orange, choisissez d’abord son **Fragment du mot reconstruit** dans
Ma phrase. Les nombres et le choix d’enregistrement concernent alors ce fragment.
Cochez **Écouter seulement ce fragment** pour l’entendre seul ; décochez pour
réécouter le mot assemblé. Les symboles entre barres, comme `/ʃa/`, désignent les
sons : il n’est pas nécessaire de savoir les lire pour écouter les propositions.

## Pourquoi ne puis-je pas télécharger ?

- **Un mot rouge reste présent** : l’aperçu insère un petit silence à sa place.
  Ajoutez une source qui contient ce mot, ou préparez ses sons puis relancez la
  recherche. Si cela ne suffit pas, changez la phrase.
- **Un mot orange n’est pas coché** : sélectionnez-le, écoutez-le puis cochez
  **Ce mot s’entend correctement** si le résultat vous convient.
- **Vous avez changé le texte** : relancez **Chercher les extraits**.

Quand la phrase est complète et les mots orange sont cochés, **Télécharger
l’audio (WAV)** devient disponible. Ce fichier est votre montage audio.
**Détails du montage (JSON)** conserve la liste des extraits et leurs coupes :
vous n’avez pas besoin de l’ouvrir pour écouter le résultat. Cette version ne
permet pas encore de rouvrir un montage depuis ce document.

## Retrouver mes sources après fermeture

Les fichiers importés sont copiés dans `data/`, à côté du lanceur. Le texte
reconnu, les minutages et les sons préparés y restent aussi. Ne supprimez pas ce
dossier si vous voulez les conserver. Un fichier identique réimporté n’est pas
transcrit une deuxième fois.

Les phrases, choix de passages et réglages sont propres à la session. Pensez à
télécharger l’audio et les détails avant de fermer. Fermer l’onglet du navigateur
n’arrête pas le serveur : pour arrêter l’application, utilisez **Ctrl+C** dans
la fenêtre Terminal du lanceur.

## Résoudre un problème

| Problème | Que faire ? |
| --- | --- |
| Le lanceur indique « Homebrew manque ». | Installez Homebrew depuis [son site officiel](https://brew.sh/fr/), puis relancez le fichier. |
| Le Mac refuse le double-clic sur le lanceur. | Dans Terminal, tapez `bash` et un espace, glissez le fichier `Lancer Phonorama.command` dans la fenêtre puis appuyez sur Entrée. |
| Le navigateur ne s’ouvre pas. | Attendez la fin de l’installation puis ouvrez http://127.0.0.1:7860. Vérifiez que la fenêtre Terminal est toujours ouverte. |
| Le port est déjà utilisé. | Phonorama est peut-être déjà ouvert : retrouvez son onglet. Pour le relancer, arrêtez l’ancienne fenêtre avec Ctrl+C. |
| Le premier lancement ou téléchargement échoue. | Vérifiez votre connexion Internet et relancez le lanceur. Conservez le message affiché s’il échoue encore. |
| Un fichier reste en erreur. | Ouvrez le texte reconnu et les erreurs. Vérifiez que le fichier contient bien une piste audio lisible, puis réimportez-le. |
| La préparation semble longue. | La progression indique le fichier en cours. Commencez par un extrait court ; le traitement se fait sur votre ordinateur. |
| Le résultat sonne mal. | Essayez un autre passage, ajustez les coupes ou ajoutez des sources. Les sons disponibles ne permettent pas toujours un résultat naturel. |

Pour demander de l’aide, [ouvrez un ticket GitHub](https://github.com/PaulGommard/Phonorama/issues)
avec la version de macOS, l’étape qui échoue et le message exact.
Il n’est pas nécessaire de publier vos enregistrements personnels.
