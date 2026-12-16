import os
import re
import secrets
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import urlparse, urlunparse

from bson import ObjectId
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    session,
    jsonify,
    abort
)
from flask_pymongo import PyMongo
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv


# ==========================================================
# 1. LOAD .ENV FILE
# ==========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
print("RUNNING FILE:", os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")

load_dotenv(dotenv_path=ENV_FILE, override=True)

app = Flask(__name__)

app.config["SECRET_KEY"] = (
    os.getenv("SECRET_KEY") or secrets.token_hex(32)
)

MONGODB_URI = os.getenv("MONGODB_URI", "").strip()
MONGODB_DATABASE = os.getenv(
    "MONGODB_DATABASE",
    "flask_music_player"
).strip()


# ==========================================================
# 2. MONGODB CONFIGURATION
# ==========================================================

mongo = PyMongo()
db = None
database_configured = False

if not MONGODB_URI:
    print("ERROR: MONGODB_URI was not found.")
    print("Check your .env file:", ENV_FILE)
else:
    try:
        parsed_uri = urlparse(MONGODB_URI)

        if parsed_uri.scheme not in ("mongodb", "mongodb+srv"):
            raise ValueError("MONGODB_URI must start with mongodb:// or mongodb+srv://")

        # If the URI has no database name, add MONGODB_DATABASE automatically.
        if not parsed_uri.path or parsed_uri.path == "/":
            parsed_uri = parsed_uri._replace(path="/" + MONGODB_DATABASE)
            MONGODB_URI = urlunparse(parsed_uri)

        app.config["MONGO_URI"] = MONGODB_URI
        mongo.init_app(app)
        db = mongo.db

        if db is None:
            raise RuntimeError(
                "MongoDB database selection failed. Check MONGODB_DATABASE and the URI."
            )

        # Test the actual connection now so startup prints the real error.
        mongo.cx.admin.command("ping")
        database_configured = True
        print("MongoDB connected successfully!")
        print("MongoDB database:", db.name)

    except Exception as error:
        print("MongoDB connection/configuration failed:", repr(error))
        db = None
        database_configured = False


def database_available():
    """Check whether MongoDB is reachable."""

    if not database_configured or db is None:
        return False

    try:
        mongo.cx.admin.command("ping")
        return True

    except Exception as error:
        print("MongoDB connection error:", error)
        return False


def database_required(function):
    """Protect routes that need MongoDB."""

    @wraps(function)
    def wrapper(*args, **kwargs):

        if not database_available():
            return render_template("setup_error.html"), 503

        return function(*args, **kwargs)

    return wrapper


# ==========================================================
# 3. HELPER FUNCTIONS
# ==========================================================

def valid_http_url(value):

    try:
        parsed = urlparse(value)

        return (
            parsed.scheme in ("http", "https")
            and bool(parsed.netloc)
        )

    except Exception:
        return False


def current_user():

    if db is None:
        return None

    user_id = session.get("user_id")

    if not user_id:
        return None

    try:
        if not ObjectId.is_valid(user_id):
            return None

        return db.users.find_one({
            "_id": ObjectId(user_id)
        })

    except Exception as error:
        print("User lookup error:", error)
        return None


def login_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if not current_user():
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))

        return function(*args, **kwargs)

    return wrapper


def admin_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        user = current_user()

        if not user or user.get("role") != "admin":
            abort(403)

        return function(*args, **kwargs)

    return wrapper


@app.context_processor
def inject_user():

    return {
        "logged_user": current_user()
    }


# ==========================================================
# 4. HOME PAGE
# ==========================================================

@app.get("/")
@database_required
def index():

    tracks = list(
        db.tracks.find({
            "approved": True
        })
        .sort("created_at", -1)
        .limit(100)
    )

    return render_template(
        "index.html",
        tracks=tracks
    )


# ==========================================================
# 5. USER REGISTRATION
# ==========================================================

