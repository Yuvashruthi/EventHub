"""Lightweight, explainable recommender (content-based).

This is the hook for the future AI phase: swap `recommend_events` with an ML model
(TF-IDF / embeddings / collaborative filtering) without touching the routes or templates.
Score = 3 * (keyword overlap with the user's interests)
      + 2 * (how often the user liked/saved this category)
      + 0.1 * (popularity)
"""
import re
from collections import Counter
from datetime import date

import db

STOP = {"the", "and", "for", "with", "from", "this", "that", "will", "you", "are", "your", "our",
        "event", "events", "college", "students", "student", "join", "all"}


def _tokens(text):
    return {t for t in re.findall(r"[a-z0-9+#]+", (text or "").lower()) if len(t) > 2 and t not in STOP}


def recommend_events(user, limit=4):
    uid = user["id"]
    interests = _tokens(user.get("interests"))
    affinity = Counter(
        r["category_id"]
        for r in db.query(
            """SELECT e.category_id FROM events e JOIN likes l ON l.event_id = e.id WHERE l.user_id = ?
               UNION ALL
               SELECT e.category_id FROM events e JOIN saved_events s ON s.event_id = e.id WHERE s.user_id = ?""",
            (uid, uid),
        )
    )
    rows = db.query(
        """SELECT e.id, e.title, e.description, e.event_date, e.poster, e.category_id,
                  c.name AS category_name, c.slug AS category_slug, c.icon AS category_icon,
                  (SELECT COUNT(*) FROM likes WHERE event_id = e.id) AS popularity
           FROM events e JOIN categories c ON c.id = e.category_id
           WHERE e.status != 'completed' AND e.event_date >= ?
             AND e.id NOT IN (SELECT event_id FROM saved_events WHERE user_id = ?)""",
        (date.today().isoformat(), uid),
    )
    scored = []
    for r in rows:
        overlap = len(interests & _tokens(f"{r['title']} {r['category_name']} {r['description']}"))
        score = 3 * overlap + 2 * affinity.get(r["category_id"], 0) + 0.1 * r["popularity"]
        item = dict(r)
        item["score"] = round(score, 2)
        scored.append(item)
    scored.sort(key=lambda x: (-x["score"], x["event_date"]))
    return scored[:limit]
