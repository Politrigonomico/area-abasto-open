import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.database import Base, get_db
from app.dependencies import get_current_user
from app.models.usuario import Usuario
from app.models.categoria import Categoria
from app.models.parametro import Parametro
from datetime import date
from app.auth_utils import get_password_hash

# Utilizar SQLite en memoria para las pruebas
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

@pytest.fixture(name="db_session")
def db_session_fixture():
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    
    db = TestingSessionLocal()
    try:
        # Seed inicial mínimo para las pruebas
        test_user = Usuario(id=1, username="admin", hashed_password=get_password_hash("admin123"))
        db.add(test_user)
        
        # Seed de categorías por defecto
        cat_a = Categoria(id=1, codigo="A", nombre="Cadena de frío / Alto riesgo sanitario", modulos=4, descripcion="Carnes rojas")
        cat_b = Categoria(id=2, codigo="B", nombre="Frescos y bebidas", modulos=3, descripcion="Frutas")
        db.add_all([cat_a, cat_b])
        
        # Seed de parámetro inicial
        param = Parametro(id=1, valor_modulo=1000.0, vigencia_desde=date(2024, 1, 1), vigencia_hasta=None, motivo="Inicial")
        db.add(param)
        
        db.commit()
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)

@pytest.fixture(name="client")
def client_fixture(db_session):
    # Override de get_db para usar la sesión de pruebas
    def override_get_db():
        try:
            yield db_session
        finally:
            pass
            
    # Override de get_current_user para autenticar automáticamente
    def override_get_current_user():
        user = db_session.query(Usuario).filter(Usuario.username == "admin").first()
        return user

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user
    
    with TestClient(app) as c:
        yield c
        
    app.dependency_overrides.clear()
