import os
import sys
from io import BytesIO
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image as RLImage
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT

from app.database import get_db
from app.models import Abastecedor, Categoria
from app.models.abastecedor_categoria import AbastecedorCategoria
from app.schemas.abastecedor import AbastecedorCreate, AbastecedorUpdate, AbastecedorOut, AbastecedorConSaldo
from app.services.cobro_service import get_saldo_abastecedor
from app.dependencies import get_current_user
from app.models.usuario import Usuario
from app.services.auditoria_service import registrar_log_auditoria

router = APIRouter(prefix="/abastecedores", tags=["Abastecedores"])

# --- Lógica de agrupamiento de períodos ---
def _formatear_periodos_agrupados(periodos):
    if not periodos: return "—"
    periodos_list = list(periodos)
    periodos_list.sort()
    
    def a_meses_totales(p):
        try:
            anio, mes = map(int, p.split('-'))
            return anio * 12 + (mes - 1)
        except:
            return 0
    
    grupos = []
    if periodos_list:
        actual = [periodos_list[0]]
        for i in range(1, len(periodos_list)):
            if a_meses_totales(periodos_list[i]) == a_meses_totales(periodos_list[i-1]) + 1:
                actual.append(periodos_list[i])
            else:
                grupos.append(actual)
                actual = [periodos_list[i]]
        grupos.append(actual)
    
    res = [f"{g[0]} hasta {g[-1]}" if len(g) > 1 else g[0] for g in grupos]
    return ", ".join(res)
# ------------------------------------------

def abastecedor_to_dict(ab: Abastecedor, db: Session) -> dict:
    relaciones = db.query(AbastecedorCategoria).filter_by(abastecedor_id=ab.id).all()
    d = {c.name: getattr(ab, c.name) for c in ab.__table__.columns}
    d['categoria_ids'] = [r.categoria_id for r in relaciones]
    return d

@router.get("/", response_model=list[AbastecedorOut])
def listar(
    estado:       str = Query(None),
    categoria_id: int = Query(None),
    buscar:       str = Query(None),
    db: Session = Depends(get_db)
):
    q = db.query(Abastecedor)
    if estado:
        q = q.filter_by(estado=estado)
    if categoria_id:
        q = q.join(AbastecedorCategoria).filter(
            AbastecedorCategoria.categoria_id == categoria_id
        )
    if buscar:
        q = q.filter(
            Abastecedor.razon_social.ilike(f"%{buscar}%") |
            Abastecedor.titular.ilike(f"%{buscar}%") |
            Abastecedor.patente.ilike(f"%{buscar}%")
        )
    abs_ = q.order_by(Abastecedor.razon_social).all()
    return [AbastecedorOut(**abastecedor_to_dict(ab, db)) for ab in abs_]

@router.get("/{id}", response_model=AbastecedorConSaldo)
def obtener(id: int, db: Session = Depends(get_db)):
    ab = db.get(Abastecedor, id)
    if not ab:
        raise HTTPException(404, "Abastecedor no encontrado")
    saldo  = get_saldo_abastecedor(db, id)
    d      = abastecedor_to_dict(ab, db)
    result = AbastecedorConSaldo(**d)
    result.saldo             = saldo["saldo"]
    result.meses_adeudados   = saldo["meses_adeudados"]
    result.periodos_deudores = saldo["periodos_deudores"]
    return result

@router.post("/", response_model=AbastecedorOut, status_code=201)
def crear(
    data: AbastecedorCreate, 
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user)
):
    if not data.categoria_ids:
        raise HTTPException(400, "Asigná al menos una categoría")
    for cid in data.categoria_ids:
        if not db.get(Categoria, cid):
            raise HTTPException(400, f"Categoría {cid} no encontrada")
    if data.cuit and db.query(Abastecedor).filter_by(cuit=data.cuit).first():
        raise HTTPException(400, "Ya existe un abastecedor con ese CUIT")

    datos = data.model_dump(exclude={"categoria_ids"})
    datos["categoria_id"] = data.categoria_ids[0]  # legacy: guardar la primera
    ab = Abastecedor(**datos)
    db.add(ab)
    db.flush()

    for cid in data.categoria_ids:
        db.add(AbastecedorCategoria(abastecedor_id=ab.id, categoria_id=cid))

    registrar_log_auditoria(
        db,
        user.username,
        "CREAR_ABASTECEDOR",
        f"Se registró un nuevo abastecedor: {ab.razon_social} (CUIT: {ab.cuit or '—'}, Patente: {ab.patente or '—'})."
    )

    db.commit()
    db.refresh(ab)
    return AbastecedorOut(**abastecedor_to_dict(ab, db))