@app.route("/register", methods=["GET", "POST"])
@database_required
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if (
            not name
            or not re.match(
                r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
                email
            )
            or len(password) < 10
        ):

            flash(
                "Enter a name, valid email and password "
                "(at least 10 characters).",
                "danger"
            )

            return render_template("register.html")

        existing_user = db.users.find_one({
            "email": email
        })

        if existing_user:

            flash(
                "That email is already registered.",
                "danger"
            )

            return render_template("register.html")

        db.users.insert_one({

            "name": name,
            "email": email,

            "password_hash": generate_password_hash(password),

            "role": "user",

            "created_at": datetime.now(timezone.utc)

        })

        flash(
            "Account created. You can now log in.",
            "success"
        )

        return redirect(url_for("login"))

    return render_template("register.html")


# ==========================================================
# 6. USER LOGIN
# ==========================================================

@app.route("/login", methods=["GET", "POST"])
@database_required
def login():

    if request.method == "POST":

        email = request.form.get(
            "email",
            ""
        ).strip().lower()

        password = request.form.get(
            "password",
            ""
        )

        user = db.users.find_one({
            "email": email
        })

        if (
            user
            and check_password_hash(
                user["password_hash"],
                password
            )
        ):

            session.clear()

            session["user_id"] = str(user["_id"])
            session.permanent = True

            flash(
                "Welcome back!",
                "success"
            )

            if user.get("role") == "admin":
                return redirect(url_for("admin"))

            return redirect(url_for("index"))

        flash(
            "Invalid email or password.",
            "danger"
        )

    return render_template("login.html")


# ==========================================================
# 7. USER LOGOUT
# ==========================================================

@app.post("/logout")
@database_required
@login_required
def logout():

    session.clear()

    flash(
        "You have been logged out.",
        "info"
    )

    return redirect(url_for("index"))


# ==========================================================
# 8. USER MUSIC LIBRARY
# ==========================================================

@app.get("/library")
@database_required
@login_required
def library():

    user = current_user()

    tracks = list(
        db.tracks.find({
            "$or": [
                {"approved": True},
                {"owner_id": str(user["_id"])}
            ]
        })
        .sort("created_at", -1)
    )

    return render_template(
        "library.html",
        tracks=tracks
    )


# ==========================================================
# 9. SUBMIT MUSIC TRACK
# ==========================================================

@app.route("/submit-track", methods=["GET", "POST"])
@database_required
@login_required
def submit_track():

    if request.method == "POST":

        title = request.form.get(
            "title", ""
        ).strip()

        artist = request.form.get(
            "artist", ""
        ).strip()

        youtube_url = request.form.get(
            "youtube_url", ""
        ).strip()

        audio_url = request.form.get(
            "audio_url", ""
        ).strip()

        vocal_url = request.form.get(
            "vocal_url", ""
        ).strip()

        instrumental_url = request.form.get(
            "instrumental_url", ""
        ).strip()

        if (
            not title
            or not valid_http_url(youtube_url)
            or not valid_http_url(audio_url)
        ):

            flash(
                "Title, valid YouTube reference URL and "
                "licensed direct audio URL are required.",
                "danger"
            )

            return render_template("submit_track.html")

        youtube_host = urlparse(youtube_url).netloc.lower()

        if not (
            youtube_host == "youtube.com"
            or youtube_host.endswith(".youtube.com")
            or youtube_host == "youtu.be"
            or youtube_host.endswith(".youtu.be")
        ):

            flash(
                "The reference URL must be a YouTube URL.",
                "danger"
            )

            return render_template("submit_track.html")

        if any(
            value and not valid_http_url(value)
            for value in (vocal_url, instrumental_url)
        ):

            flash(
                "Optional audio URLs must be valid HTTP(S) links.",
                "danger"
            )

            return render_template("submit_track.html")

        user = current_user()

        db.tracks.insert_one({

            "title": title,
            "artist": artist,

            "youtube_url": youtube_url,

            "audio_url": audio_url,
            "vocal_url": vocal_url or None,
            "instrumental_url": instrumental_url or None,

            "owner_id": str(user["_id"]),

            "approved": user.get("role") == "admin",

            "created_at": datetime.now(timezone.utc)

        })

        if user.get("role") == "admin":

            flash(
                "Track added.",
                "success"
            )

        else:

            flash(
                "Track submitted for admin approval.",
                "success"
            )

        return redirect(url_for("library"))

    return render_template("submit_track.html")


