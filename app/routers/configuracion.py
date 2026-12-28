from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
import threading

from app.database import get_db, lab_config, inicializar_db_test, desactivar_db_test
from app.dependencies import get_current_user
from app.models.usuario import Usuario
from app.models.numero_recibo import NumeroRecibo
from app.models.log_auditoria import LogAuditoria
from app.models.configuracion_smtp import ConfiguracionSMTP
from app.services.auditoria_service import registrar_log_auditoria

router = APIRouter(prefix="/api/configuracion", tags=["Configuración"])

class ModoLaboratorioUpdate(BaseModel):
    modo_laboratorio: bool

class CorrelativoUpdate(BaseModel):
    nuevo_numero: int

@router.put("/modo-laboratorio")
def update_modo_laboratorio(
    data: ModoLaboratorioUpdate,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user)
):
    try:
        old_state = lab_config.modo_laboratorio
        new_state = data.modo_laboratorio
        
        if new_state == old_state:
            return {
                "status": "success",
                "modo_laboratorio": new_state,
                "mensaje": f"El modo laboratorio ya se encuentra {'activado' if new_state else 'desactivado'}."
            }

        if new_state:
            # Activar modo laboratorio
            inicializar_db_test()
            lab_config.modo_laboratorio = True
            
            # Registrar auditoría en la base de datos de pruebas inicializada
            db_test = lab_config.SessionLocalTest()
            try:
                registrar_log_auditoria(
                    db_test, 
                    user.username, 
                    "MODO_LABORATORIO", 
                    "Modo laboratorio activado. Entorno de pruebas iniciado."
                )
                db_test.commit()
            finally:
                db_test.close()
                
            return {
                "status": "success", 
                "modo_laboratorio": True, 
                "mensaje": "Modo laboratorio activado correctamente."
            }
        else:
            # Desactivar modo laboratorio
            lab_config.modo_laboratorio = False
            
            # Nota: Al desactivar, el archivo de pruebas se borra por completo,
            # así que registramos la acción en la base de datos real (producción)
            registrar_log_auditoria(
                db, 
                user.username, 
                "MODO_LABORATORIO", 
                "Modo laboratorio desactivado. La base de datos de pruebas fue eliminada."
            )
            db.commit()
            
            # Lanzamos la limpieza física en un hilo separado
            threading.Thread(target=desactivar_db_test, daemon=True).start()
            
            return {
                "status": "success", 
                "modo_laboratorio": False, 
                "mensaje": "Modo laboratorio desactivado. La base de datos de pruebas se eliminará en breve."
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al cambiar el modo laboratorio: {str(e)}")

@router.get("/modo-laboratorio")
def get_modo_laboratorio():
    return {"modo_laboratorio": lab_config.modo_laboratorio}

@router.get("/correlativo")
def get_correlativo(db: Session = Depends(get_db)):
    contador = db.query(NumeroRecibo).filter(NumeroRecibo.id == 1).first()
    if not contador:
        # Inicialización segura
        contador = NumeroRecibo(id=1, ultimo=1499)
        db.add(contador)
        db.commit()
        db.refresh(contador)
    return {"proximo": contador.ultimo + 1}

@router.put("/correlativo")
def actualizar_correlativo(
    data: CorrelativoUpdate,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user)
):
    if data.nuevo_numero <= 0:
        raise HTTPException(status_code=400, detail="El número de recibo debe ser mayor a cero")
        
    contador = db.query(NumeroRecibo).filter(NumeroRecibo.id == 1).first()
    if not contador:
        contador = NumeroRecibo(id=1, ultimo=1499)
        db.add(contador)
        db.commit()
        db.refresh(contador)
        
    old_next = contador.ultimo + 1
    new_next = data.nuevo_numero
    
    # El valor interno 'ultimo' es el último emitido, por lo que el próximo a emitir es ultimo + 1.
    # Ajustamos 'ultimo' a nuevo_numero - 1.
    contador.ultimo = new_next - 1
    
    registrar_log_auditoria(
        db,
        user.username,
        "AJUSTE_CORRELATIVO",
        f"Se ajustó manualmente el próximo número de recibo de {old_next} a {new_next}."
    )
    db.commit()
    return {
        "status": "success",
        "mensaje": f"Contador alineado. Próxima boleta a emitir: {new_next}"
    }

@router.get("/logs-auditoria")
def get_logs_auditoria(db: Session = Depends(get_db), user: Usuario = Depends(get_current_user)):
    # Retorna los últimos 50 registros de auditoría ordenados por fecha descendente
    logs = db.query(LogAuditoria).order_by(LogAuditoria.created_at.desc()).limit(50).all()
    return logs

class SMTPConfigUpdate(BaseModel):
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str

@router.get("/smtp")
def get_smtp(db: Session = Depends(get_db), user: Usuario = Depends(get_current_user)):
    conf = db.query(ConfiguracionSMTP).first()
    if not conf:
        return {
            "smtp_host": "smtp.office365.com",
            "smtp_port": 587,
            "smtp_user": "",
            "smtp_password": ""
        }
    return {
        "smtp_host": conf.smtp_host,
        "smtp_port": conf.smtp_port,
        "smtp_user": conf.smtp_user or "",
        "smtp_password": conf.smtp_password or ""
    }

@router.put("/smtp")
def update_smtp(
    data: SMTPConfigUpdate,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user)
):
    conf = db.query(ConfiguracionSMTP).first()
    if not conf:
        conf = ConfiguracionSMTP()
        db.add(conf)
        db.flush()
        
    conf.smtp_host = data.smtp_host.strip()
    conf.smtp_port = data.smtp_port
    conf.smtp_user = data.smtp_user.strip()
    conf.smtp_password = data.smtp_password.strip()
    
    registrar_log_auditoria(
        db,
        user.username,
        "CONFIGURAR_SMTP",
        f"Se actualizó la configuración de correo emisor a {conf.smtp_user} (Host: {conf.smtp_host}:{conf.smtp_port})."
    )
    db.commit()
    return {"status": "success", "mensaje": "Configuración de correo actualizada correctamente."}
