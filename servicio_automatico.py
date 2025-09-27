import requests
import google.generativeai as genai
import time
import logging
import schedule
from datetime import datetime

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('servicio_completo.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class ServicioCompletoAutomatico:
    def __init__(self, api_key: str, api_base_url: str = "http://localhost:8000"):
        self.api_key = api_key
        self.api_url = api_base_url
        self.correos_procesados = set()
        
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('models/gemini-2.5-flash')
        
        logger.info("✅ Servicio COMPLETO inicializado (Extrae + Analiza)")
    
    def extraer_correos_automatico(self):
        """Extraer correos nuevos de Roundcube automáticamente"""
        try:
            logger.info("📥 EXTRAYENDO correos nuevos de Roundcube...")
            response = requests.post(f"{self.api_url}/extract-emails?limit=10", timeout=30)
            resultado = response.json()
            
            if resultado.get('status') == 'success':
                extraidos = resultado.get('emails_extracted', 0)
                if extraidos > 0:
                    logger.info(f"✅ {extraidos} correos nuevos extraídos")
                    time.sleep(2)  # Esperar a que se guarden en BD
                return extraidos
            return 0
                
        except Exception as e:
            logger.error(f"❌ Error extrayendo correos: {e}")
            return 0
    
    def analizar_correos_pendientes(self):
        """Analizar correos pendientes con Gemini"""
        try:
            response = requests.get(f"{self.api_url}/emails/pending-analysis", timeout=10)
            pendientes = response.json()
            
            # Filtrar no procesados en esta sesión
            nuevos = [p for p in pendientes if p['correo_id'] not in self.correos_procesados]
            logger.info(f"📧 Pendientes: {len(pendientes)} | Nuevos: {len(nuevos)}")
            
            if not nuevos:
                return 0
            
            analizados = 0
            for correo in nuevos:
                if self.analizar_correo_individual(correo['correo_id']):
                    analizados += 1
                time.sleep(1)  # Pausa entre análisis
            
            return analizados
            
        except Exception as e:
            logger.error(f"❌ Error analizando pendientes: {e}")
            return 0
    
    def analizar_correo_individual(self, correo_id: int):
        """Analizar un correo individual con Gemini"""
        if correo_id in self.correos_procesados:
            return False
        
        try:
            # Obtener detalles
            response = requests.get(f"{self.api_url}/emails/{correo_id}", timeout=10)
            email = response.json()
            
            logger.info(f"🔍 Analizando: {email['asunto'][:30]}...")
            
            # Analizar con Gemini
            prompt = f"""Analiza si este correo es phishing. Responde SOLO con "true" o "false":
Asunto: {email['asunto']}
Contenido: {email['contenido'][:1000]}"""
            
            response_gemini = self.model.generate_content(prompt)
            respuesta = response_gemini.text.strip().lower()
            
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
                self.correos_procesados.add(correo_id)
                status = "🔴" if es_phishing else "🟢"
                logger.info(f"{status} Correo {correo_id} analizado")
                return True
            
            return False
                
        except Exception as e:
            logger.error(f"💥 Error analizando correo {correo_id}: {e}")
            return False
    
    def ciclo_completo(self):
        """Ciclo completo: Extraer + Analizar"""
        logger.info("🔄 CICLO COMPLETO: Extraer + Analizar")
        
        # Paso 1: Extraer correos nuevos
        correos_extraidos = self.extraer_correos_automatico()
        
        # Paso 2: Analizar pendientes (incluyendo los nuevos)
        correos_analizados = self.analizar_correos_pendientes()
        
        # Paso 3: Estadísticas
        try:
            response = requests.get(f"{self.api_url}/stats", timeout=10)
            stats = response.json()
            logger.info(f"📊 Stats: {correos_extraidos} extraídos | {correos_analizados} analizados | Total: {stats.get('total_correos', 0)}")
        except:
            logger.info(f"📊 Ciclo: {correos_extraidos} extraídos | {correos_analizados} analizados")
    
    def iniciar_servicio_completo(self, intervalo_minutos=1):
        """Iniciar servicio completo automático"""
        logger.info(f"🚀 Servicio COMPLETO iniciado - Cada {intervalo_minutos} minuto(s)")
        
        # Ejecutar inmediatamente
        self.ciclo_completo()
        
        # Programar ejecución periódica
        schedule.every(intervalo_minutos).minutes.do(self.ciclo_completo)
        
        try:
            while True:
                schedule.run_pending()
                time.sleep(30)  # Verificar cada 30 segundos
        except KeyboardInterrupt:
            logger.info("🛑 Servicio detenido")
        except Exception as e:
            logger.error(f"💥 Error: {e}")

def main():
    print("🤖 SERVICIO COMPLETO AUTOMÁTICO")
    print("===============================")
    print("Este servicio hará automáticamente cada 60 segundos:")
    print("1. 📥 EXTRAER correos nuevos de Roundcube") 
    print("2. 🤖 ANALIZAR con Gemini")
    print("3. 💾 GUARDAR resultados en BD")
    print("4. 📊 MOSTRAR estadísticas")
    print("\nPresiona Ctrl+C para detener")
    print("=" * 50)
    
    servicio = ServicioCompletoAutomatico("AIzaSyB1MSnbGJsWjUUkRt1v35VKrs1yxBbpnUk")
    servicio.iniciar_servicio_completo(intervalo_minutos=1)

if __name__ == "__main__":
    main()