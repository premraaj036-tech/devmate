"""Users, logins, each user's chat list and daily usage.

Passwords are never stored, only a salted scrypt hash. Login tokens are stored hashed too.
"""
import hashlib
import secrets
import sqlite3
import threading
import time

LOGIN_DAYS = 30
RESET_MINUTES = 30
TABLES = (
    "CREATE TABLE IF NOT EXISTS dm_users (id TEXT PRIMARY KEY, name TEXT NOT NULL, pwhash TEXT)",
    "CREATE TABLE IF NOT EXISTS dm_logins (token TEXT PRIMARY KEY, user_id TEXT NOT NULL,"
    " expires BIGINT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS dm_chats (user_id TEXT NOT NULL, session TEXT NOT NULL,"
    " title TEXT NOT NULL, updated BIGINT NOT NULL, PRIMARY KEY (user_id, session))",
    "CREATE TABLE IF NOT EXISTS dm_feedback (user_id TEXT NOT NULL, session TEXT NOT NULL,"
    " rating INTEGER NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,"
    " comment TEXT NOT NULL, created BIGINT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS dm_reviews (user_id TEXT PRIMARY KEY, stars INTEGER NOT NULL,"
    " comment TEXT NOT NULL, created BIGINT NOT NULL, updated BIGINT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS dm_usage (user_id TEXT NOT NULL, day TEXT NOT NULL,"
    " used INTEGER NOT NULL, PRIMARY KEY (user_id, day))",
    "CREATE TABLE IF NOT EXISTS dm_github (user_id TEXT PRIMARY KEY, token TEXT NOT NULL,"
    " login TEXT NOT NULL, created BIGINT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS dm_resets (token TEXT PRIMARY KEY, user_id TEXT NOT NULL,"
    " expires BIGINT NOT NULL)",
)


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${key.hex()}"