# ==========================================================
# 10. ADMIN DASHBOARD
# ==========================================================

@app.get("/admin")
@database_required
@login_required
@admin_required
def admin():

    users = list(
        db.users.find(
            {},
            {"password_hash": 0}
        )
        .sort("created_at", -1)
    )

    tracks = list(
        db.tracks.find()
        .sort("created_at", -1)
    )

    return render_template(
        "admin.html",
        users=users,
        tracks=tracks
    )


# ==========================================================
# 11. APPROVE MUSIC TRACK
# ==========================================================

@app.post("/admin/track/<track_id>/approve")
@database_required
@login_required
@admin_required
def approve_track(track_id):

    if not ObjectId.is_valid(track_id):
        abort(404)

    db.tracks.update_one(
        {"_id": ObjectId(track_id)},
        {
            "$set": {
                "approved": True
            }
        }
    )

    flash(
        "Track approved.",
        "success"
    )

    return redirect(url_for("admin"))


# ==========================================================
# 12. DELETE MUSIC TRACK
# ==========================================================

@app.post("/admin/track/<track_id>/delete")
@database_required
@login_required
@admin_required
def delete_track(track_id):

    if not ObjectId.is_valid(track_id):
        abort(404)

    db.tracks.delete_one({
        "_id": ObjectId(track_id)
    })

    flash(
        "Track deleted.",
        "info"
    )

    return redirect(url_for("admin"))


# ==========================================================
# 13. CHANGE USER ROLE
# ==========================================================

@app.post("/admin/user/<user_id>/role")
@database_required
@login_required
@admin_required
def change_role(user_id):

    role = request.form.get("role")

    if role not in ("user", "admin"):
        abort(400)

    if not ObjectId.is_valid(user_id):
        abort(404)

    if (
        session.get("user_id") == user_id
        and role != "admin"
    ):

        flash(
            "You cannot remove your own admin role.",
            "danger"
        )

    else:

        db.users.update_one(
            {"_id": ObjectId(user_id)},
            {
                "$set": {
                    "role": role
                }
            }
        )

        flash(
            "User role updated.",
            "success"
        )

    return redirect(url_for("admin"))


# ==========================================================
# 14. CREATE PLAYLIST
# ==========================================================

@app.post("/playlist/create")
@database_required
@login_required
def create_playlist():

    name = request.form.get(
        "name", ""
    ).strip()

    if name:

        user = current_user()

        db.playlists.insert_one({

            "name": name,

            "owner_id": str(user["_id"]),

            "track_ids": [],

            "created_at": datetime.now(timezone.utc)

        })

        flash(
            "Playlist created.",
            "success"
        )

    return redirect(url_for("playlists"))


# ==========================================================
# 15. DISPLAY PLAYLISTS
# ==========================================================

@app.get("/playlists")
@database_required
@login_required
def playlists():

    user = current_user()

    items = list(
        db.playlists.find({
            "owner_id": str(user["_id"])
        })
        .sort("created_at", -1)
    )

    return render_template(
        "playlists.html",
        playlists=items
    )


# ==========================================================
# 16. ADD TRACK TO PLAYLIST
# ==========================================================

