import pytest
from fastapi import status
from app.database import lab_config
from app.models.abastecedor import Abastecedor

@pytest.fixture(name="lab_client")
def lab_client_fixture(db_session):
    # Creamos una sesión de base de datos separada para el modo laboratorio
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.database import Base, get_db
    from app.dependencies import get_current_user
    from app.models.usuario import Usuario
    from app.main import app

    engine_lab = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocalLab = sessionmaker(autocommit=False, autoflush=False, bind=engine_lab)
    Base.metadata.create_all(bind=engine_lab)
    db_lab = TestingSessionLocalLab()

    # Sembrar el usuario administrador en la base de datos de laboratorio para pasar la autenticación
    from app.auth_utils import get_password_hash
    test_user_lab = Usuario(id=1, username="admin", hashed_password=get_password_hash("admin123"))
    db_lab.add(test_user_lab)
    
    # Sembrar categorías en la base de datos de laboratorio
    from app.models.categoria import Categoria
    cat_a = Categoria(id=1, codigo="A", nombre="Cadena de frío / Alto riesgo sanitario", modulos=4, descripcion="Carnes rojas")
    db_lab.add(cat_a)
    
    db_lab.commit()

    # Sobrescribir get_db dinámicamente según el estado del modo laboratorio
    def custom_get_db():
        from app.database import lab_config
        if lab_config.modo_laboratorio:
            try:
                yield db_lab
            finally:
                pass
        else:
            try:
                yield db_session
            finally:
                pass

    # Reusar el override de get_current_user
    def override_get_current_user():
        from app.database import lab_config
        # Buscar en la sesión correspondiente
        current_db = db_lab if lab_config.modo_laboratorio else db_session
        user = current_db.query(Usuario).filter(Usuario.username == "admin").first()
        return user

    app.dependency_overrides[get_db] = custom_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user
    
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        yield c
        
    app.dependency_overrides.clear()
    db_lab.close()
    Base.metadata.drop_all(bind=engine_lab)

def test_modo_laboratorio_isolation(lab_client, db_session):
    # 1. Por defecto, el modo laboratorio debe estar apagado
    assert lab_config.modo_laboratorio is False

    # 2. Creamos un abastecedor en el modo normal (producción)
    ab_normal = Abastecedor(
        razon_social="Abastecedor Real S.A.",
        titular="Carlos Slim",
        cuit="20999999999",
        categoria_id=1,
        estado="activo"
    )
    db_session.add(ab_normal)
    db_session.commit()
    db_session.refresh(ab_normal)
    
    # 3. Activamos el Modo Laboratorio mediante la API
    response = lab_client.put("/api/configuracion/modo-laboratorio", json={"modo_laboratorio": True})
    assert response.status_code == status.HTTP_200_OK
    assert lab_config.modo_laboratorio is True

    # 4. En modo laboratorio, el abastecedor de producción no debería existir
    response_list = lab_client.get("/abastecedores/")
    assert response_list.status_code == status.HTTP_200_OK
    abastecedores_lab = response_list.json()
    assert not any(ab["razon_social"] == "Abastecedor Real S.A." for ab in abastecedores_lab)

    # 5. Creamos un abastecedor en Modo Laboratorio usando la API
    response_create = lab_client.post("/abastecedores/", json={
        "razon_social": "Abastecedor de Laboratorio S.A.",
        "titular": "Frankenstein",
        "cuit": "20888888888",
        "categoria_ids": [1],
        "estado": "activo"
    })
    assert response_create.status_code == status.HTTP_201_CREATED

    # 6. Desactivamos el Modo Laboratorio mediante la API
    response_off = lab_client.put("/api/configuracion/modo-laboratorio", json={"modo_laboratorio": False})
    assert response_off.status_code == status.HTTP_200_OK
    assert lab_config.modo_laboratorio is False

    # 7. Verificamos que volvimos a producción y el abastecedor real está ahí, pero el de laboratorio no
    response_list_prod = lab_client.get("/abastecedores/")
    abastecedores_prod = response_list_prod.json()
    assert any(ab["razon_social"] == "Abastecedor Real S.A." for ab in abastecedores_prod)
    assert not any(ab["razon_social"] == "Abastecedor de Laboratorio S.A." for ab in abastecedores_prod)