def password_matches(password, stored):
    salt = stored.split("$")[0]
    return secrets.compare_digest(hash_password(password, bytes.fromhex(salt)), stored)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, database):
        """The same Postgres URL or SQLite file that holds the chat history."""
        self.pool = self.db = None
        if str(database).startswith(("postgres://", "postgresql://")):
            from psycopg_pool import ConnectionPool

            self.pool = ConnectionPool(str(database), min_size=1, max_size=3, open=True,
                                       check=ConnectionPool.check_connection,
                                       kwargs={"autocommit": True, "prepare_threshold": None})
        else:
            self.db = sqlite3.connect(database, check_same_thread=False, isolation_level=None,
                                      timeout=30)
            self.lock = threading.Lock()
        for table in TABLES:
            self.run(table)
        self.add_column("dm_users", "email", "TEXT")  # accounts made before password reset

    def add_column(self, table, column, kind):
        """Add a column to a table made by an older version. Does nothing if it is there."""
        if self.pool:
            self.run(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {kind}")
        elif column not in [row[1] for row in self.run(f"PRAGMA table_info({table})")]:
            self.run(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")

    def run(self, sql, *values):
        """Run one statement and return its rows. Values are passed apart from the SQL."""
        if self.pool:
            with self.pool.connection() as connection:
                cursor = connection.execute(sql.replace("?", "%s"), values)
                return cursor.fetchall() if cursor.description else []
        with self.lock:
            return self.db.execute(sql, values).fetchall()

    def run_many(self, sql, rows):
        """Run one statement for many rows in one go."""
        if self.pool:
            with self.pool.connection() as connection:
                connection.cursor().executemany(sql.replace("?", "%s"), rows)
            return
        with self.lock:
            self.db.executemany(sql, rows)

    def add_user(self, user_id, name, password=None, email=""):
        """False if that user already exists."""
        rows = self.run("INSERT INTO dm_users (id, name, pwhash, email) VALUES (?, ?, ?, ?)"
                        " ON CONFLICT (id) DO NOTHING RETURNING id",
                        user_id, name, hash_password(password) if password else None, email or None)
        return bool(rows)

    def has_password(self, user_id):
        """True for username and password accounts, False for Google accounts."""
        rows = self.run("SELECT pwhash FROM dm_users WHERE id = ?", user_id)
        return bool(rows and rows[0][0])

    def email_of(self, user_id):
        rows = self.run("SELECT email FROM dm_users WHERE id = ?", user_id)
        return (rows[0][0] or "") if rows else ""

    def set_email(self, user_id, email):
        self.run("UPDATE dm_users SET email = ? WHERE id = ?", email or None, user_id)

    def new_reset(self, user_id):
        """A one-time token for a new password. Only its hash is stored. Older tokens stop working."""
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        self.run("DELETE FROM dm_resets WHERE expires < ? OR user_id = ?", now, user_id)
        self.run("INSERT INTO dm_resets (token, user_id, expires) VALUES (?, ?, ?)",
                 digest(token), user_id, now + RESET_MINUTES * 60)
        return token

    def use_reset(self, token, password):
        """Set the new password if the token is real and not used or expired. The token can
        be used once only, and every device is logged out. Returns True if it worked."""
        rows = self.run("DELETE FROM dm_resets WHERE token = ? AND expires > ? RETURNING user_id",
                        digest(token), int(time.time()))
        if not rows:
            return False
        user_id = rows[0][0]
        self.run("UPDATE dm_users SET pwhash = ? WHERE id = ? AND pwhash IS NOT NULL",
                 hash_password(password), user_id)
        self.run("DELETE FROM dm_resets WHERE user_id = ?", user_id)
        self.end_all_logins(user_id)
        return True

    def set_github(self, user_id, encrypted_token, login):
        """Keep the user's GitHub token (already encrypted) and their GitHub name."""
        self.run("INSERT INTO dm_github (user_id, token, login, created) VALUES (?, ?, ?, ?)"
                 " ON CONFLICT (user_id) DO UPDATE SET token = excluded.token, login = excluded.login,"
                 " created = excluded.created", user_id, encrypted_token, login, int(time.time()))

    def github_of(self, user_id):
        """(encrypted token, GitHub name) or None."""
        rows = self.run("SELECT token, login FROM dm_github WHERE user_id = ?", user_id)
        return tuple(rows[0]) if rows else None

    def clear_github(self, user_id):
        self.run("DELETE FROM dm_github WHERE user_id = ?", user_id)

    def end_all_logins(self, user_id):
        self.run("DELETE FROM dm_logins WHERE user_id = ?", user_id)

    def exists(self, user_id):
        return bool(self.run("SELECT 1 FROM dm_users WHERE id = ?", user_id))

    def check_password(self, user_id, password):
        rows = self.run("SELECT pwhash FROM dm_users WHERE id = ?", user_id)
        if not rows or not rows[0][0]:
            hash_password(password)  # same delay, so names cannot be guessed by timing
            return False
        return password_matches(password, rows[0][0])

    def new_login(self, user_id):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        self.run("DELETE FROM dm_logins WHERE expires < ?", now)
        self.run("INSERT INTO dm_logins (token, user_id, expires) VALUES (?, ?, ?)",
                 digest(token), user_id, now + LOGIN_DAYS * 86400)
        return token

    def user_for(self, token):
        """(id, name) of the logged-in user, or None."""
        rows = self.run("SELECT u.id, u.name FROM dm_logins l JOIN dm_users u ON u.id = l.user_id"
                        " WHERE l.token = ? AND l.expires > ?", digest(token), int(time.time()))
        return tuple(rows[0]) if rows else None

    def end_login(self, token):
        self.run("DELETE FROM dm_logins WHERE token = ?", digest(token))

    def sessions(self, user_id):
        """Every chat id of this user (the list shown on the page stops at 100)."""
        return [row[0] for row in self.run("SELECT session FROM dm_chats WHERE user_id = ?", user_id)]

    def save_chat(self, user_id, session, title):
        self.run("INSERT INTO dm_chats (user_id, session, title, updated) VALUES (?, ?, ?, ?)"
                 " ON CONFLICT (user_id, session) DO UPDATE SET updated = excluded.updated",
                 user_id, session, title, int(time.time()))

    def chats(self, user_id):
        rows = self.run("SELECT session, title FROM dm_chats WHERE user_id = ?"
                        " ORDER BY updated DESC LIMIT 100", user_id)
        return [{"id": session, "title": title} for session, title in rows]

    def delete_chat(self, user_id, session):
        self.run("DELETE FROM dm_chats WHERE user_id = ? AND session = ?", user_id, session)

    def add_feedback(self, user_id, session, rating, question, answer, comment):
        """rating is 1 (good) or -1 (wrong). Kept so the developer can fix mistakes."""
        self.run("INSERT INTO dm_feedback (user_id, session, rating, question, answer, comment, created)"
                 " VALUES (?, ?, ?, ?, ?, ?, ?)", user_id, session, rating, question[:2000],
                 answer[:4000], comment[:500], int(time.time()))

    def save_review(self, user_id, stars, comment):
        """One review per user (1 to 5 stars and some words). Saving again replaces it."""
        now = int(time.time())
        self.run("INSERT INTO dm_reviews (user_id, stars, comment, created, updated) VALUES (?, ?, ?, ?, ?)"
                 " ON CONFLICT (user_id) DO UPDATE SET stars = excluded.stars, comment = excluded.comment,"
                 " updated = excluded.updated", user_id, int(stars), comment[:1000], now, now)

    def review_of(self, user_id):
        rows = self.run("SELECT stars, comment FROM dm_reviews WHERE user_id = ?", user_id)
        return {"stars": rows[0][0], "comment": rows[0][1]} if rows else {"stars": 0, "comment": ""}

    def count_message(self, user_id):
        """Add one to today's count and return it."""
        day = time.strftime("%Y-%m-%d", time.gmtime())
        return self.run("INSERT INTO dm_usage (user_id, day, used) VALUES (?, ?, 1)"
                        " ON CONFLICT (user_id, day) DO UPDATE SET used = dm_usage.used + 1"
                        " RETURNING used", user_id, day)[0][0]

    def export(self, user_id):
        """What this file keeps about the user, apart from chat text and files."""
        who = self.run("SELECT name, email, pwhash IS NOT NULL FROM dm_users WHERE id = ?", user_id)
        name, email, has_password = who[0] if who else ("", None, False)
        feedback = self.run("SELECT session, rating, question, answer, comment, created FROM dm_feedback"
                            " WHERE user_id = ? ORDER BY created", user_id)
        usage = self.run("SELECT day, used FROM dm_usage WHERE user_id = ? ORDER BY day", user_id)
        review = self.review_of(user_id)
        github = self.github_of(user_id)
        return {
            "account": {"name": name, "email": email or "", "login": "password" if has_password else "Google"},
            "feedback": [{"chat": s, "rating": "good" if r > 0 else "wrong", "question": q, "answer": a,
                          "comment": c, "time": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t))}
                         for s, r, q, a, c, t in feedback],
            "review": review if review["stars"] else None,
            "messages_per_day": {day: used for day, used in usage},
            "github": {"connected": bool(github), "name": github[1] if github else ""},  # never the token
        }

    def delete_user(self, user_id):
        """Remove the account and everything in this file that belongs to it."""
        for table in ("dm_resets", "dm_logins", "dm_chats", "dm_feedback", "dm_reviews", "dm_usage", "dm_github"):
            self.run(f"DELETE FROM {table} WHERE user_id = ?", user_id)
        self.run("DELETE FROM dm_users WHERE id = ?", user_id)
