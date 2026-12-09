from flask import Flask, render_template, request, jsonify, session
import sqlite3
import datetime
import time
import os
from collections import defaultdict

app = Flask(__name__)
app.secret_key = 'super_secret_key_for_snikerclub'

ADMIN_LOGIN = "sterti"
ADMIN_PASSWORD = "123678-=/" 

request_counts = defaultdict(list)
def is_rate_limited(ip):
    now = time.time()
    request_counts[ip] = [t for t in request_counts[ip] if now - t < 1]
    if len(request_counts[ip]) > 30: return True
    request_counts[ip].append(now)
    return False

@app.before_request
def limit_remote_addr():
    if is_rate_limited(request.remote_addr): return jsonify({"error": "Слишком много запросов."}), 429

def get_db():
    conn = sqlite3.connect('sniker.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY, username TEXT UNIQUE, password TEXT, balance INTEGER DEFAULT 0, 
        nickname TEXT DEFAULT 'Игрок', avatar TEXT DEFAULT 'https://i.imgur.com/vHq4B7w.jpeg', bio TEXT DEFAULT 'Пусто', 
        role TEXT DEFAULT 'user', bg_image TEXT DEFAULT '', nick_color TEXT DEFAULT '#ffffff',
        phone TEXT DEFAULT '', privilege TEXT DEFAULT 'Нет', channels TEXT DEFAULT '', 
        is_banned INTEGER DEFAULT 0, time_left INTEGER DEFAULT 0, is_paused INTEGER DEFAULT 0,
        is_verified INTEGER DEFAULT 0, glow_color TEXT DEFAULT '#ff00ff',
        stake_balance INTEGER DEFAULT 0, ban_count INTEGER DEFAULT 0,
        phone_for_sale INTEGER DEFAULT 0, phone_price INTEGER DEFAULT 0,
        msg_price INTEGER DEFAULT 0
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT, description TEXT, amount INTEGER, date TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT, receiver TEXT, text TEXT, date TEXT, msg_type TEXT DEFAULT 'text', file_url TEXT DEFAULT '')''')
    
    c.execute("INSERT OR IGNORE INTO users (username, password, balance, nickname, role, nick_color, phone, is_verified, glow_color) VALUES ('admin', 'admin123', 999999, 'Создатель', 'admin', 'rainbow', '+000 000 000', 1, 'rainbow')")
    conn.commit()
    conn.close()

init_db()

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/register', methods=['POST'])
def register():
    data = request.json
    user = data['username']
    pwd = data['password']
    
    if user.lower() in ['admin', 'sterti']: return jsonify({"success": False, "message": "Это имя занято!"})
    
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE username=?", (user,))
    if c.fetchone():
        conn.close()
        return jsonify({"success": False, "message": "Этот ник уже занят!"})
        
    c.execute("INSERT INTO users (username, password, nickname) VALUES (?, ?, ?)", (user, pwd, user))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/login', methods=['POST'])
def login():
    data = request.json
    user = data['username']
    pwd = data['password']
    
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users WHERE username=? AND password=?", (user, pwd))
    row = c.fetchone()
    conn.close()
    
    if row: return jsonify({"success": True, "user": dict(row)})
    return jsonify({"success": False, "message": "Неверный ник или пароль!"})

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
    conn.close()
    return jsonify(dict(row))

@app.route('/api/messenger_users')
def messenger_users():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT username, nickname, avatar, is_verified, role, msg_price, phone, phone_for_sale FROM users")
    users = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(users)

@app.route('/api/admin_action', methods=['POST'])
def admin_action():
    data = request.json
    target = data['target']
    action = data['action']
    amount = data.get('amount', 0)
    conn = get_db()
    c = conn.cursor()
    
    if action == 'ban': 
        c.execute("UPDATE users SET is_banned=1, balance=0, ban_count = ban_count + 1 WHERE username=?", (target,))
    elif action == 'unban': 
        c.execute("UPDATE users SET is_banned=0 WHERE username=?", (target,))
    elif action == 'pause': c.execute("UPDATE users SET is_paused=1 WHERE username=?", (target,))
    elif action == 'resume': c.execute("UPDATE users SET is_paused=0 WHERE username=?", (target,))
    elif action == 'add_time': c.execute("UPDATE users SET time_left = time_left + ? WHERE username=?", (amount, target))
    elif action == 'set_phone': c.execute("UPDATE users SET phone=? WHERE username=?", (data['phone'], target))
    elif action == 'set_verify': c.execute("UPDATE users SET is_verified=? WHERE username=?", (amount, target))
    elif action == 'reset_balance': c.execute("UPDATE users SET balance=0 WHERE username=?", (target,))
    elif action == 'set_glow': c.execute("UPDATE users SET glow_color=? WHERE username=?", (data['glow'], target))
    elif action == 'set_stake': c.execute("UPDATE users SET stake_balance=? WHERE username=?", (amount, target))
    elif action == 'give_role': c.execute("UPDATE users SET role=? WHERE username=?", (data['role'], target))
    elif action == 'set_msg_price': c.execute("UPDATE users SET msg_price=? WHERE username=?", (amount, target))
    
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/update_profile', methods=['POST'])
def update_profile():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET nickname=?, avatar=?, bio=?, bg_image=?, nick_color=? WHERE username=?", 
              (data['nickname'], data['avatar'], data['bio'], data['bg_image'], data['nick_color'], data['username']))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/buy_time', methods=['POST'])
def buy_time():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT balance FROM users WHERE username=?", (data['username'],))
    row = c.fetchone()
    if row['balance'] >= data['price']:
        new_balance = row['balance'] - data['price']
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        c.execute("UPDATE users SET balance=?, time_left = time_left + ? WHERE username=?", (new_balance, data['minutes']*60, data['username']))
        c.execute("INSERT INTO transactions (username, description, amount, date) VALUES (?, ?, ?, ?)", (data['username'], data['desc'], -data['price'], now))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "new_balance": new_balance})
    conn.close()
    return jsonify({"success": False, "message": "Недостаточно средств"})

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

@app.route('/api/stake_money', methods=['POST'])
def stake_money():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT balance FROM users WHERE username=?", (data['username'],))
    row = c.fetchone()
    if row['balance'] >= data['amount']:
        new_balance = row['balance'] - data['amount']
        c.execute("UPDATE users SET balance=?, stake_balance = stake_balance + ? WHERE username=?", (new_balance, data['amount'], data['username']))
        conn.commit()
        conn.close()
        return jsonify({"success": True, "new_balance": new_balance})
    conn.close()
    return jsonify({"success": False, "message": "Недостаточно средств"})

@app.route('/api/tick_timer', methods=['POST'])
def tick_timer():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT is_paused, time_left FROM users WHERE username=?", (data['username'],))
    row = c.fetchone()
    if row and not row['is_paused'] and row['time_left'] > 0:
        c.execute("UPDATE users SET time_left = time_left - 1 WHERE username=?", (data['username'],))
        conn.commit()
        conn.close()
        return jsonify({"time_left": row['time_left'] - 1})
    conn.close()
    return jsonify({"time_left": row['time_left'] if row else 0})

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

@app.route('/api/all_users', methods=['POST'])
def all_users():
    data = request.json
    if data.get('login') != ADMIN_LOGIN or data.get('password') != ADMIN_PASSWORD: return jsonify({"error": "Доступ запрещен"}), 403
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT * FROM users")
    users = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(users)

@app.route('/api/get_messages', methods=['POST'])
def get_messages():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("""SELECT id, sender, text, date, msg_type, file_url FROM messages 
                 WHERE (sender=? AND receiver=?) OR (sender=? AND receiver=?) ORDER BY id ASC""", 
              (data['user'], data['contact'], data['contact'], data['user']))
    msgs = [{"id": r['id'], "sender": r['sender'], "text": r['text'], "date": r['date'], "type": r['msg_type'], "file": r['file_url']} for r in c.fetchall()]
    conn.close()
    return jsonify(msgs)

@app.route('/api/send_message', methods=['POST'])
def send_message():
    data = request.json
    now = datetime.datetime.now().strftime("%H:%M")
    msg_type = data.get('type', 'text')
    file_url = data.get('file', '')
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO messages (sender, receiver, text, date, msg_type, file_url) VALUES (?, ?, ?, ?, ?, ?)", 
              (data['sender'], data['receiver'], data['text'], now, msg_type, file_url))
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

# --- МАРКЕТ ---
@app.route('/api/sell_phone', methods=['POST'])
def sell_phone():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET phone_for_sale=1, phone_price=? WHERE username=?", (data['price'], data['username']))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/unsell_phone', methods=['POST'])
def unsell_phone():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE users SET phone_for_sale=0 WHERE username=?", (data['username'],))
    conn.commit()
    conn.close()
    return jsonify({"success": True})

@app.route('/api/buy_phone', methods=['POST'])
def buy_phone():
    data = request.json
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT phone, phone_price FROM users WHERE username=?", (data['seller'],))
    seller = c.fetchone()
    
    c.execute("SELECT balance FROM users WHERE username=?", (data['buyer'],))
    buyer = c.fetchone()
    
    if buyer['balance'] >= seller['phone_price']:
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        # Списание у покупателя
        c.execute("UPDATE users SET balance = balance - ?, phone = ? WHERE username=?", (seller['phone_price'], seller['phone'], data['buyer']))
        # Начисление продавцу
        c.execute("UPDATE users SET balance = balance + ?, phone='', phone_for_sale=0, phone_price=0 WHERE username=?", (seller['phone_price'], data['seller']))
        
        c.execute("INSERT INTO transactions (username, description, amount, date) VALUES (?, ?, ?, ?)", (data['buyer'], f"Покупка номера у {data['seller']}", -seller['phone_price'], now))
        c.execute("INSERT INTO transactions (username, description, amount, date) VALUES (?, ?, ?, ?)", (data['seller'], f"Продажа номера {data['buyer']}", seller['phone_price'], now))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
    conn.close()
    return jsonify({"success": False, "message": "Недостаточно средств"})

if __name__ == '__main__':
    app.run(debug=True, port=5000)