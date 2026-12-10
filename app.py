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
    if len(request_counts[ip]) > 80:
        return True
    request_counts[ip].append(now)
    return False

@app.before_request
def limit_remote_addr():
    if request.path.startswith("/static/"):
        return
    if is_rate_limited(request.remote_addr):
        return jsonify({"error": "Слишком много запросов."}), 429


def get_db():
    conn = sqlite3.connect("sniker.db")
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        username TEXT UNIQUE, password TEXT,
        balance INTEGER DEFAULT 0,
        nickname TEXT DEFAULT 'Игрок',
        avatar TEXT DEFAULT 'https://api.dicebear.com/7.x/bottts/svg?seed=sniker',
        bio TEXT DEFAULT 'Пусто',
        role TEXT DEFAULT 'user',
        bg_image TEXT DEFAULT '',
        nick_color TEXT DEFAULT '#ffffff',
        phone TEXT DEFAULT '',
        privilege TEXT DEFAULT 'Нет',
        channels TEXT DEFAULT '',
        is_banned INTEGER DEFAULT 0,
        time_left INTEGER DEFAULT 0,
        is_paused INTEGER DEFAULT 0,
        is_verified INTEGER DEFAULT 0,
        glow_color TEXT DEFAULT '#ff00ff',
        stake_balance INTEGER DEFAULT 0,
        ban_count INTEGER DEFAULT 0,
        phone_for_sale INTEGER DEFAULT 0,
        phone_price INTEGER DEFAULT 0,
        msg_price INTEGER DEFAULT 0,
        last_bonus_time INTEGER DEFAULT 0,
        achievements TEXT DEFAULT ''
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT, description TEXT, amount INTEGER, date TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender TEXT, receiver TEXT, text TEXT, date TEXT,
        msg_type TEXT DEFAULT 'text', file_url TEXT DEFAULT '', is_read INTEGER DEFAULT 0
    )""")
    # ТАБЛИЦЫ ДЛЯ НОВОГО МЕССЕНДЖЕРА (КОМНАТЫ)
    c.execute("""CREATE TABLE IF NOT EXISTS rooms (
        id TEXT PRIMARY KEY, name TEXT, creator TEXT, date TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS room_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT, room_id TEXT, sender TEXT, text TEXT, date TEXT
    )""")
    
    c.execute("SELECT id FROM users WHERE username='admin'")
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (username,password,balance,nickname,role,nick_color,phone,is_verified,glow_color) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            ("admin", generate_password_hash(ADMIN_PASSWORD), 999999, "Создатель",
             "admin", "rainbow", "+000 000 000", 1, "rainbow"),
        )
        
    c.execute("SELECT id FROM users WHERE username='boss'")
    if not c.fetchone():
        c.execute(
            "INSERT INTO users (username,password,balance,nickname,role,nick_color,phone,is_verified,glow_color,time_left) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            ("boss", generate_password_hash("boss123"), 999999999, "Владелец", 
             "admin", "rainbow", "+7 999 999-99-99", 1, "rainbow", 31536000)
        )
        
    conn.commit()
    conn.close()

init_db()
os.makedirs(os.path.join("static", "uploads"), exist_ok=True)


def check_not_banned(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        data = request.get_json(silent=True) or {}
        name = data.get("username") or data.get("sender") or data.get("buyer")
        if name:
            conn = get_db()
            row = conn.execute("SELECT is_banned FROM users WHERE username=?", (name,)).fetchone()
            conn.close()
            if row and row["is_banned"]:
                return jsonify({"success": False, "error": "banned", "message": "Вы забанены"}), 403
        return f(*args, **kwargs)
    return wrapper


def require_admin(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        data = request.get_json(silent=True) or {}
        if data.get("login") != ADMIN_LOGIN or data.get("password") != ADMIN_PASSWORD:
            return jsonify({"error": "Доступ запрещён"}), 403
        return f(*args, **kwargs)
    return wrapper


@app.route("/")
def index():
    return render_template("index.html")


@app.route('/manifest.json')
def manifest():
    return send_from_directory('.', 'manifest.json')

@app.route('/service-worker.js')
def sw():
    return send_from_directory('.', 'service-worker.js')


@app.route("/api/register", methods=["POST"])
def register():
    data = request.json or {}
    user = (data.get("username") or "").strip()
    pwd = data.get("password") or ""
    if len(user) < 3 or len(pwd) < 3:
        return jsonify({"success": False, "message": "Ник/пароль минимум 3 символа"})
    if user.lower() in ("admin", "sterti", "boss"):
        return jsonify({"success": False, "message": "Это имя занято!"})
    conn = get_db()
    c = conn.cursor()
    if c.execute("SELECT 1 FROM users WHERE username=?", (user,)).fetchone():
        conn.close()
        return jsonify({"success": False, "message": "Этот ник уже занят!"})
    c.execute("INSERT INTO users (username,password,nickname) VALUES (?,?,?)",
              (user, generate_password_hash(pwd), user))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/login", methods=["POST"])
def login():
    data = request.json or {}
    user = data.get("username")
    pwd = data.get("password")
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE username=?", (user,)).fetchone()
    conn.close()
    if not row:
        return jsonify({"success": False, "message": "Неверный ник или пароль!"})
    stored = row["password"] or ""
    ok = (stored == pwd) or (stored.startswith(("pbkdf2:", "scrypt:")) and check_password_hash(stored, pwd))
    if ok:
        return jsonify({"success": True, "user": dict(row)})
    return jsonify({"success": False, "message": "Неверный ник или пароль!"})


@app.route("/api/admin_login", methods=["POST"])
def admin_login():
    data = request.json or {}
    if data.get("login") == ADMIN_LOGIN and data.get("password") == ADMIN_PASSWORD:
        return jsonify({"success": True})
    return jsonify({"success": False, "message": "Неверный логин или пароль"})


@app.route("/api/balance/<username>")
def get_balance(username):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "not found"}), 404
    return jsonify(dict(row))


@app.route("/api/update_profile", methods=["POST"])
@check_not_banned
def update_profile():
    data = request.json
    conn = get_db()
    conn.execute(
        "UPDATE users SET nickname=?, avatar=?, bio=?, bg_image=?, nick_color=? WHERE username=?",
        (data["nickname"], data["avatar"], data["bio"], data["bg_image"], data["nick_color"], data["username"]),
    )
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/change_username", methods=["POST"])
def change_username():
    data = request.json
    old = data.get("old_username")
    new = (data.get("new_username") or "").strip()
    if not new or len(new) < 3:
        return jsonify({"success": False, "message": "Ник минимум 3 символа"})
    conn = get_db()
    if conn.execute("SELECT 1 FROM users WHERE username=?", (new,)).fetchone():
        conn.close()
        return jsonify({"success": False, "message": "Ник занят"})
    conn.execute("UPDATE users SET username=?, nickname=? WHERE username=?", (new, new, old))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/delete_account", methods=["POST"])
def delete_account():
    data = request.json
    conn = get_db()
    conn.execute("DELETE FROM users WHERE username=?", (data.get("username"),))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/messenger_users")
def messenger_users():
    conn = get_db()
    rows = conn.execute("""SELECT username,nickname,avatar,is_verified,role,msg_price,
                           phone,phone_for_sale,is_banned FROM users""").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/find_user", methods=["POST"])
def find_user():
    data = request.json
    query = data.get("nickname", "").strip()
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE OR nickname=? COLLATE NOCASE",
                       (query, query)).fetchone()
    conn.close()
    if row:
        return jsonify({"success": True, "user": dict(row)})
    return jsonify({"success": False, "message": "Игрок не найден"})


@app.route("/api/get_messages", methods=["POST"])
def get_messages():
    data = request.json
    conn = get_db()
    rows = conn.execute(
        """SELECT id,sender,text,date,msg_type,file_url,is_read FROM messages
           WHERE (sender=? AND receiver=?) OR (sender=? AND receiver=?)
           ORDER BY id ASC""",
        (data["user"], data["contact"], data["contact"], data["user"]),
    ).fetchall()
    conn.close()
    return jsonify([{
        "id": r["id"], "sender": r["sender"], "text": r["text"], "date": r["date"],
        "type": r["msg_type"], "file": r["file_url"], "is_read": r["is_read"],
    } for r in rows])


@app.route("/api/send_message", methods=["POST"])
@check_not_banned
def send_message():
    data = request.json
    now = datetime.datetime.now().strftime("%H:%M")
    sender, receiver = data["sender"], data["receiver"]
    conn = get_db()
    c = conn.cursor()
    if receiver not in ("admin", "support"):
        r = c.execute("SELECT msg_price FROM users WHERE username=?", (receiver,)).fetchone()
        price = r["msg_price"] if r else 0
        if price > 0:
            b = c.execute("SELECT balance FROM users WHERE username=?", (sender,)).fetchone()
            if not b or b["balance"] < price:
                conn.close()
                return jsonify({"success": False, "message": f"Нужно {price} ₽ для отправки"}), 400
            c.execute("UPDATE users SET balance=balance-? WHERE username=?", (price, sender))
            c.execute("UPDATE users SET balance=balance+? WHERE username=?", (price, receiver))
            c.execute("INSERT INTO transactions (username,description,amount,date) VALUES (?,?,?,?)",
                      (sender, f"ЛС для {receiver}", -price,
                       datetime.datetime.now().strftime("%d.%m.%Y %H:%M")))
    c.execute("INSERT INTO messages (sender,receiver,text,date,msg_type,file_url,is_read) VALUES (?,?,?,?,?,?,0)",
              (sender, receiver, data.get("text", ""), now,
               data.get("type", "text"), data.get("file", "")))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/edit_message", methods=["POST"])
def edit_message():
    data = request.json
    conn = get_db()
    row = conn.execute("SELECT sender FROM messages WHERE id=?", (data["id"],)).fetchone()
    if not row or row["sender"] != data.get("username"):
        conn.close()
        return jsonify({"success": False, "message": "Только свои"}), 403
    conn.execute("UPDATE messages SET text=? WHERE id=?", (data["text"], data["id"]))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/delete_message", methods=["POST"])
def delete_message():
    data = request.json
    conn = get_db()
    row = conn.execute("SELECT sender FROM messages WHERE id=?", (data["id"],)).fetchone()
    if not row or row["sender"] != data.get("username"):
        conn.close()
        return jsonify({"success": False, "message": "Только свои"}), 403
    conn.execute("DELETE FROM messages WHERE id=?", (data["id"],))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/mark_read", methods=["POST"])
def mark_read():
    data = request.json
    conn = get_db()
    conn.execute("UPDATE messages SET is_read=1 WHERE receiver=? AND sender=?",
                 (data["user"], data["contact"]))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/check_new_messages/<username>")
def check_new_messages(username):
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) FROM messages WHERE receiver=? AND is_read=0", (username,)).fetchone()[0]
    conn.close()
    return jsonify({"new_count": count})


UPLOAD_DIR = os.path.join("static", "uploads")

@app.route("/api/upload", methods=["POST"])
@check_not_banned
def upload():
    f = request.files.get("file")
    if not f:
        return jsonify({"success": False, "message": "Файл не передан"}), 400
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".webm", ".ogg", ".mp3", ".m4a"):
        return jsonify({"success": False, "message": "Недопустимый формат"}), 400
    name = f"{uuid.uuid4().hex}{ext}"
    f.save(os.path.join(UPLOAD_DIR, name))
    return jsonify({"success": True, "url": f"/static/uploads/{name}"})


@app.route("/api/all_users", methods=["POST"])
@require_admin
def all_users():
    conn = get_db()
    users = [dict(r) for r in conn.execute("SELECT * FROM users").fetchall()]
    conn.close()
    return jsonify(users)


@app.route("/api/admin_action", methods=["POST"])
@require_admin
def admin_action():
    data = request.json
    target, action = data["target"], data["action"]
    amount = data.get("amount", 0)
    conn = get_db()
    c = conn.cursor()

    if action == "ban":
        c.execute("""UPDATE users SET is_banned=1, balance=0, time_left=0, stake_balance=0,
                     ban_count=ban_count+1 WHERE username=?""", (target,))
    elif action == "unban":
        c.execute("UPDATE users SET is_banned=0 WHERE username=?", (target,))
    elif action == "pause":
        c.execute("UPDATE users SET is_paused=1 WHERE username=?", (target,))
    elif action == "resume":
        c.execute("UPDATE users SET is_paused=0 WHERE username=?", (target,))
    elif action == "add_time":
        c.execute("UPDATE users SET time_left=time_left+? WHERE username=?", (amount, target))
    elif action == "set_phone":
        c.execute("UPDATE users SET phone=? WHERE username=?", (data["phone"], target))
    elif action == "set_verify":
        c.execute("UPDATE users SET is_verified=? WHERE username=?", (amount, target))
    elif action == "reset_balance":
        c.execute("UPDATE users SET balance=0 WHERE username=?", (target,))
    elif action == "set_glow":
        c.execute("UPDATE users SET glow_color=? WHERE username=?", (data["glow"], target))
    elif action == "set_stake":
        c.execute("UPDATE users SET stake_balance=? WHERE username=?", (amount, target))
    elif action == "give_role":
        c.execute("UPDATE users SET role=? WHERE username=?", (data["role"], target))
    elif action == "set_msg_price":
        c.execute("UPDATE users SET msg_price=? WHERE username=?", (amount, target))
    elif action == "add_money":
        c.execute("UPDATE users SET balance=balance+? WHERE username=?", (amount, target))
        c.execute("INSERT INTO transactions (username,description,amount,date) VALUES (?,?,?,?)",
                  (target, "Начисление от админа", amount,
                   datetime.datetime.now().strftime("%d.%m.%Y %H:%M")))

    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/give_money", methods=["POST"])
@require_admin
def give_money():
    data = request.json
    conn = get_db()
    row = conn.execute("SELECT balance FROM users WHERE username=?", (data["username"],)).fetchone()
    new_balance = (row["balance"] if row else 0) + data["amount"]
    if not row:
        conn.execute("INSERT INTO users (username,balance) VALUES (?,?)", (data["username"], new_balance))
    conn.execute("UPDATE users SET balance=? WHERE username=?", (new_balance, data["username"]))
    conn.execute("INSERT INTO transactions (username,description,amount,date) VALUES (?,?,?,?)",
                 (data["username"], "Пополнение от админа", data["amount"],
                  datetime.datetime.now().strftime("%d.%m.%Y %H:%M")))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "new_balance": new_balance})


@app.route("/api/buy_time", methods=["POST"])
@check_not_banned
def buy_time():
    data = request.json
    conn = get_db()
    row = conn.execute("SELECT balance FROM users WHERE username=?", (data["username"],)).fetchone()
    if row["balance"] >= data["price"]:
        new_balance = row["balance"] - data["price"]
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        conn.execute("UPDATE users SET balance=?, time_left=time_left+? WHERE username=?",
                     (new_balance, data["minutes"] * 60, data["username"]))
        conn.execute("INSERT INTO transactions (username,description,amount,date) VALUES (?,?,?,?)",
                     (data["username"], data["desc"], -data["price"], now))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "new_balance": new_balance})
    conn.close()
    return jsonify({"success": False, "message": "Недостаточно средств"})


@app.route("/api/buy_privilege", methods=["POST"])
@check_not_banned
def buy_privilege():
    data = request.json
    conn = get_db()
    row = conn.execute("SELECT balance FROM users WHERE username=?", (data["username"],)).fetchone()
    if row["balance"] >= data["price"]:
        new_balance = row["balance"] - data["price"]
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        conn.execute("UPDATE users SET balance=?, privilege=? WHERE username=?",
                     (new_balance, data["privilege"], data["username"]))
        conn.execute("INSERT INTO transactions (username,description,amount,date) VALUES (?,?,?,?)",
                     (data["username"], f"Привилегия: {data['privilege']}", -data["price"], now))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "new_balance": new_balance})
    conn.close()
    return jsonify({"success": False, "message": "Недостаточно средств"})


@app.route("/api/tick_timer", methods=["POST"])
@check_not_banned
def tick_timer():
    data = request.json
    conn = get_db()
    row = conn.execute("SELECT is_paused,time_left FROM users WHERE username=?", (data["username"],)).fetchone()
    if row and not row["is_paused"] and row["time_left"] > 0:
        conn.execute("UPDATE users SET time_left=time_left-1 WHERE username=?", (data["username"],))
        conn.commit()
        conn.close()
        return jsonify({"time_left": row["time_left"] - 1})
    conn.close()
    return jsonify({"time_left": row["time_left"] if row else 0})


@app.route("/api/casino", methods=["POST"])
@check_not_banned
def casino():
    data = request.json
    conn = get_db()
    row = conn.execute("SELECT balance FROM users WHERE username=?", (data["username"],)).fetchone()
    if data["bet"] > 0 and row["balance"] < data["bet"]:
        conn.close()
        return jsonify({"success": False, "message": "Недостаточно средств!"})
    new_balance = row["balance"] - data["bet"] + data["win"]
    now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    conn.execute("UPDATE users SET balance=? WHERE username=?", (new_balance, data["username"]))
    desc = data.get("desc", "Игра")
    if data["win"] > 0:
        conn.execute("INSERT INTO transactions (username,description,amount,date) VALUES (?,?,?,?)",
                     (data["username"], f"Выигрыш: {desc}", data["win"], now))
    else:
        conn.execute("INSERT INTO transactions (username,description,amount,date) VALUES (?,?,?,?)",
                     (data["username"], f"Ставка: {desc}", -data["bet"], now))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "new_balance": new_balance})


@app.route("/api/transactions/<username>")
def get_transactions(username):
    conn = get_db()
    rows = conn.execute("SELECT description,amount,date FROM transactions WHERE username=? ORDER BY id DESC",
                        (username,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/sell_phone", methods=["POST"])
@check_not_banned
def sell_phone():
    data = request.json
    conn = get_db()
    conn.execute("UPDATE users SET phone_for_sale=1, phone_price=? WHERE username=?",
                 (data["price"], data["username"]))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/unsell_phone", methods=["POST"])
@check_not_banned
def unsell_phone():
    data = request.json
    conn = get_db()
    conn.execute("UPDATE users SET phone_for_sale=0 WHERE username=?", (data["username"],))
    conn.commit()
    conn.close()
    return jsonify({"success": True})


@app.route("/api/market_list")
def market_list():
    conn = get_db()
    rows = conn.execute("""SELECT username,nickname,phone,phone_price,avatar FROM users
                           WHERE phone_for_sale=1 AND phone!=''""").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/buy_phone", methods=["POST"])
@check_not_banned
def buy_phone():
    data = request.json
    conn = get_db()
    seller = conn.execute("SELECT phone,phone_price,phone_for_sale FROM users WHERE username=?",
                          (data["seller"],)).fetchone()
    buyer = conn.execute("SELECT balance FROM users WHERE username=?", (data["buyer"],)).fetchone()
    if not seller or not buyer or not seller["phone_for_sale"]:
        conn.close()
        return jsonify({"success": False, "message": "Лот недоступен"})
    if buyer["balance"] >= seller["phone_price"]:
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        conn.execute("UPDATE users SET balance=balance-?, phone=? WHERE username=?",
                     (seller["phone_price"], seller["phone"], data["buyer"]))
        conn.execute("""UPDATE users SET balance=balance+?, phone='', phone_for_sale=0, phone_price=0
                        WHERE username=?""", (seller["phone_price"], data["seller"]))
        conn.execute("INSERT INTO transactions (username,description,amount,date) VALUES (?,?,?,?)",
                     (data["buyer"], f"Покупка номера у {data['seller']}", -seller["phone_price"], now))
        conn.execute("INSERT INTO transactions (username,description,amount,date) VALUES (?,?,?,?)",
                     (data["seller"], f"Продажа номера {data['buyer']}", seller["phone_price"], now))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
    conn.close()
    return jsonify({"success": False, "message": "Недостаточно средств"})


@app.route("/api/daily_bonus", methods=["POST"])
@check_not_banned
def daily_bonus():
    data = request.json
    username = data.get("username")
    conn = get_db()
    user = conn.execute("SELECT last_bonus_time, balance FROM users WHERE username=?", (username,)).fetchone()
    
    now = int(time.time())
    last_bonus = user["last_bonus_time"] or 0
    if now - last_bonus < 86400:
        conn.close()
        return jsonify({"success": False, "message": "Бонус еще не готов! Жди 24 часа."})
    
    bonus_amount = 100
    new_balance = user["balance"] + bonus_amount
    
    conn.execute("UPDATE users SET balance=?, last_bonus_time=? WHERE username=?", (new_balance, now, username))
    conn.execute("INSERT INTO transactions (username, description, amount, date) VALUES (?,?,?,?)",
                 (username, "Ежедневный бонус", bonus_amount, datetime.datetime.now().strftime("%d.%m.%Y %H:%M")))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "bonus": bonus_amount, "new_balance": new_balance})

@app.route("/api/achievements/<username>")
def get_achievements(username):
    conn = get_db()
    user = conn.execute("SELECT achievements, balance, ban_count FROM users WHERE username=?", (username,)).fetchone()
    conn.close()
    unlocked = []
    if user["balance"] >= 10000: unlocked.append("bogach")
    if user["ban_count"] > 0: unlocked.append("banned")
    return jsonify({"unlocked": unlocked, "all": ["bogach", "banned"]})

# ================= МЕССЕНДЖЕР (КОМНАТЫ) =================
@app.route('/api/rooms', methods=['GET'])
def get_rooms():
    conn = get_db()
    rooms = [dict(r) for r in conn.execute("SELECT * FROM rooms ORDER BY date DESC").fetchall()]
    conn.close()
    for r in rooms:
        conn = get_db()
        last = conn.execute("SELECT text FROM room_messages WHERE room_id=? ORDER BY id DESC LIMIT 1", (r['id'],)).fetchone()
        r['last_msg'] = last['text'] if last else ''
        conn.close()
    return jsonify(rooms)

@app.route('/api/create_room', methods=['POST'])
def create_room():
    data = request.json
    room_id = ''.join(random.choices(string.ascii_lowercase + string.digits, k=8))
    conn = get_db()
    conn.execute("INSERT INTO rooms (id, name, creator, date) VALUES (?,?,?,?)", 
                 (room_id, f"Комната {data['username']}", data['username'], datetime.datetime.now().strftime("%d.%m %H:%M")))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "room_id": room_id})

@app.route('/api/send_room_message', methods=['POST'])
def send_room_message():
    data = request.json
    conn = get_db()
    conn.execute("INSERT INTO room_messages (room_id, sender, text, date) VALUES (?,?,?,?)",
                 (data['room_id'], data['sender'], data['text'], datetime.datetime.now().strftime("%H:%M")))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/get_room_messages', methods=['GET'])
def get_room_messages():
    room_id = request.args.get('room_id')
    conn = get_db()
    msgs = [dict(r) for r in conn.execute("SELECT * FROM room_messages WHERE room_id=? ORDER BY id ASC", (room_id,)).fetchall()]
    conn.close()
    return jsonify(msgs)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)