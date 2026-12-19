"""Community Connect - A Community Help Exchange & Problem-Solving Platform.

Flask + SQLite mini project.
Run with:  python app.py   (then open http://127.0.0.1:5000)
"""

import os
import sqlite3
import uuid
from datetime import datetime
from functools import wraps

from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "database.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
VIDEO_EXTENSIONS = {".mp4", ".webm", ".ogg", ".ogv", ".mov", ".m4v", ".mkv"}
MAX_VIDEO_MB = 50

app = Flask(__name__)
app.secret_key = os.environ.get("COMMUNITY_CONNECT_SECRET",
                                "community-connect-mini-project-secret")
app.config["MAX_CONTENT_LENGTH"] = MAX_VIDEO_MB * 1024 * 1024  # 50 MB uploads
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# ---------------------------------------------------------------------------
# Application constants
# ---------------------------------------------------------------------------
HELP_CATEGORIES = [
    "Community Cleaning",
    "Food Distribution",
    "Event Organisation",
    "Environmental Activities",
    "Other Community Activities",
]

FORUM_CATEGORIES = ["Education", "Technology", "Business", "General"]

CATEGORY_ICONS = {
    "Community Cleaning": "bi-brush",
    "Food Distribution": "bi-basket",
    "Event Organisation": "bi-calendar-event",
    "Environmental Activities": "bi-tree",
    "Other Community Activities": "bi-people",
    "Education": "bi-mortarboard",
    "Technology": "bi-cpu",
    "Business": "bi-briefcase",
    "General": "bi-chat-dots",
}

