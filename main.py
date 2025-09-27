from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import imaplib
import email
from email.policy import default
from datetime import datetime
from typing import Optional
import database as db

app = FastAPI(title="Sistema de Análisis de Correos")

# Configuración IMAP
IMAP_HOST = "127.0.0.1"
IMAP_PORT = 143
USER = "admin@mail.com"
PASSWORD = "superpasswor"

class EmailCreate(BaseModel):
    sender: str
    recipient: str
    subject: str
    body: str

class EmailResponse(BaseModel):
    correo_id: int
    remitente: str
    destinatario: str
    asunto: str
    contenido: str
    fecha_recepcion: datetime
    es_phishing: Optional[bool] = None
    explicacion: Optional[str] = None

# ✅ MODELO CORREGIDO - sin correo_id en el body
class AnalysisResult(BaseModel):
    es_phishing: bool
    explicacion: str
    modelo_utilizado: str

def save_email_to_db(email_data: EmailCreate) -> int:
    """Guarda un email en la base de datos y retorna el ID"""
    with db.db.get_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT correo_id FROM correos 
            WHERE remitente = %s AND asunto = %s AND fecha_recepcion >= DATE_SUB(NOW(), INTERVAL 1 HOUR)
        """, (email_data.sender, email_data.subject))
        
        existing = cursor.fetchone()
        if existing:
            return existing[0]
        
        cursor.execute("""
            INSERT INTO correos (remitente, destinatario, asunto, contenido, fecha_recepcion)
            VALUES (%s, %s, %s, %s, NOW())
        """, (email_data.sender, email_data.recipient, email_data.subject, email_data.body))
        
        email_id = cursor.lastrowid
        conn.commit()
        return email_id

@app.post("/extract-emails")
def extract_and_save_emails(limit: int = 5):
    """Extrae emails del IMAP y los guarda en la base de datos"""
    try:
        mail = imaplib.IMAP4(IMAP_HOST, IMAP_PORT)
        mail.login(USER, PASSWORD)
        mail.select("INBOX")
        
        typ, data = mail.search(None, "ALL")
        mail_ids = data[0].split()
        mail_ids = mail_ids[-limit:]
        
        extracted_count = 0
        for num in reversed(mail_ids):
            typ, msg_data = mail.fetch(num, "(RFC822)")
            for response_part in msg_data:
                if isinstance(response_part, tuple):
                    msg = email.message_from_bytes(response_part[1], policy=default)
                    
                    body = ""
                    if msg.is_multipart():
                        for part in msg.walk():
                            ctype = part.get_content_type()
                            if ctype == "text/html":
                                body = part.get_payload(decode=True).decode(errors="ignore")
                                break
                            elif ctype == "text/plain" and not body:
                                body = part.get_payload(decode=True).decode(errors="ignore")
                    else:
                        body = msg.get_payload(decode=True).decode(errors="ignore")
                    
                    email_data = EmailCreate(
                        sender=msg["From"] or "",
                        recipient=msg["To"] or "",
                        subject=msg["Subject"] or "",
                        body=body
                    )
                    
                    email_id = save_email_to_db(email_data)
                    extracted_count += 1
                    print(f"Email guardado con ID: {email_id}")
        
        mail.logout()
        return {
            "message": f"Extracción completada",
            "emails_extracted": extracted_count,
            "status": "success"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error en extracción: {str(e)}")

@app.get("/emails", response_model=list[EmailResponse])
def get_emails_from_db(limit: int = 10):
    """Obtiene emails desde la base de datos"""
    try:
        with db.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute("""
                SELECT c.correo_id, c.remitente, c.destinatario, c.asunto, 
                       c.contenido, c.fecha_recepcion, ap.es_phishing, ap.explicacion
                FROM correos c
                LEFT JOIN analisis_phishing ap ON c.correo_id = ap.correo_id
                ORDER BY c.fecha_recepcion DESC 
                LIMIT %s
            """, (limit,))
            
            emails = cursor.fetchall()
            formatted_emails = []
            for email in emails:
                formatted_emails.append({
                    "correo_id": email["correo_id"],
                    "remitente": email["remitente"],
                    "destinatario": email["destinatario"],
                    "asunto": email["asunto"],
                    "contenido": email["contenido"],
                    "fecha_recepcion": email["fecha_recepcion"],
                    "es_phishing": email["es_phishing"],
                    "explicacion": email["explicacion"]
                })
            return formatted_emails
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/emails/pending-analysis")
def get_pending_analysis():
    """Obtiene emails pendientes de análisis de phishing"""
    try:
        with db.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute("""
                SELECT c.correo_id, c.remitente, c.asunto, c.fecha_recepcion
                FROM correos c
                LEFT JOIN analisis_phishing ap ON c.correo_id = ap.correo_id
                WHERE ap.analisis_id IS NULL
                ORDER BY c.fecha_recepcion DESC
            """)
            return cursor.fetchall()
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/emails/{correo_id}")
def get_email_detail(correo_id: int):
    """Obtener detalles de un email específico"""
    try:
        with db.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute("""
                SELECT * FROM correos WHERE correo_id = %s
            """, (correo_id,))
            
            email = cursor.fetchone()
            if not email:
                raise HTTPException(status_code=404, detail="Email no encontrado")
            
            return email
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ✅ ENDPOINT CORREGIDO
@app.post("/analyze-email/{correo_id}")
def analyze_email(correo_id: int, analysis_result: AnalysisResult):
    """Guarda el resultado del análisis de phishing para un email"""
    try:
        with db.db.get_connection() as conn:
            cursor = conn.cursor()
            
            # Verificar si el correo existe
            cursor.execute("SELECT correo_id FROM correos WHERE correo_id = %s", (correo_id,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Correo no encontrado")
            
            # Insertar o actualizar el análisis
            cursor.execute("""
                INSERT INTO analisis_phishing (correo_id, es_phishing, explicacion, modelo_utilizado)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE 
                    es_phishing = VALUES(es_phishing),
                    explicacion = VALUES(explicacion),
                    modelo_utilizado = VALUES(modelo_utilizado),
                    fecha_analisis = NOW()
            """, (correo_id, analysis_result.es_phishing, analysis_result.explicacion, analysis_result.modelo_utilizado))
            
            conn.commit()
            return {"message": "Análisis guardado correctamente", "correo_id": correo_id}
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/email-action/{correo_id}")
def register_email_action(correo_id: int, tipo_accion: str, comentario: str = None):
    """Registra una acción manual sobre un correo"""
    try:
        with db.db.get_connection() as conn:
            cursor = conn.cursor()
            
            cursor.execute("SELECT correo_id FROM correos WHERE correo_id = %s", (correo_id,))
            if not cursor.fetchone():
                raise HTTPException(status_code=404, detail="Correo no encontrado")
            
            cursor.execute("""
                INSERT INTO historial_acciones (correo_id, tipo_accion, comentario)
                VALUES (%s, %s, %s)
            """, (correo_id, tipo_accion, comentario))
            
            conn.commit()
            return {"message": "Acción registrada correctamente", "correo_id": correo_id}
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/stats")
def get_stats():
    """Obtiene estadísticas de los análisis"""
    try:
        with db.db.get_connection() as conn:
            cursor = conn.cursor(dictionary=True)
            
            cursor.execute("""
                SELECT 
                    COUNT(*) as total_correos,
                    SUM(CASE WHEN ap.es_phishing = TRUE THEN 1 ELSE 0 END) as phishing_detectados,
                    SUM(CASE WHEN ap.es_phishing = FALSE THEN 1 ELSE 0 END) as correos_legitimos,
                    COUNT(ap.analisis_id) as correos_analizados
                FROM correos c
                LEFT JOIN analisis_phishing ap ON c.correo_id = ap.correo_id
            """)
            
            stats = cursor.fetchone()
            return stats
            
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/")
def root():
    return {"message": "API de Análisis de Correos funcionando"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)