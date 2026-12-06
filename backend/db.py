"""Tiny SQLite helper layer. All queries use bound parameters (no string formatting of user input)."""
import sqlite3

from flask import current_app, g

CATEGORIES = [
    ("Hackathons", "hackathons", "bi-code-slash"),
    ("Technical Symposiums", "technical-symposiums", "bi-cpu"),
    ("Workshops", "workshops", "bi-tools"),
    ("Seminars", "seminars", "bi-mic"),
    ("Cultural Events", "cultural-events", "bi-music-note-beamed"),
    ("Sports Tournaments", "sports-tournaments", "bi-trophy"),
    ("College Festivals", "college-festivals", "bi-stars"),
    ("Other Events", "other-events", "bi-grid"),
]


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    conn = get_db()
    with open(current_app.config["SCHEMA"], encoding="utf-8") as fh:
        conn.executescript(fh.read())
    conn.executemany(
        "INSERT OR IGNORE INTO categories (name, slug, icon) VALUES (?, ?, ?)", CATEGORIES
    )
    conn.commit()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    if one:
        return rows[0] if rows else None
    return rows


def execute(sql, args=()):
    conn = get_db()
    cur = conn.execute(sql, args)
    conn.commit()
    return cur.lastrowid
