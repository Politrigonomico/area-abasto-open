import os
from fastapi import Request, Depends, HTTPException, status, Cookie
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth_utils import SECRET_KEY, ALGORITHM
from app.models.usuario import Usuario

# Prefijo de ruta para el proxy reverso Nginx (/abasto)
ROOT_PATH = "/abasto"

async def get_current_user(request: Request, access_token: str = Cookie(None), db: Session = Depends(get_db)):
    """
    Verifica si existe una cookie de sesión válida.
    Si no existe o es inválida, redirige al login para páginas HTML,
    o retorna 401 Unauthorized para llamadas de API/AJAX.
    """
    # Si no hay usuarios en la base de datos, forzar la redirección a /setup
    if db.query(Usuario).count() == 0:
        setup_url = f"{ROOT_PATH}/setup" if ROOT_PATH else "/setup"
        if "text/html" in request.headers.get("accept", ""):
            raise HTTPException(
                status_code=status.HTTP_307_TEMPORARY_REDIRECT,
                headers={"Location": setup_url}
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Configuración inicial requerida. Por favor, acceda a /setup."
        )

    login_url = f"{ROOT_PATH}/login" if ROOT_PATH else "/login"
    
    def raise_unauthorized():
        # Si la solicitud espera HTML (navegación del navegador), redirige
        if "text/html" in request.headers.get("accept", ""):
            raise HTTPException(
                status_code=status.HTTP_307_TEMPORARY_REDIRECT,
                headers={"Location": login_url}
            )
        # Para APIs y llamadas AJAX, retorna 401
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión expirada o no autorizada. Por favor, inicie sesión nuevamente."
        )

    if not access_token:
        raise_unauthorized()
    
    try:
        # El token se guarda como "Bearer <token>"
        token = access_token.split(" ")[1]
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise_unauthorized()
    except (JWTError, IndexError):
        raise_unauthorized()
        
    user = db.query(Usuario).filter(Usuario.username == username).first()
    if user is None:
        raise_unauthorized()
    return user
