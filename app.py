from flask import Flask, render_template, request, redirect, send_file, flash, url_for, session, jsonify
import sqlite3, io
from datetime import date, datetime
from functools import wraps

from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash

from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch

app = Flask(__name__)
app.secret_key = "manageforce_ultra_secret_2025"

# ─── LOGIN MANAGER ─────────────────────────────────────────────
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

class User(UserMixin):
    def __init__(self, id, username, full_name, role, avatar_initials):
        self.id = id
        self.username = username
        self.full_name = full_name
        self.role = role          # 'admin' | 'manager' | 'viewer'
        self.avatar_initials = avatar_initials

@login_manager.user_loader
def load_user(user_id):
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("SELECT id, username, full_name, role FROM app_users WHERE id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    if row:
        initials = ''.join([p[0].upper() for p in row[2].split()[:2]])
        return User(row[0], row[1], row[2], row[3], initials)
    return None

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role not in ('admin', 'manager'):
            flash("You don't have permission to do that.", "error")
            return redirect('/')
        return f(*args, **kwargs)
    return decorated

# ─── DATABASE INIT ──────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect('database.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()

    # App users table (multi-user auth)
    c.execute('''CREATE TABLE IF NOT EXISTS app_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        full_name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT DEFAULT 'viewer',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')

    # Seed default admin if no users exist
    c.execute("SELECT COUNT(*) FROM app_users")
    if c.fetchone()[0] == 0:
        c.execute("INSERT INTO app_users (username, full_name, password_hash, role) VALUES (?,?,?,?)",
                  ('admin', 'Administrator', generate_password_hash('admin123'), 'admin'))

    c.execute('''CREATE TABLE IF NOT EXISTS clients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        payment REAL NOT NULL,
        contact_person TEXT DEFAULT '',
        phone TEXT DEFAULT '',
        email TEXT DEFAULT '',
        address TEXT DEFAULT '',
        industry TEXT DEFAULT '',
        contract_start TEXT DEFAULT '',
        contract_end TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        status TEXT DEFAULT 'active',
        created_at TEXT DEFAULT CURRENT_DATE
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS workers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        role TEXT NOT NULL,
        salary REAL NOT NULL,
        client_id INTEGER,
        phone TEXT DEFAULT '',
        email TEXT DEFAULT '',
        address TEXT DEFAULT '',
        doj TEXT DEFAULT '',
        aadhaar TEXT DEFAULT '',
        driving_licence TEXT DEFAULT '',
        account_number TEXT DEFAULT '',
        ifsc_code TEXT DEFAULT '',
        bank_name TEXT DEFAULT '',
        emergency_contact TEXT DEFAULT '',
        status TEXT DEFAULT 'active',
        created_at TEXT DEFAULT CURRENT_DATE,
        FOREIGN KEY(client_id) REFERENCES clients(id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS attendance (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        worker_id INTEGER NOT NULL,
        status TEXT NOT NULL,
        date TEXT DEFAULT CURRENT_DATE,
        note TEXT DEFAULT '',
        FOREIGN KEY(worker_id) REFERENCES workers(id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS salary_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        worker_id INTEGER NOT NULL,
        month TEXT NOT NULL,
        year INTEGER NOT NULL,
        base_salary REAL NOT NULL,
        bonus REAL DEFAULT 0,
        deduction REAL DEFAULT 0,
        net_salary REAL NOT NULL,
        paid INTEGER DEFAULT 0,
        paid_date TEXT DEFAULT '',
        payment_method TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(worker_id) REFERENCES workers(id)
    )''')

    c.execute('''CREATE TABLE IF NOT EXISTS client_payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL,
        amount REAL NOT NULL,
        month TEXT NOT NULL,
        year INTEGER NOT NULL,
        received INTEGER DEFAULT 0,
        received_date TEXT DEFAULT '',
        notes TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(client_id) REFERENCES clients(id)
    )''')

    # Schema migrations
    migrations = [
        ("workers", "status TEXT DEFAULT 'active'"),
        ("clients", "industry TEXT DEFAULT ''"),
        ("clients", "contract_start TEXT DEFAULT ''"),
        ("clients", "contract_end TEXT DEFAULT ''"),
        ("clients", "notes TEXT DEFAULT ''"),
        ("clients", "status TEXT DEFAULT 'active'"),
        ("attendance", "note TEXT DEFAULT ''"),
        ("salary_records", "payment_method TEXT DEFAULT ''"),
    ]
    for table, col_def in migrations:
        col_name = col_def.split()[0]
        try:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col_def}")
        except:
            pass

    conn.commit()
    conn.close()

# ─── AUTH ROUTES ────────────────────────────────────────────────
@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect('/')
    error = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        conn = sqlite3.connect('database.db')
        c = conn.cursor()
        c.execute("SELECT id, username, full_name, role, password_hash FROM app_users WHERE username=?", (username,))
        row = c.fetchone()
        conn.close()
        if row and check_password_hash(row[4], password):
            initials = ''.join([p[0].upper() for p in row[2].split()[:2]])
            user = User(row[0], row[1], row[2], row[3], initials)
            login_user(user, remember=request.form.get('remember') == 'on')
            return redirect(request.args.get('next') or '/')
        error = "Invalid username or password."
    return render_template('login.html', error=error)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect('/')
    error = None
    success = None
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        full_name = request.form.get('full_name', '').strip()
        password = request.form.get('password', '')
        confirm = request.form.get('confirm_password', '')
        role = request.form.get('role', 'viewer')

        if not username or not full_name or not password:
            error = "All fields are required."
        elif len(username) < 3:
            error = "Username must be at least 3 characters."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif password != confirm:
            error = "Passwords do not match."
        else:
            try:
                conn = sqlite3.connect('database.db')
                c = conn.cursor()
                c.execute("INSERT INTO app_users (username, full_name, password_hash, role) VALUES (?,?,?,?)",
                          (username, full_name, generate_password_hash(password), role))
                conn.commit()
                conn.close()
                success = f"Account created for '{full_name}'! You can now sign in."
            except sqlite3.IntegrityError:
                error = f"Username '{username}' is already taken."

    return render_template('register.html', error=error, success=success)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash("You've been signed out.", "info")
    return redirect('/login')

# ─── DASHBOARD ──────────────────────────────────────────────────
@app.route('/')
@login_required
def index():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()

    c.execute("SELECT COUNT(*) FROM workers WHERE status='active'")
    total_workers = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM clients WHERE status='active'")
    total_clients = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM workers WHERE client_id IS NOT NULL AND status='active'")
    assigned_workers = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM workers WHERE client_id IS NULL AND status='active'")
    unassigned_workers = c.fetchone()[0]

    c.execute("""SELECT workers.salary, clients.payment FROM workers 
                 LEFT JOIN clients ON workers.client_id = clients.id
                 WHERE workers.status='active'""")
    data = c.fetchall()
    total_salary = sum(s for s, p in data)
    total_revenue = sum((p or 0) for s, p in data)
    total_profit = total_revenue - total_salary

    today_str = date.today().isoformat()
    c.execute("SELECT COUNT(*) FROM attendance WHERE status='Present' AND date=?", (today_str,))
    today_present = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM attendance WHERE status='Absent' AND date=?", (today_str,))
    today_absent = c.fetchone()[0]

    c.execute("""SELECT workers.name, workers.role, clients.name, workers.salary, workers.id
                 FROM workers LEFT JOIN clients ON workers.client_id = clients.id
                 WHERE workers.status='active' ORDER BY workers.id DESC LIMIT 5""")
    recent_workers = c.fetchall()

    # Monthly trend — last 6 months salary paid
    c.execute("""SELECT month, year, SUM(net_salary) FROM salary_records 
                 WHERE paid=1 GROUP BY year, month ORDER BY year DESC, id DESC LIMIT 6""")
    monthly_pay = c.fetchall()

    # Pending salary payments this month
    cur_month = date.today().strftime('%B')
    cur_year = date.today().year
    c.execute("""SELECT COUNT(*) FROM workers WHERE status='active' AND id NOT IN 
                 (SELECT worker_id FROM salary_records WHERE month=? AND year=? AND paid=1)""",
              (cur_month, cur_year))
    pending_salaries = c.fetchone()[0]

    conn.close()
    return render_template('index.html',
        total_workers=total_workers, total_clients=total_clients,
        total_profit=total_profit, total_salary=total_salary,
        total_revenue=total_revenue, today_present=today_present,
        today_absent=today_absent, assigned_workers=assigned_workers,
        unassigned_workers=unassigned_workers, recent_workers=recent_workers,
        pending_salaries=pending_salaries, monthly_pay=monthly_pay,
        cur_month=cur_month, cur_year=cur_year)

# ─── WORKERS ────────────────────────────────────────────────────
@app.route('/workers')
@login_required
def workers():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    search = request.args.get('search', '')
    status_filter = request.args.get('status', 'active')
    if search:
        c.execute("""SELECT workers.*, clients.name FROM workers
                     LEFT JOIN clients ON workers.client_id = clients.id
                     WHERE (workers.name LIKE ? OR workers.role LIKE ?) AND workers.status=?
                     ORDER BY workers.id DESC""", (f'%{search}%', f'%{search}%', status_filter))
    else:
        c.execute("""SELECT workers.*, clients.name FROM workers
                     LEFT JOIN clients ON workers.client_id = clients.id
                     WHERE workers.status=? ORDER BY workers.id DESC""", (status_filter,))
    data = c.fetchall()
    conn.close()
    return render_template('workers.html', workers=data, search=search, status_filter=status_filter)

@app.route('/hire', methods=['GET', 'POST'])
@login_required
@admin_required
def hire():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("SELECT * FROM clients WHERE status='active' ORDER BY name")
    clients = c.fetchall()
    if request.method == 'POST':
        c.execute("""INSERT INTO workers 
                     (name, role, salary, client_id, phone, email, address, doj,
                      aadhaar, driving_licence, account_number, ifsc_code, bank_name, emergency_contact)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                  (request.form['name'], request.form['role'], request.form['salary'],
                   request.form.get('client_id') or None, request.form.get('phone',''),
                   request.form.get('email',''), request.form.get('address',''),
                   request.form.get('doj',''), request.form.get('aadhaar',''),
                   request.form.get('driving_licence',''), request.form.get('account_number',''),
                   request.form.get('ifsc_code',''), request.form.get('bank_name',''),
                   request.form.get('emergency_contact','')))
        conn.commit()
        flash(f"✓ Employee '{request.form['name']}' hired successfully!", "success")
        conn.close()
        return redirect('/workers')
    conn.close()
    return render_template('hire.html', clients=clients, today=date.today().isoformat())

@app.route('/workers/<int:wid>')
@login_required
def worker_detail(wid):
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("""SELECT workers.*, clients.name FROM workers
                 LEFT JOIN clients ON workers.client_id = clients.id
                 WHERE workers.id=?""", (wid,))
    worker = c.fetchone()
    if not worker:
        conn.close()
        flash("Worker not found.", "info")
        return redirect('/workers')
    c.execute("""SELECT * FROM salary_records WHERE worker_id=? 
                 ORDER BY year DESC, id DESC""", (wid,))
    salary_history = c.fetchall()
    c.execute("""SELECT date, status, note FROM attendance WHERE worker_id=? 
                 ORDER BY date DESC LIMIT 14""", (wid,))
    attendance_recent = c.fetchall()
    # Attendance stats
    c.execute("SELECT COUNT(*) FROM attendance WHERE worker_id=? AND status='Present'", (wid,))
    total_present = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM attendance WHERE worker_id=?", (wid,))
    total_att = c.fetchone()[0]
    att_pct = round(total_present / total_att * 100) if total_att else 0
    conn.close()
    return render_template('worker_detail.html', worker=worker,
                           salary_history=salary_history, attendance_recent=attendance_recent,
                           att_pct=att_pct, total_present=total_present, total_att=total_att)

@app.route('/workers/<int:wid>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_worker(wid):
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("SELECT * FROM clients WHERE status='active' ORDER BY name")
    clients = c.fetchall()
    c.execute("SELECT * FROM workers WHERE id=?", (wid,))
    worker = c.fetchone()
    if not worker:
        conn.close()
        return redirect('/workers')
    if request.method == 'POST':
        c.execute("""UPDATE workers SET name=?, role=?, salary=?, client_id=?, phone=?, email=?,
                     address=?, doj=?, aadhaar=?, driving_licence=?, account_number=?, 
                     ifsc_code=?, bank_name=?, emergency_contact=? WHERE id=?""",
                  (request.form['name'], request.form['role'], request.form['salary'],
                   request.form.get('client_id') or None, request.form.get('phone',''),
                   request.form.get('email',''), request.form.get('address',''),
                   request.form.get('doj',''), request.form.get('aadhaar',''),
                   request.form.get('driving_licence',''), request.form.get('account_number',''),
                   request.form.get('ifsc_code',''), request.form.get('bank_name',''),
                   request.form.get('emergency_contact',''), wid))
        conn.commit()
        flash("✓ Employee updated.", "success")
        conn.close()
        return redirect(f'/workers/{wid}')
    conn.close()
    return render_template('hire.html', clients=clients, worker=worker,
                           today=date.today().isoformat(), edit_mode=True)

@app.route('/workers/delete/<int:wid>')
@login_required
@admin_required
def delete_worker(wid):
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    # Soft delete
    c.execute("UPDATE workers SET status='inactive', client_id=NULL WHERE id=?", (wid,))
    conn.commit()
    conn.close()
    flash("Employee removed.", "info")
    return redirect('/workers')

# ─── CLIENTS ────────────────────────────────────────────────────
@app.route('/add-client', methods=['GET', 'POST'])
@login_required
@admin_required
def add_client():
    if request.method == 'POST':
        conn = sqlite3.connect('database.db')
        c = conn.cursor()
        c.execute("""INSERT INTO clients (name, payment, contact_person, phone, email, address,
                                          industry, contract_start, contract_end, notes)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                  (request.form['name'], request.form['payment'],
                   request.form.get('contact_person',''), request.form.get('phone',''),
                   request.form.get('email',''), request.form.get('address',''),
                   request.form.get('industry',''), request.form.get('contract_start',''),
                   request.form.get('contract_end',''), request.form.get('notes','')))
        conn.commit()
        conn.close()
        flash(f"✓ Client '{request.form['name']}' added!", "success")
        return redirect('/clients')
    return render_template('add_client.html')

@app.route('/clients')
@login_required
def clients():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("""SELECT clients.*, COUNT(workers.id) as worker_count
                 FROM clients LEFT JOIN workers ON workers.client_id = clients.id AND workers.status='active'
                 WHERE clients.status='active'
                 GROUP BY clients.id ORDER BY clients.id DESC""")
    data = c.fetchall()
    conn.close()
    return render_template('clients.html', clients=data)

@app.route('/clients/delete/<int:cid>')
@login_required
@admin_required
def delete_client(cid):
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("UPDATE workers SET client_id=NULL WHERE client_id=?", (cid,))
    c.execute("UPDATE clients SET status='inactive' WHERE id=?", (cid,))
    conn.commit()
    conn.close()
    flash("Client removed.", "info")
    return redirect('/clients')

# ─── ASSIGN ─────────────────────────────────────────────────────
@app.route('/assign', methods=['GET', 'POST'])
@login_required
def assign():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    if request.method == 'POST':
        worker_id = request.form['worker_id']
        client_id = request.form['client_id'] or None
        c.execute("UPDATE workers SET client_id=? WHERE id=?", (client_id, worker_id))
        conn.commit()
        flash("✓ Assignment saved!", "success")
        conn.close()
        return redirect('/assign')
    c.execute("""SELECT workers.*, clients.name FROM workers
                 LEFT JOIN clients ON workers.client_id = clients.id
                 WHERE workers.status='active' ORDER BY workers.name""")
    workers_data = c.fetchall()
    c.execute("SELECT * FROM clients WHERE status='active' ORDER BY name")
    clients_data = c.fetchall()
    assigned = sum(1 for w in workers_data if w[4] is not None)
    unassigned = len(workers_data) - assigned
    conn.close()
    return render_template('assign.html', workers=workers_data, clients=clients_data,
                           assigned=assigned, unassigned=unassigned)

# ─── ATTENDANCE ─────────────────────────────────────────────────
@app.route('/attendance', methods=['GET', 'POST'])
@login_required
def attendance():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    if request.method == 'POST':
        worker_id = request.form['worker_id']
        att_date = request.form.get('date', date.today().isoformat())
        note = request.form.get('note', '')
        c.execute("SELECT id FROM attendance WHERE worker_id=? AND date=?", (worker_id, att_date))
        existing = c.fetchone()
        if existing:
            c.execute("UPDATE attendance SET status=?, note=? WHERE worker_id=? AND date=?",
                      (request.form['status'], note, worker_id, att_date))
        else:
            c.execute("INSERT INTO attendance (worker_id, status, date, note) VALUES (?, ?, ?, ?)",
                      (worker_id, request.form['status'], att_date, note))
        conn.commit()
        flash("✓ Attendance recorded!", "success")
        conn.close()
        return redirect(f'/attendance?date={att_date}')

    c.execute("SELECT * FROM workers WHERE status='active' ORDER BY name")
    workers_list = c.fetchall()
    filter_date = request.args.get('date', date.today().isoformat())
    c.execute("""SELECT attendance.id, workers.name, attendance.status, attendance.date, attendance.note
                 FROM attendance JOIN workers ON attendance.worker_id = workers.id
                 WHERE attendance.date=? ORDER BY workers.name""", (filter_date,))
    records = c.fetchall()
    c.execute("SELECT COUNT(*) FROM attendance WHERE status='Present' AND date=?", (filter_date,))
    present_count = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM attendance WHERE status='Absent' AND date=?", (filter_date,))
    absent_count = c.fetchone()[0]

    # Workers not marked today
    c.execute("""SELECT id, name FROM workers WHERE status='active' AND id NOT IN
                 (SELECT worker_id FROM attendance WHERE date=?)""", (filter_date,))
    unmarked = c.fetchall()

    conn.close()
    return render_template('attendance.html', workers=workers_list, records=records,
                           filter_date=filter_date, present_count=present_count,
                           absent_count=absent_count, today=date.today().isoformat(),
                           unmarked=unmarked)

@app.route('/attendance/bulk', methods=['POST'])
@login_required
def bulk_attendance():
    att_date = request.form.get('date', date.today().isoformat())
    default_status = request.form.get('default_status', 'Present')
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("SELECT id FROM workers WHERE status='active'")
    workers = c.fetchall()
    for (wid,) in workers:
        status = request.form.get(f'status_{wid}', default_status)
        c.execute("SELECT id FROM attendance WHERE worker_id=? AND date=?", (wid, att_date))
        if not c.fetchone():
            c.execute("INSERT INTO attendance (worker_id, status, date) VALUES (?,?,?)",
                      (wid, status, att_date))
    conn.commit()
    conn.close()
    flash(f"✓ Bulk attendance marked for {att_date}!", "success")
    return redirect(f'/attendance?date={att_date}')

@app.route('/attendance/delete/<int:aid>')
@login_required
def delete_attendance(aid):
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("SELECT date FROM attendance WHERE id=?", (aid,))
    row = c.fetchone()
    att_date = row[0] if row else date.today().isoformat()
    c.execute("DELETE FROM attendance WHERE id=?", (aid,))
    conn.commit()
    conn.close()
    return redirect(f'/attendance?date={att_date}')

# ─── SALARY ─────────────────────────────────────────────────────
@app.route('/salary')
@login_required
def salary():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute('''SELECT workers.id, workers.name, workers.role, workers.salary, 
                        clients.name, clients.payment
                 FROM workers LEFT JOIN clients ON workers.client_id = clients.id
                 WHERE workers.status='active' ORDER BY workers.name''')
    raw = c.fetchall()
    result = []
    for wid, name, role, sal, cname, payment in raw:
        payment = payment or 0
        profit = payment - sal
        result.append({'id': wid, 'name': name, 'role': role, 'salary': sal,
                       'client': cname or 'Unassigned', 'payment': payment, 'profit': profit})

    total_salary = sum(r['salary'] for r in result)
    total_payment = sum(r['payment'] for r in result)
    total_profit = sum(r['profit'] for r in result)

    current_month = date.today().strftime('%B')
    current_year = date.today().year
    c.execute("SELECT worker_id, paid FROM salary_records WHERE month=? AND year=?",
              (current_month, current_year))
    paid_this_month = {row[0]: row[1] for row in c.fetchall()}
    conn.close()
    return render_template('salary.html', data=result,
                           total_salary=total_salary, total_payment=total_payment,
                           total_profit=total_profit, paid_this_month=paid_this_month,
                           current_month=current_month, current_year=current_year)

@app.route('/salary/pay', methods=['POST'])
@login_required
@admin_required
def mark_salary_paid():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    worker_id = request.form['worker_id']
    month = request.form['month']
    year = request.form['year']
    base_salary = float(request.form['base_salary'])
    bonus = float(request.form.get('bonus', 0))
    deduction = float(request.form.get('deduction', 0))
    net_salary = base_salary + bonus - deduction
    notes = request.form.get('notes', '')
    payment_method = request.form.get('payment_method', '')

    c.execute("SELECT id FROM salary_records WHERE worker_id=? AND month=? AND year=?",
              (worker_id, month, year))
    existing = c.fetchone()
    if existing:
        c.execute("""UPDATE salary_records SET bonus=?, deduction=?, net_salary=?, paid=1,
                     paid_date=?, notes=?, payment_method=? WHERE worker_id=? AND month=? AND year=?""",
                  (bonus, deduction, net_salary, date.today().isoformat(), notes,
                   payment_method, worker_id, month, year))
    else:
        c.execute("""INSERT INTO salary_records 
                     (worker_id, month, year, base_salary, bonus, deduction, net_salary,
                      paid, paid_date, notes, payment_method)
                     VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)""",
                  (worker_id, month, year, base_salary, bonus, deduction, net_salary,
                   date.today().isoformat(), notes, payment_method))
    conn.commit()
    conn.close()
    flash("✓ Salary marked as paid!", "success")
    return redirect('/salary')

@app.route('/salary/history')
@login_required
def salary_history():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    month_filter = request.args.get('month', '')
    year_filter = request.args.get('year', '')
    q = """SELECT sr.*, w.name, w.role FROM salary_records sr
           JOIN workers w ON sr.worker_id = w.id WHERE 1=1"""
    params = []
    if month_filter:
        q += " AND sr.month=?"; params.append(month_filter)
    if year_filter:
        q += " AND sr.year=?"; params.append(year_filter)
    q += " ORDER BY sr.year DESC, sr.id DESC"
    c.execute(q, params)
    records = c.fetchall()
    c.execute("SELECT SUM(net_salary) FROM salary_records WHERE paid=1")
    total_paid_out = c.fetchone()[0] or 0
    conn.close()
    return render_template('salary_history.html', records=records,
                           total_paid_out=total_paid_out,
                           month_filter=month_filter, year_filter=year_filter)

# ─── PDF DOWNLOAD ───────────────────────────────────────────────
@app.route('/download_salary')
@login_required
def download_salary():
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute('''SELECT workers.name, workers.role, workers.salary, clients.name, clients.payment
                 FROM workers LEFT JOIN clients ON workers.client_id = clients.id
                 WHERE workers.status='active' ORDER BY workers.name''')
    data = c.fetchall()
    conn.close()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, rightMargin=inch*0.5, leftMargin=inch*0.5,
                            topMargin=inch*0.75, bottomMargin=inch*0.5)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('title', fontSize=18, fontName='Helvetica-Bold',
                                  textColor=colors.HexColor('#1a2238'), spaceAfter=6)
    sub_style = ParagraphStyle('sub', fontSize=10, textColor=colors.HexColor('#666'), spaceAfter=20)
    elements = [
        Paragraph("ManageForce — Salary Report", title_style),
        Paragraph(f"Generated: {date.today().strftime('%d %B %Y')} | By: {current_user.full_name}", sub_style),
    ]
    table_data = [["Employee", "Role", "Client", "Salary (₹)", "Client Pay (₹)", "Profit (₹)"]]
    total_s, total_p, total_prof = 0, 0, 0
    for name, role, sal, cname, pay in data:
        pay = pay or 0
        prof = pay - sal
        total_s += sal; total_p += pay; total_prof += prof
        table_data.append([name, role or '', cname or 'Unassigned',
                            f'{sal:,.0f}', f'{pay:,.0f}', f'{prof:,.0f}'])
    table_data.append(['', '', 'TOTAL', f'{total_s:,.0f}', f'{total_p:,.0f}', f'{total_prof:,.0f}'])
    table = Table(table_data, colWidths=[1.4*inch, 1.1*inch, 1.3*inch, 1.1*inch, 1.1*inch, 1.1*inch])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#4f6ef7')),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE', (0,0), (-1,0), 10),
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#e8ecf4')),
        ('ROWBACKGROUNDS', (0,1), (-1,-2), [colors.white, colors.HexColor('#f8f9fc')]),
        ('BACKGROUND', (0,-1), (-1,-1), colors.HexColor('#0f1623')),
        ('TEXTCOLOR', (0,-1), (-1,-1), colors.white),
        ('FONTNAME', (0,-1), (-1,-1), 'Helvetica-Bold'),
        ('TOPPADDING', (0,0), (-1,-1), 8), ('BOTTOMPADDING', (0,0), (-1,-1), 8),
    ]))
    elements.append(table)
    doc.build(elements)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True,
                     download_name=f"salary_report_{date.today()}.pdf",
                     mimetype='application/pdf')

# ─── USER MANAGEMENT ────────────────────────────────────────────
@app.route('/settings/users')
@login_required
def manage_users():
    if current_user.role != 'admin':
        flash("Admin access required.", "error")
        return redirect('/')
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("SELECT id, username, full_name, role, created_at FROM app_users ORDER BY id")
    users = c.fetchall()
    conn.close()
    return render_template('users.html', users=users)

@app.route('/settings/users/delete/<int:uid>')
@login_required
def delete_user(uid):
    if current_user.role != 'admin':
        flash("Admin access required.", "error")
        return redirect('/')
    if uid == current_user.id:
        flash("You cannot delete your own account.", "error")
        return redirect('/settings/users')
    conn = sqlite3.connect('database.db')
    c = conn.cursor()
    c.execute("DELETE FROM app_users WHERE id=?", (uid,))
    conn.commit()
    conn.close()
    flash("User removed.", "info")
    return redirect('/settings/users')

if __name__ == '__main__':
    init_db()
    app.run(debug=True)