@app.post("/playlist/<playlist_id>/add/<track_id>")
@database_required
@login_required
def playlist_add(playlist_id, track_id):

    if (
        not ObjectId.is_valid(playlist_id)
        or not ObjectId.is_valid(track_id)
    ):
        abort(404)

    user = current_user()

    playlist = db.playlists.find_one({
        "_id": ObjectId(playlist_id),
        "owner_id": str(user["_id"])
    })

    track = db.tracks.find_one({
        "_id": ObjectId(track_id)
    })

    if not playlist or not track:
        abort(404)

    if (
        not track.get("approved")
        and track.get("owner_id") != str(user["_id"])
    ):
        abort(403)

    db.playlists.update_one(
        {
            "_id": ObjectId(playlist_id),
            "owner_id": str(user["_id"])
        },
        {
            "$addToSet": {
                "track_ids": track_id
            }
        }
    )

    flash(
        "Track added to playlist.",
        "success"
    )

    return redirect(url_for("playlists"))


# ==========================================================
# 17. PLAYLIST DETAILS
# ==========================================================

@app.get("/playlist/<playlist_id>")
@database_required
@login_required
def playlist_detail(playlist_id):

    if not ObjectId.is_valid(playlist_id):
        abort(404)

    user = current_user()

    playlist = db.playlists.find_one({
        "_id": ObjectId(playlist_id),
        "owner_id": str(user["_id"])
    })

    if not playlist:
        abort(404)

    track_ids = [
        ObjectId(track_id)
        for track_id in playlist.get("track_ids", [])
        if ObjectId.is_valid(track_id)
    ]

    tracks = list(
        db.tracks.find({
            "_id": {
                "$in": track_ids
            }
        })
    )

    return render_template(
        "playlist_detail.html",
        playlist=playlist,
        tracks=tracks
    )


# ==========================================================
# 18. LYRICS TRANSLATION
# ==========================================================

@app.post("/api/lyrics/translate")
@database_required
@login_required
def translate_lyrics():

    from deep_translator import GoogleTranslator

    data = request.get_json(silent=True) or {}

    source = (
        data.get("lyrics") or ""
    ).strip()

    target = data.get(
        "language",
        "en"
    )

    languages = {
        "en": "english",
        "hi": "hindi",
        "ur": "urdu"
    }

    if (
        not source
        or len(source) > 12000
        or target not in languages
    ):

        return jsonify({
            "error": (
                "Provide lyrics (maximum 12,000 characters) "
                "and choose en, hi or ur."
            )
        }), 400

    try:

        translated = GoogleTranslator(
            source="auto",
            target=target
        ).translate(source)

        return jsonify({

            "language": languages[target],

            "lyrics": translated

        })

    except Exception as error:

        print("Lyrics translation error:", error)

        return jsonify({
            "error": (
                "Translation provider is temporarily unavailable. "
                "Please try again later."
            )
        }), 502


# ==========================================================
# 19. DATABASE STATUS
# ==========================================================

@app.get("/database-status")
def database_status():

    if database_available():

        return jsonify({

            "status": "connected",

            "database": db.name,

            "message": "MongoDB connected successfully!"

        })

    return jsonify({

        "status": "disconnected",

        "message": (
            "MongoDB connection failed. "
            "Check your .env file and MongoDB Atlas settings."
        )

    }), 503


# ==========================================================
# 20. ERROR HANDLERS
# ==========================================================

@app.errorhandler(403)
def forbidden(error):

    return render_template(
        "error.html",
        code=403,
        message="Admin access required."
    ), 403


@app.errorhandler(404)
def not_found(error):

    return render_template(
        "error.html",
        code=404,
        message="Page not found."
    ), 404


# ==========================================================
# 21. RUN APPLICATION
# ==========================================================

if __name__ == "__main__":

    print("\n================================")
    print("       FLASK MUSIC PLAYER")
    print("================================")

    print("Project folder:", BASE_DIR)
    print(".env file found:", os.path.isfile(ENV_FILE))
    print("MongoDB URI loaded:", bool(MONGODB_URI))

    if database_available():

        print("Database status: CONNECTED")
        print("Database name:", MONGODB_DATABASE)

    else:

        print("Database status: NOT CONNECTED")

    print("================================\n")

    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG") == "1"
    )