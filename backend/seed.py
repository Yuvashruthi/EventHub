"""Populate EventHub with sample users, events, generated posters, likes, saves and notifications.

Usage (from the project root):
    python backend/seed.py            # seed only if the database is empty
    python backend/seed.py --reset    # wipe users/events and seed again
"""
import argparse
import os
import random
import textwrap
from datetime import date, datetime, timedelta, timezone

from PIL import Image, ImageDraw, ImageFont
from werkzeug.security import generate_password_hash

import db as database
from app import app

PASSWORD = "Password123"

PALETTES = {
    "hackathons": ((109, 94, 252), (56, 189, 248)),
    "technical-symposiums": ((14, 165, 233), (99, 102, 241)),
    "workshops": ((245, 158, 11), (239, 68, 68)),
    "seminars": ((20, 184, 166), (59, 130, 246)),
    "cultural-events": ((236, 72, 153), (249, 115, 22)),
    "sports-tournaments": ((34, 197, 94), (14, 165, 233)),
    "college-festivals": ((168, 85, 247), (236, 72, 153)),
    "other-events": ((100, 116, 139), (99, 102, 241)),
}

ORGANIZERS = [
    ("Tech Club - Sunrise Institute", "techclub@sunrise.edu", "Sunrise Institute of Technology"),
    ("Cultural Committee", "culture@greenfield.edu", "Greenfield Engineering College"),
    ("Sports & Fitness Council", "sports@lakeview.edu", "Lakeview University"),
]
STUDENTS = [
    ("Arun Kumar", "arun@student.edu", "Sunrise Institute of Technology", "AI, machine learning, hackathons, python"),
    ("Priya Sharma", "priya@student.edu", "Greenfield Engineering College", "music, dance, cultural, design"),
    ("Karthik Raj", "karthik@student.edu", "Lakeview University", "cricket, football, sports, fitness"),
]

