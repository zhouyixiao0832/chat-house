# -*- coding: utf-8 -*-
from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from flask_socketio import SocketIO, send, emit
import json
import time
import os
import hashlib
from datetime import datetime, timedelta

app = Flask(__name__)
app.config['SECRET_KEY'] = 'chat_admin_2026'
app.config['UPLOAD_FOLDER'] = 'static/uploads'

socketio = SocketIO(
    app, 
    cors_allowed_origins="*", 
    max_http_buffer_size=10 * 1024 * 1024,
    async_mode='eventlet',
    ping_timeout=60,
    ping_interval=25,
    logger=False,
    engineio_logger=False
)

if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

ADMIN_USER = "admin"
ADMIN_PASSWORD = "admin123"
USER_DB_FILE = "users.json"

if not os.path.exists(USER_DB_FILE):
    initial_users = {
        ADMIN_USER: hashlib.md5(ADMIN_PASSWORD.encode()).hexdigest(),
        "user1": hashlib.md5("123456".encode()).hexdigest(),
        "user2": hashlib.md5("654321".encode()).hexdigest(),
        "初中生": hashlib.md5("123123".encode()).hexdigest()
    }
    with open(USER_DB_FILE, 'w', encoding='utf-8') as f:
        json.dump(initial_users, f)

def load_users():
    with open(USER_DB_FILE, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_user(username, password):
    users = load_users()
    users[username] = hashlib.md5(password.encode()).hexdigest()
    with open(USER_DB_FILE, 'w', encoding='utf-8') as f:
        json.dump(users, f)

def delete_user(username):
    users = load_users()
    if username in users and username != ADMIN_USER:
        del users[username]
        with open(USER_DB_FILE, 'w', encoding='utf-8') as f:
            json.dump(users, f)
        return True
    return False

def verify_user(username, password):
    users = load_users()
    if username == ADMIN_USER:
        return hashlib.md5(password.encode()).hexdigest() == users.get(username)
    return username in users and hashlib.md5(password.encode()).hexdigest() == users.get(username)

online_users = set()
chat_history = []
message_store = {}
user_join_times = {}

def get_beijing_time():
    utc_now = datetime.utcnow()
    beijing_now = utc_now + timedelta(hours=8)
    return beijing_now.strftime('%H:%M:%S')

@app.route('/')
def login_page():
    return render_template('login.html')

@app.route('/register')
def register_page():
    return render_template('register.html')

@app.route('/do_register', methods=['POST'])
def do_register():
    username = request.form.get('username').strip()
    password = request.form.get('password').strip()
    confirm_pwd = request.form.get('confirm_pwd').strip()

    if not username or not password:
        return render_template('register.html', error="账号和密码不能为空！")
    if password != confirm_pwd:
        return render_template('register.html', error="两次密码不一致！")
    if username == ADMIN_USER:
        return render_template('register.html', error="该账号名已被占用！")

    users = load_users()
    if username in users:
        return render_template('register.html', error="账号已存在！")

    save_user(username, password)
    return render_template('login.html', success="注册成功！请登录")

@app.route('/login', methods=['POST'])
def login():
    username = request.form.get('username').strip()
    password = request.form.get('password').strip()

    if verify_user(username, password):
        session['username'] = username
        if username == ADMIN_USER:
            return redirect(url_for('admin_panel'))
        return redirect(url_for('chat_page'))
    else:
        return render_template('login.html', error="账号或密码错误！")

@app.route('/chat')
def chat_page():
    if 'username' not in session or session['username'] == ADMIN_USER:
        return redirect(url_for('login_page'))
    return render_template('chat.html',
                           username=session['username'],
                           chat_history=json.dumps(chat_history))

@app.route('/admin')
def admin_panel():
    if 'username' not in session or session['username'] != ADMIN_USER:
        return redirect(url_for('login_page'))
    users = load_users()
    users.pop(ADMIN_USER, None)
    return render_template('admin.html',
                           online_users=list(online_users),
                           all_users=users.keys())

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'success': False, 'msg': '无文件'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'msg': '文件为空'}), 400
    
    filename = f"{int(time.time())}_{file.filename}"
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)
    
    file_url = f"/static/uploads/{filename}"
    return jsonify({'success': True, 'url': file_url})

