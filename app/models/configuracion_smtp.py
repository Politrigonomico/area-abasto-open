from sqlalchemy import Column, Integer, String
from app.database import Base

class ConfiguracionSMTP(Base):
    __tablename__ = "configuracion_smtp"

    id            = Column(Integer, primary_key=True)
    smtp_host     = Column(String(255), default="smtp.office365.com")
    smtp_port     = Column(Integer, default=587)
    smtp_user     = Column(String(255), nullable=True)
    smtp_password = Column(String(255), nullable=True)
