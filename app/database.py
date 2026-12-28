import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

# ELIMINA la importación de Usuario si está por aquí arriba

DATABASE_URL = os.environ.get('DATABASE_URL', 'sqlite:///./abasto.db')

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False}
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# --- Configuración del Modo Laboratorio ---
class LabModeConfig:
    def __init__(self):
        self.modo_laboratorio = False
        self.engine_test = None
        self.SessionLocalTest = None

lab_config = LabModeConfig()

def obtener_ruta_db_prod() -> str:
    import sys
    db_url = os.environ.get('DATABASE_URL', '')
    if db_url.lower().startswith('sqlite:///'):
        path = db_url[10:]
        if os.name == 'nt' and len(path) >= 3 and path[0] in ('/', '\\') and path[2] == ':':
            path = path[1:]
        return os.path.abspath(path)
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), 'abasto.db')
    return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'abasto.db'))

def inicializar_db_test():
    import sys
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import NullPool
    
    prod_path = obtener_ruta_db_prod()
    db_dir = os.path.dirname(prod_path)
    test_path = os.path.join(db_dir, "abasto_test_cache.db")
    
    test_url = f"sqlite:///{test_path}"
    lab_config.engine_test = create_engine(
        test_url,
        connect_args={"check_same_thread": False},
        poolclass=NullPool
    )
    lab_config.SessionLocalTest = sessionmaker(autocommit=False, autoflush=False, bind=lab_config.engine_test)
    
    if not os.path.exists(test_path):
        from app.models import Categoria, Parametro, Abastecedor, Transaccion, LogAuditoria, ConfiguracionSMTP
        from app.models.pago_detalle import PagoDetalle
        from app.models.abastecedor_categoria import AbastecedorCategoria
        from app.models.usuario import Usuario
        from app.auth_utils import get_password_hash
        
        Base.metadata.create_all(bind=lab_config.engine_test)
        
        db = lab_config.SessionLocalTest()
        try:
            # Seed Usuario
            if db.query(Usuario).count() == 0:
                db.add(Usuario(
                    username="admin",
                    hashed_password=get_password_hash(os.environ["LAB_PASSWORD"])
                ))
            # Seed Categorias
            if db.query(Categoria).count() == 0:
                categorias = [
                    Categoria(codigo="A", nombre="Cadena de frío / Alto riesgo sanitario",
                              modulos=4, descripcion="Carnes rojas y blancas, pescados, lácteos, fiambres, pastas frescas"),
                    Categoria(codigo="B", nombre="Frescos y bebidas",
                              modulos=3, descripcion="Frutas, verduras, panificados, bebidas no alcohólicas, agua, hielo"),
                    Categoria(codigo="C", nombre="Almacén general",
                              modulos=2, descripcion="Productos envasados, limpieza, perfumería, almacén seco"),
                    Categoria(codigo="D", nombre="Golosinas y snacks",
                              modulos=1, descripcion="Golosinas, galletitas, snacks"),
                ]
                db.add_all(categorias)
            # Seed Parametros
            if db.query(Parametro).count() == 0:
                from datetime import date
                db.add(Parametro(
                    valor_modulo   = 1000.00,
                    vigencia_desde = date(2024, 1, 1),
                    motivo         = "Valor inicial del sistema"
                ))
            db.commit()
        except Exception as e:
            db.rollback()
            raise e
        finally:
            db.close()

def desactivar_db_test():
    import os
    import gc
    import time
    
    lab_config.modo_laboratorio = False
    
    # Esperar a que se liberen los recursos y se complete el ciclo de request de FastAPI
    time.sleep(1.0)
    
    if lab_config.engine_test:
        try:
            lab_config.engine_test.dispose()
        except Exception as e:
            print(f"Error al disponer del engine de pruebas: {e}")
        lab_config.engine_test = None
        lab_config.SessionLocalTest = None
        
    gc.collect()
    
    prod_path = obtener_ruta_db_prod()
    db_dir = os.path.dirname(prod_path)
    test_path = os.path.join(db_dir, "abasto_test_cache.db")
    
    if os.path.exists(test_path):
        for i in range(5):
            try:
                os.remove(test_path)
                print("Base de datos de laboratorio eliminada correctamente.")
                break
            except Exception as e:
                print(f"Intento {i+1} de eliminar db de laboratorio fallido: {e}")
                time.sleep(0.5)

