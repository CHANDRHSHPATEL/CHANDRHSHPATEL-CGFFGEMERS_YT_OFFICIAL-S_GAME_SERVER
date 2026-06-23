import os
import sqlite3
from flask import Flask, request, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

app = Flask(__name__)

# Database file path (Uses SQLite)
DB_PATH = os.environ.get("DATABASE_URL", "game_server.db")

def get_db_connection():
    # If using PostgreSQL in production, we can switch here
    # For SQLite:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Users Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 2. Leaderboards Table (Supports multiple games and levels)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS leaderboards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            game_id TEXT NOT NULL,
            score INTEGER NOT NULL,
            level TEXT,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 3. Chat Messages Table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            message TEXT NOT NULL,
            sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # 4. Game Save State Table (Stores custom JSON data for each user)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS game_states (
            user_id INTEGER PRIMARY KEY,
            game_id TEXT NOT NULL,
            state_data TEXT NOT NULL,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    ''')

    conn.commit()
    conn.close()
    print("Database initialized successfully!")

# Initialize the database
init_db()

@app.route("/", methods=["GET"])
def home():
    return jsonify({
        "status": "online",
        "message": "Welcome to CGFFGEMERS_YT_OFFICIAL Universal Game Server!",
        "endpoints": {
            "auth": ["/register (POST)", "/login (POST)"],
            "scores": ["/score/submit (POST)", "/score/leaderboard (GET)"],
            "chat": ["/chat/send (POST)", "/chat/history (GET)"],
            "save_state": ["/state/save (POST)", "/state/load (POST)"]
        }
    })

# ==================== USER AUTHENTICATION ====================

@app.route("/register", methods=["POST"])
def register():
    data = request.get_json() or {}
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()

    if not username or not password:
        return jsonify({"success": False, "error": "Username and password are required"}), 400

    if len(username) < 3 or len(password) < 6:
        return jsonify({"success": False, "error": "Username must be >= 3 chars, password >= 6 chars"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        password_hash = generate_password_hash(password)
        cursor.execute("INSERT INTO users (username, password_hash) VALUES (?, ?)", (username, password_hash))
        conn.commit()
        return jsonify({"success": True, "message": "Account created successfully!"}), 201
    except sqlite3.IntegrityError:
        return jsonify({"success": False, "error": "Username already exists"}), 400
    finally:
        conn.close()

@app.route("/login", methods=["POST"])
def login():
    data = request.get_json() or {}
    username = data.get("username", "").strip()
    password = data.get("password", "").strip()

    if not username or not password:
        return jsonify({"success": False, "error": "Username and password are required"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
    user = cursor.fetchone()
    conn.close()

    if user and check_password_hash(user["password_hash"], password):
        return jsonify({
            "success": True,
            "message": "Login successful!",
            "user": {
                "id": user["id"],
                "username": user["username"]
            }
        }), 200
    else:
        return jsonify({"success": False, "error": "Invalid username or password"}), 401


# ==================== GLOBAL LEADERBOARDS ====================

@app.route("/score/submit", methods=["POST"])
def submit_score():
    data = request.get_json() or {}
    username = data.get("username", "").strip()
    game_id = data.get("game_id", "default_game").strip()
    score = data.get("score")
    level = data.get("level", "1")

    if not username or score is None:
        return jsonify({"success": False, "error": "Username and score are required"}), 400

    try:
        score = int(score)
    except ValueError:
        return jsonify({"success": False, "error": "Score must be an integer"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()

    # Optional: If player already has a score for this game, only update if it is higher
    cursor.execute(
        "SELECT score FROM leaderboards WHERE username = ? AND game_id = ?", 
        (username, game_id)
    )
    existing = cursor.fetchone()

    if existing:
        if score > existing["score"]:
            cursor.execute(
                "UPDATE leaderboards SET score = ?, level = ?, submitted_at = CURRENT_TIMESTAMP WHERE username = ? AND game_id = ?",
                (score, level, username, game_id)
            )
            message = "New high score updated!"
        else:
            message = "Score submitted, but didn't beat your personal high score."
    else:
        cursor.execute(
            "INSERT INTO leaderboards (username, game_id, score, level) VALUES (?, ?, ?, ?)",
            (username, game_id, score, level)
        )
        message = "Score submitted successfully!"

    conn.commit()
    conn.close()
    return jsonify({"success": True, "message": message}), 200

@app.route("/score/leaderboard", methods=["GET"])
def get_leaderboard():
    game_id = request.args.get("game_id", "default_game")
    limit = request.args.get("limit", 10)
    try:
        limit = int(limit)
    except ValueError:
        limit = 10

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT username, score, level, submitted_at FROM leaderboards WHERE game_id = ? ORDER BY score DESC LIMIT ?",
        (game_id, limit)
    )
    rows = cursor.fetchall()
    conn.close()

    leaderboard = []
    for r in rows:
        leaderboard.append({
            "username": r["username"],
            "score": r["score"],
            "level": r["level"],
            "submitted_at": r["submitted_at"]
        })

    return jsonify({"success": True, "game_id": game_id, "leaderboard": leaderboard}), 200


# ==================== WORLD CHAT SYSTEM ====================

@app.route("/chat/send", methods=["POST"])
def send_message():
    data = request.get_json() or {}
    username = data.get("username", "").strip()
    message = data.get("message", "").strip()

    if not username or not message:
        return jsonify({"success": False, "error": "Username and message are required"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO chat_messages (username, message) VALUES (?, ?)",
        (username, message)
    )
    conn.commit()
    conn.close()
    return jsonify({"success": True, "message": "Message sent!"}), 200

@app.route("/chat/history", methods=["GET"])
def get_chat_history():
    limit = request.args.get("limit", 50)
    try:
        limit = int(limit)
    except ValueError:
        limit = 50

    conn = get_db_connection()
    cursor = conn.cursor()
    # Fetch latest messages in ascending order of sent time
    cursor.execute(
        "SELECT username, message, sent_at FROM (SELECT * FROM chat_messages ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
        (limit,)
    )
    rows = cursor.fetchall()
    conn.close()

    history = []
    for r in rows:
        history.append({
            "username": r["username"],
            "message": r["message"],
            "sent_at": r["sent_at"]
        })

    return jsonify({"success": True, "chat_history": history}), 200


# ==================== CLOUD SAVE STATE ====================

@app.route("/state/save", methods=["POST"])
def save_state():
    data = request.get_json() or {}
    user_id = data.get("user_id")
    game_id = data.get("game_id", "default_game").strip()
    state_data = data.get("state_data") # Can be any JSON string or dictionary

    if user_id is None or not state_data:
        return jsonify({"success": False, "error": "user_id and state_data are required"}), 400

    import json
    if isinstance(state_data, dict):
        state_data = json.dumps(state_data)

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO game_states (user_id, game_id, state_data) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET game_id = excluded.game_id, state_data = excluded.state_data, updated_at = CURRENT_TIMESTAMP",
        (user_id, game_id, state_data)
    )
    conn.commit()
    conn.close()
    return jsonify({"success": True, "message": "Game state saved successfully!"}), 200

@app.route("/state/load", methods=["POST"])
def load_state():
    data = request.get_json() or {}
    user_id = data.get("user_id")

    if user_id is None:
        return jsonify({"success": False, "error": "user_id is required"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT state_data, updated_at FROM game_states WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()

    if row:
        import json
        try:
            parsed_data = json.loads(row["state_data"])
        except Exception:
            parsed_data = row["state_data"]

        return jsonify({
            "success": True,
            "found": True,
            "state_data": parsed_data,
            "updated_at": row["updated_at"]
        }), 200
    else:
        return jsonify({
            "success": True,
            "found": False,
            "message": "No saved state found for this user."
        }), 200

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
