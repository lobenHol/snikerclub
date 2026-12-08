from flask import Flask, render_template, request, jsonify
import sqlite3
import datetime
import time
from collections import defaultdict

app = Flask(__name__)

ADMIN_LOGIN = "sterti"
ADMIN_PASSWORD = "123678-=/" 

request_counts = defaultdict(list)
def is_rate_limited(ip):
    now = time.time()
    request_counts[ip] = [t for t in request_counts[ip] if now - t < 1]
    if len(request_counts[ip]) > 10:
        return True
    request_counts[ip].append(now)
    return False

@app.before_request
def limit_remote_addr():
    if is_rate_limited(request.remote_addr):
        return jsonify({"error": "Слишком много запросов. Подождите."}), 429

def get_db():
    conn = sqlite3.connect('sniker.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY, username TEXT UNIQUE, balance INTEGER DEFAULT 0, 
        nickname TEXT DEFAULT 'Игрок', avatar TEXT DEFAULT '🐱', bio TEXT DEFAULT 'Пусто', 
        role TEXT DEFAULT 'user', bg_image TEXT DEFAULT '', nick_color TEXT DEFAULT '#ffffff',
        phone TEXT DEFAULT '', privilege TEXT DEFAULT 'Нет', channels TEXT DEFAULT '', 
        time_paused INTEGER DEFAULT 0, remaining_time INTEGER DEFAULT 0
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, description TEXT, amount INTEGER, date TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT, receiver TEXT, text TEXT, date TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS channels (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, owner TEXT, description TEXT, posts TEXT DEFAULT '', subscribers INTEGER DEFAULT 0)''')
    
    # СОЗДАЕМ АДМИНА (только если его нет)
    c.execute("SELECT * FROM users WHERE username='admin'")
    if not c.fetchone():
        c.execute("INSERT INTO users (username, balance, nickname, role, nick_color, phone) VALUES ('admin', 999999, 'Создатель', 'admin', 'rainbow', '+000 000 000')")
    
    conn.commit()
    conn.close()

init_db()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/admin_login', methods=['POST'])
def admin_login():
    data = request.json
    if data['login'] == ADMIN_LOGIN and data['password'] == ADMIN_PASSWORD:
        return jsonify({"success": True})
    return jsonify({"success": False, "message": "Неверный логин или пароль"})

@app.route('/api/balance/<username>')
def get_balance(username):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE username=?", (username,))
    row = c.fetchone()
    
    if not row:
        # НОВЫЙ ИГРОК - 0 БАЛАНСА
        c.execute("INSERT INTO users (username, balance, nickname) VALUES (?, 0, ?)", (username, username))
        conn.commit()
        c.execute("SELECT * FROM users WHERE username=?", (username,))
        row = c.fetchone()
        
    user_data = dict(row)
    if user_data['role'] == 'admin' and not user_data['phone']:
        user_data['phone'] = '+000 000 000'
        c.execute("UPDATE users SET phone=? WHERE username=?", (user_data['phone'], username))
        conn.commit()
    elif user_data['role'] == 'zam' and not user_data['phone']:
        user_data['phone'] = '+000 00'
        c.execute("UPDATE users SET phone=? WHERE username=?", (user_data['phone'], username))
        conn.commit()

    conn.close()
    return jsonify(user_data)

@app.route('/api/update_profile', methods=['POST'])
def update_profile():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET nickname=?, avatar=?, bio=?, bg_image=?, nick_color=?, channels=? WHERE username=?", 
              (data['nickname'], data['avatar'], data['bio'], data['bg_image'], data['nick_color'], data['channels'], data['username']))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/buy_privilege', methods=['POST'])
def buy_privilege():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT balance FROM users WHERE username=?", (data['username'],))
    row = c.fetchone()
    if row['balance'] >= data['price']:
        new_balance = row['balance'] - data['price']
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        c.execute("UPDATE users SET balance=?, privilege=? WHERE username=?", (new_balance, data['privilege'], data['username']))
        c.execute("INSERT INTO transactions (username, description, amount, date) VALUES (?, ?, ?, ?)", (data['username'], f"Привилегия: {data['privilege']}", -data['price'], now))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "new_balance": new_balance})
    conn.close()
    return jsonify({"success": False, "message": "Недостаточно средств"})

@app.route('/api/create_channel', methods=['POST'])
def create_channel():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT role FROM users WHERE username=?", (data['owner'],))
    role = c.fetchone()['role']
    if role not in ['admin', 'zam']:
        conn.close()
        return jsonify({"success": False, "message": "Только Админ или Зам!"})
    c.execute("INSERT INTO channels (name, owner, description) VALUES (?, ?, ?)", (data['name'], data['owner'], data['desc']))
    
    c.execute("SELECT channels FROM users WHERE username=?", (data['owner'],))
    current_channels = c.fetchone()['channels'] or ""
    new_channels = current_channels + f", {data['name']}"
    c.execute("UPDATE users SET channels=? WHERE username=?", (new_channels.strip(', '), data['owner']))
    
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/get_channels', methods=['GET'])
def get_channels():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM channels")
    channels = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(channels)

@app.route('/api/add_post', methods=['POST'])
def add_post():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT posts FROM channels WHERE name=?", (data['channel'],))
    row = c.fetchone()
    current_posts = row['posts'] if row else ""
    new_posts = current_posts + "|||" + data['text']
    c.execute("UPDATE channels SET posts=? WHERE name=?", (new_posts, data['channel']))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/transactions/<username>')
def get_transactions(username):
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT description, amount, date FROM transactions WHERE username=? ORDER BY id DESC", (username,))
    trans = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(trans)

@app.route('/api/buy', methods=['POST'])
def buy():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT balance FROM users WHERE username=?", (data['username'],))
    row = c.fetchone()
    balance = row['balance']
    if balance >= data['price']:
        new_balance = balance - data['price']
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        c.execute("UPDATE users SET balance=? WHERE username=?", (new_balance, data['username']))
        c.execute("INSERT INTO transactions (username, description, amount, date) VALUES (?, ?, ?, ?)", (data['username'], data.get('desc', 'Покупка'), -data['price'], now))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "new_balance": new_balance})
    conn.close()
    return jsonify({"success": False, "message": "Недостаточно средств"})

@app.route('/api/get_messages', methods=['POST'])
def get_messages():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT sender, text, date FROM messages 
                 WHERE (sender=? AND receiver=?) OR (sender=? AND receiver=?) ORDER BY id ASC""", 
              (data['user'], data['contact'], data['contact'], data['user']))
    msgs = [{"sender": r['sender'], "text": r['text'], "date": r['date']} for r in c.fetchall()]
    conn.close()
    return jsonify(msgs)

@app.route('/api/send_message', methods=['POST'])
def send_message():
    data = request.json
    now = datetime.datetime.now().strftime("%H:%M")
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO messages (sender, receiver, text, date) VALUES (?, ?, ?, ?)", 
              (data['sender'], data['receiver'], data['text'], now))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/find_user', methods=['POST'])
def find_user():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE nickname=?", (data['nickname'],))
    row = c.fetchone()
    conn.close()
    if row: return jsonify({"success": True, "user": dict(row)})
    return jsonify({"success": False, "message": "Игрок не найден"})

@app.route('/api/all_users', methods=['POST'])
def all_users():
    data = request.json
    if data.get('login') != ADMIN_LOGIN or data.get('password') != ADMIN_PASSWORD:
        return jsonify({"error": "Доступ запрещен"}), 403
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users")
    users = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(users)

@app.route('/api/set_role', methods=['POST'])
def set_role():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET role=? WHERE username=?", (data['role'], data['username']))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/give_money', methods=['POST'])
def give_money():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT balance FROM users WHERE username=?", (data['username'],))
    row = c.fetchone()
    new_balance = (row['balance'] if row else 0) + data['amount']
    if not row: c.execute("INSERT INTO users (username, balance) VALUES (?, ?)", (data['username'], new_balance))
    now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    c.execute("UPDATE users SET balance=? WHERE username=?", (new_balance, data['username']))
    c.execute("INSERT INTO transactions (username, description, amount, date) VALUES (?, ?, ?, ?)", (data['username'], "Пополнение от админа", data['amount'], now))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "new_balance": new_balance})

@app.route('/api/casino', methods=['POST'])
def casino():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT balance FROM users WHERE username=?", (data['username'],))
    row = c.fetchone()
    balance = row['balance']
    if data['bet'] > 0 and balance < data['bet']:
        conn.close()
        return jsonify({"success": False, "message": "Недостаточно средств!"})
    new_balance = balance - data['bet'] + data['win']
    now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    c.execute("UPDATE users SET balance=? WHERE username=?", (new_balance, data['username']))
    desc = data.get('desc', 'Игра')
    if data['win'] > 0: c.execute("INSERT INTO transactions (username, description, amount, date) VALUES (?, ?, ?, ?)", (data['username'], f"Выигрыш: {desc}", data['win'], now))
    else: c.execute("INSERT INTO transactions (username, description, amount, date) VALUES (?, ?, ?, ?)", (data['username'], f"Ставка: {desc}", -data['bet'], now))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "new_balance": new_balance})

@app.route('/api/give_phone', methods=['POST'])
def give_phone():
    data = request.json
    username = data['username']
    phone = "+1488 888 888"
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET phone=? WHERE username=?", (phone, username))
    conn.commit()
    conn.close()
    return jsonify({"success": True, "phone": phone})

if __name__ == '__main__':
    app.run(debug=True, port=5000)