# (title, category slug, day offset, time, mode, venue, city, organizer idx, status, eligibility, deadline offset, description)
EVENTS = [
    ("CodeSprint 24h Hackathon", "hackathons", 9, "09:00", "offline", "Innovation Lab, Block C", "Chennai", 0, "upcoming",
     "Open to all UG/PG students. Teams of 2-4.", 6,
     "Build, break and ship in 24 hours! Solve real-world problems in AI, healthcare and sustainability. Mentors from the industry, free meals and swag for all participants.\n\nPrizes worth Rs. 1,00,000 for the top three teams plus internship opportunities."),
    ("AI & Data Science Symposium 2026", "technical-symposiums", 14, "10:00", "hybrid", "Main Auditorium", "Chennai", 0, "upcoming",
     "Students from any department. IEEE members get priority.", 10,
     "A full-day symposium featuring paper presentations, a poster session and keynote talks on generative AI, MLOps and data engineering.\n\nBest paper receives a research grant."),
    ("Hands-on Machine Learning Workshop", "workshops", 4, "14:00", "offline", "Seminar Hall 2", "Coimbatore", 0, "upcoming",
     "Basic Python knowledge required. Laptop mandatory.", 3,
     "Two hours of hands-on practice: build and evaluate your first classification model using scikit-learn. Certificates will be provided."),
    ("Cloud Computing Bootcamp", "workshops", 20, "09:30", "online", None, "Online", 0, "upcoming",
     "Open to all. Free AWS account recommended.", 17,
     "A one-day online bootcamp covering core cloud concepts, deploying a web app and cost optimisation. Recordings shared with all registrants."),
    ("Future of Generative AI - Guest Lecture", "seminars", 6, "11:00", "offline", "Conference Hall", "Bengaluru", 0, "upcoming",
     "Open to all students and faculty.", 5,
     "Industry expert Dr. Meera Nair shares how generative AI is reshaping software, creativity and research, followed by a Q&A session."),
    ("Career Skills Seminar: Cracking Placements", "seminars", -1, "15:00", "offline", "Placement Cell Auditorium", "Chennai", 1, "completed",
     "Final-year students.", None,
     "HR leaders walked through resume building, aptitude rounds and interview strategies. Slides will be shared with attendees."),
    ("Rhythm 2026 - Inter-College Cultural Fest", "cultural-events", 18, "17:00", "offline", "Open Air Theatre", "Chennai", 1, "upcoming",
     "Open to all colleges. Team and solo events.", 12,
     "Music, dance, drama and stand-up comedy - three evenings of unforgettable performances. Register for any of 20+ competitions and win exciting prizes."),
    ("Battle of Bands", "cultural-events", 11, "18:30", "offline", "Greenfield Amphitheatre", "Bengaluru", 1, "upcoming",
     "Bands of 3-6 members. Original compositions encouraged.", 8,
     "Bring your band and your best set. Judged by professional musicians; the winner opens for a headline act at the main fest."),
    ("Inter-College Cricket Tournament", "sports-tournaments", 7, "07:30", "offline", "University Cricket Ground", "Coimbatore", 2, "upcoming",
     "Teams of 11 + 4 substitutes. College ID required.", 4,
     "T20 knock-out tournament with 16 teams. Entry fee Rs. 2,000 per team. Trophies and cash prizes for winners and runners-up."),
    ("Football League - Match Week 3", "sports-tournaments", 0, "16:00", "offline", "Lakeview Stadium", "Coimbatore", 2, "ongoing",
     "Registered teams only. Open for spectators.", None,
     "The most exciting week of the season is here! Come cheer for your college. Free entry for students with ID."),
    ("TechnoVerse - Annual College Festival", "college-festivals", 30, "09:00", "offline", "Sunrise Campus", "Chennai", 0, "upcoming",
     "Open to all.", 25,
     "Three days of tech expos, gaming arenas, food stalls, concerts and a flea market. The biggest student-run festival in the city!"),
    ("Green Campus Drive & Tree Plantation", "other-events", 5, "08:00", "offline", "Campus Garden", "Chennai", 1, "upcoming",
     "Volunteers from every department.", 3,
     "Join the NSS unit to plant 500 saplings across campus. Refreshments and volunteer certificates provided."),
    ("Web Development Crash Course", "workshops", 2, "10:00", "online", None, "Online", 0, "upcoming",
     "Beginners welcome. No prerequisites.", 1,
     "Learn HTML, CSS, JavaScript and Flask in a fast-paced, project-based online workshop. Build and deploy your own portfolio website."),
    ("Smart India Hackathon - Internal Round", "hackathons", 13, "10:00", "hybrid", "Computer Centre", "Bengaluru", 1, "upcoming",
     "Teams of 6 including at least one female member.", 9,
     "Internal screening for the Smart India Hackathon. Present your problem statement solution to the jury and get selected to represent the college."),
]


def get_font(size):
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "Helvetica.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def make_poster(path, title, slug, subtitle):
    """Generate a gradient event poster so the demo works without any external images."""
    w, h = 800, 1000
    c1, c2 = PALETTES[slug]
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / h
        draw.line([(0, y), (w, y)], fill=tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)))
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse((-180, -180, 440, 440), fill=(255, 255, 255, 38))
    od.ellipse((420, 520, 1050, 1150), fill=(255, 255, 255, 32))
    od.ellipse((520, -120, 900, 260), fill=(255, 255, 255, 24))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(img)
    label = slug.replace("-", " ").upper()
    d.text((60, 90), label, font=get_font(32), fill=(255, 255, 255))
    d.line([(60, 140), (200, 140)], fill=(255, 255, 255), width=5)
    y = 260
    for line in textwrap.wrap(title, width=15)[:5]:
        d.text((60, y), line, font=get_font(70), fill=(255, 255, 255))
        y += 88
    d.text((60, h - 200), subtitle, font=get_font(34), fill=(255, 255, 255))
    d.rounded_rectangle((60, h - 120, 380, h - 50), radius=35, fill=(255, 255, 255))
    d.text((100, h - 104), "REGISTER NOW", font=get_font(30), fill=c1)
    img.save(path, "PNG", optimize=True)


