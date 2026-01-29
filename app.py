from flask import Flask, render_template, redirect, url_for, request, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
from flask_socketio import SocketIO, emit, join_room
from sqlalchemy import or_, and_

app = Flask(__name__)
app.config['SECRET_KEY'] = 'supersecretkey2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///pro_jobs.db'

# إعداد SocketIO للشات
socketio = SocketIO(app, cors_allowed_origins="*")

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# --- جداول قاعدة البيانات ---

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    is_employer = db.Column(db.Boolean, default=False)
    jobs = db.relationship('Job', backref='author', lazy=True)

class Job(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=False)
    company = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(100), nullable=False)
    date_posted = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    applications = db.relationship('Application', backref='job_ref', lazy=True, cascade="all, delete-orphan")

class Application(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    cover_letter = db.Column(db.Text, nullable=False)
    job_id = db.Column(db.Integer, db.ForeignKey('job.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    receiver_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    
    sender = db.relationship('User', foreign_keys=[sender_id], backref='sent_messages')
    receiver = db.relationship('User', foreign_keys=[receiver_id], backref='received_messages')

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- المسارات (Routes) ---

@app.route('/')
def index():
    jobs = Job.query.order_by(Job.date_posted.desc()).all()
    return render_template('index.html', jobs=jobs)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        role = request.form.get('role')
        
        if User.query.filter_by(email=email).first():
            flash('البريد الإلكتروني مستخدم مسبقاً', 'danger')
            return redirect(url_for('register'))

        hashed_password = generate_password_hash(password, method='pbkdf2:sha256')
        is_employer = True if role == 'employer' else False
        
        new_user = User(username=username, email=email, password=hashed_password, is_employer=is_employer)
        db.session.add(new_user)
        db.session.commit()
        flash('تم إنشاء الحساب بنجاح', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = User.query.filter_by(email=email).first()
        
        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for('dashboard'))
        else:
            flash('بيانات الدخول غير صحيحة', 'danger')
    return render_template('login.html')

@app.route('/dashboard')
@login_required
def dashboard():
    if current_user.is_employer:
        my_jobs = Job.query.filter_by(user_id=current_user.id).all()
        return render_template('dashboard_employer.html', jobs=my_jobs)
    else:
        my_apps = Application.query.filter_by(user_id=current_user.id).all()
        return render_template('dashboard_seeker.html', applications=my_apps)

@app.route('/post_job', methods=['GET', 'POST'])
@login_required
def post_job():
    if not current_user.is_employer:
        return redirect(url_for('index'))
    if request.method == 'POST':
        new_job = Job(
            title=request.form.get('title'),
            company=request.form.get('company'),
            location=request.form.get('location'),
            description=request.form.get('description'),
            author=current_user
        )
        db.session.add(new_job)
        db.session.commit()
        flash('تم نشر الوظيفة بنجاح', 'success')
        return redirect(url_for('dashboard'))
    return render_template('post_job.html')

@app.route('/apply/<int:job_id>', methods=['GET', 'POST'])
@login_required
def apply_job(job_id):
    job = Job.query.get_or_404(job_id)
    if current_user.is_employer:
        flash('أصحاب العمل لا يمكنهم التقديم', 'warning')
        return redirect(url_for('index'))

    if request.method == 'POST':
        new_app = Application(
            full_name=request.form.get('full_name'),
            cover_letter=request.form.get('cover_letter'),
            job_ref=job,
            user_id=current_user.id
        )
        db.session.add(new_app)
        db.session.commit()
        flash('تم إرسال طلبك بنجاح', 'success')
        return redirect(url_for('dashboard'))
    return render_template('apply_job.html', job=job)

@app.route('/delete_job/<int:job_id>')
@login_required
def delete_job(job_id):
    job = Job.query.get_or_404(job_id)
    if job.author != current_user:
        return redirect(url_for('dashboard'))
    db.session.delete(job)
    db.session.commit()
    flash('تم حذف الوظيفة', 'info')
    return redirect(url_for('dashboard'))

@app.route('/chat/<int:user_id>')
@login_required
def chat(user_id):
    other_user = User.query.get_or_404(user_id)
    messages = Message.query.filter(
        or_(
            and_(Message.sender_id == current_user.id, Message.receiver_id == user_id),
            and_(Message.sender_id == user_id, Message.receiver_id == current_user.id)
        )
    ).order_by(Message.timestamp.asc()).all()
    return render_template('chat.html', other_user=other_user, messages=messages)

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

# --- SocketIO Logic ---
@socketio.on('join')
def on_join(data):
    user_a = current_user.id
    user_b = data['receiver_id']
    room = f"chat_{min(user_a, user_b)}_{max(user_a, user_b)}"
    join_room(room)

@socketio.on('send_message')
def handle_send_message(data):
    sender_id = current_user.id
    receiver_id = data['receiver_id']
    content = data['message']
    
    new_msg = Message(sender_id=sender_id, receiver_id=receiver_id, content=content)
    db.session.add(new_msg)
    db.session.commit()
    
    room = f"chat_{min(sender_id, receiver_id)}_{max(sender_id, receiver_id)}"
    emit('receive_message', {
        'content': content,
        'sender_id': sender_id,
        'timestamp': datetime.utcnow().strftime('%H:%M')
    }, room=room)

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    socketio.run(app, debug=True)