from datetime import date
from app.services.cobro_service import get_parametro_vigente

def test_parametro_vigente_overlap_same_day(client, db_session):
    # 1. El parámetro inicial (id=1) tiene valor_modulo=1000.0, vigencia_desde=2024-01-01, vigencia_hasta=None
    
    # 2. Actualizamos el parámetro hoy (crea un nuevo parámetro y cierra el anterior fijando vigencia_hasta = hoy)
    response = client.post("/parametros/", json={
        "valor_modulo": 2500.0,
        "motivo": "Aumento por inflación"
    })
    assert response.status_code == 200
    nuevo_param = response.json()
    assert nuevo_param["valor_modulo"] == 2500.0
    
    # 3. Consultamos el parámetro vigente para HOY
    param_vigente = get_parametro_vigente(db_session, date.today())
    
    # El parámetro devuelto para HOY debería ser el NUEVO (2500.0), no el viejo (1000.0)
    assert float(param_vigente.valor_modulo) == 2500.0
