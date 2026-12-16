"""Users, logins, each user's chat list and daily usage.

Passwords are never stored, only a salted scrypt hash. Login tokens are stored hashed too.
"""
import hashlib
import secrets
import sqlite3
import threading
import time

LOGIN_DAYS = 30
TABLES = (
    "CREATE TABLE IF NOT EXISTS dm_users (id TEXT PRIMARY KEY, name TEXT NOT NULL, pwhash TEXT)",
    "CREATE TABLE IF NOT EXISTS dm_logins (token TEXT PRIMARY KEY, user_id TEXT NOT NULL,"
    " expires BIGINT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS dm_chats (user_id TEXT NOT NULL, session TEXT NOT NULL,"
    " title TEXT NOT NULL, updated BIGINT NOT NULL, PRIMARY KEY (user_id, session))",
    "CREATE TABLE IF NOT EXISTS dm_feedback (user_id TEXT NOT NULL, session TEXT NOT NULL,"
    " rating INTEGER NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,"
    " comment TEXT NOT NULL, created BIGINT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS dm_usage (user_id TEXT NOT NULL, day TEXT NOT NULL,"
    " used INTEGER NOT NULL, PRIMARY KEY (user_id, day))",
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

    def add_user(self, user_id, name, password=None):
        """False if that user already exists."""
        rows = self.run("INSERT INTO dm_users (id, name, pwhash) VALUES (?, ?, ?)"
                        " ON CONFLICT (id) DO NOTHING RETURNING id",
                        user_id, name, hash_password(password) if password else None)
        return bool(rows)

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

    def count_message(self, user_id):
        """Add one to today's count and return it."""
        day = time.strftime("%Y-%m-%d", time.gmtime())
        return self.run("INSERT INTO dm_usage (user_id, day, used) VALUES (?, ?, 1)"
                        " ON CONFLICT (user_id, day) DO UPDATE SET used = dm_usage.used + 1"
                        " RETURNING used", user_id, day)[0][0]
