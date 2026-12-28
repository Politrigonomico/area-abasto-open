import os
import shutil
import threading
# pyrefly: ignore [missing-import]
import schedule
import time
from datetime import datetime

def get_db_path() -> str:
    """Obtiene la ruta de la base de datos según el entorno."""
    import sys
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), 'abasto.db')
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'abasto.db')

def get_backup_dir() -> str:
    """Carpeta de backups junto al ejecutable o en el proyecto."""
    import sys
    if getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
        base = os.path.join(base, '..')
    carpeta = os.path.join(base, 'backups')
    os.makedirs(carpeta, exist_ok=True)
    return carpeta

def hacer_backup(motivo: str = "programado") -> str | None:
    """
    Copia la base de datos a la carpeta backups/.
    El archivo se llama abasto_YYYY-MM-DD_{motivo}.db
    Si ya existe uno del mismo día y motivo, lo reemplaza.
    Retorna la ruta del backup creado o None si falló.
    """
    from app.database import lab_config
    if lab_config.modo_laboratorio:
        print("Ignorando backup automático en Modo Laboratorio.")
        return None

    try:
        db_path     = get_db_path()
        backup_dir  = get_backup_dir()
        hoy         = datetime.now().strftime('%Y-%m-%d')
        nombre      = f"abasto_{hoy}_{motivo}.db"
        destino     = os.path.join(backup_dir, nombre)

        if not os.path.exists(db_path):
            return None

        # Usar la API de backup nativa de SQLite para evitar inconsistencias ("hot backup")
        import sqlite3
        src_conn = None
        dst_conn = None
        try:
            src_conn = sqlite3.connect(db_path)
            dst_conn = sqlite3.connect(destino)
            with dst_conn:
                src_conn.backup(dst_conn)
        except Exception as e_sql:
            # Fallback robusto al copiado de archivo tradicional por si ocurre algún fallo de conexión o corrupción
            shutil.copy2(db_path, destino)
        finally:
            if dst_conn:
                dst_conn.close()
            if src_conn:
                src_conn.close()

        # Copia de seguridad secundaria ultra segura en la carpeta HOME del usuario
        # Esto previene pérdida de datos incluso si se elimina el directorio de la aplicación
        try:
            home_backup_dir = os.path.expanduser('~/.abasto_backups')
            os.makedirs(home_backup_dir, exist_ok=True)
            destino_secundario = os.path.join(home_backup_dir, nombre)
            src_conn = None
            dst_conn = None
            try:
                src_conn = sqlite3.connect(db_path)
                dst_conn = sqlite3.connect(destino_secundario)
                with dst_conn:
                    src_conn.backup(dst_conn)
            except Exception:
                shutil.copy2(db_path, destino_secundario)
            finally:
                if dst_conn:
                    dst_conn.close()
                if src_conn:
                    src_conn.close()
            limpiar_backups_viejos(home_backup_dir)
        except Exception as e_sec:
            print(f"Error en copia de seguridad secundaria: {e_sec}")

        # Copia de seguridad terciaria en una carpeta externa (fuera de /var/www/abasto)
        try:
            if os.name != 'nt':
                external_backup_dir = "/var/www/abasto_backups_sistema"
            else:
                external_backup_dir = "C:\\abasto_backups_sistema"
            
            os.makedirs(external_backup_dir, exist_ok=True)
            destino_externo = os.path.join(external_backup_dir, nombre)
            src_conn = None
            dst_conn = None
            try:
                src_conn = sqlite3.connect(db_path)
                dst_conn = sqlite3.connect(destino_externo)
                with dst_conn:
                    src_conn.backup(dst_conn)
            except Exception:
                shutil.copy2(db_path, destino_externo)
            finally:
                if dst_conn:
                    dst_conn.close()
                if src_conn:
                    src_conn.close()
            limpiar_backups_viejos(external_backup_dir)
            print(f"Backup externo guardado en: {destino_externo}")
        except Exception as e_ext:
            print(f"Error en copia de seguridad externa: {e_ext}")

        limpiar_backups_viejos(backup_dir)
        return destino
    except Exception as e:
        print(f"Error en backup: {e}")
        return None

def limpiar_backups_viejos(backup_dir: str, mantener: int = 30):
    """
    Mantiene solo los últimos N backups de cada tipo.
    Borra los más viejos automáticamente.
    """
    try:
        archivos = sorted([
            f for f in os.listdir(backup_dir) if f.endswith('.db')
        ])
        if len(archivos) > mantener:
            para_borrar = archivos[:len(archivos) - mantener]
            for f in para_borrar:
                os.remove(os.path.join(backup_dir, f))
    except Exception as e:
        print(f"Error limpiando backups: {e}")

def iniciar_scheduler():
    """
    Corre el scheduler en un hilo separado.
    Programa backup automático a las 8:00 AM de lunes a viernes.
    """
    from app.services.auditoria_service import rotar_logs_y_vacuum

    schedule.every().monday.at("08:00").do(hacer_backup, motivo="automatico")
    schedule.every().tuesday.at("08:00").do(hacer_backup, motivo="automatico")
    schedule.every().wednesday.at("08:00").do(hacer_backup, motivo="automatico")
    schedule.every().thursday.at("08:00").do(hacer_backup, motivo="automatico")
    schedule.every().friday.at("08:00").do(hacer_backup, motivo="automatico")
    
    # Rotación diaria de logs y optimización
    schedule.every().day.at("03:00").do(rotar_logs_y_vacuum)


    def loop():
        while True:
            schedule.run_pending()
            time.sleep(30)

    t = threading.Thread(target=loop, daemon=True)
    t.start()