import atexit
from fastapi import FastAPI, Request, Depends, HTTPException, status, Cookie
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, RedirectResponse
from jinja2 import Environment, FileSystemLoader
from jose import JWTError, jwt

from app.database import init_db, get_db
from app.routers import categorias, abastecedores, transacciones, parametros, reportes, recibo_pdf, auth, configuracion
from app.backup import hacer_backup, iniciar_scheduler
from app.dependencies import ROOT_PATH, get_current_user
from app.models.usuario import Usuario

app = FastAPI(title="Sistema de Abasto", version="1.0.0", root_path=ROOT_PATH)

class RootPathMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope["root_path"] = ROOT_PATH
        await self.app(scope, receive, send)

app.add_middleware(RootPathMiddleware)

app.mount("/static", StaticFiles(directory="static"), name="static")

jinja_env = Environment(loader=FileSystemLoader("app/templates"))

def render(template_name: str, context: dict):
    if "root_path" not in context:
        context["root_path"] = ROOT_PATH
    from app.database import lab_config
    context["modo_laboratorio"] = lab_config.modo_laboratorio
    template = jinja_env.get_template(template_name)
    return HTMLResponse(template.render(**context))


# --- Registro de Routers ---
app.include_router(auth.router) # Router para login/logout (PÚBLICO)
app.include_router(categorias.router, dependencies=[Depends(get_current_user)])
app.include_router(abastecedores.router, dependencies=[Depends(get_current_user)])
app.include_router(transacciones.router, dependencies=[Depends(get_current_user)])
app.include_router(parametros.router, dependencies=[Depends(get_current_user)])
app.include_router(reportes.router, dependencies=[Depends(get_current_user)])
app.include_router(recibo_pdf.router, dependencies=[Depends(get_current_user)])
app.include_router(configuracion.router, dependencies=[Depends(get_current_user)])

@app.on_event("startup")
def startup():
    init_db()
    hacer_backup(motivo="inicio")
    iniciar_scheduler()

@app.on_event("shutdown")
def shutdown():
    hacer_backup(motivo="cierre")

# ── Páginas HTML Protegidas ──────────────────────────────────────────
# Se añade user=Depends(get_current_user) para exigir login en cada página

@app.get("/")
def dashboard(request: Request, user: Usuario = Depends(get_current_user)):
    return render("dashboard.html", {"active": "dashboard", "usuario": user})

@app.get("/categorias-page")
def categorias_page(request: Request, user: Usuario = Depends(get_current_user)):
    return render("categorias/lista.html", {"active": "categorias", "usuario": user})

@app.get("/abastecedores")
def abastecedores_page(request: Request, user: Usuario = Depends(get_current_user)):
    return render("abastecedores/lista.html", {"active": "abastecedores", "usuario": user})

@app.get("/abastecedores/{id}/detalle")
def abastecedor_detalle(id: int, request: Request, user: Usuario = Depends(get_current_user)):
    return render("abastecedores/detalle.html", {
        "active": "abastecedores",
        "abastecedor_id": id,
        "usuario": user
    })

@app.get("/reportes/mensual")
def reporte_mensual(request: Request, user: Usuario = Depends(get_current_user)):
    return render("reportes/mensual.html", {"active": "reportes", "usuario": user})

@app.get("/parametros")
def parametros_page(request: Request, user: Usuario = Depends(get_current_user)):
    return render("parametros.html", {"active": "parametros", "usuario": user})

@app.get("/configuracion")
def configuracion_page(request: Request, user: Usuario = Depends(get_current_user)):
    return render("configuracion.html", {"active": "configuracion", "usuario": user})

@app.get("/recibo")
def recibo_page(request: Request, user: Usuario = Depends(get_current_user)):
    return render("recibo.html", {"usuario": user})

@app.get("/recibo/datos/{pago_id}")
def recibo_datos(pago_id: int, db=Depends(get_db), user: Usuario = Depends(get_current_user)):
    from app.routers.transacciones import datos_recibo
    return datos_recibo(pago_id, db)