@router.put("/{id}", response_model=AbastecedorOut)
def editar(
    id: int, 
    data: AbastecedorUpdate, 
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user)
):
    ab = db.get(Abastecedor, id)
    if not ab:
        raise HTTPException(404, "Abastecedor no encontrado")

    datos = data.model_dump(exclude_unset=True, exclude={"categoria_ids"})
    for campo, valor in datos.items():
        setattr(ab, campo, valor)

    if data.categoria_ids is not None:
        if not data.categoria_ids:
            raise HTTPException(400, "Asigná al menos una categoría")
        for cid in data.categoria_ids:
            if not db.get(Categoria, cid):
                raise HTTPException(400, f"Categoría {cid} no encontrada")
        db.query(AbastecedorCategoria).filter_by(abastecedor_id=id).delete()
        for cid in data.categoria_ids:
            db.add(AbastecedorCategoria(abastecedor_id=id, categoria_id=cid))
        ab.categoria_id = data.categoria_ids[0]  # legacy

    registrar_log_auditoria(
        db,
        user.username,
        "MODIFICAR_ABASTECEDOR",
        f"Se modificaron los datos del abastecedor: {ab.razon_social} (ID: {ab.id})."
    )

    db.commit()
    db.refresh(ab)
    return AbastecedorOut(**abastecedor_to_dict(ab, db))

@router.delete("/{id}", status_code=204)
def eliminar(
    id: int, 
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user)
):
    ab = db.get(Abastecedor, id)
    if not ab:
        raise HTTPException(404, "Abastecedor no encontrado")
    
    razon_social = ab.razon_social
    cuit = ab.cuit
    db.delete(ab)
    
    registrar_log_auditoria(
        db,
        user.username,
        "ELIMINAR_ABASTECEDOR",
        f"Se eliminó el abastecedor: {razon_social} (ID: {id}, CUIT: {cuit or '—'})."
    )
    db.commit()

