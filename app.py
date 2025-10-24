from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, logout_user, login_required, current_user, UserMixin
from flask_mail import Mail, Message
from datetime import datetime, timedelta
from utils import send_reminder_email
import os
from werkzeug.security import generate_password_hash, check_password_hash
from email_validator import validate_email, EmailNotValidError

app = Flask(__name__)
app.config['SECRET_KEY'] = 'your-secret-key'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///clinic.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# --- MAIL CONFIG ---
# Try env variables first, fallback to hardcoded for quick testing (change below before production)
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.getenv("MAIL_USERNAME", "kumaran2597@gmail.com")
app.config['MAIL_PASSWORD'] = os.getenv("MAIL_PASSWORD", "ximw wmbc iwib imvd")
app.config['MAIL_DEFAULT_SENDER'] = app.config['MAIL_USERNAME']

db = SQLAlchemy(app)
mail = Mail(app)

login_manager = LoginManager()
login_manager.login_view = 'login'
login_manager.init_app(app)

# --- MODELS ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True)
    password = db.Column(db.String(150))  # hashed password
    is_doctor = db.Column(db.Boolean, default=False)

class Appointment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    patient_name = db.Column(db.String(150))
    patient_email = db.Column(db.String(150))
    doctor_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    appointment_time = db.Column(db.DateTime)
    status = db.Column(db.String(50), default='Booked')  # Booked, Cancelled, Completed

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- ROUTES ---

@app.route('/')
def index():
    doctors = User.query.filter_by(is_doctor=True).all()
    return render_template('index.html', doctors=doctors)

@app.route('/book/<int:doctor_id>', methods=['GET', 'POST'])
def book(doctor_id):
    doctor = User.query.get_or_404(doctor_id)
    if request.method == 'POST':
        patient_name = request.form['patient_name']
        patient_email = request.form['patient_email']
        appointment_time_str = request.form['appointment_time']
        appointment_time = datetime.strptime(appointment_time_str, '%Y-%m-%dT%H:%M')
        # Check if slot is free
        exists = Appointment.query.filter_by(doctor_id=doctor.id, appointment_time=appointment_time, status='Booked').first()
        if exists:
            flash('This slot is already booked, please choose another.', 'error')
        else:
            appt = Appointment(patient_name=patient_name, patient_email=patient_email,
                               doctor_id=doctor.id, appointment_time=appointment_time)
            db.session.add(appt)
            db.session.commit()
            flash('Appointment booked successfully!', 'success')
            return redirect(url_for('index'))
    return render_template('book.html', doctor=doctor)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password, password):
            login_user(user)
            flash('Logged in successfully.', 'success')
            return redirect(url_for('doctor_dashboard' if user.is_doctor else 'index'))
        else:
            flash('Invalid credentials.', 'error')

    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logged out.', 'info')
    return redirect(url_for('index'))

@app.route('/doctor/dashboard')
@login_required
def doctor_dashboard():
    if not current_user.is_doctor:
        flash("Unauthorized access", "error")
        return redirect(url_for('index'))
    appointments = Appointment.query.filter_by(doctor_id=current_user.id).order_by(Appointment.appointment_time.asc()).all()
    return render_template('doctor_dashboard.html', appointments=appointments)

@app.route('/doctor/appointment/<int:appt_id>/cancel')
@login_required
def cancel_appointment(appt_id):
    appt = Appointment.query.get_or_404(appt_id)
    if appt.doctor_id != current_user.id:
        flash("Unauthorized", "error")
        return redirect(url_for('doctor_dashboard'))
    appt.status = "Cancelled"
    db.session.commit()
    flash("Appointment cancelled", "info")
    return redirect(url_for('doctor_dashboard'))

# Helper function for sending reminder email
def send_reminder_email(mail, recipient_email, patient_name, appointment_time):
    msg = Message(subject="Appointment Reminder",
                  recipients=[recipient_email],
                  body=f"Dear {patient_name},\n\nThis is a reminder for your appointment on {appointment_time.strftime('%Y-%m-%d %H:%M')}.\n\nThank you!")
    mail.send(msg)

# Send reminders automatically (can be called by cron)
@app.route('/send_reminders')
def send_reminders():
    now = datetime.now()
    reminder_time = now + timedelta(hours=24)
    upcoming_appts = Appointment.query.filter(Appointment.appointment_time.between(now, reminder_time),
                                             Appointment.status=='Booked').all()
    for appt in upcoming_appts:
        send_reminder_email(mail, appt.patient_email, appt.patient_name, appt.appointment_time)
    return f"Sent {len(upcoming_appts)} reminders"

# Manual send reminders from doctor dashboard
@app.route('/doctor/send_reminders', methods=['POST'])
@login_required
def manual_send_reminders():
    if not current_user.is_doctor:
        flash("Unauthorized", "error")
        return redirect(url_for('index'))
    now = datetime.now()
    reminder_time = now + timedelta(hours=24)
    upcoming_appts = Appointment.query.filter(Appointment.appointment_time.between(now, reminder_time),
                                             Appointment.status=='Booked').all()
    for appt in upcoming_appts:
        send_reminder_email(mail, appt.patient_email, appt.patient_name, appt.appointment_time)
    flash(f"Sent {len(upcoming_appts)} reminders.", "success")
    return redirect(url_for('doctor_dashboard'))

# Signup route
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        is_doctor = 'is_doctor' in request.form

        # Validate email
        try:
            valid = validate_email(email)
            email = valid.email
        except EmailNotValidError as e:
            flash(str(e), 'error')
            return render_template('signup.html')

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template('signup.html')

        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return render_template('signup.html')

        user_exists = User.query.filter_by(email=email).first()
        if user_exists:
            flash("Email already registered.", "error")
            return render_template('signup.html')

        hashed_password = generate_password_hash(password)  # defaults to pbkdf2:sha256
        new_user = User(email=email, password=hashed_password, is_doctor=is_doctor)
        db.session.add(new_user)
        db.session.commit()
        flash("Signup successful! Please log in.", "success")
        return redirect(url_for('login'))

    return render_template('signup.html')

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
