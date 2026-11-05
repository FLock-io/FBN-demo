"""Private transactional checkpoints and recoverable one-task summary files."""
import contextlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from fbn.session_analysis.summary.task import canonical, time_iso


def atomic_write(path, value):
    """Publish complete UTF-8 JSON with owner-only permissions; never touch source logs."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix=".fbn-write-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(canonical(value))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class SkillStore:
    def __init__(self, output_dir, codex_home=None):
        self.root = Path(output_dir).expanduser().resolve()
        if codex_home:
            home = Path(codex_home).expanduser().resolve()
            if self.root == home or home in self.root.parents:
                raise ValueError("Choose an output directory outside Codex's own data directory.")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root/".fbn-state.sqlite3"
        if self.path.is_symlink():
            raise ValueError("The private checkpoint database cannot be a symbolic link.")
        # Reserve the private file with restrictive permissions before SQLite opens it.
        fd = os.open(str(self.path), os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        os.chmod(str(self.path), 0o600)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS summaries (
                    id TEXT PRIMARY KEY, session TEXT NOT NULL, status TEXT NOT NULL,
                    private TEXT NOT NULL, record TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS controls (
                    session TEXT NOT NULL, turn TEXT NOT NULL, summary_id TEXT NOT NULL,
                    PRIMARY KEY(session, turn)
                );
                CREATE TABLE IF NOT EXISTS exports (
                    summary_id TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL,
                    path TEXT NOT NULL, exported_at TEXT NOT NULL
                );
            """)
            import secrets
            db.execute("INSERT OR IGNORE INTO meta VALUES ('salt', ?)", (secrets.token_hex(24),))
            self.salt = db.execute("SELECT value FROM meta WHERE key='salt'").fetchone()[0]

    @contextlib.contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def unpack(row):
        return {"id": row["id"], "session": row["session"], "status": row["status"],
                "private": json.loads(row["private"]), "record": json.loads(row["record"])} if row else None

    def get(self, summary_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM summaries WHERE id=?", (summary_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown summary/draft ID in this output directory.")
        return self.unpack(row)

    def for_session(self, session):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM summaries WHERE session=? ORDER BY rowid", (session,)).fetchall()
        return [self.unpack(row) for row in rows]

    def controls(self, session):
        with self.connect() as db:
            return {row[0] for row in db.execute("SELECT turn FROM controls WHERE session=?", (session,))}

    def put_draft(self, summary_id, session, private, record, control_turns=()):
        with self.connect() as db:
            existing = db.execute("SELECT status FROM summaries WHERE id=?", (summary_id,)).fetchone()
            if existing and existing[0] != "draft":
                raise ValueError("Only a draft can have its boundaries changed.")
            for other in db.execute("SELECT id,status,private FROM summaries WHERE session=? AND id<>? AND status<>'discarded'", (session, summary_id)):
                if other["status"] in {"draft", "pending"}:
                    raise ValueError("Another draft or pending save exists in this chat; reload it before proceeding.")
                if set(private["work_turns"]).intersection(json.loads(other["private"])["work_turns"]):
                    raise ValueError("This work was already saved concurrently; reload the existing summary.")
            db.execute("INSERT OR REPLACE INTO summaries VALUES (?,?,?,?,?,?)",
                       (summary_id, session, "draft", canonical(private), canonical(record), time_iso()))
            for turn in control_turns:
                db.execute("INSERT OR IGNORE INTO controls VALUES (?,?,?)", (session, turn, summary_id))

    def mark_controls(self, row, turn_ids):
        work = set(row["private"]["work_turns"])
        if work.intersection(turn_ids):
            raise ValueError("A selected work turn cannot also be marked as skill control.")
        with self.connect() as db:
            for other in db.execute("SELECT private FROM summaries WHERE session=? AND status IN ('saved','pending')", (row["session"],)):
                if set(json.loads(other[0])["work_turns"]).intersection(turn_ids):
                    raise ValueError("A measured work turn cannot also be skill control.")
            for turn in turn_ids:
                db.execute("INSERT OR IGNORE INTO controls VALUES (?,?,?)", (row["session"], turn, row["id"]))

    def publish(self, row, record, control_turns=()):
        """Journal intended output first; mark work consumed only after publication succeeds."""
        if set(row["private"]["work_turns"]).intersection(control_turns):
            raise ValueError("Work and skill-control turns must be disjoint.")
        with self.connect() as db:
            current = db.execute("SELECT status,record,private FROM summaries WHERE id=?", (row["id"],)).fetchone()
            if current is None or current[0] == "discarded":
                raise ValueError("The draft is no longer available.")
            if current[1] != canonical(row["record"]) or current[2] != canonical(row["private"]):
                raise ValueError("The summary changed concurrently; reload before saving.")
            db.execute("UPDATE summaries SET status='pending',record=?,updated_at=? WHERE id=?",
                       (canonical(record), time_iso(), row["id"]))
            for turn in control_turns:
                db.execute("INSERT OR IGNORE INTO controls VALUES (?,?,?)", (row["session"], turn, row["id"]))
        self.materialize(row["id"])

    def materialize(self, summary_id):
        path = self.root/(summary_id+".json")
        with self.connect() as db:
            row = db.execute("SELECT status,record FROM summaries WHERE id=?", (summary_id,)).fetchone()
            if row is None or row["status"] not in {"pending", "saved"}:
                raise ValueError("Only a saved or pending summary can be materialized.")
            # Hold the same write lock while publishing; an older writer cannot replace a newer file.
            atomic_write(path, json.loads(row["record"]))
            db.execute("UPDATE summaries SET status='saved' WHERE id=?", (summary_id,))
        return path

    def recover(self):
        with self.connect() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM summaries WHERE status='pending'")]
        for summary_id in ids:
            self.materialize(summary_id)
        return len(ids)

    def discard(self, summary_id):
        with self.connect() as db:
            result = db.execute("UPDATE summaries SET status='discarded' WHERE id=? AND status='draft'", (summary_id,))
            if not result.rowcount:
                raise ValueError("Only a draft can be discarded; saved task history is retained.")

    def log_export(self, row, digest_value, path):
        with self.connect() as db:
            db.execute("INSERT INTO exports VALUES (?,?,?,?,?)", (row["id"], row["record"]["revision"], digest_value, str(path), time_iso()))
