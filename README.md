# 🎟️ EventHub – Smart Event Discovery & Announcement Platform

EventHub is a full-stack web application where **event organizers** publish Instagram-style announcements
(poster, details, registration link) and **students** discover, search, filter, like, save and share
college events – hackathons, symposiums, workshops, seminars, cultural programs and sports tournaments – in one place.

> Built with **Flask + SQLite + Bootstrap 5** as a third-year B.Tech Artificial Intelligence & Data Science project.
## Screenshots

![Feed](Screenshots/feed.png)
![Event details](Screenshots/event.png)
![Organizer dashboard](Screenshots/dashboard.png)

## ✨ Features

| Area | What works |
|------|-----------|
| **Authentication** | Register / login / logout, hashed passwords, student & organizer roles, profile editing, change password |
| **Organizer tools** | Create / edit / delete events, poster upload, categories, upcoming / ongoing / completed status, dashboard with likes, views & saves |
| **Student tools** | Instagram-style feed, explore grid, search, filters (category, date range, location, status), sorting, like, save, share, saved-events page |
| **Event details** | Poster, organizer info, date & time, venue / meeting link, eligibility, registration deadline & link, status |
| **Notifications** | New-event alerts, reminders for saved events (within 2 days), update / status-change alerts, unread badge |
| **AI-ready** | Explainable content-based recommender (`backend/recommender.py`), `/api/events` JSON endpoint, interests field |
| **Security** | Password hashing, CSRF protection, parameterized SQL, owner-only edit/delete, role-protected routes, validated image uploads (type, real image content, 5 MB limit, random file names), open-redirect protection, security headers |

## 🗂️ Project structure

```
EventHub/
├── backend/
│   ├── app.py           # Flask app: routes, auth, validation, uploads
│   ├── config.py        # configuration
│   ├── db.py            # SQLite helpers (parameterized queries)
│   ├── recommender.py   # interest-based event recommendations (AI hook)
│   └── seed.py          # sample data + generated posters
├── database/
│   └── schema.sql       # tables: users, categories, events, likes, saved_events, notifications
├── frontend/
│   ├── templates/       # Jinja2 HTML pages
│   └── static/
│       ├── css/style.css
│       ├── js/main.js
│       └── uploads/     # uploaded posters
├── requirements.txt
└── README.md
```

## 🚀 Installation & running

Requires **Python 3.9+**.

```bash
# 1. Clone and enter the project
git clone https://github.com/<your-username>/EventHub.git
cd EventHub

# 2. Create & activate a virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Load sample data (creates the SQLite database and sample posters)
python backend/seed.py

# 5. Run the app
python backend/app.py
```

Open **http://127.0.0.1:5000** in your browser.

The database is created automatically on first run. To wipe everything and re-seed: `python backend/seed.py --reset`.
For production, set a strong secret: `set SECRET_KEY=your-long-random-string` (Windows) / `export SECRET_KEY=...`.

## 🔑 Demo accounts (after seeding) – password: `Password123`

| Role | Email |
|------|-------|
| Organizer | `techclub@sunrise.edu` |
| Organizer | `culture@greenfield.edu` |
| Student | `arun@student.edu` |
| Student | `priya@student.edu` |

## 🧭 Pages

Landing · Register · Login · Student dashboard (`/feed`) · Explore (`/explore`) · Organizer dashboard (`/organizer`) ·
Create / Edit event · Event details · Profile · Saved events · Notifications

## 🗄️ Database design

- **users** (role: student | organizer) 1—N **events** (organizer_id)
- **categories** 1—N **events**
- **likes** and **saved_events**: M—N between users and events (composite primary keys)
- **notifications**: per-user messages linked to events (with dedupe key for reminders)

Foreign keys use `ON DELETE CASCADE`, so deleting an event removes its likes, saves and notifications.

## 🤖 Future AI roadmap

The architecture is already prepared for AI features:

1. **Personalized recommendations** – `recommender.py` currently scores events by interest keywords, liked/saved categories and popularity. Replace it with TF-IDF / sentence embeddings or collaborative filtering.
2. **Automatic categorization** – train a text classifier on event descriptions and call it in `parse_event_form`.
3. **Intelligent search** – swap the `LIKE` search in `fetch_events` for semantic search with embeddings.
4. **Popularity analytics** – use the `/api/events` endpoint and the likes / saves / views tables for dashboards.

## 🛠️ Tech stack

Python · Flask · SQLite · Pillow · HTML5 · CSS3 · JavaScript · Bootstrap 5 · Bootstrap Icons

## 📌 Notes

- The page uses Bootstrap, icons and the Inter font from CDNs, so an internet connection is needed for full styling.
- Login rate-limiting and email verification are not included (good extensions: Flask-Limiter, Flask-Mail).

## 📄 License

MIT – free to use for learning and portfolios.
