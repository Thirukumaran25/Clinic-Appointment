from flask_mail import Message
from flask import render_template

def send_reminder_email(mail, to_email, patient_name, appointment_time):
    msg = Message(subject="Appointment Reminder",
                  sender="noreply@clinic.com",
                  recipients=[to_email])
    msg.body = f"Dear {patient_name},\nThis is a reminder for your appointment on {appointment_time.strftime('%Y-%m-%d %H:%M')}."
    mail.send(msg)