def get_db():
    if lab_config.modo_laboratorio:
        if lab_config.SessionLocalTest is None:
            inicializar_db_test()
        db = lab_config.SessionLocalTest()
    else:
        db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    # --- LAS IMPORTACIONES DEBEN ESTAR AQUÍ ADENTRO ---
    from app.models import Categoria, Parametro, Abastecedor, Transaccion, LogAuditoria, ConfiguracionSMTP
    from app.models.pago_detalle import PagoDetalle
    from app.models.abastecedor_categoria import AbastecedorCategoria
    
    from app.models.usuario import Usuario # <-- AQUÍ
    from app.auth_utils import get_password_hash # <-- AQUÍ

    Base.metadata.create_all(bind=engine)

    # Migración rápida para agregar columna email a la tabla usuarios en SQLite si no existe
    try:
        with engine.begin() as conn:
            cursor = conn.execute(text("PRAGMA table_info(usuarios);"))
            columnas = [row[1] for row in cursor.fetchall()]
            if "email" not in columnas:
                conn.execute(text("ALTER TABLE usuarios ADD COLUMN email VARCHAR(255);"))
                conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS idx_usuarios_email ON usuarios(email);"))
                print("Columna 'email' agregada a la tabla 'usuarios' con índice único.")
    except Exception as e:
        print(f"Error al verificar/migrar columna email: {e}")

    db = SessionLocal()

    # --- Seed Usuario desactivado para permitir asistente de registro ---
    # if db.query(Usuario).count() == 0:
    #     db.add(Usuario(
    #         username="admin",
    #         hashed_password=get_password_hash(os.environ["LAB_PASSWORD"])
    #     ))
    #     db.commit()

    # ... (el resto de tu código para seed de categorías y parámetros) ...
    # ── Seed categorías ──────────────────────────────────────
    if db.query(Categoria).count() == 0:
        categorias = [
            Categoria(codigo="A", nombre="Cadena de frío / Alto riesgo sanitario",
                      modulos=4, descripcion="Carnes rojas y blancas, pescados, lácteos, fiambres, pastas frescas"),
            Categoria(codigo="B", nombre="Frescos y bebidas",
                      modulos=3, descripcion="Frutas, verduras, panificados, bebidas no alcohólicas, agua, hielo"),
            Categoria(codigo="C", nombre="Almacén general",
                      modulos=2, descripcion="Productos envasados, limpieza, perfumería, almacén seco"),
            Categoria(codigo="D", nombre="Golosinas y snacks",
                      modulos=1, descripcion="Golosinas, galletitas, snacks"),
        ]
        db.add_all(categorias)
        db.commit()

    # ── Seed parámetro inicial ───────────────────────────────
    if db.query(Parametro).count() == 0:
        from datetime import date
        db.add(Parametro(
            valor_modulo   = 1000.00,
            vigencia_desde = date(2024, 1, 1),
            motivo         = "Valor inicial del sistema"
        ))
        db.commit()

    # ── Migración automática: categoria_id → abastecedor_categorias ──
    # Se ejecuta una sola vez cuando la tabla nueva está vacía
    # pero ya existen abastecedores con categoria_id
    total_ab  = db.query(Abastecedor).count()
    total_rel = db.query(AbastecedorCategoria).count()

    if total_ab > 0 and total_rel == 0:
        print("Migrando categorías de abastecedores...")
        abastecedores = db.query(Abastecedor).all()
        migrados = 0
        for ab in abastecedores:
            if ab.categoria_id:
                rel = AbastecedorCategoria(
                    abastecedor_id = ab.id,
                    categoria_id   = ab.categoria_id,
                )
                db.add(rel)
                migrados += 1
        db.commit()
        print(f"Migración completa: {migrados} abastecedores migrados")




    db.close()