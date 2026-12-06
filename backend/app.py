"""EventHub - Smart Event Discovery and Announcement Platform (Flask backend)."""
import math
import os
import re
import secrets
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlparse

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from PIL import Image
from werkzeug.security import check_password_hash, generate_password_hash

import db as database
from config import Config
from db import execute, query
from recommender import recommend_events

app = Flask(__name__, template_folder="../frontend/templates", static_folder="../frontend/static")
app.config.from_object(Config)
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
os.makedirs(os.path.dirname(app.config["DATABASE"]), exist_ok=True)
Image.MAX_IMAGE_PIXELS = 40_000_000  # guards against decompression bombs
app.teardown_appcontext(database.close_db)
with app.app_context():
    database.init_db()

EVENT_STATUSES = ("upcoming", "ongoing", "completed")
MODES = ("offline", "online", "hybrid")
ROLES = ("student", "organizer")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FORMAT_EXT = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "GIF": "gif"}
DUMMY_HASH = generate_password_hash("not-a-real-password")
LIKE_ESCAPE = " ESCAPE '\\'"

EVENT_SELECT = """
    SELECT e.*, c.name AS category_name, c.slug AS category_slug, c.icon AS category_icon,
           u.name AS organizer_name, u.college AS organizer_college,
           (SELECT COUNT(*) FROM likes WHERE event_id = e.id) AS like_count,
           (SELECT COUNT(*) FROM saved_events WHERE event_id = e.id) AS save_count,
           EXISTS(SELECT 1 FROM likes WHERE event_id = e.id AND user_id = :uid) AS liked,
           EXISTS(SELECT 1 FROM saved_events WHERE event_id = e.id AND user_id = :uid) AS saved
"""


# --------------------------------------------------------------------------- hooks
@app.before_request
def load_user_and_protect():
    if request.endpoint == "static":
        return
    g.user = None
    uid = session.get("user_id")
    if uid:
        row = query("SELECT id, name, email, role, college, bio, interests, created_at "
                    "FROM users WHERE id = ?", (uid,), one=True)
        if row:
            g.user = dict(row)
        else:
            session.clear()
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):  # CSRF protection
        sent = request.form.get("_csrf") or request.headers.get("X-CSRFToken") or ""
        expected = session.get("_csrf", "")
        if not expected or not secrets.compare_digest(sent.encode(), expected.encode()):
            abort(400)
    elif g.user and request.method == "GET":
        generate_reminders(g.user["id"])


@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return resp


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.context_processor
def inject_globals():
    user = getattr(g, "user", None)
    unread = 0
    if user:
        unread = query("SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND is_read = 0",
                       (user["id"],), one=True)["c"]
    return dict(current_user=user, unread_count=unread,
                categories=query("SELECT * FROM categories ORDER BY id"),
                today=date.today().isoformat())


@app.template_filter("nice_date")
def nice_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%a, %d %b %Y")
    except (TypeError, ValueError):
        return value or ""


@app.template_filter("short_date")
def short_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d %b")
    except (TypeError, ValueError):
        return value or ""


@app.template_filter("nice_time")
def nice_time(value):
    try:
        return datetime.strptime(value, "%H:%M").strftime("%I:%M %p").lstrip("0")
    except (TypeError, ValueError):
        return value or ""


@app.template_filter("timeago")
def timeago(value):
    try:
        then = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return ""
    secs = (datetime.now(timezone.utc).replace(tzinfo=None) - then).total_seconds()
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)}m ago"
    if secs < 86400:
        return f"{int(secs // 3600)}h ago"
    if secs < 86400 * 7:
        return f"{int(secs // 86400)}d ago"
    return then.strftime("%d %b %Y")