# --- NUEVO ENDPOINT: FICHA PDF ---
@router.get("/{id}/ficha-pdf")
def descargar_ficha_pdf(id: int, db: Session = Depends(get_db)):
    ab = db.get(Abastecedor, id)
    if not ab:
        raise HTTPException(404, "Abastecedor no encontrado")

    saldo_info = get_saldo_abastecedor(db, id)
    
    # Obtener categorías formateadas
    relaciones = db.query(AbastecedorCategoria).filter_by(abastecedor_id=ab.id).all()
    codigos_cats = " - ".join(sorted(r.categoria.codigo for r in relaciones)) if relaciones else "Sin categoría asignada"

    # Preparar el entorno PDF
    if getattr(sys, 'frozen', False):
        logo_path = os.path.join(sys._MEIPASS, 'static', 'img', 'logo.png')
    else:
        logo_path = os.path.join('static', 'img', 'logo.png')

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=15*mm, rightMargin=15*mm,
        topMargin=15*mm, bottomMargin=15*mm
    )

    # Colores institucionales
    AZUL_OSCURO  = colors.HexColor('#1a3a5c')
    GRIS_BORDE   = colors.HexColor('#e2e8f0')
    GRIS_FONDO   = colors.HexColor('#f8fafc')
    NEGRO_TEXTO  = colors.HexColor('#1e293b')
    ROJO_TEXTO   = colors.HexColor('#dc2626')
    VERDE_TEXTO  = colors.HexColor('#16a34a')
    BLANCO       = colors.white

    # Estilos
    def estilo(nombre, **kwargs):
        base = {'fontName': 'Helvetica', 'fontSize': 10, 'textColor': NEGRO_TEXTO, 'leading': 14}
        base.update(kwargs)
        return ParagraphStyle(nombre, **base)

    s_lbl = estilo('lbl', fontName='Helvetica-Bold', textColor=colors.HexColor('#64748b'))
    s_val = estilo('val', fontName='Helvetica', fontSize=11)
    s_val_bold = estilo('val_bold', fontName='Helvetica-Bold', fontSize=12)
    s_titulo_seccion = estilo('ts', fontName='Helvetica-Bold', fontSize=14, textColor=AZUL_OSCURO, spaceAfter=8)

    elementos = []

    # 1. Encabezado
    logo_cell = [RLImage(logo_path, width=15*mm, height=15*mm)] if os.path.exists(logo_path) else [Paragraph('', estilo('x'))]
    
    enc_izq = Table([[
        logo_cell[0],
        Paragraph(f"<b>Comuna de Fighiera</b><br/><font size=9 color='#93c5fd'>Área de Abasto</font>",
            estilo('th', fontSize=16, fontName='Helvetica-Bold', textColor=BLANCO, leading=20))
    ]], colWidths=[20*mm, 80*mm])
    enc_izq.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE'), ('LEFTPADDING', (1,0), (1,0), 8)]))

    enc_der = Table([[
        Paragraph("Ficha de Abastecedor", estilo('pl', fontSize=14, fontName='Helvetica-Bold', textColor=BLANCO, alignment=TA_RIGHT, leading=18)),
    ]], colWidths=[75*mm])
    enc_der.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE')]))

    enc_table = Table([[enc_izq, enc_der]], colWidths=[105*mm, 75*mm])
    enc_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), AZUL_OSCURO),
        ('PADDING', (0,0), (-1,-1), 12),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))
    elementos.append(enc_table)
    elementos.append(Spacer(1, 8*mm))

    # Estilo base para las tablas de datos
    estilo_tabla_datos = TableStyle([
        ('BACKGROUND', (0,0), (0,-1), GRIS_FONDO),
        ('PADDING', (0,0), (-1,-1), 8),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BOX', (0,0), (-1,-1), 0.5, GRIS_BORDE),
        ('INNERGRID', (0,0), (-1,-1), 0.5, GRIS_BORDE),
    ])

    # 2. Datos Comerciales
    elementos.append(Paragraph("Datos Comerciales", s_titulo_seccion))
    data_com = [
        [Paragraph("Razón Social:", s_lbl), Paragraph(ab.razon_social, s_val_bold)],
        [Paragraph("Titular:", s_lbl), Paragraph(ab.titular or "—", s_val)],
        [Paragraph("CUIT:", s_lbl), Paragraph(ab.cuit or "—", s_val)],
        [Paragraph("Categoría(s):", s_lbl), Paragraph(codigos_cats, s_val)],
        [Paragraph("Estado:", s_lbl), Paragraph(ab.estado.upper(), s_val)]
    ]
    t_com = Table(data_com, colWidths=[40*mm, 140*mm])
    t_com.setStyle(estilo_tabla_datos)
    elementos.append(t_com)
    elementos.append(Spacer(1, 6*mm))

    # 3. Datos de Contacto
    elementos.append(Paragraph("Datos de Contacto", s_titulo_seccion))
    data_con = [
        [Paragraph("Tel. Principal:", s_lbl), Paragraph(ab.telefono_principal or "—", s_val)],
        [Paragraph("Tel. Alternativo:", s_lbl), Paragraph(ab.telefono_alternativo or "—", s_val)],
        [Paragraph("Email:", s_lbl), Paragraph(ab.email or "—", s_val)],
        [Paragraph("Domicilio:", s_lbl), Paragraph(ab.domicilio or "—", s_val)],
        [Paragraph("Ubicación:", s_lbl), Paragraph(f"{ab.localidad or '—'}, {ab.provincia or '—'}", s_val)]
    ]
    t_con = Table(data_con, colWidths=[40*mm, 140*mm])
    t_con.setStyle(estilo_tabla_datos)
    elementos.append(t_con)
    elementos.append(Spacer(1, 6*mm))

    # 4. Datos del Vehículo
    elementos.append(Paragraph("Datos del Vehículo", s_titulo_seccion))
    data_veh = [
        [Paragraph("Dominio (Patente):", s_lbl), Paragraph(ab.patente or "—", s_val_bold)],
        [Paragraph("Descripción:", s_lbl), Paragraph(ab.descripcion_vehiculo or "—", s_val)],
        [Paragraph("Observaciones:", s_lbl), Paragraph(ab.observaciones or "—", s_val)]
    ]
    t_veh = Table(data_veh, colWidths=[40*mm, 140*mm])
    t_veh.setStyle(estilo_tabla_datos)
    elementos.append(t_veh)
    elementos.append(Spacer(1, 10*mm))

    # 5. Estado de Cuenta Corriente
    elementos.append(Paragraph("Estado de Cuenta Corriente", s_titulo_seccion))
    
    saldo = saldo_info["saldo"]
    meses = saldo_info["meses_adeudados"]
    periodos_str = _formatear_periodos_agrupados(saldo_info["periodos_deudores"])

    # Estilos dinámicos según deuda
    color_saldo = ROJO_TEXTO if saldo > 0 else VERDE_TEXTO
    estado_txt = "CON DEUDA" if saldo > 0 else "AL DÍA"
    s_estado = estilo('est', fontName='Helvetica-Bold', fontSize=14, textColor=color_saldo)
    s_monto = estilo('mon', fontName='Helvetica-Bold', fontSize=16, textColor=color_saldo)

    data_cc = [
        [Paragraph("Estado actual:", s_lbl), Paragraph(estado_txt, s_estado)],
        [Paragraph("Saldo Deudor:", s_lbl), Paragraph(f"${saldo:,.2f}".replace(',','X').replace('.',',').replace('X','.'), s_monto)],
    ]
    
    if saldo > 0:
        data_cc.append([Paragraph("Meses atrasados:", s_lbl), Paragraph(str(meses), s_val_bold)])
        data_cc.append([Paragraph("Períodos adeudados:", s_lbl), Paragraph(periodos_str, s_val)])

    t_cc = Table(data_cc, colWidths=[40*mm, 140*mm])
    estilo_cc = TableStyle([
        ('BACKGROUND', (0,0), (0,-1), GRIS_FONDO),
        ('PADDING', (0,0), (-1,-1), 10),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BOX', (0,0), (-1,-1), 1.5, color_saldo), # Borde grueso del color del estado
        ('INNERGRID', (0,0), (-1,-1), 0.5, GRIS_BORDE),
    ])
    t_cc.setStyle(estilo_cc)
    elementos.append(t_cc)

    # Pie de página
    elementos.append(Spacer(1, 15*mm))
    elementos.append(Paragraph(f"Ficha generada el {datetime.now().strftime('%d/%m/%Y a las %H:%M')} — Sistema de Abasto Comuna de Fighiera", 
                               estilo('pie', fontSize=8, textColor=colors.gray, alignment=TA_CENTER)))

    doc.build(elementos)
    buffer.seek(0)

    filename = f"Ficha_Abastecedor_{ab.id}_{ab.razon_social.replace(' ', '_')}.pdf"
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename={filename}"}
    )