def reset(conn):
    for table in ("notifications", "saved_events", "likes", "events", "users"):
        conn.execute(f"DELETE FROM {table}")
    conn.commit()
    folder = app.config["UPLOAD_FOLDER"]
    for fname in os.listdir(folder):
        if fname.startswith("sample_") and fname.endswith(".png"):
            os.remove(os.path.join(folder, fname))


def seed(do_reset=False):
    random.seed(42)
    with app.app_context():
        conn = database.get_db()
        if do_reset:
            reset(conn)
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
            print("Database already has data. Use --reset to wipe and re-seed.")
            return
        pw_hash = generate_password_hash(PASSWORD)
        org_ids = [conn.execute("INSERT INTO users (name,email,password_hash,role,college,bio) VALUES (?,?,?,?,?,?)",
                                (n, e, pw_hash, "organizer", c, f"Official events team of {c}.")).lastrowid
                   for n, e, c in ORGANIZERS]
        stu_ids = [conn.execute("INSERT INTO users (name,email,password_hash,role,college,interests) VALUES (?,?,?,?,?,?)",
                                (n, e, pw_hash, "student", c, i)).lastrowid for n, e, c, i in STUDENTS]
        cats = {r["slug"]: r["id"] for r in conn.execute("SELECT id, slug FROM categories")}
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        event_ids = []
        for idx, (title, slug, off, tm, mode, venue, city, org, status, elig, dl_off, desc) in enumerate(EVENTS):
            ev_date = date.today() + timedelta(days=off)
            deadline = (date.today() + timedelta(days=dl_off)).isoformat() if dl_off is not None else None
            fname = f"sample_{idx + 1:02d}.png"
            make_poster(os.path.join(app.config["UPLOAD_FOLDER"], fname), title, slug,
                        f"{ev_date.strftime('%d %b %Y')} | {city}")
            created = (now - timedelta(hours=idx * 7 + 1)).strftime("%Y-%m-%d %H:%M:%S")
            eid = conn.execute(
                """INSERT INTO events (organizer_id, category_id, title, description, event_date, event_time, mode,
                       venue, location, meeting_link, eligibility, registration_deadline, registration_link,
                       poster, status, views, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (org_ids[org], cats[slug], title, desc, ev_date.isoformat(), tm, mode, venue, city,
                 "https://meet.google.com/sample-meet-link" if mode != "offline" else None, elig, deadline,
                 "https://forms.gle/example" if status != "completed" else None, fname, status,
                 random.randint(20, 400), created, created)).lastrowid
            event_ids.append(eid)
        for sid in stu_ids:  # likes and saves
            for eid in random.sample(event_ids, 6):
                conn.execute("INSERT OR IGNORE INTO likes (user_id, event_id) VALUES (?,?)", (sid, eid))
            for eid in random.sample(event_ids, 3):
                conn.execute("INSERT OR IGNORE INTO saved_events (user_id, event_id) VALUES (?,?)", (sid, eid))
        for sid in stu_ids:  # notifications
            for eid, (title, *_rest) in list(zip(event_ids, EVENTS))[:3]:
                conn.execute("INSERT INTO notifications (user_id, event_id, type, message) VALUES (?,?,?,?)",
                             (sid, eid, "new_event", f"New event: {title}"))
        conn.commit()
        print(f"Seeded {len(ORGANIZERS)} organizers, {len(STUDENTS)} students and {len(EVENTS)} events.")
        print(f"Demo password for every account: {PASSWORD}")
        print("Organizer: techclub@sunrise.edu | Student: arun@student.edu")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed EventHub with sample data")
    parser.add_argument("--reset", action="store_true", help="delete existing data first")
    seed(parser.parse_args().reset)
