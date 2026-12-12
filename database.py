import sqlite3
from config import DB_PATH

def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db

def init_db():
    with connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS users(
            user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
            xp INTEGER NOT NULL DEFAULT 0, joined_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS progress(
            user_id INTEGER NOT NULL, lesson_id TEXT NOT NULL,
            completed_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(user_id, lesson_id)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS quiz_results(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
            topic TEXT, score INTEGER, total INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")

def touch_user(user):
    with connect() as db:
        db.execute("""INSERT INTO users(user_id,username,first_name) VALUES(?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, first_name=excluded.first_name""",
        (user.id, user.username or "", user.first_name or ""))

def get_user(user_id):
    with connect() as db:
        return db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()

def add_xp(user_id, amount):
    with connect() as db:
        db.execute("UPDATE users SET xp=xp+? WHERE user_id=?", (amount, user_id))

def complete_lesson(user_id, lesson_id):
    with connect() as db:
        cur = db.execute("INSERT OR IGNORE INTO progress(user_id,lesson_id) VALUES(?,?)",
                         (user_id, lesson_id))
        if cur.rowcount:
            db.execute("UPDATE users SET xp=xp+20 WHERE user_id=?", (user_id,))
            return True
        return False

def completed_ids(user_id):
    with connect() as db:
        return {r["lesson_id"] for r in db.execute(
            "SELECT lesson_id FROM progress WHERE user_id=?", (user_id,)).fetchall()}

def save_quiz(user_id, topic, score, total):
    with connect() as db:
        db.execute("INSERT INTO quiz_results(user_id,topic,score,total) VALUES(?,?,?,?)",
                   (user_id, topic, score, total))

def leaderboard(limit=10):
    with connect() as db:
        return db.execute("SELECT first_name,username,xp FROM users ORDER BY xp DESC LIMIT ?",
                          (limit,)).fetchall()
