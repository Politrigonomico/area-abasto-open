from fastapi import status
from app.models.abastecedor import Abastecedor
from app.models.abastecedor_categoria import AbastecedorCategoria

def test_delete_categoria_in_use_by_abastecedor_legacy(client, db_session):
    # Crear un abastecedor usando la relación legacy (categoria_id)
    ab = Abastecedor(
        razon_social="Test Abastecedor Legacy",
        titular="Juan Perez",
        cuit="20123456789",
        categoria_id=1,  # Categoria A
        estado="activo"
    )
    db_session.add(ab)
    db_session.commit()

    # Intentar eliminar la categoría A (id=1)
    response = client.delete("/categorias/1")
    assert response.status_code == status.HTTP_409_CONFLICT
    assert "No podés eliminar" in response.json()["detail"]


def test_delete_categoria_in_use_by_abastecedor_relation(client, db_session):
    # Crear un abastecedor
    ab = Abastecedor(
        razon_social="Test Abastecedor Relation",
        titular="Maria Lopez",
        cuit="27123456789",
        categoria_id=None,
        estado="activo"
    )
    db_session.add(ab)
    db_session.flush()

    # Asociar con Categoría B (id=2) a través de la tabla intermedia
    rel = AbastecedorCategoria(abastecedor_id=ab.id, categoria_id=2)
    db_session.add(rel)
    db_session.commit()

    # Intentar eliminar la categoría B (id=2)
    # Esto debería dar 409 CONFLICT porque la categoría está asignada a un abastecedor
    response = client.delete("/categorias/2")
    assert response.status_code == status.HTTP_409_CONFLICT
    assert "No podés eliminar" in response.json()["detail"]
