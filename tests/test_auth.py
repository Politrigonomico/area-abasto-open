def test_login_failure_no_crash(client):
    # Enviar credenciales incorrectas para forzar el flujo de renderizar con error
    # Sin autenticación previa
    response = client.post("/login", data={
        "username": "usuario_inexistente",
        "password": "clave_incorrecta"
    })
    
    # Si tiene el NameError/bug, esto fallará con un error del servidor (500)
    # Si está bien implementado, debería devolver 200/renderizar la página con error
    assert response.status_code == 200
    assert "Usuario o contraseña incorrectos" in response.text
