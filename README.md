# Phonorama

**Faites prononcer une nouvelle phrase à vos enregistrements, en assemblant de vrais extraits.**

Ajoutez une vidéo ou un audio en français, écrivez votre phrase, puis écoutez et
téléchargez le montage. Les mots absents peuvent être reconstruits avec les sons
déjà présents dans vos fichiers. Aucune voix de synthèse n’est ajoutée.

Phonorama fonctionne **sur votre Mac**, dans Safari ou Chrome. Vos fichiers
restent sur votre ordinateur. Aucune clé API ni carte graphique n’est nécessaire.
Le lien GitHub permet de télécharger le projet ; l’application se lance ensuite
sur votre ordinateur.

## Installer sur Mac

Le lanceur automatique nécessite **macOS 15 ou plus récent**. La version actuelle
est vérifiée sur un Mac Apple Silicon. Prévoyez Internet pour l’installation.

### 1. Télécharger le projet

[**Télécharger Phonorama en ZIP**](https://github.com/PaulGommard/Phonorama/archive/refs/heads/main.zip),
puis double-cliquez sur le ZIP pour le décompresser. Placez le dossier obtenu
dans **Documents**, par exemple, et gardez-le à cet endroit.

### 2. Installer Homebrew, une seule fois

Si Homebrew est déjà installé, passez à l’étape 3.
Sinon, suivez les instructions du [site Homebrew en français](https://brew.sh/fr/).
Homebrew sert à installer les outils audio nécessaires sur votre Mac.
Cette étape utilise Terminal ; aucune connaissance de Python n’est requise.

### 3. Ouvrir Phonorama

Dans le dossier téléchargé, double-cliquez sur **`Lancer Phonorama.command`**.

Le lanceur installe automatiquement ce qui manque, puis ouvre votre navigateur.
**Le premier lancement peut prendre plusieurs minutes et nécessite Internet.**
Gardez la fenêtre Terminal ouverte pendant l’utilisation.
Si le navigateur ne s’ouvre pas, rendez-vous à **http://127.0.0.1:7860**.

Si le double-clic ne lance pas le fichier, ouvrez Terminal, tapez `bash` suivi
d’un espace, glissez **`Lancer Phonorama.command`** dans la fenêtre et appuyez sur Entrée.
Le résultat est le même.

Pour les prochaines utilisations, double-cliquez simplement sur le même fichier.
Pour arrêter Phonorama, cliquez dans sa fenêtre Terminal et appuyez sur **Ctrl+C**.

## Réaliser votre premier montage

Pour commencer, prenez un enregistrement court et clair, avec une seule personne
qui parle français.

1. **Mes sources** : ajoutez votre MP4, MOV, WAV ou MP3, puis cliquez sur
   **Préparer mes fichiers**. Attendez l’état **Prête**. Vous pouvez donner un nom
   à chaque fichier ; le nom proposé convient aussi.
2. **Ma phrase** : écrivez une phrase contenant des mots de l’enregistrement,
   puis cliquez sur **Chercher les extraits**. Pour voir les mots disponibles,
   ouvrez **Voir le texte reconnu et les erreurs** dans Mes sources.
3. **Mon montage** : lancez le lecteur **Montage audio recomposé**, puis cliquez
   sur **Télécharger l’audio (WAV)**. Le bouton **Détails du montage (JSON)**
   télécharge un document qui indique l’origine des extraits ; il est facultatif.

Lors de la toute première préparation, Phonorama télécharge l’outil de
reconnaissance vocale. Les préparations suivantes utilisent sa copie locale.

![Les trois zones de Phonorama : fichiers à gauche, phrase au centre, écoute et téléchargement à droite.](docs/images/apercu.png)

*Aperçu sur les données de démonstration ; elles utilisent des tonalités de test.*

## Comprendre les couleurs et les téléchargements

| Dans votre phrase | Ce que cela veut dire | Que faire ? |
| --- | --- | --- |
| Vert | Les mots existent dans vos fichiers. | Écoutez le montage ; vous pouvez corriger les coupes si besoin. |
| Orange | Le mot a été assemblé avec plusieurs sons. | Sélectionnez ce mot, écoutez-le, puis cochez **Ce mot s’entend correctement**. |
| Rouge | Le mot ou ses sons ne sont pas disponibles. | Ajoutez un autre enregistrement, préparez les sons ou changez la phrase. |

**Cocher « Ce mot s’entend correctement » ne change pas le son.** Cela permet
simplement de télécharger le montage. Chaque mot orange doit être coché ;
aucun mot rouge ne doit rester pour que le téléchargement soit possible.

Pour tenter de reconstruire les mots absents, ouvrez **Mes sources → Mots absents :
préparer les sons**, cliquez sur **Préparer les syllabes et sons**, puis relancez
la recherche. Cette étape facultative peut prendre plusieurs minutes. Elle
télécharge un second outil d’environ 318 Mo au premier usage.

## Besoin d’aide ?

- [Guide utilisateur : corriger un passage, comprendre les mots reconstruits et résoudre un problème](docs/UTILISATION.md)
- [Pour les développeurs : structure du code, installation manuelle et tests](docs/DEVELOPPEMENT.md)
- [Vérifications effectuées et limites des résultats](docs/VERIFICATION.md)
- [Signaler un problème sur GitHub](https://github.com/PaulGommard/Phonorama/issues)

Les sources et le texte reconnu sont conservés après fermeture. Les phrases et
corrections de montage restent propres à la session : téléchargez le résultat
avant de fermer. La reconstruction par sons est expérimentale et peut donner
un résultat peu naturel. La version actuelle est testée sur Mac Apple Silicon ;
elle n’est pas encore une application Mac autonome prête à glisser dans Applications.
