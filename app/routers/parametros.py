from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import date
from pydantic import BaseModel

from app.database import get_db
from app.dependencies import get_current_user
from app.models.usuario import Usuario
from app.models.parametro import Parametro
from app.services.auditoria_service import registrar_log_auditoria

router = APIRouter(prefix="/parametros", tags=["Parámetros"])

class ParametroCreate(BaseModel):
    valor_modulo: float
    motivo:       str = ""

@router.get("/")
def listar(db: Session = Depends(get_db)):
    return db.query(Parametro).order_by(Parametro.vigencia_desde.desc()).all()

@router.post("/")
def actualizar(
    data: ParametroCreate, 
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user)
):
    if data.valor_modulo <= 0:
        raise HTTPException(400, "El valor del módulo debe ser mayor a cero")

    # Cerrar el parámetro vigente
    actual = db.query(Parametro).filter(Parametro.vigencia_hasta == None).first()
    old_value_str = f"${actual.valor_modulo:,.2f}" if actual else "Ninguno"
    if actual:
        actual.vigencia_hasta = date.today()

    # Crear el nuevo
    nuevo = Parametro(
        valor_modulo   = data.valor_modulo,
        vigencia_desde = date.today(),
        vigencia_hasta = None,
        motivo         = data.motivo,
    )
    db.add(nuevo)
    
    # Registrar auditoría
    registrar_log_auditoria(
        db,
        user.username,
        "MODIFICAR_PARAMETRO",
        f"Se actualizó el valor del módulo de abasto. Valor anterior: {old_value_str} -> Nuevo valor: ${data.valor_modulo:,.2f}. Motivo: {data.motivo or 'Sin motivo detallado.'}"
    )
    
    db.commit()
    db.refresh(nuevo)
    return nuevo

@router.delete("/{id}")
def eliminar_parametro(
    id: int, 
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user)
):
    param = db.get(Parametro, id)
    if not param:
        raise HTTPException(404, "Parámetro no encontrado")
    if param.vigencia_hasta is None:
        raise HTTPException(400, "No podés eliminar el valor del módulo vigente")
        
    val_anterior = param.valor_modulo
    db.delete(param)
    
    # Registrar auditoría
    registrar_log_auditoria(
        db,
        user.username,
        "ELIMINAR_PARAMETRO",
        f"Se eliminó el parámetro histórico con ID {id} (Valor: ${val_anterior:,.2f}, Vigencia: {param.vigencia_desde} a {param.vigencia_hasta})."
    )
    
    db.commit()
    return {"mensaje": "Registro eliminado correctamente"}