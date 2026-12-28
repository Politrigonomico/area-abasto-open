from sqlalchemy import Column, Integer, String, Text, DateTime
from sqlalchemy.sql import func
from app.database import Base

class LogAuditoria(Base):
    """
    Tabla nativa para auditar acciones críticas del sistema,
    permitiendo registrar el usuario ejecutor y detalles del cambio.
    Los logs se conservan durante una semana antes de eliminarse.
    """
    __tablename__ = "logs_auditoria"

    id          = Column(Integer, primary_key=True, index=True)
    username    = Column(String, nullable=False, index=True)
    accion      = Column(String, nullable=False)
    descripcion = Column(Text, nullable=False)
    created_at  = Column(DateTime, server_default=func.now(), index=True)