@app.route('/admin/kick', methods=['POST'])
def admin_kick():
    if 'username' not in session or session['username'] != ADMIN_USER:
        return jsonify({'success': False, 'msg': '无管理员权限'})
    
    user = request.form.get('user')
    
    if user in online_users:
        socketio.emit('kicked', {'msg': '你已被管理员踢出'}, to=user)
        online_users.discard(user)
        socketio.emit('user_list', list(online_users), broadcast=True)
        kick_msg = {
            'msg': f'管理员踢出了用户 {user}',
            'user': '系统',
            'type': 'text',
            'time': get_beijing_time(),
            'msg_id': f'sys_kick_{int(time.time())}'
        }
        chat_history.append(kick_msg)
        socketio.send(kick_msg, broadcast=True)
        return jsonify({'success': True, 'msg': f'已成功踢出 {user}'})
    return jsonify({'success': False, 'msg': '该用户不在线'})

@app.route('/admin/delete', methods=['POST'])
def admin_delete():
    if 'username' not in session or session['username'] != ADMIN_USER:
        return jsonify({'success': False, 'msg': '无管理员权限'})
    
    user = request.form.get('user')
    if delete_user(user):
        if user in online_users:
            socketio.emit('kicked', {'msg': '你的账号已被管理员删除'}, to=user)
            online_users.discard(user)
            socketio.emit('user_list', list(online_users), broadcast=True)
        return jsonify({'success': True, 'msg': f'已成功删除用户 {user}'})
    return jsonify({'success': False, 'msg': '删除失败，用户不存在或为管理员账号'})

@socketio.on('connect')
def handle_connect():
    if 'username' in session and session['username'] != ADMIN_USER:
        username = session['username']
        
        if username not in online_users:
            online_users.add(username)
            socketio.emit('user_list', list(online_users), broadcast=True)
            welcome_msg = {
                'msg': f'{username} 加入聊天',
                'user': '系统',
                'type': 'text',
                'time': get_beijing_time(),
                'msg_id': f'sys_{int(time.time())}'
            }
            chat_history.append(welcome_msg)
            socketio.send(welcome_msg, broadcast=True)

@socketio.on('disconnect')
def handle_disconnect():
    if 'username' in session and session['username'] != ADMIN_USER:
        username = session['username']
        
        if username in online_users:
            online_users.discard(username)
            socketio.emit('user_list', list(online_users), broadcast=True)
            leave_msg = {
                'msg': f'{username} 离开聊天',
                'user': '系统',
                'type': 'text',
                'time': get_beijing_time(),
                'msg_id': f'sys_{int(time.time())}'
            }
            chat_history.append(leave_msg)
            socketio.send(leave_msg, broadcast=True)

@socketio.on('message')
def handle_message(data):
    sender = session.get('username', '匿名')
    if sender == ADMIN_USER:
        return

    msg_type = data.get('type', 'text')
    msg = data.get('msg', '')
    at_users = data.get('at_users', [])
    msg_id = data.get('msg_id', f'{sender}_{int(time.time())}')
    send_time = get_beijing_time()

    send_data = {
        'msg': msg,
        'user': sender,
        'type': msg_type,
        'at_users': at_users,
        'time': send_time,
        'msg_id': msg_id
    }

    message_store[msg_id] = {
        'data': send_data,
        'send_time': time.time(),
        'sender': sender
    }
    chat_history.append(send_data)
    socketio.send(send_data, broadcast=True)

@socketio.on('recall_message')
def handle_recall(data):
    sender = session.get('username', '匿名')
    if sender == ADMIN_USER:
        return

    msg_id = data.get('msg_id')
    if msg_id not in message_store:
        return

    msg_info = message_store[msg_id]
    if msg_info['sender'] != sender:
        return

    if time.time() - msg_info['send_time'] > 120:
        return

    recall_msg = {
        'msg': f'{sender} 撤回了一条消息',
        'user': '系统',
        'type': 'text',
        'time': get_beijing_time(),
        'msg_id': f'recall_{msg_id}',
        'recall_id': msg_id
    }
    chat_history.append(recall_msg)
    socketio.send(recall_msg, broadcast=True)
    del message_store[msg_id]

if __name__ == '__main__':
    print("聊天屋服务器启动（本地开发模式）")
    # socketio.run(app, host='0.0.0.0', port=5000, debug=True)
    pass