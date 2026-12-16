import os
from datetime import datetime, timezone
from dotenv import load_dotenv
from pymongo import MongoClient
from werkzeug.security import generate_password_hash

load_dotenv()
uri = os.getenv("MONGODB_URI")
email = os.getenv("ADMIN_EMAIL", "").strip().lower()
password = os.getenv("ADMIN_PASSWORD", "")
name = os.getenv("ADMIN_NAME", "Music Player Admin")
if not uri or not email or len(password) < 7:
    raise SystemExit("Set MONGODB_URI, ADMIN_EMAIL and ADMIN_PASSWORD (7 characters) in .env first.")
client = MongoClient(uri, serverSelectionTimeoutMS=10000)
db = client[os.getenv("MONGODB_DATABASE", "flask_music_player")]
db.users.update_one({"email": email}, {"$set": {
    "name": name, "email": email, "password_hash": generate_password_hash(password),
    "role": "admin", "created_at": datetime.now(timezone.utc)
}}, upsert=True)
print(f"Admin account ready: {email}")