@app.template_filter("initials")
def initials(name):
    parts = [p for p in (name or "?").split() if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


# --------------------------------------------------------------------------- helpers
def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.user:
            if request.headers.get("X-Requested-With") == "fetch":
                return jsonify(error="login_required", login_url=url_for("login")), 401
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def organizer_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user["role"] != "organizer":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def safe_next(target):
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return None


def valid_date(value):
    try:
        datetime.strptime(value or "", "%Y-%m-%d")
        return value
    except ValueError:
        return ""


def valid_url(value):
    p = urlparse(value or "")
    return p.scheme in ("http", "https") and bool(p.netloc)


def like_pattern(text):
    esc = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


def parse_filters(args, default_sort="newest"):
    f = {
        "q": args.get("q", "").strip()[:100],
        "category": args.get("category", "").strip()[:60],
        "date_from": valid_date(args.get("date_from", "")),
        "date_to": valid_date(args.get("date_to", "")),
        "location": args.get("location", "").strip()[:80],
        "status": args.get("status", ""),
        "sort": args.get("sort", default_sort),
    }
    if f["sort"] not in ("newest", "upcoming"):
        f["sort"] = default_sort
    if f["status"] not in EVENT_STATUSES:
        f["status"] = ""
    try:
        f["page"] = max(1, int(args.get("page", 1)))
    except ValueError:
        f["page"] = 1
    return f


def filter_args(f):
    return {k: v for k, v in f.items() if v and k != "page"}


def fetch_events(f, per_page=9, extra_where="", joins=""):
    """Search / filter / sort / paginate events. Returns (list_of_dicts, total_count)."""
    params = {"uid": g.user["id"] if g.user else 0, "today": date.today().isoformat()}
    where = ["1=1"]
    if extra_where:
        where.append(extra_where)
    if f.get("q"):
        where.append("(e.title LIKE :q" + LIKE_ESCAPE + " OR e.description LIKE :q" + LIKE_ESCAPE +
                     " OR e.venue LIKE :q" + LIKE_ESCAPE + " OR e.location LIKE :q" + LIKE_ESCAPE +
                     " OR c.name LIKE :q" + LIKE_ESCAPE + " OR u.name LIKE :q" + LIKE_ESCAPE + ")")
        params["q"] = like_pattern(f["q"])
    if f.get("category"):
        where.append("c.slug = :cat")
        params["cat"] = f["category"]
    if f.get("date_from"):
        where.append("e.event_date >= :df")
        params["df"] = f["date_from"]
    if f.get("date_to"):
        where.append("e.event_date <= :dt")
        params["dt"] = f["date_to"]
    if f.get("location"):
        where.append("e.location = :loc")
        params["loc"] = f["location"]
    if f.get("status"):
        where.append("e.status = :status")
        params["status"] = f["status"]

    base = (f" FROM events e {joins} JOIN categories c ON c.id = e.category_id "
            f"JOIN users u ON u.id = e.organizer_id WHERE {' AND '.join(where)}")
    total = query("SELECT COUNT(*) AS c" + base, params, one=True)["c"]
    if f.get("sort") == "upcoming":
        order = "(e.event_date < :today) ASC, e.event_date ASC, e.event_time ASC"
    else:
        order = "e.created_at DESC, e.id DESC"
    params["limit"] = per_page
    params["offset"] = (f.get("page", 1) - 1) * per_page
    rows = query(EVENT_SELECT + base + f" ORDER BY {order} LIMIT :limit OFFSET :offset", params)
    return [dict(r) for r in rows], total


def get_event(event_id):
    row = query(EVENT_SELECT + " FROM events e JOIN categories c ON c.id = e.category_id "
                "JOIN users u ON u.id = e.organizer_id WHERE e.id = :id",
                {"uid": g.user["id"] if g.user else 0, "id": event_id}, one=True)
    return dict(row) if row else None


def get_locations():
    return [r["location"] for r in query("SELECT DISTINCT location FROM events ORDER BY location")]


def paginate_ctx(f, total, per_page):
    return dict(f=f, total=total, page=f["page"], pages=max(1, math.ceil(total / per_page)),
                base_args=filter_args(f), locations=get_locations())


def notify_all_students(event_id, message, ntype="new_event"):
    execute("INSERT INTO notifications (user_id, event_id, type, message) "
            "SELECT id, ?, ?, ? FROM users WHERE role = 'student'", (event_id, ntype, message))


def notify_engaged(event_id, message, ntype="update"):
    execute("INSERT INTO notifications (user_id, event_id, type, message) "
            "SELECT user_id, ?, ?, ? FROM (SELECT user_id FROM likes WHERE event_id = ? "
            "UNION SELECT user_id FROM saved_events WHERE event_id = ?)",
            (event_id, ntype, message, event_id, event_id))


def generate_reminders(user_id):
    """Create reminders for saved events that happen within the next 2 days (deduplicated)."""
    today = date.today()
    rows = query(
        """SELECT e.id, e.title, e.event_date FROM events e
           JOIN saved_events s ON s.event_id = e.id
           WHERE s.user_id = ? AND e.status != 'completed' AND e.event_date BETWEEN ? AND ?""",
        (user_id, today.isoformat(), (today + timedelta(days=2)).isoformat()))
    for r in rows:
        if r["event_date"] == today.isoformat():
            when = "today"
        elif r["event_date"] == (today + timedelta(days=1)).isoformat():
            when = "tomorrow"
        else:
            when = "on " + nice_date(r["event_date"])
        execute("INSERT OR IGNORE INTO notifications (user_id, event_id, type, message, dedupe_key) "
                "VALUES (?, ?, 'reminder', ?, ?)",
                (user_id, r["id"], f"Reminder: your saved event “{r['title']}” starts {when}.",
                 f"reminder:{r['id']}:{r['event_date']}"))


def save_poster(file_storage):
    """Validate (extension, real image content, size) and store with a random file name."""
    if not file_storage or not file_storage.filename:
        return None, None
    name = file_storage.filename
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in app.config["ALLOWED_EXTENSIONS"]:
        return None, "Poster must be a PNG, JPG, WEBP or GIF image."
    try:
        img = Image.open(file_storage.stream)
        fmt = img.format
        img.verify()
    except Exception:
        return None, "The uploaded poster is not a valid image."
    if fmt not in FORMAT_EXT:
        return None, "Unsupported image format."
    file_storage.stream.seek(0)
    filename = f"{uuid.uuid4().hex}.{FORMAT_EXT[fmt]}"
    file_storage.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
    return filename, None


def delete_poster(filename):
    if filename:
        path = os.path.join(app.config["UPLOAD_FOLDER"], os.path.basename(filename))
        if os.path.isfile(path):
            os.remove(path)


def parse_event_form(form):
    d = {k: form.get(k, "").strip() for k in (
        "title", "description", "category_id", "event_date", "event_time", "mode", "venue",
        "location", "meeting_link", "eligibility", "registration_deadline", "registration_link", "status")}
    errors = []
    if not 3 <= len(d["title"]) <= 120:
        errors.append("Title must be 3–120 characters.")
    if not 10 <= len(d["description"]) <= 5000:
        errors.append("Description must be 10–5000 characters.")
    if not d["category_id"].isdigit() or not query("SELECT 1 FROM categories WHERE id = ?",
                                                   (d["category_id"],), one=True):
        errors.append("Please choose a valid category.")
    if not valid_date(d["event_date"]):
        errors.append("Please enter a valid event date.")
    try:
        datetime.strptime(d["event_time"], "%H:%M")
    except ValueError:
        errors.append("Please enter a valid event time.")
    if d["mode"] not in MODES:
        errors.append("Please choose a valid event mode.")
    if d["status"] not in EVENT_STATUSES:
        d["status"] = "upcoming"
    if d["mode"] in ("offline", "hybrid") and not d["venue"]:
        errors.append("Venue is required for offline / hybrid events.")
    if d["mode"] == "online" and not d["location"]:
        d["location"] = "Online"
    if not d["location"] or len(d["location"]) > 80:
        errors.append("Location (city) is required (max 80 characters).")
    if len(d["venue"]) > 150:
        errors.append("Venue is too long (max 150 characters).")
    if d["mode"] in ("online", "hybrid") and not d["meeting_link"]:
        errors.append("Meeting link is required for online / hybrid events.")
    if d["meeting_link"] and not valid_url(d["meeting_link"]):
        errors.append("Meeting link must start with http:// or https://")
    if d["registration_link"] and not valid_url(d["registration_link"]):
        errors.append("Registration link must start with http:// or https://")
    if len(d["eligibility"]) > 300:
        errors.append("Eligibility text is too long (max 300 characters).")
    if d["registration_deadline"]:
        if not valid_date(d["registration_deadline"]):
            errors.append("Please enter a valid registration deadline.")
        elif valid_date(d["event_date"]) and d["registration_deadline"] > d["event_date"]:
            errors.append("Registration deadline cannot be after the event date.")
    return d, errors


def get_owned_event(event_id):
    ev = query("SELECT * FROM events WHERE id = ?", (event_id,), one=True)
    if not ev:
        abort(404)
    if ev["organizer_id"] != g.user["id"]:
        abort(403)
    return dict(ev)


# --------------------------------------------------------------------------- public pages
@app.route("/")
def index():
    f = {"sort": "upcoming", "page": 1}
    events, _ = fetch_events(f, per_page=6, extra_where="e.status != 'completed'")
    stats = {
        "events": query("SELECT COUNT(*) AS c FROM events", one=True)["c"],
        "organizers": query("SELECT COUNT(*) AS c FROM users WHERE role='organizer'", one=True)["c"],
        "students": query("SELECT COUNT(*) AS c FROM users WHERE role='student'", one=True)["c"],
    }
    return render_template("index.html", events=events, stats=stats)


@app.route("/explore")
def explore():
    f = parse_filters(request.args, "upcoming")
    events, total = fetch_events(f, per_page=9)
    return render_template("explore.html", events=events, **paginate_ctx(f, total, 9))


@app.route("/feed")
def feed():
    f = parse_filters(request.args, "newest")
    events, total = fetch_events(f, per_page=6)
    recs = recommend_events(g.user) if g.user and g.user["role"] == "student" else []
    return render_template("feed.html", events=events, recs=recs, **paginate_ctx(f, total, 6))


@app.route("/event/<int:event_id>")
def event_detail(event_id):
    ev = get_event(event_id)
    if not ev:
        abort(404)
    is_owner = bool(g.user and g.user["id"] == ev["organizer_id"])
    viewed = session.get("viewed", [])
    if not is_owner and event_id not in viewed:  # count a view once per session
        execute("UPDATE events SET views = views + 1 WHERE id = ?", (event_id,))
        ev["views"] += 1
        session["viewed"] = (viewed + [event_id])[-200:]
    related, _ = fetch_events({"category": ev["category_slug"], "sort": "upcoming", "page": 1},
                              per_page=3, extra_where=f"e.id != {int(event_id)} AND e.status != 'completed'")
    deadline_passed = bool(ev["registration_deadline"] and ev["registration_deadline"] < date.today().isoformat())
    return render_template("event_detail.html", event=ev, is_owner=is_owner, related=related,
                           deadline_passed=deadline_passed)


# --------------------------------------------------------------------------- auth
@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))
    form = {}
    if request.method == "POST":
        form = {k: request.form.get(k, "").strip() for k in ("name", "email", "role", "college")}
        form["email"] = form["email"].lower()
        password, confirm = request.form.get("password", ""), request.form.get("confirm", "")
        errors = []
        if not 2 <= len(form["name"]) <= 80:
            errors.append("Name must be 2–80 characters.")
        if not EMAIL_RE.match(form["email"]) or len(form["email"]) > 120:
            errors.append("Please enter a valid email address.")
        if form["role"] not in ROLES:
            errors.append("Please choose a role.")
        if len(form["college"]) > 120:
            errors.append("College name is too long.")
        if len(password) < 8 or not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
            errors.append("Password must be at least 8 characters and contain a letter and a number.")
        if password != confirm:
            errors.append("Passwords do not match.")
        if not errors:
            try:
                uid = execute("INSERT INTO users (name, email, password_hash, role, college) VALUES (?,?,?,?,?)",
                              (form["name"], form["email"], generate_password_hash(password),
                               form["role"], form["college"]))
            except sqlite3.IntegrityError:
                errors.append("An account with this email already exists.")
        if errors:
            for e in errors:
                flash(e, "danger")
        else:
            session.clear()
            session["user_id"] = uid
            flash("Welcome to EventHub! Your account has been created.", "success")
            return redirect(url_for("dashboard"))
    return render_template("register.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    nxt = safe_next(request.values.get("next"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = query("SELECT id, password_hash FROM users WHERE email = ?", (email,), one=True)
        ok = check_password_hash(user["password_hash"] if user else DUMMY_HASH, password)
        if user and ok:
            session.clear()
            session["user_id"] = user["id"]
            flash("Logged in successfully.", "success")
            return redirect(nxt or url_for("dashboard"))
        flash("Invalid email or password.", "danger")
    return render_template("login.html", next=nxt)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    return redirect(url_for("organizer_dashboard" if g.user["role"] == "organizer" else "feed"))


# --------------------------------------------------------------------------- organizer
@app.route("/organizer")
@organizer_required
def organizer_dashboard():
    rows = query(
        """SELECT e.*, c.name AS category_name, c.slug AS category_slug,
                  (SELECT COUNT(*) FROM likes WHERE event_id = e.id) AS like_count,
                  (SELECT COUNT(*) FROM saved_events WHERE event_id = e.id) AS save_count
           FROM events e JOIN categories c ON c.id = e.category_id
           WHERE e.organizer_id = ? ORDER BY e.created_at DESC, e.id DESC""", (g.user["id"],))
    events = [dict(r) for r in rows]
    totals = {"events": len(events), "likes": sum(e["like_count"] for e in events),
              "views": sum(e["views"] for e in events), "saves": sum(e["save_count"] for e in events)}
    return render_template("organizer_dashboard.html", events=events, totals=totals,
                           statuses=EVENT_STATUSES)


@app.route("/organizer/event/new", methods=["GET", "POST"])
@organizer_required
def event_new():
    if request.method == "POST":
        data, errors = parse_event_form(request.form)
        poster = None
        if not errors:
            poster, perr = save_poster(request.files.get("poster"))
            if perr:
                errors.append(perr)
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("event_form.html", event=data, editing=False, modes=MODES,
                                   statuses=EVENT_STATUSES)
        eid = execute(
            """INSERT INTO events (organizer_id, category_id, title, description, event_date, event_time,
                                   mode, venue, location, meeting_link, eligibility, registration_deadline,
                                   registration_link, poster, status)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (g.user["id"], data["category_id"], data["title"], data["description"], data["event_date"],
             data["event_time"], data["mode"], data["venue"], data["location"], data["meeting_link"],
             data["eligibility"], data["registration_deadline"] or None, data["registration_link"],
             poster, data["status"]))
        notify_all_students(eid, f"New event: {data['title']} by {g.user['name']}")
        flash("Event published! Students have been notified.", "success")
        return redirect(url_for("event_detail", event_id=eid))
    return render_template("event_form.html", event={"mode": "offline", "status": "upcoming"},
                           editing=False, modes=MODES, statuses=EVENT_STATUSES)


@app.route("/organizer/event/<int:event_id>/edit", methods=["GET", "POST"])
@organizer_required
def event_edit(event_id):
    ev = get_owned_event(event_id)
    if request.method == "POST":
        data, errors = parse_event_form(request.form)
        new_poster = None
        if not errors:
            new_poster, perr = save_poster(request.files.get("poster"))
            if perr:
                errors.append(perr)
        if errors:
            for e in errors:
                flash(e, "danger")
            data["id"], data["poster"] = ev["id"], ev["poster"]
            return render_template("event_form.html", event=data, editing=True, modes=MODES,
                                   statuses=EVENT_STATUSES)
        poster = ev["poster"]
        if new_poster:
            delete_poster(poster)
            poster = new_poster
        elif request.form.get("remove_poster"):
            delete_poster(poster)
            poster = None
        execute(
            """UPDATE events SET category_id=?, title=?, description=?, event_date=?, event_time=?, mode=?,
                      venue=?, location=?, meeting_link=?, eligibility=?, registration_deadline=?,
                      registration_link=?, poster=?, status=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=? AND organizer_id=?""",
            (data["category_id"], data["title"], data["description"], data["event_date"], data["event_time"],
             data["mode"], data["venue"], data["location"], data["meeting_link"], data["eligibility"],
             data["registration_deadline"] or None, data["registration_link"], poster, data["status"],
             event_id, g.user["id"]))
        notify_engaged(event_id, f"Update: “{data['title']}” was updated by the organizer.")
        flash("Event updated.", "success")
        return redirect(url_for("event_detail", event_id=event_id))
    return render_template("event_form.html", event=ev, editing=True, modes=MODES, statuses=EVENT_STATUSES)


@app.route("/organizer/event/<int:event_id>/delete", methods=["POST"])
@organizer_required
def event_delete(event_id):
    ev = get_owned_event(event_id)
    delete_poster(ev["poster"])
    execute("DELETE FROM events WHERE id = ? AND organizer_id = ?", (event_id, g.user["id"]))
    flash("Event deleted.", "info")
    return redirect(url_for("organizer_dashboard"))


@app.route("/organizer/event/<int:event_id>/status", methods=["POST"])
@organizer_required
def event_status(event_id):
    ev = get_owned_event(event_id)
    status = request.form.get("status", "")
    if status not in EVENT_STATUSES:
        abort(400)
    if status != ev["status"]:
        execute("UPDATE events SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND organizer_id = ?",
                (status, event_id, g.user["id"]))
        notify_engaged(event_id, f"Status update: “{ev['title']}” is now {status}.")
    flash(f"Status changed to {status}.", "success")
    return redirect(url_for("organizer_dashboard"))


# --------------------------------------------------------------------------- interactions
def _toggle(table, event_id):
    if not query("SELECT 1 FROM events WHERE id = ?", (event_id,), one=True):
        abort(404)
    uid = g.user["id"]
    exists = query(f"SELECT 1 FROM {table} WHERE user_id = ? AND event_id = ?", (uid, event_id), one=True)
    if exists:
        execute(f"DELETE FROM {table} WHERE user_id = ? AND event_id = ?", (uid, event_id))
    else:
        execute(f"INSERT INTO {table} (user_id, event_id) VALUES (?, ?)", (uid, event_id))
    count = query(f"SELECT COUNT(*) AS c FROM {table} WHERE event_id = ?", (event_id,), one=True)["c"]
    return jsonify(active=not exists, count=count)


@app.route("/event/<int:event_id>/like", methods=["POST"])
@login_required
def toggle_like(event_id):
    return _toggle("likes", event_id)


@app.route("/event/<int:event_id>/save", methods=["POST"])
@login_required
def toggle_save(event_id):
    return _toggle("saved_events", event_id)


@app.route("/saved")
@login_required
def saved():
    f = parse_filters(request.args, "upcoming")
    events, total = fetch_events(
        f, per_page=9, joins="JOIN saved_events sv ON sv.event_id = e.id AND sv.user_id = :uid")
    return render_template("saved.html", events=events, **paginate_ctx(f, total, 9))


# --------------------------------------------------------------------------- notifications
@app.route("/notifications")
@login_required
def notifications():
    rows = query("SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC, id DESC LIMIT 100",
                 (g.user["id"],))
    return render_template("notifications.html", items=[dict(r) for r in rows])


@app.route("/notifications/read-all", methods=["POST"])
@login_required
def notifications_read_all():
    execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (g.user["id"],))
    return redirect(url_for("notifications"))


@app.route("/notifications/<int:nid>/open")
@login_required
def notification_open(nid):
    n = query("SELECT * FROM notifications WHERE id = ? AND user_id = ?", (nid, g.user["id"]), one=True)
    if not n:
        abort(404)
    execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (nid,))
    return redirect(url_for("event_detail", event_id=n["event_id"]) if n["event_id"] else url_for("notifications"))


# --------------------------------------------------------------------------- profile
@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        college = request.form.get("college", "").strip()
        bio = request.form.get("bio", "").strip()
        interests = request.form.get("interests", "").strip()
        if not 2 <= len(name) <= 80 or len(college) > 120 or len(bio) > 500 or len(interests) > 200:
            flash("Please check your inputs (name 2–80 chars, college ≤120, bio ≤500, interests ≤200).", "danger")
        else:
            execute("UPDATE users SET name=?, college=?, bio=?, interests=? WHERE id=?",
                    (name, college, bio, interests, g.user["id"]))
            flash("Profile updated.", "success")
            return redirect(url_for("profile"))
    uid = g.user["id"]
    stats = {
        "liked": query("SELECT COUNT(*) AS c FROM likes WHERE user_id=?", (uid,), one=True)["c"],
        "saved": query("SELECT COUNT(*) AS c FROM saved_events WHERE user_id=?", (uid,), one=True)["c"],
        "events": query("SELECT COUNT(*) AS c FROM events WHERE organizer_id=?", (uid,), one=True)["c"],
    }
    return render_template("profile.html", stats=stats)


@app.route("/profile/password", methods=["POST"])
@login_required
def change_password():
    row = query("SELECT password_hash FROM users WHERE id = ?", (g.user["id"],), one=True)
    current, new, confirm = (request.form.get(k, "") for k in ("current", "new", "confirm"))
    if not check_password_hash(row["password_hash"], current):
        flash("Current password is incorrect.", "danger")
    elif len(new) < 8 or not re.search(r"[A-Za-z]", new) or not re.search(r"\d", new):
        flash("New password must be at least 8 characters with a letter and a number.", "danger")
    elif new != confirm:
        flash("New passwords do not match.", "danger")
    else:
        execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new), g.user["id"]))
        flash("Password changed.", "success")
    return redirect(url_for("profile"))


# --------------------------------------------------------------------------- JSON API (AI-ready)
@app.route("/api/events")
def api_events():
    f = parse_filters(request.args, "upcoming")
    events, total = fetch_events(f, per_page=50)
    keys = ("id", "title", "category_name", "event_date", "event_time", "location", "mode", "status",
            "like_count", "views")
    return jsonify(total=total, events=[{k: e[k] for k in keys} for e in events])


# --------------------------------------------------------------------------- errors
def _error(code, title, text):
    return render_template("error.html", code=code, title=title, text=text), code


@app.errorhandler(400)
def err400(_e):
    return _error(400, "Bad request", "Your session may have expired. Please go back, refresh the page and try again.")


@app.errorhandler(403)
def err403(_e):
    return _error(403, "Access denied", "You don't have permission to do that.")


@app.errorhandler(404)
def err404(_e):
    return _error(404, "Page not found", "The page you're looking for doesn't exist.")


@app.errorhandler(413)
def err413(_e):
    return _error(413, "File too large", "Uploaded files must be 5 MB or smaller.")


if __name__ == "__main__":
    app.run(debug=True)
