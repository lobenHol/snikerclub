import os, uuid, datetime, time, sqlite3, random, string
from collections import defaultdict
from functools import wraps
from flask import Flask, render_template, request, jsonify, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

ADMIN_LOGIN = os.environ.get("ADMIN_LOGIN", "sterti")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "123678-=/")


request_counts = defaultdict(list)
def is_rate_limited(ip):
    now = time.time()
    request_counts[ip] = [t for t in request_counts[ip] if now - t < 1]
    if len(request_counts[ip]) > 80: return True
    request_counts[ip].append(now)
    return False

@app.before_request
def limit_remote_addr():
    if request.path.startswith("/static/"): return
    if is_rate_limited(request.remote_addr):
        return jsonify({"error": "Слишком много запросов."}), 429

def get_db():
    conn = sqlite3.connect("sniker.db")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    # Основная таблица юзеров
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        username TEXT UNIQUE, password TEXT, email TEXT DEFAULT '',
        balance INTEGER DEFAULT 0,
        nickname TEXT DEFAULT 'Игрок',
        avatar TEXT DEFAULT 'https://api.dicebear.com/7.x/bottts/svg?seed=Exsut',
        bio TEXT DEFAULT 'Пусто',
        role TEXT DEFAULT 'user',
        nick_color TEXT DEFAULT '#ffffff',
        is_verified INTEGER DEFAULT 0,
        is_banned INTEGER DEFAULT 0,
        ban_count INTEGER DEFAULT 0,
        last_bonus_time INTEGER DEFAULT 0
    )""")
    # Таблица для каналов и чатов (валюта MM2)
    c.execute("""CREATE TABLE IF NOT EXISTS rooms (
        id TEXT PRIMARY KEY, name TEXT, type TEXT, creator TEXT, date TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS room_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, room_id TEXT, sender TEXT, text TEXT, date TEXT
    )""")
    # Таблица для валюты
    c.execute("""CREATE TABLE IF NOT EXISTS items (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, value TEXT, tier TEXT, image TEXT
    )""")
    
    # Создаем главного админа (Владелец)
    c.execute("SELECT id FROM users WHERE username='boss'")
    if not c.fetchone():
        c.execute("INSERT INTO users (username,password,balance,nickname,role,nick_color,is_verified) VALUES (?,?,?,?,?,?,?)",
                  ("boss", generate_password_hash("boss123"), 999999999, "Владелец", "admin", "rainbow", 1))
    
    # Заполняем базу валют (Данные с SupremeValues)
    c.execute("SELECT COUNT(*) FROM items")
    if c.fetchone()[0] == 0:
        items_data = [
            ("Nik's Scythe", "Priceless", "Special Tier", "https://supremevalues.com/images/items/niks-scythe.png"),
            ("Batwing", "17,250", "Tier 2", "https://supremevalues.com/images/items/batwing.png"),
            ("Elderwood Scythe", "7,100", "Tier 2", "https://supremevalues.com/images/items/elderwood-scythe.png"),
            ("Logchopper", "2,050", "Tier 2", "https://supremevalues.com/images/items/logchopper.png"),
            ("Icebreaker", "1,200", "Tier 2", "https://supremevalues.com/images/items/icebreaker.png"),
            ("Slasher", "65", "Tier 1", "https://supremevalues.com/images/items/slasher.png"),
            ("Laser", "40", "Tier 1", "https://supremevalues.com/images/items/laser.png"),
        ]
        for name, val, tier, img in items_data:
            c.execute("INSERT INTO items (name, value, tier, image) VALUES (?,?,?,?)", (name, val, tier, img))

    conn.commit()
    conn.close()

init_db()

def check_not_banned(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        data = request.get_json(silent=True) or {}
        name = data.get("username") or data.get("sender")
        if name:
            conn = get_db()
            row = conn.execute("SELECT is_banned FROM users WHERE username=?", (name,)).fetchone()
            conn.close()
            if row and row["is_banned"]: return jsonify({"error": "banned"}), 403
        return f(*args, **kwargs)
    return wrapper

@app.route("/")
def index(): return render_template("index.html")

# --- АВТОРИЗАЦИЯ ---
@app.route("/api/register", methods=["POST"])
def register():
    data = request.json
    u, p, email = data.get("username"), data.get("password"), data.get("email", "")
    if not (4 <= len(u) <= 10) or not u.isalnum(): return jsonify({"success": False, "message": "Ник 4-10 символов, только англ. буквы/цифры"})
    conn = get_db()
    if conn.execute("SELECT 1 FROM users WHERE username=?", (u,)).fetchone(): return jsonify({"success": False, "message": "Ник занят"})
    conn.execute("INSERT INTO users (username,password,email,nickname) VALUES (?,?,?,?)", (u, generate_password_hash(p), email, u))
    conn.commit(); conn.close()
    return jsonify({"success": True})

@app.route("/api/login", methods=["POST"])
def login():
    data = request.json
    u, p = data.get("username"), data.get("password")
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE username=?", (u,)).fetchone()
    conn.close()
    if row and check_password_hash(row["password"], p):
        return jsonify({"success": True, "user": dict(row)})
    return jsonify({"success": False, "message": "Неверный логин/пароль"})

@app.route("/api/balance/<username>")
def get_balance(username):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    conn.close()
    return jsonify(dict(row) if row else {"error": "not found"})

# --- ВАЛЮТА (MM2) ---
@app.route("/api/items")
def get_items():
    conn = get_db()
    items = [dict(r) for r in conn.execute("SELECT * FROM items").fetchall()]
    conn.close()
    return jsonify(items)

# --- МЕССЕНДЖЕР / КАНАЛЫ ---
@app.route('/api/rooms', methods=['GET'])
def get_rooms():
    conn = get_db()
    rooms = [dict(r) for r in conn.execute("SELECT * FROM rooms ORDER BY date DESC").fetchall()]
    conn.close()
    return jsonify(rooms)

@app.route('/api/create_room', methods=['POST'])
def create_room():
    data = request.json
    username = data['username']
    conn = get_db()
    user = conn.execute("SELECT role FROM users WHERE username=?", (username,)).fetchone()
    conn.close()
    
    # Создавать могут только Админы, Разработчики, Модераторы, Поддержка
    allowed_roles = ['admin', 'developer', 'moder', 'support']
    if user['role'] not in allowed_roles:
        return jsonify({"success": False, "message": "Нет прав на создание чата"})
    
    room_id = ''.join(random.choices(string.ascii_lowercase + string.digits, k=8))
    conn = get_db()
    conn.execute("INSERT INTO rooms (id, name, type, creator, date) VALUES (?,?,?,?,?)", 
                 (room_id, data.get('name', f"Чат {username}"), data.get('type', 'chat'), username, datetime.datetime.now().strftime("%d.%m %H:%M")))
    conn.commit(); conn.close()
    return jsonify({"success": True, "room_id": room_id})

@app.route('/api/send_room_message', methods=['POST'])
@check_not_banned
def send_room_message():
    data = request.json
    conn = get_db()
    conn.execute("INSERT INTO room_messages (room_id, sender, text, date) VALUES (?,?,?,?)",
                 (data['room_id'], data['sender'], data['text'], datetime.datetime.now().strftime("%H:%M")))
    conn.commit(); conn.close()
    return jsonify({"success": True})

@app.route('/api/get_room_messages', methods=['GET'])
def get_room_messages():
    room_id = request.args.get('room_id')
    conn = get_db()
    msgs = [dict(r) for r in conn.execute("SELECT * FROM room_messages WHERE room_id=? ORDER BY id ASC", (room_id,)).fetchall()]
    conn.close()
    return jsonify(msgs)

# --- АДМИНКА ---
@app.route("/api/admin_action", methods=["POST"])
def admin_action():
    data = request.json
    if data.get("login") != ADMIN_LOGIN or data.get("password") != ADMIN_PASSWORD: return jsonify({"error": "Нет доступа"}), 403
    target, action = data["target"], data["action"]
    conn = get_db(); c = conn.cursor()
    
    if action == "verify": c.execute("UPDATE users SET is_verified=1 WHERE username=?", (target,))
    elif action == "unverify": c.execute("UPDATE users SET is_verified=0 WHERE username=?", (target,))
    elif action == "ban": c.execute("UPDATE users SET is_banned=1, balance=0 WHERE username=?", (target,))
    elif action == "unban": c.execute("UPDATE users SET is_banned=0 WHERE username=?", (target,))
    elif action == "give_role": c.execute("UPDATE users SET role=? WHERE username=?", (data["role"], target))
    elif action == "add_money": c.execute("UPDATE users SET balance=balance+? WHERE username=?", (data["amount"], target))
    
    conn.commit(); conn.close()
    return jsonify({"success": True})

@app.route("/api/all_users", methods=["POST"])
def all_users():
    data = request.json
    if data.get("login") != ADMIN_LOGIN or data.get("password") != ADMIN_PASSWORD: return jsonify({"error": "Нет доступа"}), 403
    conn = get_db()
    users = [dict(r) for r in conn.execute("SELECT * FROM users").fetchall()]
    conn.close()
    return jsonify(users)

@app.route('/manifest.json')
def manifest(): return send_from_directory('.', 'manifest.json')

@app.route('/service-worker.js')
def sw(): return send_from_directory('.', 'service-worker.js')

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)