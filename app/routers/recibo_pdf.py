import os
import sys
from io import BytesIO

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas

from app.database import get_db

router = APIRouter(prefix="/recibo-pdf", tags=["Recibo PDF"])

AZUL_TITULO = colors.HexColor('#1a3a7c')
AZUL_LINEA  = colors.HexColor('#3a6fd8')
GRIS_BORDE  = colors.HexColor('#7a9ac0')
NEGRO       = colors.black

def _numero_formateado(n: int) -> str:
    return str(n).zfill(6)

def _numero_recibo_vigente(db: Session, pago) -> int:
    from app.models.numero_recibo import NumeroRecibo
    
    # 1. Verificamos si la transacción ya tiene el número guardado en 'comprobante'
    if getattr(pago, 'comprobante', None) and pago.comprobante.isdigit():
        return int(pago.comprobante)
        
    # 2. Si no, consultamos el contador 'ultimo' en la base de datos
    contador = db.query(NumeroRecibo).first()
    return contador.ultimo if contador else 0

def _ruta_logo() -> str:
    if getattr(sys, 'frozen', False):
        return os.path.join(sys._MEIPASS, 'static', 'img', 'logo.png')
    candidatos = [
        os.path.join('static', 'img', 'logo.png'),
        os.path.join(os.path.dirname(__file__), '..', '..', 'static', 'img', 'logo.png'),
    ]
    for p in candidatos:
        if os.path.exists(p):
            return p
    return ''

# --- LÓGICA DE CONVERSIÓN DE NÚMEROS A LETRAS ---
def _numero_a_letras(n):
    n = int(n)
    if n == 0: return 'cero'
    
    if n >= 1000000000:
        mil_millones = n // 1000000000
        resto = n % 1000000000
        p = _numero_a_letras(mil_millones)
        return p + " mil millones" + (' ' + _numero_a_letras(resto) if resto else '')

    if n >= 1000000:
        millones = n // 1000000
        resto = n % 1000000
        p = _seg(millones)
        txt_millon = " millón" if millones == 1 else " millones"
        return p + txt_millon + (' ' + _numero_a_letras(resto) if resto else '')

    if n >= 1000:
        miles = n // 1000
        resto = n % 1000
        p = 'mil' if miles == 1 else _seg(miles) + ' mil'
        return p + (' ' + _seg(resto) if resto else '')
    
    return _seg(n)