STATUS_CLASSES = {"Pending": "warning", "Accepted": "info", "Completed": "success"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    role          TEXT    NOT NULL CHECK (role IN ('seeker', 'volunteer')),
    location      TEXT,
    created_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS help_requests (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id           INTEGER NOT NULL REFERENCES users(id),
    title             TEXT    NOT NULL,
    description       TEXT    NOT NULL,
    category          TEXT    NOT NULL,
    location          TEXT    NOT NULL,
    date_needed       TEXT    NOT NULL,
    volunteers_needed INTEGER NOT NULL DEFAULT 1,
    status            TEXT    NOT NULL DEFAULT 'Pending'
                      CHECK (status IN ('Pending', 'Accepted', 'Completed')),
    created_at        TEXT    NOT NULL,
    accepted_at       TEXT,
    completed_at      TEXT
);

CREATE TABLE IF NOT EXISTS acceptances (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id  INTEGER NOT NULL REFERENCES help_requests(id) ON DELETE CASCADE,
    volunteer_id INTEGER NOT NULL REFERENCES users(id),
    accepted_at TEXT    NOT NULL,
    UNIQUE (request_id, volunteer_id)
);

CREATE TABLE IF NOT EXISTS forum_questions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    category   TEXT    NOT NULL,
    title      TEXT    NOT NULL,
    body       TEXT    NOT NULL,
    video_path TEXT,
    created_at TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS forum_answers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id INTEGER NOT NULL REFERENCES forum_questions(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    body        TEXT    NOT NULL,
    video_path  TEXT,
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id INTEGER NOT NULL REFERENCES help_requests(id),
    user_id    INTEGER NOT NULL REFERENCES users(id),
    rating     INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment    TEXT,
    created_at TEXT    NOT NULL,
    UNIQUE (request_id, user_id)
);
"""

# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def query(sql, params=()):
    db = get_db()
    try:
        return db.execute(sql, params).fetchall()
    finally:
        db.close()


def query_one(sql, params=()):
    db = get_db()
    try:
        return db.execute(sql, params).fetchone()
    finally:
        db.close()


def execute(sql, params=()):
    db = get_db()
    try:
        cur = db.execute(sql, params)
        db.commit()
        return cur.lastrowid
    finally:
        db.close()


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def init_db():
    db = get_db()
    try:
        db.executescript(SCHEMA)
        # Migration for databases created before video support existed.
        for table in ("forum_questions", "forum_answers"):
            columns = [row["name"] for row in
                       db.execute("PRAGMA table_info(%s)" % table).fetchall()]
            if "video_path" not in columns:
                db.execute("ALTER TABLE %s ADD COLUMN video_path TEXT" % table)
        db.commit()
    finally:
        db.close()


def save_video(file_storage):
    """Store an uploaded video in static/uploads and return its web path.

    Returns None when no file (or an empty/invalid file) was submitted.
    """
    if file_storage is None or not file_storage.filename:
        return None
    extension = os.path.splitext(file_storage.filename)[1].lower()
    if extension not in VIDEO_EXTENSIONS:
        flash("Unsupported video format. Allowed: " +
              ", ".join(sorted(VIDEO_EXTENSIONS)), "danger")
        return None
    filename = uuid.uuid4().hex[:10] + "_" + secure_filename(file_storage.filename)
    if not filename or filename.startswith("_"):
        filename = uuid.uuid4().hex[:10] + "_video" + extension
    file_storage.save(os.path.join(UPLOAD_FOLDER, filename))
    return "uploads/" + filename


def seed_sample_data():
    """Insert demo users, requests, forum threads and feedback (once)."""
    if query_one("SELECT id FROM users LIMIT 1"):
        return

    demo_password = generate_password_hash("demo123")
    users = [
        ("Aarav Menon", "seeker@demo.com", demo_password, "seeker", "Kochi"),
        ("Priya Nair", "volunteer@demo.com", demo_password, "volunteer", "Kakkanad"),
        ("Rahul Verma", "volunteer2@demo.com", demo_password, "volunteer", "Thrissur"),
        ("Sneha Iyer", "seeker2@demo.com", demo_password, "seeker", "Kozhikode"),
    ]
    db = get_db()
    try:
        for u in users:
            db.execute(
                "INSERT INTO users (name, email, password_hash, role, location, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (u[0], u[1], u[2], u[3], u[4], "2026-10-01 10:00"),
            )
        db.commit()
    finally:
        db.close()

    requests = [
        # (owner_id, title, description, category, location, date, needed, status, created, accepted, completed)
        (1, "Sunday Lake Trail Cleanup",
         "Join us to clear plastic waste along the lake trail near Marine Drive. "
         "Gloves and bags will be provided. Breakfast and refreshments for all volunteers.",
         "Community Cleaning", "Marine Drive, Kochi", "2026-11-08", 4, "Completed",
         "2026-11-02 09:00", "2026-11-03 10:00", "2026-11-08 17:00"),
        (4, "Weekend Food Packet Distribution",
         "We are preparing 300 food packets for the city shelter. Volunteers are needed "
         "for packing on Saturday evening and distribution on Sunday morning.",
         "Food Distribution", "City Shelter, Kozhikode", "2026-12-20", 6, "Accepted",
         "2026-12-10 11:00", "2026-12-12 09:00", None),
        (1, "Organise Annual Community Sports Day",
         "Help arrange a one-day sports event for 150 neighbourhood children: setup, "
         "refreshment stalls, scoring and prize distribution. Prior experience welcome "
         "but not required.",
         "Event Organisation", "Community Ground, Kochi", "2027-01-17", 10, "Pending",
         "2026-12-14 15:30", None, None),
        (4, "Plant 200 Saplings in Riverside Park",
         "Green initiative to plant native saplings and set up tree guards in Riverside "
         "Park. Tools and saplings provided by the municipal office.",
         "Environmental Activities", "Riverside Park, Kozhikode", "2026-11-29", 8, "Completed",
         "2026-11-20 08:00", "2026-11-22 12:00", "2026-11-29 18:00"),
        (1, "Neighbourhood Plastic-Free Awareness Drive",
         "Door-to-door awareness drive explaining plastic segregation and reusable "
         "alternatives. Flyers and talking points will be shared before the event.",
         "Other Community Activities", "Panampilly Nagar, Kochi", "2027-01-10", 5, "Pending",
         "2026-12-15 10:00", None, None),
        (4, "Flood Relief Supply Sorting Volunteers",
         "Sort and pack donated relief supplies (blankets, dry food, medicines) for the "
         "district flood relief collection centre. Two shifts available.",
         "Food Distribution", "Relief Centre, Kozhikode", "2026-12-28", 12, "Accepted",
         "2026-12-13 09:00", "2026-12-14 10:00", None),
    ]
    for r in requests:
        execute(
            "INSERT INTO help_requests (user_id, title, description, category, location,"
            " date_needed, volunteers_needed, status, created_at, accepted_at, completed_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", r)

    acceptances = [
        (1, 2, "2026-11-03 10:00"),
        (1, 3, "2026-11-03 12:00"),
        (2, 2, "2026-12-12 09:00"),
        (4, 2, "2026-11-22 12:00"),
        (4, 3, "2026-11-23 09:00"),
        (6, 2, "2026-12-14 10:00"),
        (6, 3, "2026-12-14 11:00"),
    ]
    for a in acceptances:
        execute("INSERT INTO acceptances (request_id, volunteer_id, accepted_at)"
                " VALUES (?, ?, ?)", a)

    questions = [
        (2, "Education", "Best free resources to learn Python for beginners?",
         "I want to start learning Python for my college project. Which free websites "
         "or YouTube channels explain basics clearly for absolute beginners?"),
        (1, "Technology", "How to choose a laptop for college projects?",
         "My budget is around 45k. I mainly need it for coding, browsing and "
         "presentations. Which specifications should I prioritise?"),
        (4, "Business", "How do small local shops start online delivery?",
         "My family runs a small bakery and customers keep asking for home delivery. "
         "What is the simplest way to start taking orders online?"),
        (1, "General", "Ideas for weekend community cleanliness drives?",
         "Our residents association wants to conduct monthly cleanliness drives. "
         "What activities keep volunteers engaged and make a visible impact?"),
        (4, "Education", "Scholarship options for first-generation college students?",
         "Are there trusted scholarships or fee waivers for students who are the first "
         "in their family to attend college? Any application tips?"),
    ]
    question_ids = []
    for q in questions:
        question_ids.append(execute(
            "INSERT INTO forum_questions (user_id, category, title, body, created_at)"
            " VALUES (?, ?, ?, ?, ?)", q + ("2026-12-01 10:00",)))

    answers = [
        (question_ids[0], 1, "Start with the official Python tutorial, then solve small "
         "exercises daily on free coding practice sites. Consistency matters more than "
         "the specific course.", "2026-12-01 12:00"),
        (question_ids[0], 3, "Also try free university course notes and build one mini "
         "project like a to-do list app. It cements the concepts quickly.", "2026-12-02 09:00"),
        (question_ids[1], 2, "Prioritise 16GB RAM and an SSD. Processor generation matters "
         "less for your use case, but avoid entry-level Pentium chips.", "2026-12-03 18:00"),
        (question_ids[2], 2, "Begin with a simple order form shared on WhatsApp, then move "
         "to a basic website with a payment link. Registering for a small business UPI "
         "account helps a lot.", "2026-12-04 11:00"),
        (question_ids[3], 4, "Combine cleaning with a small plantation or waste-segregation "
         "demo. Ending every drive with a group photo and sharing it locally attracts "
         "repeat volunteers.", "2026-12-05 16:00"),
        (question_ids[4], 1, "Check state minority and merit-cum-means scholarships, and "
         "keep income certificates ready. Apply early; deadlines close fast.", "2026-12-06 10:00"),
    ]
    for a in answers:
        execute("INSERT INTO forum_answers (question_id, user_id, body, created_at)"
                " VALUES (?, ?, ?, ?)", a)

    feedback = [
        (1, 2, 5, "Very well organised. Clear meeting point, gloves provided and the "
         "team leader guided everyone patiently.", "2026-11-09 20:00"),
        (1, 1, 5, "Grateful to every volunteer who showed up on a Sunday morning. "
         "The trail looks completely different now!", "2026-11-10 09:00"),
        (4, 2, 4, "Sapling planting was rewarding. A short briefing on planting depth "
         "would make it even better next time.", "2026-11-30 12:00"),
        (4, 4, 5, "Volunteers were punctual and energetic. Almost all 200 saplings "
         "were planted before noon.", "2026-12-01 08:00"),
    ]
    for f in feedback:
        execute("INSERT INTO feedback (request_id, user_id, rating, comment, created_at)"
                " VALUES (?, ?, ?, ?, ?)", f)


# ---------------------------------------------------------------------------
# Auth helpers & decorators
# ---------------------------------------------------------------------------
def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return query_one("SELECT * FROM users WHERE id = ?", (uid,))


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None:
                flash("Please log in to continue.", "warning")
                return redirect(url_for("login", next=request.path))
            if user["role"] not in roles:
                flash("Your account role does not have access to that page.", "warning")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ---------------------------------------------------------------------------
# Template helpers
# ---------------------------------------------------------------------------
@app.context_processor
def inject_globals():
    return {
        "current_user": current_user(),
        "HELP_CATEGORIES": HELP_CATEGORIES,
        "FORUM_CATEGORIES": FORUM_CATEGORIES,
        "STATUS_CLASSES": STATUS_CLASSES,
    }


@app.template_filter("cat_icon")
def cat_icon(category):
    return CATEGORY_ICONS.get(category, "bi-people")


@app.template_filter("stars")
def stars(rating):
    try:
        rating = int(rating)
    except (TypeError, ValueError):
        rating = 0
    return "\u2605" * rating + "\u2606" * (5 - rating)


@app.template_filter("fmt_date")
def fmt_date(value):
    if not value:
        return "\u2014"
    return value[:16].replace("T", " ")


# ---------------------------------------------------------------------------
# Public routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    stats = {
        "volunteers": query_one("SELECT COUNT(*) AS c FROM users WHERE role='volunteer'")["c"],
        "seekers": query_one("SELECT COUNT(*) AS c FROM users WHERE role='seeker'")["c"],
        "requests": query_one("SELECT COUNT(*) AS c FROM help_requests")["c"],
        "completed": query_one("SELECT COUNT(*) AS c FROM help_requests WHERE status='Completed'")["c"],
        "questions": query_one("SELECT COUNT(*) AS c FROM forum_questions")["c"],
        "answers": query_one("SELECT COUNT(*) AS c FROM forum_answers")["c"],
    }
    rating_row = query_one("SELECT ROUND(AVG(rating), 1) AS avg FROM feedback")
    stats["rating"] = rating_row["avg"] or "5.0"

    completed_activities = query(
        "SELECT r.*, u.name AS seeker_name,"
        " (SELECT COUNT(*) FROM acceptances a WHERE a.request_id = r.id) AS accepted_count"
        " FROM help_requests r JOIN users u ON u.id = r.user_id"
        " WHERE r.status = 'Completed' ORDER BY r.completed_at DESC LIMIT 3")
    recent_questions = query(
        "SELECT q.*, u.name AS author_name,"
        " (SELECT COUNT(*) FROM forum_answers a WHERE a.question_id = q.id) AS answer_count"
        " FROM forum_questions q JOIN users u ON u.id = q.user_id"
        " ORDER BY q.created_at DESC LIMIT 3")
    recent_feedback = query(
        "SELECT f.*, u.name AS author_name, r.title AS request_title"
        " FROM feedback f JOIN users u ON u.id = f.user_id"
        " JOIN help_requests r ON r.id = f.request_id"
        " ORDER BY f.created_at DESC LIMIT 3")

    return render_template("index.html", stats=stats,
                           completed_activities=completed_activities,
                           recent_questions=recent_questions,
                           recent_feedback=recent_feedback)


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        role = request.form.get("role", "")
        location = request.form.get("location", "").strip()

        errors = []
        if not name or not email or not password:
            errors.append("Name, email and password are required.")
        if password and len(password) < 6:
            errors.append("Password must be at least 6 characters long.")
        if password != confirm:
            errors.append("Passwords do not match.")
        if role not in ("seeker", "volunteer"):
            errors.append("Please select an account type.")
        if query_one("SELECT id FROM users WHERE email = ?", (email,)):
            errors.append("An account with this email already exists.")

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("register.html", form=request.form), 400

        uid = execute(
            "INSERT INTO users (name, email, password_hash, role, location, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (name, email, generate_password_hash(password), role,
             location or "Not specified", now_str()))
        session.clear()
        session["user_id"] = uid
        flash("Welcome to Community Connect, {}!".format(name), "success")
        return redirect(url_for("dashboard"))

    return render_template("register.html", form={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = query_one("SELECT * FROM users WHERE email = ?", (email,))
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            flash("Logged in successfully. Welcome back, {}!".format(user["name"]), "success")
            target = request.args.get("next") or request.form.get("next")
            if target and target.startswith("/") and not target.startswith("//"):
                return redirect(target)
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "danger")
        return render_template("login.html", email=email), 401
    return render_template("login.html", email="")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    stats = {
        "my_questions": query_one("SELECT COUNT(*) AS c FROM forum_questions WHERE user_id=?",
                                  (user["id"],))["c"],
        "my_answers": query_one("SELECT COUNT(*) AS c FROM forum_answers WHERE user_id=?",
                                (user["id"],))["c"],
    }

    if user["role"] == "seeker":
        rows = query(
            "SELECT r.*, (SELECT COUNT(*) FROM acceptances a WHERE a.request_id = r.id)"
            " AS accepted_count FROM help_requests r WHERE r.user_id = ?"
            " ORDER BY r.created_at DESC", (user["id"],))
        stats.update({
            "my_requests": len(rows),
            "pending": sum(1 for r in rows if r["status"] == "Pending"),
            "accepted": sum(1 for r in rows if r["status"] == "Accepted"),
            "completed": sum(1 for r in rows if r["status"] == "Completed"),
        })
        fb = query_one(
            "SELECT COUNT(*) AS c, ROUND(AVG(f.rating), 1) AS avg FROM feedback f"
            " JOIN help_requests r ON r.id = f.request_id WHERE r.user_id = ?", (user["id"],))
        stats["feedback_count"] = fb["c"]
        stats["feedback_avg"] = fb["avg"] or "\u2014"
        recent_requests = rows[:5]
        volunteer_list = []
    else:
        rows = query(
            "SELECT r.* FROM acceptances a JOIN help_requests r ON r.id = a.request_id"
            " WHERE a.volunteer_id = ? ORDER BY a.accepted_at DESC", (user["id"],))
        stats.update({
            "my_activities": len(rows),
            "active": sum(1 for r in rows if r["status"] != "Completed"),
            "completed": sum(1 for r in rows if r["status"] == "Completed"),
            "available": query_one(
                "SELECT COUNT(*) AS c FROM help_requests r WHERE r.status != 'Completed'"
                " AND r.user_id != ? AND (SELECT COUNT(*) FROM acceptances a"
                " WHERE a.request_id = r.id) < r.volunteers_needed", (user["id"],))["c"],
        })
        fb = query_one(
            "SELECT COUNT(*) AS c, ROUND(AVG(f.rating), 1) AS avg FROM feedback f"
            " JOIN acceptances a ON a.request_id = f.request_id WHERE a.volunteer_id = ?",
            (user["id"],))
        stats["feedback_count"] = fb["c"]
        stats["feedback_avg"] = fb["avg"] or "\u2014"
        recent_requests = []
        volunteer_list = rows[:5]

    return render_template("dashboard.html", stats=stats,
                           recent_requests=recent_requests,
                           volunteer_list=volunteer_list)


# ---------------------------------------------------------------------------
# Module 2 & 3: Community Help Exchange + request management
# ---------------------------------------------------------------------------
@app.route("/help-requests")
def help_requests():
    category = request.args.get("category", "")
    status = request.args.get("status", "")
    q = request.args.get("q", "").strip().lower()

    rows = query(
        "SELECT r.*, u.name AS seeker_name,"
        " (SELECT COUNT(*) FROM acceptances a WHERE a.request_id = r.id) AS accepted_count"
        " FROM help_requests r JOIN users u ON u.id = r.user_id"
        " ORDER BY CASE r.status WHEN 'Pending' THEN 0 WHEN 'Accepted' THEN 1 ELSE 2 END,"
        " r.created_at DESC")

    if category:
        rows = [r for r in rows if r["category"] == category]
    if status:
        rows = [r for r in rows if r["status"] == status]
    if q:
        rows = [r for r in rows if q in r["title"].lower() or q in r["location"].lower()
                or q in r["description"].lower()]

    accepted_ids = []
    user = current_user()
    if user and user["role"] == "volunteer":
        accepted_ids = [r["request_id"] for r in query(
            "SELECT request_id FROM acceptances WHERE volunteer_id = ?", (user["id"],))]

    return render_template("help_requests.html", requests=rows,
                           accepted_ids=accepted_ids,
                           filters={"category": category, "status": status, "q": q})


@app.route("/help-requests/<int:request_id>")
def request_detail(request_id):
    req = query_one(
        "SELECT r.*, u.name AS seeker_name, u.location AS seeker_location,"
        " u.email AS seeker_email"
        " FROM help_requests r JOIN users u ON u.id = r.user_id WHERE r.id = ?",
        (request_id,))
    if req is None:
        abort(404)

    volunteers = query(
        "SELECT a.*, u.name, u.location FROM acceptances a"
        " JOIN users u ON u.id = a.volunteer_id WHERE a.request_id = ?"
        " ORDER BY a.accepted_at", (request_id,))
    feedback_rows = query(
        "SELECT f.*, u.name AS author_name, u.role AS author_role"
        " FROM feedback f JOIN users u ON u.id = f.user_id WHERE f.request_id = ?"
        " ORDER BY f.created_at DESC", (request_id,))

    user = current_user()
    can_complete = False
    already_accepted = False
    feedback_given = False
    if user:
        can_complete = (req["status"] != "Completed" and
                        (req["user_id"] == user["id"] or
                         any(v["volunteer_id"] == user["id"] for v in volunteers)))
        already_accepted = any(v["volunteer_id"] == user["id"] for v in volunteers)
        feedback_given = bool(query_one(
            "SELECT id FROM feedback WHERE request_id = ? AND user_id = ?",
            (request_id, user["id"])))
    can_accept = (user and user["role"] == "volunteer" and req["user_id"] != user["id"]
                 and req["status"] != "Completed" and not already_accepted
                 and len(volunteers) < req["volunteers_needed"])
    can_feedback = (user and req["status"] == "Completed"
                    and (req["user_id"] == user["id"] or already_accepted)
                    and not feedback_given)

    return render_template("request_detail.html", req=req, volunteers=volunteers,
                           feedback_rows=feedback_rows, can_accept=can_accept,
                           can_complete=can_complete, can_feedback=can_feedback)


@app.route("/help-requests/create", methods=["GET", "POST"])
@role_required("seeker")
def create_request():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "")
        location = request.form.get("location", "").strip()
        date_needed = request.form.get("date_needed", "")
        volunteers_needed = request.form.get("volunteers_needed", "1")

        errors = []
        if len(title) < 5:
            errors.append("Title must be at least 5 characters long.")
        if len(description) < 15:
            errors.append("Please describe the activity in at least 15 characters.")
        if category not in HELP_CATEGORIES:
            errors.append("Please choose a valid category.")
        if not location:
            errors.append("Location is required.")
        if not date_needed:
            errors.append("Please pick the date on which help is needed.")
        try:
            volunteers_needed = int(volunteers_needed)
            if volunteers_needed < 1 or volunteers_needed > 100:
                errors.append("Volunteers needed must be between 1 and 100.")
        except ValueError:
            errors.append("Volunteers needed must be a number.")
            volunteers_needed = 1

        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("create_request.html", form=request.form), 400

        execute(
            "INSERT INTO help_requests (user_id, title, description, category, location,"
            " date_needed, volunteers_needed, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending', ?)",
            (current_user()["id"], title, description, category, location,
             date_needed, volunteers_needed, now_str()))
        flash("Help request posted successfully. Volunteers can now see it.", "success")
        return redirect(url_for("my_requests"))

    return render_template("create_request.html", form={})


@app.route("/help-requests/<int:request_id>/delete", methods=["POST"])
@login_required
def delete_request(request_id):
    req = query_one("SELECT * FROM help_requests WHERE id = ?", (request_id,))
    if req is None:
        abort(404)
    if req["user_id"] != current_user()["id"]:
        flash("You can only delete your own requests.", "danger")
        return redirect(url_for("help_requests"))
    execute("DELETE FROM feedback WHERE request_id = ?", (request_id,))
    execute("DELETE FROM acceptances WHERE request_id = ?", (request_id,))
    execute("DELETE FROM help_requests WHERE id = ?", (request_id,))
    flash("Help request deleted.", "info")
    return redirect(url_for("my_requests"))


@app.route("/help-requests/<int:request_id>/accept", methods=["POST"])
@role_required("volunteer")
def accept_request(request_id):
    user = current_user()
    req = query_one("SELECT * FROM help_requests WHERE id = ?", (request_id,))
    if req is None:
        abort(404)
    if req["user_id"] == user["id"]:
        flash("You cannot accept your own help request.", "warning")
        return redirect(url_for("help_requests"))
    if req["status"] == "Completed":
        flash("This activity is already completed.", "info")
        return redirect(url_for("help_requests"))
    if query_one("SELECT id FROM acceptances WHERE request_id = ? AND volunteer_id = ?",
                 (request_id, user["id"])):
        flash("You have already accepted this request.", "info")
        return redirect(url_for("volunteer_page"))
    count = query_one("SELECT COUNT(*) AS c FROM acceptances WHERE request_id = ?",
                      (request_id,))["c"]
    if count >= req["volunteers_needed"]:
        flash("All required volunteers have already joined this activity.", "info")
        return redirect(url_for("help_requests"))

    ts = now_str()
    execute("INSERT INTO acceptances (request_id, volunteer_id, accepted_at) VALUES (?, ?, ?)",
            (request_id, user["id"], ts))
    execute("UPDATE help_requests SET status = 'Accepted',"
            " accepted_at = COALESCE(accepted_at, ?) WHERE id = ?", (ts, request_id))
    flash("You have accepted the activity. It is now visible under My Activities.", "success")
    return redirect(url_for("volunteer_page"))


@app.route("/volunteer")
@role_required("volunteer")
def volunteer_page():
    user = current_user()
    accepted = query(
        "SELECT r.*, a.accepted_at AS my_accepted_at FROM acceptances a"
        " JOIN help_requests r ON r.id = a.request_id WHERE a.volunteer_id = ?"
        " ORDER BY CASE r.status WHEN 'Pending' THEN 0 WHEN 'Accepted' THEN 1 ELSE 2 END,"
        " r.date_needed", (user["id"],))
    available = query(
        "SELECT r.*, u.name AS seeker_name,"
        " (SELECT COUNT(*) FROM acceptances a WHERE a.request_id = r.id) AS accepted_count"
        " FROM help_requests r JOIN users u ON u.id = r.user_id"
        " WHERE r.status != 'Completed' AND r.user_id != ?"
        " AND (SELECT COUNT(*) FROM acceptances a WHERE a.request_id = r.id)"
        " < r.volunteers_needed ORDER BY r.created_at DESC LIMIT 6", (user["id"],))
    accepted_ids = [r["id"] for r in accepted]
    return render_template("volunteer.html", accepted=accepted, available=available,
                           accepted_ids=accepted_ids)


@app.route("/my-requests")
@role_required("seeker")
def my_requests():
    user = current_user()
    rows = query(
        "SELECT r.*,"
        " (SELECT COUNT(*) FROM acceptances a WHERE a.request_id = r.id) AS accepted_count,"
        " (SELECT GROUP_CONCAT(u.name, ', ') FROM acceptances a"
        "  JOIN users u ON u.id = a.volunteer_id WHERE a.request_id = r.id) AS volunteer_names"
        " FROM help_requests r WHERE r.user_id = ? ORDER BY r.created_at DESC", (user["id"],))
    feedback_given = [r["request_id"] for r in query(
        "SELECT request_id FROM feedback WHERE user_id = ?", (user["id"],))]
    return render_template("my_requests.html", requests=rows, feedback_given=feedback_given)


@app.route("/help-requests/<int:request_id>/complete", methods=["POST"])
@login_required
def mark_completed(request_id):
    user = current_user()
    req = query_one("SELECT * FROM help_requests WHERE id = ?", (request_id,))
    if req is None:
        abort(404)
    is_owner = req["user_id"] == user["id"]
    is_volunteer = query_one(
        "SELECT id FROM acceptances WHERE request_id = ? AND volunteer_id = ?",
        (request_id, user["id"]))
    if not (is_owner or is_volunteer):
        flash("Only the help seeker or an accepted volunteer can mark this completed.",
              "warning")
        return redirect(url_for("request_detail", request_id=request_id))
    execute("UPDATE help_requests SET status = 'Completed', completed_at = ? WHERE id = ?",
            (now_str(), request_id))
    flash("Activity marked as completed. You can now share feedback.", "success")
    return redirect(url_for("request_detail", request_id=request_id))


# ---------------------------------------------------------------------------
# Module 4: Discussion forum
# ---------------------------------------------------------------------------
@app.route("/forum")
def forum():
    category = request.args.get("category", "")
    q = request.args.get("q", "").strip().lower()
    rows = query(
        "SELECT qs.*, u.name AS author_name, u.role AS author_role,"
        " (SELECT COUNT(*) FROM forum_answers a WHERE a.question_id = qs.id) AS answer_count"
        " FROM forum_questions qs JOIN users u ON u.id = qs.user_id"
        " ORDER BY qs.created_at DESC")
    if category:
        rows = [r for r in rows if r["category"] == category]
    if q:
        rows = [r for r in rows if q in r["title"].lower() or q in r["body"].lower()]
    return render_template("forum.html", questions=rows,
                           filters={"category": category, "q": q})


@app.route("/forum/ask", methods=["GET", "POST"])
@login_required
def ask_question():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "")
        body = request.form.get("body", "").strip()
        errors = []
        if len(title) < 8:
            errors.append("Question title must be at least 8 characters long.")
        if category not in FORUM_CATEGORIES:
            errors.append("Please choose a valid forum category.")
        if len(body) < 15:
            errors.append("Please describe your question in at least 15 characters.")
        video_path = save_video(request.files.get("video"))
        uploaded_question_video = request.files.get("video")
        if uploaded_question_video and uploaded_question_video.filename and video_path is None:
            errors.append("Please attach a valid video file or remove the attachment.")
        if errors:
            for e in errors:
                flash(e, "danger")
            return render_template("ask_question.html", form=request.form), 400
        execute("INSERT INTO forum_questions (user_id, category, title, body, video_path, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (current_user()["id"], category, title, body, video_path, now_str()))
        flash("Your question has been posted to the forum.", "success")
        return redirect(url_for("forum"))
    return render_template("ask_question.html", form={})


@app.route("/forum/<int:question_id>", methods=["GET", "POST"])
def question_detail(question_id):
    question = query_one(
        "SELECT qs.*, u.name AS author_name, u.role AS author_role"
        " FROM forum_questions qs JOIN users u ON u.id = qs.user_id WHERE qs.id = ?",
        (question_id,))
    if question is None:
        abort(404)

    if request.method == "POST":
        if not session.get("user_id"):
            flash("Please log in to post an answer.", "warning")
            return redirect(url_for("login", next=request.path))
        body = request.form.get("body", "").strip()
        if len(body) < 5:
            flash("Your answer is too short.", "danger")
            return redirect(url_for("question_detail", question_id=question_id))
        uploaded = request.files.get("video")
        video_path = save_video(uploaded)
        if uploaded and uploaded.filename and video_path is None:
            # Unsupported file type: keep the written answer, skip the attachment.
            flash("The attached file was not a supported video, so the answer was saved without it.",
                  "warning")
        execute("INSERT INTO forum_answers (question_id, user_id, body, video_path, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (question_id, current_user()["id"], body, video_path, now_str()))
        flash("Thanks for sharing your answer!", "success")
        return redirect(url_for("question_detail", question_id=question_id))

    answers = query(
        "SELECT a.*, u.name AS author_name, u.role AS author_role"
        " FROM forum_answers a JOIN users u ON u.id = a.user_id"
        " WHERE a.question_id = ? ORDER BY a.created_at", (question_id,))
    return render_template("question.html", question=question, answers=answers)


# ---------------------------------------------------------------------------
# Module 5: Feedback & ratings
# ---------------------------------------------------------------------------
@app.route("/feedback")
def feedback_page():
    user = current_user()
    eligible = []
    if user:
        eligible = query(
            "SELECT r.* FROM help_requests r WHERE r.status = 'Completed'"
            " AND (r.user_id = ? OR r.id IN (SELECT request_id FROM acceptances"
            "      WHERE volunteer_id = ?))"
            " AND r.id NOT IN (SELECT request_id FROM feedback WHERE user_id = ?)"
            " ORDER BY r.completed_at DESC", (user["id"], user["id"], user["id"]))
    feedback_rows = query(
        "SELECT f.*, u.name AS author_name, u.role AS author_role,"
        " r.title AS request_title, r.category AS request_category"
        " FROM feedback f JOIN users u ON u.id = f.user_id"
        " JOIN help_requests r ON r.id = f.request_id"
        " ORDER BY f.created_at DESC")
    completed_activities = query(
        "SELECT r.*, u.name AS seeker_name,"
        " (SELECT COUNT(*) FROM acceptances a WHERE a.request_id = r.id) AS accepted_count"
        " FROM help_requests r JOIN users u ON u.id = r.user_id"
        " WHERE r.status = 'Completed' ORDER BY r.completed_at DESC")
    avg_row = query_one("SELECT ROUND(AVG(rating), 1) AS avg, COUNT(*) AS c FROM feedback")
    return render_template("feedback.html", eligible=eligible,
                           feedback_rows=feedback_rows,
                           completed_activities=completed_activities,
                           avg_rating=avg_row["avg"] or "\u2014",
                           feedback_count=avg_row["c"])


@app.route("/feedback/<int:request_id>", methods=["POST"])
@login_required
def submit_feedback(request_id):
    user = current_user()
    req = query_one("SELECT * FROM help_requests WHERE id = ?", (request_id,))
    if req is None:
        abort(404)
    is_volunteer = query_one(
        "SELECT id FROM acceptances WHERE request_id = ? AND volunteer_id = ?",
        (request_id, user["id"]))
    if req["status"] != "Completed" or not (req["user_id"] == user["id"] or is_volunteer):
        flash("Feedback can only be submitted for completed activities you took part in.",
              "warning")
        return redirect(url_for("feedback_page"))
    if query_one("SELECT id FROM feedback WHERE request_id = ? AND user_id = ?",
                 (request_id, user["id"])):
        flash("You have already submitted feedback for this activity.", "info")
        return redirect(url_for("feedback_page"))

    try:
        rating = int(request.form.get("rating", "0"))
    except ValueError:
        rating = 0
    if not 1 <= rating <= 5:
        flash("Please choose a star rating between 1 and 5.", "danger")
        return redirect(url_for("feedback_page"))
    comment = request.form.get("comment", "").strip()

    execute("INSERT INTO feedback (request_id, user_id, rating, comment, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (request_id, user["id"], rating, comment or None, now_str()))
    flash("Thank you! Your feedback has been recorded.", "success")
    return redirect(url_for("feedback_page"))


# ---------------------------------------------------------------------------
# Errors & entry point
# ---------------------------------------------------------------------------
@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404


# Create the schema and load demo data once at import time, so the app works
# identically whether started with `python app.py` locally or under gunicorn
# on a hosting service (gunicorn imports this module without running __main__).
init_db()
seed_sample_data()

if __name__ == "__main__":
    # host="0.0.0.0" makes the site reachable from phones/tablets on the
    # same Wi-Fi network via http://<your-pc-ip>:5000. Hosting platforms set
    # PORT, so it is honoured automatically; debug is off when the
    # COMMUNITY_CONNECT_DEBUG environment variable is "0".
    app.run(host="0.0.0.0",
            port=int(os.environ.get("PORT", "5000")),
            debug=os.environ.get("COMMUNITY_CONNECT_DEBUG", "1") == "1")
