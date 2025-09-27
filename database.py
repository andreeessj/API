import mysql.connector
from mysql.connector import pooling
import os
from typing import Optional

class DatabaseConfig:
    """Configuración de la base de datos"""
    def __init__(self):
        self.host = os.getenv('DB_HOST', 'localhost')
        self.port = int(os.getenv('DB_PORT', 3306))
        self.user = os.getenv('DB_USER', 'admin')
        self.password = os.getenv('DB_PASSWORD', 'superpasswor')
        self.database = os.getenv('DB_NAME', 'correo_db')
        self.pool_size = int(os.getenv('DB_POOL_SIZE', 5))

class Database:
    """Clase para manejar la conexión a la base de datos"""
    _instance = None
    _connection_pool = None
    
    def __init__(self):
        if Database._instance is not None:
            raise Exception("Esta clase es un singleton! Usa get_instance()")
        else:
            Database._instance = self
            self._init_connection_pool()
    
    @classmethod
    def get_instance(cls):
        """Obtener la instancia singleton de la base de datos"""
        if cls._instance is None:
            cls()
        return cls._instance
    
    def _init_connection_pool(self):
        """Inicializar el pool de conexiones"""
        try:
            config = DatabaseConfig()
            
            self._connection_pool = pooling.MySQLConnectionPool(
                pool_name="correo_pool",
                pool_size=config.pool_size,
                host=config.host,
                port=config.port,
                user=config.user,
                password=config.password,
                database=config.database,
                autocommit=False,
                charset='utf8mb4',
                collation='utf8mb4_unicode_ci'
            )
            print(f"Pool de conexiones creado para la base de datos: {config.database}")
            
        except mysql.connector.Error as e:
            print(f"Error al crear el pool de conexiones: {e}")
            raise
    
    def get_connection(self):
        """Obtener una conexión del pool"""
        try:
            if self._connection_pool is None:
                self._init_connection_pool()
            
            connection = self._connection_pool.get_connection()
            return connection
            
        except mysql.connector.Error as e:
            print(f"Error al obtener conexión del pool: {e}")
            raise
    
    def test_connection(self):
        """Probar la conexión a la base de datos"""
        try:
            connection = self.get_connection()
            cursor = connection.cursor()
            cursor.execute("SELECT 1")
            result = cursor.fetchone()
            cursor.close()
            connection.close()
            return result[0] == 1
        except mysql.connector.Error as e:
            print(f"Error probando conexión: {e}")
            return False
    
    def create_tables(self):
        """Crear las tablas si no existen"""
        create_tables_sql = [
            """
            CREATE TABLE IF NOT EXISTS correos (
                correo_id INT AUTO_INCREMENT PRIMARY KEY,
                remitente VARCHAR(255) NOT NULL,
                destinatario VARCHAR(255) NOT NULL,
                asunto VARCHAR(500) NOT NULL,
                contenido TEXT NOT NULL,
                fecha_recepcion DATETIME DEFAULT CURRENT_TIMESTAMP,
                procesado BOOLEAN DEFAULT FALSE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS analisis_phishing (
                analisis_id INT AUTO_INCREMENT PRIMARY KEY,
                correo_id INT UNIQUE NOT NULL,
                es_phishing BOOLEAN NOT NULL,
                explicacion TEXT NOT NULL,
                modelo_utilizado VARCHAR(100) NOT NULL,
                fecha_analisis DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (correo_id) REFERENCES correos(correo_id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS historial_acciones (
                accion_id INT AUTO_INCREMENT PRIMARY KEY,
                correo_id INT NOT NULL,
                tipo_accion ENUM(
                    'marcar_phishing', 
                    'marcar_legitimo', 
                    'falso_positivo', 
                    'falso_negativo'
                ) NOT NULL,
                comentario TEXT,
                fecha_accion DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (correo_id) REFERENCES correos(correo_id) ON DELETE CASCADE
            )
            """
        ]
        
        index_sql = [
            "CREATE INDEX IF NOT EXISTS idx_correos_fecha ON correos(fecha_recepcion)",
            "CREATE INDEX IF NOT EXISTS idx_correos_procesado ON correos(procesado)",
            "CREATE INDEX IF NOT EXISTS idx_analisis_phishing_result ON analisis_phishing(es_phishing)",
            "CREATE INDEX IF NOT EXISTS idx_analisis_fecha ON analisis_phishing(fecha_analisis)",
            "CREATE INDEX IF NOT EXISTS idx_historial_accion_fecha ON historial_acciones(fecha_accion)"
        ]
        
        connection = None
        try:
            connection = self.get_connection()
            cursor = connection.cursor()
            
            # Crear tablas
            for sql in create_tables_sql:
                cursor.execute(sql)
            
            # Crear índices
            for sql in index_sql:
                try:
                    cursor.execute(sql)
                except mysql.connector.Error as e:
                    print(f"Error creando índice (puede que ya exista): {e}")
            
            connection.commit()
            print("Tablas e índices creados/verificados correctamente")
            
        except mysql.connector.Error as e:
            if connection:
                connection.rollback()
            print(f"Error creando tablas: {e}")
            raise
        finally:
            if connection:
                cursor.close()
                connection.close()
    
    def get_email_for_analysis(self, limit: int = 5):
        """Obtener emails pendientes de análisis"""
        try:
            connection = self.get_connection()
            cursor = connection.cursor(dictionary=True)
            
            cursor.execute("""
                SELECT c.correo_id, c.remitente, c.destinatario, c.asunto, c.contenido, c.fecha_recepcion
                FROM correos c
                LEFT JOIN analisis_phishing ap ON c.correo_id = ap.correo_id
                WHERE ap.analisis_id IS NULL
                ORDER BY c.fecha_recepcion ASC
                LIMIT %s
            """, (limit,))
            
            emails = cursor.fetchall()
            cursor.close()
            connection.close()
            return emails
            
        except mysql.connector.Error as e:
            print(f"Error obteniendo emails para análisis: {e}")
            return []
    
    def save_analysis_result(self, correo_id: int, es_phishing: bool, explicacion: str, modelo_utilizado: str = "LLM"):
        """Guardar resultado del análisis de phishing"""
        try:
            connection = self.get_connection()
            cursor = connection.cursor()
            
            cursor.execute("""
                INSERT INTO analisis_phishing (correo_id, es_phishing, explicacion, modelo_utilizado)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE 
                    es_phishing = VALUES(es_phishing),
                    explicacion = VALUES(explicacion),
                    modelo_utilizado = VALUES(modelo_utilizado),
                    fecha_analisis = NOW()
            """, (correo_id, es_phishing, explicacion, modelo_utilizado))
            
            # Marcar como procesado en la tabla correos
            cursor.execute("""
                UPDATE correos SET procesado = TRUE WHERE correo_id = %s
            """, (correo_id,))
            
            connection.commit()
            cursor.close()
            connection.close()
            return True
            
        except mysql.connector.Error as e:
            print(f"Error guardando resultado de análisis: {e}")
            if connection:
                connection.rollback()
            return False

# Instancia global de la base de datos
db = Database.get_instance()

# Función de inicialización
def init_database():
    """Inicializar la base de datos (crear tablas, etc.)"""
    try:
        # Probar conexión
        if db.test_connection():
            print("Conexión a la base de datos exitosa")
            
            # Crear tablas si no existen
            db.create_tables()
            return True
        else:
            print("Error: No se pudo conectar a la base de datos")
            return False
            
    except Exception as e:
        print(f"Error inicializando base de datos: {e}")
        return False

if __name__ == "__main__":
    # Prueba de conexión
    if init_database():
        print("Base de datos inicializada correctamente")
    else:
        print("Error inicializando base de datos")