def _seg(n):
    if n >= 1000:
        return _numero_a_letras(n)
        
    unidades = ["", "un", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve"]
    especiales = ["diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve"]
    decenas = ["", "", "veinte", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta", "ochenta", "noventa"]
    centenas = ["", "cien", "doscientos", "trescientos", "cuatrocientos", "quinientos", "seiscientos", "setecientos", "ochocientos", "novecientos"]

    if n == 100: return "cien"
    if n > 100 and n < 200: 
        res = "ciento"
    else:
        res = centenas[n // 100]

    r = n % 100
    if r > 0:
        if res: res += " "
        if r < 10: res += unidades[r]
        elif r < 20: res += especiales[r - 10]
        else:
            u, d = r % 10, r // 10
            if d == 2 and u > 0: res += "veinti" + unidades[u]
            else:
                res += decenas[d]
                if u > 0: res += " y " + unidades[u]
    return res

# --- LÓGICA DE AGRUPAMIENTO DE PERIODOS ---
def _formatear_periodos_agrupados(periodos):
    if not periodos: return ""
    periodos.sort()
    
    def a_meses_totales(p):
        anio, mes = map(int, p.split('-'))
        return anio * 12 + (mes - 1)
    
    grupos, actual_grupo = [], [periodos[0]]
    for i in range(1, len(periodos)):
        if a_meses_totales(periodos[i]) == a_meses_totales(periodos[i-1]) + 1:
            actual_grupo.append(periodos[i])
        else:
            grupos.append(actual_grupo)
            actual_grupo = [periodos[i]]
    grupos.append(actual_grupo)
    
    resultado = [f"{g[0]} hasta {g[-1]}" if len(g) > 1 else g[0] for g in grupos]
    return ", ".join(resultado)

# --- DIBUJO DEL PDF ---
def _dibujar_recibo(c: canvas.Canvas, x0: float, y0: float,
                    ancho: float, alto: float,
                    datos: dict, etiqueta: str, logo_path: str):

    margen = 5 * mm
    xi = x0 + margen
    xa = x0 + ancho - margen

    c.setStrokeColor(GRIS_BORDE)
    c.setLineWidth(0.8)
    c.rect(x0, y0, ancho, alto)

    # ENCABEZADO OFICIAL FIGHIERA
    enc_h = 23 * mm
    enc_y = y0 + alto - enc_h
    c.setFillColor(colors.HexColor('#e8f0fb'))
    c.rect(x0, enc_y, ancho, enc_h, fill=1, stroke=0)

    if logo_path and os.path.exists(logo_path):
        try:
            c.drawImage(logo_path, xi, enc_y + 2.5 * mm,
                        width=18 * mm, height=18 * mm, preserveAspectRatio=True)
        except Exception:
            pass

    c.setFont('Helvetica', 7.5)
    c.setFillColor(NEGRO)
    
    inst = [
        'San Martín 1075 - S2126 AFG Fighiera',
        'Tel. 3402533508',
        'Provincia de Santa Fe',
        'E-mail: areaabastofighiera@hotmail.com',
    ]
    ty = enc_y + enc_h - 4.5 * mm
    for linea in inst:
        c.drawString(xi + 22 * mm, ty, linea)
        ty -= 3.8 * mm

    cx = x0 + ancho * 0.55
    c.setStrokeColor(GRIS_BORDE)
    c.line(cx, enc_y + 2 * mm, cx, enc_y + enc_h - 2 * mm)

    numero = _numero_formateado(datos['numero'])
    c.setFont('Helvetica-Bold', 14)
    c.setFillColor(AZUL_TITULO)
    c.drawString(cx + 5 * mm, enc_y + enc_h - 7 * mm, 'RECIBO   Nº   ' + numero)
    c.setFont('Helvetica-Bold', 11)
    c.drawString(cx + 5 * mm, enc_y + enc_h - 14 * mm, 'CONTROL ABASTO')

    c.setFont('Helvetica-Bold', 8)
    c.setFillColor(colors.HexColor('#444444'))
    c.drawRightString(xa, enc_y + 2 * mm, etiqueta)

    c.setStrokeColor(AZUL_LINEA)
    c.line(x0, enc_y, x0 + ancho, enc_y)

    # CUERPO
    FS = 10.5
    c.setFont('Helvetica', FS)
    c.setFillColor(NEGRO)

    def linea_punteada(y, desde, hasta=xa):
        c.setStrokeColor(AZUL_LINEA)
        c.setLineWidth(0.35)
        c.setDash([1, 2])
        c.line(desde, y, hasta, y)
        c.setDash([])

    cy = enc_y - 9 * mm
    c.drawString(xi, cy, 'El Señor:')
    # Sin recortes para evitar pérdida de datos
    c.drawString(xi + 18 * mm, cy, datos['razon_social'])
    linea_punteada(cy, xi + 16 * mm)

    cy = enc_y - 18 * mm
    c.drawString(xi, cy, 'en calle')
    c.drawString(xi + 16 * mm, cy, datos.get('domicilio', ''))
    c.drawRightString(xa, cy, 'Ha satisfecho la')
    linea_punteada(cy, xi + 14 * mm, xa - 30 * mm)

    cy = enc_y - 27 * mm
    en_letras = _numero_a_letras(datos['total'])
    c.drawString(xi, cy, 'suma de Pesos')
    fuente_letras = FS if len(en_letras) < 60 else FS - 2
    c.setFont('Helvetica', fuente_letras)
    c.drawString(xi + 28 * mm, cy, en_letras)
    c.setFont('Helvetica', FS)
    linea_punteada(cy, xi + 26 * mm)

    cy = enc_y - 36 * mm
    c.drawString(xi, cy, 'Por concepto de')
    c.drawString(xi + 30 * mm, cy, datos.get('concept', ''))
    linea_punteada(cy, xi + 28 * mm)

    cy = enc_y - 45 * mm
    p_str = datos.get('periodos_str', '')
    fuente_p = FS if len(p_str) < 80 else 8 
    c.setFont('Helvetica', fuente_p)
    c.drawString(xi, cy, p_str)
    c.setFont('Helvetica', FS)
    linea_punteada(cy, xi + 15 * mm)

    # PIE (Caja y Firmas)
    caja_y = y0 + 8.5 * mm
    caja_h = 12 * mm
    caja_w = 48 * mm
    c.setStrokeColor(GRIS_BORDE)
    c.setDash([])
    c.rect(xi, caja_y, caja_w, caja_h)
    
    c.setFont('Helvetica', 8)
    c.setFillColor(AZUL_TITULO)
    c.drawString(xi + 2 * mm, caja_y + caja_h - 3 * mm, 'SON $')
    
    monto_num = '{:,.2f}'.format(datos['total']).replace(',', 'X').replace('.', ',').replace('X', '.')
    monto_final = '$ ' + monto_num
    
    fs_monto = 13 if len(monto_final) < 12 else 10
    if len(monto_final) > 15: fs_monto = 8

    c.setFont('Helvetica-Bold', fs_monto)
    c.setFillColor(NEGRO)
    c.drawCentredString(xi + caja_w / 2, caja_y + 3.5 * mm, monto_final)

    firma_y = y0 + 11 * mm
    cx_sello = x0 + ancho * 0.55
    c.line(cx_sello - 15 * mm, firma_y, cx_sello + 15 * mm, firma_y)
    c.setFont('Helvetica', 8)
    c.drawCentredString(cx_sello, firma_y - 3.5 * mm, 'Sello')

    cx_firma = x0 + ancho * 0.85
    c.line(cx_firma - 15 * mm, firma_y, cx_firma + 15 * mm, firma_y)
    c.drawCentredString(cx_firma, firma_y - 3.5 * mm, 'Firma')

    c.setFont('Helvetica', 9)
    c.drawString(xi, y0 + 3.5 * mm, 'Recibido en Fighiera, el    ' + datos.get('fecha_str', ''))

@router.get("/triplicado/{pago_id}")
def recibo_triplicado(pago_id: int, db: Session = Depends(get_db)):
    from app.models.transaccion  import Transaccion
    from app.models.abastecedor  import Abastecedor
    from app.models.pago_detalle import PagoDetalle

    pago = db.get(Transaccion, pago_id)
    if not pago or pago.tipo != 'pago':
        raise HTTPException(404, "Pago no encontrado")

    ab       = db.get(Abastecedor, pago.abastecedor_id)
    detalles = db.query(PagoDetalle).filter_by(pago_id=pago_id).all()
    cargos   = [db.get(Transaccion, d.cargo_id) for d in detalles if db.get(Transaccion, d.cargo_id)]

    periodos_sorted = sorted(set(c.periodo for c in cargos if c.periodo))
    agrupados = _formatear_periodos_agrupados(periodos_sorted)
    periodos_str = 'Periodos: ' + agrupados if agrupados else ''
    concepto     = f'Cuota Abasto - {len(periodos_sorted)} periodo(s)' if periodos_sorted else (pago.descripcion or 'Pago Abasto')

    meses_es  = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
                 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']
    fecha_str = f"{pago.fecha.day} de {meses_es[pago.fecha.month - 1]} de {pago.fecha.year}"

    datos = {
        'numero':       _numero_recibo_vigente(db, pago),
        'razon_social': f"{ab.razon_social}  -  Tit: {ab.titular}",
        'domicilio':    ab.domicilio or '',
        'concept':      concepto,
        'periodos_str': periodos_str,
        'total':        float(pago.importe),
        'fecha_str':    fecha_str,
    }

    logo_path = _ruta_logo()
    buffer    = BytesIO()
    W, H      = A4
    c = canvas.Canvas(buffer, pagesize=A4)

    # Las líneas de troquel físicas (cortes de lapicera a regla) están exactamente a:
    # Corte 1: 98mm desde la parte superior (y = H - 98mm = 199mm)
    # Corte 2: 196mm desde la parte superior (y = H - 196mm = 101mm)
    y_corte1 = H - 98 * mm
    y_corte2 = H - 196 * mm

    alto       = 92 * mm
    margen_ext = 8 * mm
    recibo_w   = W - 2 * margen_ext

    # Cada recibo empieza a una distancia del troquel o borde superior correspondiente
    for i, etiqueta in enumerate(['ORIGINAL', 'DUPLICADO', 'TRIPLICADO']):
        if i == 0:
            y_superior = H
            desplazamiento = 3.5 * mm
        elif i == 1:
            y_superior = y_corte1
            desplazamiento = 5.5 * mm  # Tirar el del medio un poquito más abajo
        else:
            y_superior = y_corte2
            desplazamiento = 7.5 * mm  # Tirar el de abajo más abajo aún

        y0 = y_superior - alto - desplazamiento
        _dibujar_recibo(c, margen_ext, y0, recibo_w, alto, datos, etiqueta, logo_path)

    c.save()
    buffer.seek(0)
    return StreamingResponse(buffer, media_type='application/pdf')