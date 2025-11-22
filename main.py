from flask import Flask, url_for, request, render_template, redirect, flash, session, jsonify
import sqlite3
import hashlib
from datetime import datetime
import os

app = Flask(__name__)
app.secret_key = 'your-secret-key-here-change-this-in-production'
app.template_folder = 'templates'


def init_db():
    conn = sqlite3.connect('charity.db')
    cursor = conn.cursor()

    # Таблица пользователей
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            full_name TEXT,
            user_type TEXT NOT NULL,
            phone TEXT,
            address TEXT,
            description TEXT,
            is_verified BOOLEAN DEFAULT TRUE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Таблица объявлений благотворителей
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS donor_offers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            help_type TEXT NOT NULL,
            amount DECIMAL(10,2),
            status TEXT DEFAULT 'active',
            contact_info TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')

    # Таблица программ фондов
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS fund_programs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            target_amount DECIMAL(10,2),
            current_amount DECIMAL(10,2) DEFAULT 0,
            status TEXT DEFAULT 'active',
            contact_info TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')

    # Таблица заявок нуждающихся
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS needy_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            urgency TEXT DEFAULT 'normal',
            status TEXT DEFAULT 'active',
            contact_info TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    ''')

    # Таблица откликов на объявления
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_user_id INTEGER NOT NULL,
            to_user_id INTEGER NOT NULL,
            offer_id INTEGER,
            offer_type TEXT NOT NULL, -- 'donor', 'fund', 'needy'
            message TEXT NOT NULL,
            status TEXT DEFAULT 'new',
            from_user_contact TEXT,
            from_user_name TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (from_user_id) REFERENCES users (id),
            FOREIGN KEY (to_user_id) REFERENCES users (id)
        )
    ''')
    
    # Добавляем новые колонки, если их еще нет
    try:
        cursor.execute('ALTER TABLE responses ADD COLUMN from_user_contact TEXT')
    except:
        pass
    try:
        cursor.execute('ALTER TABLE responses ADD COLUMN from_user_name TEXT')
    except:
        pass

    # Таблица пожертвований в фонды
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS donations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            donor_id INTEGER NOT NULL,
            fund_id INTEGER NOT NULL,
            program_id INTEGER NOT NULL,
            amount DECIMAL(10,2) NOT NULL,
            message TEXT,
            status TEXT DEFAULT 'completed',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (donor_id) REFERENCES users (id),
            FOREIGN KEY (fund_id) REFERENCES users (id),
            FOREIGN KEY (program_id) REFERENCES fund_programs (id)
        )
    ''')

    conn.commit()
    conn.close()


def get_db_connection():
    conn = sqlite3.connect('charity.db')
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


# ==================== БАЗОВЫЕ МАРШРУТЫ ====================

@app.route("/")
def index():
    return render_template("home.html")


@app.route("/register", methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        full_name = request.form['full_name']
        user_type = request.form['user_type']
        phone = request.form.get('phone', '')
        address = request.form.get('address', '')
        description = request.form.get('description', '')

        if not email or not password or not user_type:
            flash('Заполните все обязательные поля', 'error')
            return render_template('register.html')

        conn = get_db_connection()
        existing_user = conn.execute(
            'SELECT id FROM users WHERE email = ?', (email,)
        ).fetchone()

        if existing_user:
            flash('Пользователь с таким email уже зарегистрирован', 'error')
            conn.close()
            return render_template('register.html')

        password_hash = hash_password(password)
        conn.execute(
            'INSERT INTO users (email, password_hash, full_name, user_type, phone, address, description) VALUES (?, ?, ?, ?, ?, ?, ?)',
            (email, password_hash, full_name, user_type, phone, address, description)
        )
        conn.commit()
        conn.close()

        flash('Регистрация успешна! Теперь вы можете войти в систему.', 'success')
        return redirect('/login')

    user_type = request.args.get('type', '')
    return render_template('register.html', default_type=user_type)


@app.route("/login", methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        conn = get_db_connection()
        user = conn.execute(
            'SELECT * FROM users WHERE email = ?', (email,)
        ).fetchone()
        conn.close()

        if user and user['password_hash'] == hash_password(password):
            session['user_id'] = user['id']
            session['user_email'] = user['email']
            session['user_type'] = user['user_type']
            session['full_name'] = user['full_name']

            flash(f'Добро пожаловать, {user["full_name"] or user["email"]}!', 'success')
            return redirect(f'/dashboard/{user["user_type"]}')
        else:
            flash('Неверный email или пароль', 'error')

    return render_template('login.html')


@app.route("/dashboard/<user_type>")
def dashboard(user_type):
    if 'user_id' not in session:
        return redirect('/login')

    if session.get('user_type') != user_type:
        flash('Доступ запрещен', 'error')
        return redirect(f'/dashboard/{session.get("user_type")}')

    conn = get_db_connection()

    if user_type == 'needy':
        # Статистика для нуждающихся
        stats = conn.execute('''
            SELECT 
                COUNT(*) as total_requests,
                COUNT(CASE WHEN status = 'active' THEN 1 END) as active_requests,
                (SELECT COUNT(*) FROM responses WHERE from_user_id = ?) as total_responses
            FROM needy_requests WHERE user_id = ?
        ''', (session['user_id'], session['user_id'])).fetchone()

    elif user_type == 'donor':
        # Статистика для благотворителей
        stats = conn.execute('''
            SELECT 
                COUNT(*) as total_offers,
                COUNT(CASE WHEN status = 'active' THEN 1 END) as active_offers,
                (SELECT COUNT(*) FROM responses WHERE from_user_id = ?) as total_responses,
                (SELECT COALESCE(SUM(amount), 0) FROM donations WHERE donor_id = ?) as total_donated
            FROM donor_offers WHERE user_id = ?
        ''', (session['user_id'], session['user_id'], session['user_id'])).fetchone()

    elif user_type == 'fund':
        # Статистика для фондов
        stats = conn.execute('''
            SELECT 
                COUNT(*) as total_programs,
                COUNT(CASE WHEN status = 'active' THEN 1 END) as active_programs,
                (SELECT COUNT(*) FROM responses WHERE to_user_id = ?) as total_responses,
                (SELECT COALESCE(SUM(current_amount), 0) FROM fund_programs WHERE user_id = ?) as total_collected,
                (SELECT COALESCE(SUM(target_amount), 0) FROM fund_programs WHERE user_id = ?) as total_target
            FROM fund_programs WHERE user_id = ?
        ''', (session['user_id'], session['user_id'], session['user_id'], session['user_id'])).fetchone()

    conn.close()

    return render_template(f'dashboard_{user_type}.html',
                           full_name=session.get('full_name'),
                           email=session.get('user_email'),
                           stats=stats)


@app.route("/dashboard")
def dashboard_redirect():
    if 'user_id' not in session:
        return redirect('/login')
    return redirect(f'/dashboard/{session.get("user_type")}')


@app.route("/logout")
def logout():
    session.clear()
    flash('Вы успешно вышли из системы', 'info')
    return redirect('/')


# ==================== ФУНКЦИОНАЛ ДЛЯ НУЖДАЮЩИХСЯ ====================

@app.route("/needy/create-request", methods=['GET', 'POST'])
def needy_create_request():
    if 'user_id' not in session or session.get('user_type') != 'needy':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        category = request.form['category']
        urgency = request.form['urgency']
        contact_info = request.form['contact_info']

        conn = get_db_connection()
        conn.execute(
            'INSERT INTO needy_requests (user_id, title, description, category, urgency, contact_info) VALUES (?, ?, ?, ?, ?, ?)',
            (session['user_id'], title, description, category, urgency, contact_info)
        )
        conn.commit()
        conn.close()

        flash('Заявка на помощь успешно создана!', 'success')
        return redirect('/needy/my-requests')

    return render_template('needy_create_request.html')


@app.route("/needy/my-requests")
def needy_my_requests():
    if 'user_id' not in session or session.get('user_type') != 'needy':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    requests = conn.execute(
        'SELECT * FROM needy_requests WHERE user_id = ? ORDER BY created_at DESC',
        (session['user_id'],)
    ).fetchall()
    conn.close()

    return render_template('needy_my_requests.html', requests=requests)


@app.route("/needy/close-request/<int:request_id>")
def needy_close_request(request_id):
    if 'user_id' not in session or session.get('user_type') != 'needy':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    conn.execute(
        'UPDATE needy_requests SET status = "completed" WHERE id = ? AND user_id = ?',
        (request_id, session['user_id'])
    )
    conn.commit()
    conn.close()

    flash('Заявка успешно закрыта!', 'success')
    return redirect('/needy/my-requests')


@app.route("/needy/available-help")
def needy_available_help():
    if 'user_id' not in session or session.get('user_type') != 'needy':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()

    # Активные предложения от благотворителей
    donor_offers = conn.execute('''
        SELECT do.*, u.full_name, u.phone, u.email 
        FROM donor_offers do 
        JOIN users u ON do.user_id = u.id 
        WHERE do.status = "active" 
        ORDER BY do.created_at DESC
    ''').fetchall()

    # Активные программы фондов
    fund_programs = conn.execute('''
        SELECT fp.*, u.full_name, u.phone, u.email 
        FROM fund_programs fp 
        JOIN users u ON fp.user_id = u.id 
        WHERE fp.status = "active" 
        ORDER BY fp.created_at DESC
    ''').fetchall()

    conn.close()

    return render_template('needy_available_help.html',
                           donor_offers=donor_offers,
                           fund_programs=fund_programs)


@app.route("/needy/respond-to-offer/<int:offer_id>/<offer_type>", methods=['POST'])
def needy_respond_to_offer(offer_id, offer_type):
    if 'user_id' not in session or session.get('user_type') != 'needy':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    message = request.form.get('message', '')
    responder_contact = request.form.get('responder_contact', '')
    responder_name = request.form.get('responder_name', '')

    if not message:
        return jsonify({'success': False, 'message': 'Сообщение обязательно'})

    conn = get_db_connection()

    # Получаем ID владельца объявления
    if offer_type == 'donor':
        owner = conn.execute('SELECT user_id FROM donor_offers WHERE id = ?', (offer_id,)).fetchone()
    else:  # fund
        owner = conn.execute('SELECT user_id FROM fund_programs WHERE id = ?', (offer_id,)).fetchone()

    if not owner:
        conn.close()
        return jsonify({'success': False, 'message': 'Объявление не найдено'})

    # Создаем отклик с контактной информацией
    conn.execute(
        'INSERT INTO responses (from_user_id, to_user_id, offer_id, offer_type, message, from_user_contact, from_user_name) VALUES (?, ?, ?, ?, ?, ?, ?)',
        (session['user_id'], owner['user_id'], offer_id, offer_type, message, responder_contact, responder_name)
    )
    conn.commit()
    conn.close()

    return jsonify({'success': True, 'message': 'Отклик отправлен!'})


# ==================== ФУНКЦИОНАЛ ДЛЯ БЛАГОТВОРИТЕЛЕЙ ====================

@app.route("/donor/create-offer", methods=['GET', 'POST'])
def donor_create_offer():
    if 'user_id' not in session or session.get('user_type') != 'donor':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        category = request.form['category']
        help_type = request.form['help_type']
        amount = request.form.get('amount')
        contact_info = request.form['contact_info']

        conn = get_db_connection()
        conn.execute(
            'INSERT INTO donor_offers (user_id, title, description, category, help_type, amount, contact_info) VALUES (?, ?, ?, ?, ?, ?, ?)',
            (session['user_id'], title, description, category, help_type, amount, contact_info)
        )
        conn.commit()
        conn.close()

        flash('Предложение помощи успешно создано!', 'success')
        return redirect('/donor/my-offers')

    return render_template('donor_create_offer.html')


@app.route("/donor/my-offers")
def donor_my_offers():
    if 'user_id' not in session or session.get('user_type') != 'donor':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    offers = conn.execute(
        'SELECT * FROM donor_offers WHERE user_id = ? ORDER BY created_at DESC',
        (session['user_id'],)
    ).fetchall()
    conn.close()

    return render_template('donor_my_offers.html', offers=offers)


@app.route("/donor/needy-requests")
def donor_needy_requests():
    if 'user_id' not in session or session.get('user_type') != 'donor':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    requests = conn.execute('''
        SELECT nr.*, u.full_name, u.phone, u.email 
        FROM needy_requests nr 
        JOIN users u ON nr.user_id = u.id 
        WHERE nr.status = "active" 
        ORDER BY nr.created_at DESC
    ''').fetchall()
    conn.close()

    return render_template('donor_needy_requests.html', requests=requests)


@app.route("/donor/respond-to-request/<int:request_id>", methods=['POST'])
def donor_respond_to_request(request_id):
    if 'user_id' not in session or session.get('user_type') != 'donor':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    message = request.form.get('message', '')
    responder_contact = request.form.get('responder_contact', '')
    responder_name = request.form.get('responder_name', '')

    if not message:
        return jsonify({'success': False, 'message': 'Сообщение обязательно'})

    conn = get_db_connection()

    # Получаем ID нуждающегося
    needy = conn.execute('SELECT user_id FROM needy_requests WHERE id = ?', (request_id,)).fetchone()

    if not needy:
        conn.close()
        return jsonify({'success': False, 'message': 'Заявка не найдена'})

    # Создаем отклик с контактной информацией
    conn.execute(
        'INSERT INTO responses (from_user_id, to_user_id, offer_id, offer_type, message, from_user_contact, from_user_name) VALUES (?, ?, ?, "needy", ?, ?, ?)',
        (session['user_id'], needy['user_id'], request_id, message, responder_contact, responder_name)
    )
    conn.commit()
    conn.close()

    return jsonify({'success': True, 'message': 'Отклик отправлен!'})


@app.route("/donor/fund-programs")
def donor_fund_programs():
    if 'user_id' not in session or session.get('user_type') != 'donor':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    programs = conn.execute('''
        SELECT fp.*, u.full_name, u.phone, u.email 
        FROM fund_programs fp 
        JOIN users u ON fp.user_id = u.id 
        WHERE fp.status = "active" 
        ORDER BY fp.created_at DESC
    ''').fetchall()
    conn.close()

    return render_template('donor_fund_programs.html', programs=programs)


@app.route("/donor/donate-to-fund/<int:program_id>", methods=['POST'])
def donor_donate_to_fund(program_id):
    if 'user_id' not in session or session.get('user_type') != 'donor':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    try:
        # Проверяем наличие суммы
        if 'amount' not in request.form or not request.form['amount']:
            return jsonify({'success': False, 'message': 'Укажите сумму пожертвования'})
        
        amount = float(request.form['amount'])
        
        if amount <= 0:
            return jsonify({'success': False, 'message': 'Сумма пожертвования должна быть больше нуля'})
        
        message = request.form.get('message', '')

        conn = get_db_connection()
        
        try:
            # Получаем информацию о программе
            program = conn.execute('SELECT * FROM fund_programs WHERE id = ?', (program_id,)).fetchone()

            if not program:
                return jsonify({'success': False, 'message': 'Программа не найдена'})

            # Создаем пожертвование
            conn.execute(
                'INSERT INTO donations (donor_id, fund_id, program_id, amount, message) VALUES (?, ?, ?, ?, ?)',
                (session['user_id'], program['user_id'], program_id, amount, message)
            )

            # Обновляем текущую сумму в программе
            # Проверяем, что current_amount не NULL
            current_amount = program['current_amount'] if program['current_amount'] is not None else 0
            conn.execute(
                'UPDATE fund_programs SET current_amount = ? WHERE id = ?',
                (current_amount + amount, program_id)
            )

            conn.commit()
            return jsonify({'success': True, 'message': f'Пожертвование {amount}₽ успешно отправлено!'})
        
        finally:
            conn.close()
    
    except ValueError:
        return jsonify({'success': False, 'message': 'Неверный формат суммы пожертвования'})
    except Exception as e:
        return jsonify({'success': False, 'message': f'Произошла ошибка: {str(e)}'})


# ==================== ФУНКЦИОНАЛ ДЛЯ ФОНДОВ ====================

@app.route("/fund/create-program", methods=['GET', 'POST'])
def fund_create_program():
    if 'user_id' not in session or session.get('user_type') != 'fund':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        category = request.form['category']
        target_amount = request.form.get('target_amount')
        contact_info = request.form['contact_info']

        conn = get_db_connection()
        conn.execute(
            'INSERT INTO fund_programs (user_id, title, description, category, target_amount, contact_info) VALUES (?, ?, ?, ?, ?, ?)',
            (session['user_id'], title, description, category, target_amount, contact_info)
        )
        conn.commit()
        conn.close()

        flash('Программа помощи успешно создана!', 'success')
        return redirect('/fund/my-programs')

    return render_template('fund_create_program.html')


@app.route("/fund/my-programs")
def fund_my_programs():
    if 'user_id' not in session or session.get('user_type') != 'fund':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    programs = conn.execute(
        'SELECT * FROM fund_programs WHERE user_id = ? ORDER BY created_at DESC',
        (session['user_id'],)
    ).fetchall()
    conn.close()

    return render_template('fund_my_programs.html', programs=programs)


@app.route("/fund/close-program/<int:program_id>")
def fund_close_program(program_id):
    if 'user_id' not in session or session.get('user_type') != 'fund':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    conn.execute(
        'UPDATE fund_programs SET status = "completed" WHERE id = ? AND user_id = ?',
        (program_id, session['user_id'])
    )
    conn.commit()
    conn.close()

    flash('Программа успешно закрыта!', 'success')
    return redirect('/fund/my-programs')


@app.route("/fund/donations")
def fund_donations():
    if 'user_id' not in session or session.get('user_type') != 'fund':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    donations = conn.execute('''
        SELECT d.*, u.full_name as donor_name, fp.title as program_name
        FROM donations d
        JOIN users u ON d.donor_id = u.id
        JOIN fund_programs fp ON d.program_id = fp.id
        WHERE d.fund_id = ?
        ORDER BY d.created_at DESC
    ''', (session['user_id'],)).fetchall()
    conn.close()

    return render_template('fund_donations.html', donations=donations)


@app.route("/fund/needy-requests")
def fund_needy_requests():
    if 'user_id' not in session or session.get('user_type') != 'fund':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    requests = conn.execute('''
        SELECT nr.*, u.full_name, u.phone, u.email 
        FROM needy_requests nr 
        JOIN users u ON nr.user_id = u.id 
        WHERE nr.status = "active" 
        ORDER BY nr.created_at DESC
    ''').fetchall()
    conn.close()

    return render_template('fund_needy_requests.html', requests=requests)


@app.route("/fund/responses")
def fund_responses():
    if 'user_id' not in session or session.get('user_type') != 'fund':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    responses = conn.execute('''
        SELECT r.*, 
               COALESCE(r.from_user_name, u.full_name) as needy_name,
               COALESCE(r.from_user_contact, u.phone, u.email) as needy_contact,
               fp.title as program_title
        FROM responses r
        JOIN users u ON r.from_user_id = u.id
        LEFT JOIN fund_programs fp ON r.offer_id = fp.id AND r.offer_type = 'fund'
        WHERE r.to_user_id = ? AND r.offer_type = 'fund'
        ORDER BY r.created_at DESC
    ''', (session['user_id'],)).fetchall()
    conn.close()

    return render_template('fund_responses.html', responses=responses)


@app.route("/fund/respond-to-request/<int:request_id>", methods=['POST'])
def fund_respond_to_request(request_id):
    if 'user_id' not in session or session.get('user_type') != 'fund':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    message = request.form.get('message', '')
    responder_contact = request.form.get('responder_contact', '')
    responder_name = request.form.get('responder_name', '')

    if not message:
        return jsonify({'success': False, 'message': 'Сообщение обязательно'})

    conn = get_db_connection()

    # Получаем ID нуждающегося
    needy = conn.execute('SELECT user_id FROM needy_requests WHERE id = ?', (request_id,)).fetchone()

    if not needy:
        conn.close()
        return jsonify({'success': False, 'message': 'Заявка не найдена'})

    # Создаем отклик с контактной информацией
    conn.execute(
        'INSERT INTO responses (from_user_id, to_user_id, offer_id, offer_type, message, from_user_contact, from_user_name) VALUES (?, ?, ?, "needy", ?, ?, ?)',
        (session['user_id'], needy['user_id'], request_id, message, responder_contact, responder_name)
    )
    conn.commit()
    conn.close()

    return jsonify({'success': True, 'message': 'Отклик отправлен!'})


@app.route("/needy/responses")
def needy_responses():
    if 'user_id' not in session or session.get('user_type') != 'needy':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    responses = conn.execute('''
        SELECT r.*,
               COALESCE(r.from_user_name, u.full_name) as responder_name,
               COALESCE(r.from_user_contact, u.phone, u.email) as responder_contact,
               u.user_type as responder_type,
               nr.title as request_title,
               do.help_type,
               do.amount
        FROM responses r
        JOIN users u ON r.from_user_id = u.id
        LEFT JOIN needy_requests nr ON r.offer_id = nr.id AND r.offer_type = 'needy'
        LEFT JOIN donor_offers do ON r.offer_id = do.id AND r.offer_type = 'donor'
        WHERE r.to_user_id = ? AND r.offer_type = 'needy'
        ORDER BY r.created_at DESC
    ''', (session['user_id'],)).fetchall()
    conn.close()

    return render_template('needy_responses.html', responses=responses)


@app.route("/donor/responses")
def donor_responses():
    if 'user_id' not in session or session.get('user_type') != 'donor':
        flash('Доступ запрещен', 'error')
        return redirect('/login')

    conn = get_db_connection()
    responses = conn.execute('''
        SELECT r.*,
               COALESCE(r.from_user_name, u.full_name) as needy_name,
               COALESCE(r.from_user_contact, u.phone, u.email) as needy_contact,
               do.title as offer_title
        FROM responses r
        JOIN users u ON r.from_user_id = u.id
        LEFT JOIN donor_offers do ON r.offer_id = do.id AND r.offer_type = 'donor'
        WHERE r.to_user_id = ? AND r.offer_type = 'donor'
        ORDER BY r.created_at DESC
    ''', (session['user_id'],)).fetchall()
    conn.close()

    return render_template('donor_responses.html', responses=responses)


@app.route("/needy/mark-response-contacted/<int:response_id>", methods=['POST'])
def needy_mark_response_contacted(response_id):
    if 'user_id' not in session or session.get('user_type') != 'needy':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    conn = get_db_connection()
    conn.execute(
        'UPDATE responses SET status = "contacted" WHERE id = ? AND to_user_id = ?',
        (response_id, session['user_id'])
    )
    conn.commit()
    conn.close()

    return jsonify({'success': True})


@app.route("/needy/delete-response/<int:response_id>", methods=['DELETE'])
def needy_delete_response(response_id):
    if 'user_id' not in session or session.get('user_type') != 'needy':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    conn = get_db_connection()
    conn.execute(
        'DELETE FROM responses WHERE id = ? AND to_user_id = ?',
        (response_id, session['user_id'])
    )
    conn.commit()
    conn.close()

    return jsonify({'success': True})


@app.route("/donor/mark-response-contacted/<int:response_id>", methods=['POST'])
def donor_mark_response_contacted(response_id):
    if 'user_id' not in session or session.get('user_type') != 'donor':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    conn = get_db_connection()
    conn.execute(
        'UPDATE responses SET status = "contacted" WHERE id = ? AND to_user_id = ?',
        (response_id, session['user_id'])
    )
    conn.commit()
    conn.close()

    return jsonify({'success': True})


@app.route("/donor/delete-response/<int:response_id>", methods=['DELETE'])
def donor_delete_response(response_id):
    if 'user_id' not in session or session.get('user_type') != 'donor':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    conn = get_db_connection()
    conn.execute(
        'DELETE FROM responses WHERE id = ? AND to_user_id = ?',
        (response_id, session['user_id'])
    )
    conn.commit()
    conn.close()

    return jsonify({'success': True})


@app.route("/fund/mark-response-contacted/<int:response_id>", methods=['POST'])
def fund_mark_response_contacted(response_id):
    if 'user_id' not in session or session.get('user_type') != 'fund':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    conn = get_db_connection()
    conn.execute(
        'UPDATE responses SET status = "contacted" WHERE id = ? AND to_user_id = ?',
        (response_id, session['user_id'])
    )
    conn.commit()
    conn.close()

    return jsonify({'success': True})


@app.route("/fund/delete-response/<int:response_id>", methods=['DELETE'])
def fund_delete_response(response_id):
    if 'user_id' not in session or session.get('user_type') != 'fund':
        return jsonify({'success': False, 'message': 'Доступ запрещен'})

    conn = get_db_connection()
    conn.execute(
        'DELETE FROM responses WHERE id = ? AND to_user_id = ?',
        (response_id, session['user_id'])
    )
    conn.commit()
    conn.close()

    return jsonify({'success': True})


if __name__ == "__main__":
    init_db()
    app.run(port=8080, host="127.0.0.1", debug=True)