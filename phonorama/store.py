"""Index durable. Une connexion courte par opération, utilisable depuis Gradio."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .text import index_words


class Store:
    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "index.sqlite3"
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY,
                    sha256 TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    original_name TEXT NOT NULL,
                    original_path TEXT NOT NULL,
                    audio_path TEXT NOT NULL,
                    duration REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending',
                    transcript TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS words (
                    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    norm TEXT NOT NULL,
                    start REAL NOT NULL,
                    end REAL NOT NULL,
                    can_start INTEGER NOT NULL,
                    can_end INTEGER NOT NULL,
                    PRIMARY KEY(source_id, position)
                );
                CREATE INDEX IF NOT EXISTS words_norm ON words(norm);
                CREATE TABLE IF NOT EXISTS phonetic_indexes (
                    source_id INTEGER PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
                    status TEXT NOT NULL,
                    version TEXT NOT NULL DEFAULT '',
                    diagnostics TEXT NOT NULL DEFAULT '{}',
                    error TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS phones (
                    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    word_position INTEGER NOT NULL,
                    word_text TEXT NOT NULL,
                    phone_index INTEGER NOT NULL,
                    ipa TEXT NOT NULL,
                    syllable INTEGER NOT NULL,
                    syllable_start INTEGER NOT NULL,
                    syllable_end INTEGER NOT NULL,
                    start REAL NOT NULL,
                    end REAL NOT NULL,
                    confidence REAL NOT NULL,
                    PRIMARY KEY(source_id, position)
                );
                CREATE INDEX IF NOT EXISTS phones_ipa ON phones(ipa);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def recover_interrupted(self):
        with self.connect() as db:
            db.execute("UPDATE sources SET status='error', error=? WHERE status='indexing'",
                       ("Indexation interrompue. Réimportez le fichier pour reprendre.",))
            db.execute("UPDATE phonetic_indexes SET status='error', error=? WHERE status='indexing'",
                       ("Préparation des sons interrompue. Relancez-la pour reprendre.",))

    def sources(self, ready_only=False) -> list[dict]:
        with self.connect() as db:
            query = "SELECT * FROM sources" + (" WHERE status='ready'" if ready_only else "") + " ORDER BY id"
            return [dict(row) for row in db.execute(query)]

    def source(self, source_id: int) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone()
        if row is None:
            raise ValueError("Source introuvable.")
        return dict(row)

    def by_hash(self, digest: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM sources WHERE sha256=?", (digest,)).fetchone()
        return dict(row) if row else None

    def register(self, digest: str, name: str, original_name: str, original: Path, audio: Path) -> dict:
        with self.connect() as db:
            db.execute("""INSERT INTO sources(sha256,name,original_name,original_path,audio_path)
                          VALUES(?,?,?,?,?) ON CONFLICT(sha256) DO UPDATE SET name=excluded.name""",
                       (digest, name, original_name, str(original), str(audio)))
        return self.by_hash(digest)

    def set_status(self, source_id: int, status: str, error=""):
        with self.connect() as db:
            db.execute("UPDATE sources SET status=?, error=? WHERE id=?", (status, error, source_id))

    def rename(self, source_id: int, name: str):
        with self.connect() as db:
            db.execute("UPDATE sources SET name=? WHERE id=?", (name, source_id))

    def save_transcription(self, source_id: int, duration: float, raw_words: list[dict], model: str):
        transcript, words = index_words(raw_words, duration)
        if not words:
            raise ValueError("Aucun mot français horodaté détecté dans ce fichier.")
        source = self.source(source_id)
        archive = Path(source["audio_path"]).with_name("transcription.json")
        temporary = archive.with_suffix(".tmp")
        temporary.write_text(json.dumps({"model": model, "language": "fr", "duration": duration,
                                         "transcript": transcript, "words": raw_words},
                                        ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(archive)
        with self.connect() as db:
            db.execute("DELETE FROM phones WHERE source_id=?", (source_id,))
            db.execute("DELETE FROM phonetic_indexes WHERE source_id=?", (source_id,))
            db.execute("DELETE FROM words WHERE source_id=?", (source_id,))
            db.executemany("INSERT INTO words VALUES(?,?,?,?,?,?,?,?)", [
                (source_id, w["position"], w["text"], w["norm"], w["start"], w["end"],
                 int(w["can_start"]), int(w["can_end"])) for w in words
            ])
            db.execute("""UPDATE sources SET duration=?, transcript=?, model=?, status='ready', error=''
                          WHERE id=?""", (duration, transcript, model, source_id))

    def corpus(self) -> dict[int, dict]:
        # Un seul instantané de lecture, y compris si une autre requête termine une indexation.
        with self.connect() as db:
            db.execute("BEGIN")
            corpus = {row["id"]: {**dict(row), "words": []}
                      for row in db.execute("SELECT * FROM sources WHERE status='ready' ORDER BY id")}
            for row in db.execute("SELECT * FROM words ORDER BY source_id, position"):
                if row["source_id"] in corpus:
                    corpus[row["source_id"]]["words"].append(dict(row))
            return corpus

    def words(self, source_id: int) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM words WHERE source_id=? ORDER BY position", (source_id,))]

    def phonetic_status(self) -> dict[int, dict]:
        with self.connect() as db:
            return {row["source_id"]: {**dict(row), "diagnostics": json.loads(row["diagnostics"])}
                    for row in db.execute("SELECT * FROM phonetic_indexes")}

    def set_phonetic_status(self, source_id: int, status: str, error=""):
        with self.connect() as db:
            db.execute("""INSERT INTO phonetic_indexes(source_id,status,error) VALUES(?,?,?)
                          ON CONFLICT(source_id) DO UPDATE SET status=excluded.status,
                          error=excluded.error, updated_at=CURRENT_TIMESTAMP""", (source_id, status, error))

    def save_phones(self, source_id: int, result: dict):
        source = self.source(source_id)
        archive = Path(source["audio_path"]).with_name("phonetics.json")
        temporary = archive.with_suffix(".tmp")
        temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(archive)
        diagnostics = {key: value for key, value in result.items() if key != "phones"}
        diagnostics["phone_count"] = len(result["phones"])
        with self.connect() as db:
            db.execute("DELETE FROM phones WHERE source_id=?", (source_id,))
            db.executemany("INSERT INTO phones VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", [
                (source_id, p["position"], p["word_position"], p["word_text"], p["phone_index"], p["ipa"],
                 p["syllable"], int(p["syllable_start"]), int(p["syllable_end"]), p["start"], p["end"],
                 p["confidence"]) for p in result["phones"]
            ])
            db.execute("""INSERT INTO phonetic_indexes(source_id,status,version,diagnostics) VALUES(?,'ready',?,?)
                          ON CONFLICT(source_id) DO UPDATE SET status='ready',version=excluded.version,
                          diagnostics=excluded.diagnostics,error='',updated_at=CURRENT_TIMESTAMP""",
                       (source_id, result["version"], json.dumps(diagnostics, ensure_ascii=False)))

    def phone_corpus(self) -> list[dict]:
        from .phonetics import INDEX_VERSION
        with self.connect() as db:
            return [dict(row) for row in db.execute("""
                SELECT p.* FROM phones p
                JOIN sources s ON s.id=p.source_id AND s.status='ready'
                JOIN phonetic_indexes i ON i.source_id=p.source_id AND i.status='ready' AND i.version=?
                ORDER BY p.source_id,p.position
            """, (INDEX_VERSION,))]
