from sqlalchemy.orm import Session
from sqlalchemy import text
from app.models.log_auditoria import LogAuditoria

def registrar_log_auditoria(db: Session, username: str, accion: str, descripcion: str):
    """
    Registra una acción de auditoría en la base de datos dentro de la transacción activa.
    No ejecuta commit(), delegando esto a la transacción del endpoint correspondiente.
    """
    try:
        log = LogAuditoria(
            username=username,
            accion=accion,
            descripcion=descripcion
        )
        db.add(log)
    except Exception as e:
        print(f"Error al agregar log de auditoría a la sesión: {e}")

def rotar_logs_y_vacuum():
    """
    Elimina los registros de auditoría con más de 7 días de antigüedad
    y ejecuta un VACUUM sobre la base de datos de producción SQLite
    para optimizar y recuperar el espacio en disco.
    Se ejecuta de madrugada en el scheduler de segundo plano.
    """
    from app.database import SessionLocal, lab_config, engine
    
    # Si el modo laboratorio está activo, no realizamos rotaciones en base de datos real
    if lab_config.modo_laboratorio:
        print("Rotación de logs ignorada: Modo Laboratorio activo.")
        return
        
    print("Iniciando rotación diaria de logs de auditoría...")
    db = SessionLocal()
    try:
        # 1. Eliminar registros antiguos
        db.execute(text("DELETE FROM logs_auditoria WHERE created_at < datetime('now', '-7 days');"))
        db.commit()
        print("Registros de auditoría con más de 7 días eliminados con éxito.")
    except Exception as e:
        db.rollback()
        print(f"Error al eliminar registros antiguos de auditoría: {e}")
    finally:
        db.close()
        
    # 2. Ejecutar VACUUM
    # SQLite no permite correr VACUUM en transacciones activas. Cerramos todo antes.
    try:
        with engine.raw_connection() as conn:
            # Desactivar temporalmente transacciones implícitas de dbapi para correr VACUUM
            conn.isolation_level = None
            with conn.cursor() as cur:
                cur.execute("VACUUM;")
        print("Comando VACUUM de base de datos ejecutado correctamente.")
    except Exception as e:
        print(f"Error al ejecutar VACUUM en base de datos: {e}")
