#!/bin/bash
# Lanceur macOS : installation locale au premier lancement, puis ouverture de l'app.
set -Eeuo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
export HOMEBREW_NO_AUTO_UPDATE=1
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd "$project_dir"

on_error() {
    code=$?
    printf '\nPhonorama n’a pas pu démarrer.\n'
    printf 'Le message ci-dessus indique l’étape qui a échoué.\n'
    printf 'Aide : docs/UTILISATION.md, rubrique « Résoudre un problème ».\n'
    if [ -t 0 ]; then read -r -p 'Appuyez sur Entrée pour fermer cette fenêtre. ' || true; fi
    exit "$code"
}
trap on_error ERR

if [ "${1:-}" = "--help" ]; then
    printf 'Phonorama — lanceur macOS\n\n'
    printf 'Double-cliquez sur ce fichier pour installer puis ouvrir Phonorama.\n'
    printf 'Première installation : Homebrew requis (https://brew.sh/fr/).\n'
    printf 'Options : --check (vérifier sans installer), --port 7861 (autre port).\n'
    exit 0
fi

if [ "$(uname -s)" != "Darwin" ]; then
    printf 'Ce lanceur est prévu pour macOS. Voir docs/DEVELOPPEMENT.md pour le lancement manuel.\n'
    exit 1
fi

macos_version="$(sw_vers -productVersion)"
if [ "${macos_version%%.*}" -lt 15 ]; then
    printf 'Le lancement automatique nécessite macOS 15 ou plus récent. Votre version : %s.\n' "$macos_version"
    printf 'Voir docs/DEVELOPPEMENT.md pour les dépendances et le lancement manuel.\n'
    if [ -t 0 ]; then read -r -p 'Appuyez sur Entrée pour fermer. ' || true; fi
    exit 1
fi

check_only=false
if [ "${1:-}" = "--check" ]; then check_only=true; fi
printf 'Phonorama — vérification de votre Mac\n\n'

if ! command -v brew >/dev/null 2>&1; then
    printf 'Homebrew manque sur ce Mac.\n'
    printf '1. Installez-le en suivant https://brew.sh/fr/\n'
    printf '2. Relancez ce fichier par double-clic.\n'
    printf 'Aucune vidéo ni transcription ne sera supprimée.\n'
    if [ -t 0 ] && ! "$check_only"; then read -r -p 'Appuyez sur Entrée pour fermer. ' || true; fi
    exit 1
fi

missing=()
command -v python3.11 >/dev/null 2>&1 || missing+=(python@3.11)
if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then missing+=(ffmpeg); fi
command -v espeak-ng >/dev/null 2>&1 || missing+=(espeak-ng)

if "$check_only"; then
    if [ "${#missing[@]}" -gt 0 ]; then
        printf 'À installer au prochain lancement : %s\n' "${missing[*]}"
        exit 1
    fi
    printf 'Python 3.11, FFmpeg et eSpeak NG : disponibles.\n'
    if [ -x .venv/bin/python ]; then
        .venv/bin/python -c 'import gradio, faster_whisper, onnxruntime; print("Bibliothèques Python : disponibles.")'
    else
        printf 'Les bibliothèques Python seront installées au premier lancement.\n'
    fi
    exit 0
fi

if [ "${#missing[@]}" -gt 0 ]; then
    printf 'Installation des outils nécessaires : %s\n' "${missing[*]}"
    brew install "${missing[@]}"
fi

if [ ! -x .venv/bin/python ]; then
    printf '\nCréation de l’environnement local de Phonorama…\n'
    python3.11 -m venv .venv
fi

# Réinstaller uniquement si les dépendances, Python ou le dossier ont changé.
fingerprint="$(.venv/bin/python - <<'PY'
import hashlib, sys
from pathlib import Path
data = str(Path.cwd()).encode() + sys.version.encode()
for name in ('pyproject.toml', 'constraints.txt'):
    data += Path(name).read_bytes()
print(hashlib.sha256(data).hexdigest())
PY
)"
stamp=.venv/phonorama-installation.txt
if [ ! -f "$stamp" ] || [ "$(cat "$stamp")" != "$fingerprint" ]; then
    printf '\nInstallation de Phonorama (quelques minutes au premier lancement)…\n'
    .venv/bin/python -m pip install -c constraints.txt -e .
    printf '%s\n' "$fingerprint" > "$stamp"
fi

printf '\nOuverture de Phonorama dans votre navigateur…\n'
printf 'Gardez cette fenêtre ouverte pendant l’utilisation.\n'
printf 'Pour arrêter : cliquez dans cette fenêtre et appuyez sur Ctrl+C.\n\n'
.venv/bin/python app.py --open-browser "$@"
