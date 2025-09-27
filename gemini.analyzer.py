import requests
import google.generativeai as genai
import logging
import time
from datetime import datetime

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class AnalyzerFinal:
    def __init__(self, api_key: str, api_base_url: str = "http://localhost:8000"):
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('models/gemini-2.5-flash')
        self.api_url = api_base_url
        self.procesados = set()  # Control de correos ya procesados en esta sesión
    
    def get_pending_emails(self):
        """Obtener emails pendientes con verificación robusta"""
        try:
            response = requests.get(f"{self.api_url}/emails/pending-analysis")
            emails = response.json()
            
            # Filtrar correos que ya hemos procesado en esta sesión
            nuevos_emails = [email for email in emails if email['correo_id'] not in self.procesados]
            
            logger.info(f"📧 Pendientes totales: {len(emails)}, Nuevos: {len(nuevos_emails)}")
            return nuevos_emails
            
        except Exception as e:
            logger.error(f"❌ Error obteniendo pendientes: {e}")
            return []
    
    def analyze_single_email(self, correo_id: int):
        """Analizar un solo email con control de estado"""
        if correo_id in self.procesados:
            logger.info(f"⏭️  Correo {correo_id} ya procesado en esta sesión, saltando")
            return False
        
        try:
            # Obtener detalles del correo
            detail_response = requests.get(f"{self.api_url}/emails/{correo_id}")
            email_detail = detail_response.json()
            
            logger.info(f"🔍 Analizando correo {correo_id}: {email_detail['asunto']}")
            
            # Analizar con Gemini
            prompt = f"""Analiza si este correo es phishing. Responde SOLO con "true" o "false":
Asunto: {email_detail['asunto']}
Contenido: {email_detail['contenido'][:1000]}"""
            
            response = self.model.generate_content(prompt)
            respuesta = response.text.strip().lower()
            
            es_phishing = 'true' in respuesta
            explicacion = f"Gemini: {'phishing' if es_phishing else 'legítimo'}"
            
            # Guardar resultado
            payload = {
                "es_phishing": es_phishing,
                "explicacion": explicacion,
                "modelo_utilizado": "gemini-2.5-flash"
            }
            
            response = requests.post(f"{self.api_url}/analyze-email/{correo_id}", json=payload)
            
            if response.status_code == 200:
                self.procesados.add(correo_id)  # Marcar como procesado
                logger.info(f"✅ Correo {correo_id} analizado y guardado")
                return True
            else:
                logger.error(f"❌ Error guardando correo {correo_id}")
                return False
                
        except Exception as e:
            logger.error(f"💥 Error analizando correo {correo_id}: {e}")
            return False
    
    def process_once(self):
        """Procesar solo correos no analizados una vez"""
        pending_emails = self.get_pending_emails()
        
        if not pending_emails:
            logger.info("🎉 No hay correos nuevos pendientes")
            return 0
        
        procesados_count = 0
        for email in pending_emails:
            if self.analyze_single_email(email['correo_id']):
                procesados_count += 1
            time.sleep(1)  # Pausa entre análisis
        
        logger.info(f"📊 Procesados: {procesados_count} correos nuevos")
        return procesados_count

def main():
    print("🚀 ANALIZADOR FINAL - Solo correos no analizados")
    print("=" * 50)
    
    analyzer = AnalyzerFinal("AIzaSyB1MSnbGJsWjUUkRt1v35VKrs1yxBbpnUk")
    
    # Procesar una sola vez
    analyzer.process_once()
    
    print(f"\n💡 Ejecuta nuevamente para verificar si hay nuevos correos")

if __name__ == "__main__":
    main()