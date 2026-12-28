import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from app.database import SessionLocal
from app.models.configuracion_smtp import ConfiguracionSMTP

def enviar_correo(destinatario: str, asunto: str, cuerpo_html: str):
    """
    Envía un correo electrónico utilizando la configuración almacenada en la base de datos
    o, en su defecto, en variables de entorno.
    """
    db = SessionLocal()
    conf = None
    try:
        conf = db.query(ConfiguracionSMTP).first()
    except Exception as e:
        print(f"Error al leer configuración SMTP de la BD: {e}")
    finally:
        db.close()
        
    smtp_host = conf.smtp_host if conf and conf.smtp_host else os.environ.get("SMTP_HOST", "smtp.office365.com")
    smtp_port = conf.smtp_port if conf and conf.smtp_port else int(os.environ.get("SMTP_PORT", 587))
    smtp_user = conf.smtp_user if conf and conf.smtp_user else os.environ.get("SMTP_USER", "")
    smtp_pass = conf.smtp_password if conf and conf.smtp_password else os.environ.get("SMTP_PASSWORD", "")
    
    if not smtp_user or not smtp_pass:
        print(f"\n=== SIMULACIÓN DE ENVÍO DE EMAIL ===")
        print(f"Destinatario: {destinatario}")
        print(f"Asunto: {asunto}")
        print(f"Cuerpo HTML:\n{cuerpo_html}")
        print(f"=====================================\n")
        return True
        
    msg = MIMEMultipart("alternative")
    msg["Subject"] = asunto
    msg["From"] = smtp_user
    msg["To"] = destinatario
    
    part = MIMEText(cuerpo_html, "html")
    msg.attach(part)
    
    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.sendmail(smtp_user, destinatario, msg.as_string())
    return True
