
import sqlite3

from config import DB_PATH


def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def init_db():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users(
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                xp INTEGER NOT NULL DEFAULT 0,
                joined_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS progress(
                user_id INTEGER NOT NULL,
                lesson_id TEXT NOT NULL,
                completed_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id, lesson_id)
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS quiz_results(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                topic TEXT,
                score INTEGER,
                total INTEGER,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)


def touch_user(user):
    with connect() as db:
        db.execute("""
            INSERT INTO users(user_id, username, first_name)
            VALUES(?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name
        """, (
            user.id,
            user.username or "",
            user.first_name or ""
        ))


def get_user(user_id):
    with connect() as db:
        return db.execute(
            "SELECT * FROM users WHERE user_id = ?",
            (user_id,)
        ).fetchone()


def add_xp(user_id, amount):
    with connect() as db:
        db.execute(
            "UPDATE users SET xp = xp + ? WHERE user_id = ?",
            (amount, user_id)
        )


def complete_lesson(user_id, lesson_id):
    with connect() as db:
        cur = db.execute("""
            INSERT OR IGNORE INTO progress(user_id, lesson_id)
            VALUES(?, ?)
        """, (user_id, lesson_id))

        if cur.rowcount:
            db.execute(
                "UPDATE users SET xp = xp + 20 WHERE user_id = ?",
                (user_id,)
            )
            return True

        return False


def completed_ids(user_id):
    with connect() as db:
        rows = db.execute("""
            SELECT lesson_id
            FROM progress
            WHERE user_id = ?
        """, (user_id,)).fetchall()

        return {row["lesson_id"] for row in rows}


def save_quiz(user_id, topic, score, total):
    with connect() as db:
        db.execute("""
            INSERT INTO quiz_results(user_id, topic, score, total)
            VALUES(?, ?, ?, ?)
        """, (user_id, topic, score, total))


def quiz_reward_available(user_id, topic):
    with connect() as db:
        result = db.execute("""
            SELECT 1
            FROM quiz_results
            WHERE user_id = ? AND topic = ?
            LIMIT 1
        """, (user_id, topic)).fetchone()

        return result is None


def save_quiz_once(user_id, topic, score, total):
    reward = max(0, score) * 10

    with connect() as db:
        existing = db.execute("""
            SELECT 1
            FROM quiz_results
            WHERE user_id = ? AND topic = ?
            LIMIT 1
        """, (user_id, topic)).fetchone()

        if existing:
            return False

        db.execute("""
            INSERT INTO quiz_results(user_id, topic, score, total)
            VALUES(?, ?, ?, ?)
        """, (user_id, topic, score, total))

        db.execute("""
            UPDATE users
            SET xp = xp + ?
            WHERE user_id = ?
        """, (reward, user_id))

        return True


def leaderboard(limit=10):
    with connect() as db:
        return db.execute("""
            SELECT first_name, username, xp
            FROM users
            ORDER BY xp DESC
            LIMIT ?
        """, (limit,)).fetchall()


# ==========================================
# ADMIN STATISTICS
# ==========================================

def count_users():
    with connect() as db:
        return db.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]


def count_new_users(days=7):
    days = max(1, int(days))

    with connect() as db:
        return db.execute("""
            SELECT COUNT(*)
            FROM users
            WHERE datetime(joined_at) >= datetime('now', ?)
        """, (f"-{days} days",)).fetchone()[0]


def count_completed_lessons():
    with connect() as db:
        return db.execute(
            "SELECT COUNT(*) FROM progress"
        ).fetchone()[0]


def count_quiz_attempts():
    with connect() as db:
        return db.execute(
            "SELECT COUNT(*) FROM quiz_results"
        ).fetchone()[0]
