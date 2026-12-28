import os
from fastapi import APIRouter, Depends, HTTPException, status, Request, Form, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.usuario import Usuario
from app.auth_utils import verify_password, create_access_token, COOKIE_SECURE
request = Request 

router = APIRouter(tags=["auth"])

@router.get("/login")
def login_page(request: Request, db: Session = Depends(get_db)):
    from app.main import render, ROOT_PATH
    if db.query(Usuario).count() == 0:
        return RedirectResponse(url=f"{ROOT_PATH}/setup" if ROOT_PATH else "/setup", status_code=status.HTTP_302_FOUND)
    return render("login.html", {"request": request})

@router.post("/login")
def login(
    request: Request,
    response: Response,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    from app.main import render # <-- Importación local aquí
    
    # Permitir buscar por nombre de usuario o por email
    user = db.query(Usuario).filter(
        (Usuario.username == username) | (Usuario.email == username)
    ).first()
    
    if not user or not verify_password(password, user.hashed_password):
        return render("login.html", {"error": "Usuario o contraseña incorrectos", "request": request})
    
    # Crear token
    access_token = create_access_token(data={"sub": user.username})
    
    # Redirigir al dashboard y setear la cookie
    from app.main import ROOT_PATH
    redirect = RedirectResponse(url=f"{ROOT_PATH}/" if ROOT_PATH else "/", status_code=status.HTTP_302_FOUND)
    redirect.set_cookie(
        key="access_token", 
        value=f"Bearer {access_token}", 
        httponly=True, 
        samesite="lax",
        secure=COOKIE_SECURE,
        max_age=28800 # 8 horas en segundos
    )

    return redirect

@router.get("/logout")
def logout():
    from app.main import ROOT_PATH
    redirect = RedirectResponse(url=f"{ROOT_PATH}/login" if ROOT_PATH else "/login", status_code=status.HTTP_302_FOUND)
    redirect.delete_cookie(key="access_token")
    return redirect

@router.get("/setup")
def setup_page(request: Request, db: Session = Depends(get_db)):
    from app.main import render, ROOT_PATH
    if db.query(Usuario).count() > 0:
        return RedirectResponse(url=f"{ROOT_PATH}/login" if ROOT_PATH else "/login", status_code=status.HTTP_302_FOUND)
    return render("setup.html", {"request": request})

@router.post("/setup")
def setup(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db)
):
    from app.main import render, ROOT_PATH
    from app.auth_utils import get_password_hash
    
    if db.query(Usuario).count() > 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El sistema ya ha sido configurado previamente."
        )
        
    try:
        user = Usuario(
            username=email,
            email=email,
            hashed_password=get_password_hash(password),
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        
        access_token = create_access_token(data={"sub": user.username})
        
        redirect = RedirectResponse(url=f"{ROOT_PATH}/" if ROOT_PATH else "/", status_code=status.HTTP_302_FOUND)
        redirect.set_cookie(
            key="access_token", 
            value=f"Bearer {access_token}", 
            httponly=True, 
            samesite="lax",
            secure=COOKIE_SECURE,
            max_age=28800
        )
        return redirect
    except Exception as e:
        db.rollback()
        return render("setup.html", {"error": f"Error al configurar la cuenta: {str(e)}", "request": request})