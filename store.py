"""Penyimpanan ringan (SQLite): config, persona, memori obrolan, catatan user."""
import os
import sqlite3


class Store:
    def __init__(self, path: str):
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS config (k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS personas (name TEXT PRIMARY KEY, instruction TEXT);
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, channel_id INTEGER, role TEXT,
            author_id INTEGER, author TEXT, content TEXT);
        CREATE INDEX IF NOT EXISTS idx_msg_ch ON messages(channel_id, id);
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, note TEXT);
        """)
        self.db.commit()

    # config
    def get(self, k, default=None):
        r = self.db.execute("SELECT v FROM config WHERE k=?", (k,)).fetchone()
        return r["v"] if r else default

    def set(self, k, v):
        self.db.execute("INSERT OR REPLACE INTO config(k,v) VALUES(?,?)", (k, str(v)))
        self.db.commit()

    # persona
    def seed_persona(self, name, instruction):
        self.db.execute("INSERT OR IGNORE INTO personas VALUES(?,?)", (name, instruction))
        self.db.commit()

    def set_persona(self, name, instruction):
        self.db.execute("INSERT OR REPLACE INTO personas VALUES(?,?)", (name, instruction))
        self.db.commit()

    def get_persona(self, name):
        r = self.db.execute("SELECT instruction FROM personas WHERE name=?", (name,)).fetchone()
        return r["instruction"] if r else None

    def persona_names(self):
        return [r["name"] for r in self.db.execute("SELECT name FROM personas ORDER BY name")]

    def del_persona(self, name):
        c = self.db.execute("DELETE FROM personas WHERE name=?", (name,)).rowcount
        self.db.commit()
        return c > 0

    # memori obrolan
    def add_message(self, channel_id, role, author_id, author, content, keep=30):
        self.db.execute(
            "INSERT INTO messages(channel_id,role,author_id,author,content) VALUES(?,?,?,?,?)",
            (channel_id, role, author_id, author, content[:1000]))
        self.db.execute(
            "DELETE FROM messages WHERE channel_id=? AND id NOT IN "
            "(SELECT id FROM messages WHERE channel_id=? ORDER BY id DESC LIMIT ?)",
            (channel_id, channel_id, keep))
        self.db.commit()

    def recent(self, channel_id, n):
        return self.db.execute(
            "SELECT role,author_id,author,content FROM "
            "(SELECT * FROM messages WHERE channel_id=? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
            (channel_id, n)).fetchall()

    def clear_messages(self, channel_id=None):
        if channel_id:
            self.db.execute("DELETE FROM messages WHERE channel_id=?", (channel_id,))
        else:
            self.db.execute("DELETE FROM messages")
        self.db.commit()

    # catatan per user
    def add_note(self, user_id, name, note, limit=10):
        n = self.db.execute("SELECT COUNT(*) c FROM notes WHERE user_id=?", (user_id,)).fetchone()["c"]
        if n >= limit:
            return False
        self.db.execute("INSERT INTO notes(user_id,name,note) VALUES(?,?,?)", (user_id, name, note))
        self.db.commit()
        return True

    def notes_of(self, user_id):
        return [r["note"] for r in self.db.execute(
            "SELECT note FROM notes WHERE user_id=? ORDER BY id", (user_id,))]

    def notes_for(self, user_ids):
        out = []
        for uid in user_ids:
            rows = self.db.execute("SELECT name,note FROM notes WHERE user_id=? ORDER BY id", (uid,)).fetchall()
            if rows:
                out.append((rows[0]["name"], [r["note"] for r in rows]))
        return out

    def clear_notes(self, user_id):
        self.db.execute("DELETE FROM notes WHERE user_id=?", (user_id,))
        self.db.commit()

    def counts(self):
        m = self.db.execute("SELECT COUNT(*) c FROM messages").fetchone()["c"]
        n = self.db.execute("SELECT COUNT(*) c FROM notes").fetchone()["c"]
        return m, n