@router.post("/{id}/notificar-deuda")
def notificar_deuda(
    id: int,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user)
):
    from app.services.email_service import enviar_correo
    
    ab = db.get(Abastecedor, id)
    if not ab:
        raise HTTPException(404, "Abastecedor no encontrado")
    if not ab.email:
        raise HTTPException(400, "El abastecedor no tiene un correo registrado")
        
    saldo_info = get_saldo_abastecedor(db, id)
    saldo = saldo_info["saldo"]
    if saldo <= 0:
        raise HTTPException(400, "El abastecedor no registra deudas.")
        
    periodos_str = _formatear_periodos_agrupados(saldo_info["periodos_deudores"])
    
    asunto = "Aviso de Deuda - Área de Abasto Comuna de Fighiera"
    cuerpo = f"""
    <html>
    <body style="font-family: Arial, sans-serif; color: #333; line-height: 1.6;">
        <h2 style="color: #1e3a8a;">Aviso de Deuda Pendiente</h2>
        <p>Hola <strong>{ab.titular or ab.razon_social}</strong>,</p>
        <p>Queríamos informar que la firma <strong>{ab.razon_social}</strong> registra una deuda en su cuenta corriente por un monto total de <strong>${saldo:,.2f}</strong>.</p>
        <p>Los períodos adeudados corresponden a: <strong>{periodos_str}</strong>.</p>
        <p>Por favor, acérquese a regularizar su situación. Si ya realizó el pago, por favor desestime este mensaje.</p>
        <br/>
        <hr style="border: none; border-top: 1px solid #ddd;"/>
        <p style="font-size: 0.85rem; color: #777;">Este es un mensaje automático enviado por el Sistema de Abasto de la Comuna de Fighiera.</p>
    </body>
    </html>
    """
    
    try:
        enviar_correo(ab.email, asunto, cuerpo)
        
        # Registrar en la auditoría
        registrar_log_auditoria(
            db,
            user.username,
            "NOTIFICAR_DEUDA",
            f"Se envió notificación de deuda por email a {ab.email} ({ab.razon_social}). Saldo: ${saldo:,.2f}."
        )
        return {"mensaje": f"Notificación de deuda enviada con éxito a {ab.email}"}
    except Exception as e:
        raise HTTPException(500, f"Error al enviar correo: {str(e)}")