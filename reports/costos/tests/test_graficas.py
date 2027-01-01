"""Gráficas y correo con imágenes incrustadas. Datos inventados."""

import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import envio  # noqa: E402
import graficas  # noqa: E402
import render_html  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n"


def dias():
    filas = []
    for d in range(1, 8):
        litros = None if d == 7 else Decimal("550")  # el 7 sin entrega registrada
        vacas = 50 if d < 5 else 40
        filas.append({
            "fecha": date(2026, 12, d),
            "vacas_ordeno": vacas,
            "litros_dia": litros,
            "litros_por_vaca": None if litros is None else litros / vacas,
            "costo_diario": Decimal("279.34"),
            "ingreso_cobrado": Decimal("2900") if d == 3 else Decimal("0"),
        })
    return filas


FILA = {"litros_minimos_finca": Decimal("416.1"), "precio_promedio_litro": Decimal("0.6713")}


MUESTRAS = [
    {"fecha_muestra": date(2026, 12, 1), "microbiologia_muestra": 8000},
    {"fecha_muestra": date(2026, 12, 9), "microbiologia_muestra": 14000},
]


CATEGORIAS = [
    {"tipo": "Ingreso", "categoria": "Venta de Leche", "monto": Decimal("13752.75")},
    {"tipo": "Ingreso", "categoria": "Venta de Hato", "monto": Decimal("4822.15")},
    {"tipo": "Egreso", "categoria": "Alimento", "monto": Decimal("5088.40")},
    {"tipo": "Egreso", "categoria": "Administracion", "monto": Decimal("3046.60")},
]


def test_graficas_png_en_orden():
    hechas = graficas.construir(dias(), FILA, MUESTRAS, CATEGORIAS)
    assert [g.cid for g in hechas] == ["litros", "por_vaca", "microbiologia", "ingresos", "egresos"]
    assert all(g.png.startswith(PNG) and len(g.png) > 5000 for g in hechas)


def test_sin_muestras_no_hay_grafica_de_microbiologia():
    assert [g.cid for g in graficas.construir(dias(), FILA, [])] == ["litros", "por_vaca"]


def test_pastel_junta_lo_pequeno_en_otras():
    partes = [(f"C{i}", 10 - i) for i in range(9)] + [("Cero", 0)]
    agrupadas = graficas.agrupar_partes(partes)
    assert len(agrupadas) == 6 and agrupadas[0] == ("C0", 10.0)
    assert agrupadas[-1] == ("Otras", float(sum(10 - i for i in range(5, 9))))


def test_sin_dias_ni_muestras_no_hay_graficas():
    assert graficas.construir([], FILA) == []


def test_sin_minimo_igual_dibuja():
    assert len(graficas.construir(dias(), {"litros_minimos_finca": None})) == 2


def test_correo_con_imagenes_incrustadas():
    hechas = graficas.construir(dias(), FILA, MUESTRAS, CATEGORIAS)
    html = render_html.cuerpo(
        finca="Finca A", titulo="Cierre de diciembre 2026",
        fila={"periodo_inicio": date(2026, 12, 1), "periodo_fin": date(2026, 12, 31),
              "precio_promedio_litro": Decimal("0.6713"), "cubre_costos": True},
        semanales=[], nota="", actualizado=datetime(2027, 1, 1, 3, tzinfo=timezone.utc),
        graficas=[(g.cid, g.titulo, g.descripcion) for g in hechas],
        finanzas={"saldo_inicio": Decimal("475"), "ingresos": Decimal("18574.90"), "egresos": Decimal("13508.70")},
    )
    assert 'src="cid:litros"' in html and 'src="cid:microbiologia"' in html
    assert "$0.6713" in html
    assert "Costo por día" not in html
    # Mismas cifras que el tablero de la app: 475 + 18,574.90 - 13,508.70.
    assert "$5,541.20" in html and "$18,574.90" in html and "$13,508.70" in html
    assert "Dinero del período" not in html
    # Leche, Calidad de leche, Dinero (finanzas y pasteles), en ese orden.
    assert html.index("cid:litros") < html.index("Calidad de leche") < html.index("cid:microbiologia") \
        < html.index("Finanzas del mes") < html.index("cid:ingresos") < html.index("cid:egresos")

    mensaje = envio.construir(
        remitente="a@ejemplo.com", para=["b@ejemplo.com"], asunto="Prueba",
        html=html, imagenes={g.cid: g.png for g in hechas},
    )
    ids = [p["Content-ID"] for p in mensaje.walk() if p.get_content_type() == "image/png"]
    assert ids == ["<litros>", "<por_vaca>", "<microbiologia>", "<ingresos>", "<egresos>"]


def test_balance_negativo_como_en_la_app():
    html = render_html.finanzas_del_mes({"saldo_inicio": Decimal("-100"), "ingresos": Decimal("50"), "egresos": Decimal("600")})
    assert "-$650.00" in html


def test_correo_sin_graficas_sigue_igual():
    html = render_html.cuerpo(
        finca="Finca A", titulo="Cierre", fila={"periodo_inicio": date(2026, 12, 1), "periodo_fin": date(2026, 12, 31)},
        semanales=[], nota="", actualizado=datetime(2027, 1, 1, 3, tzinfo=timezone.utc),
    )
    assert "cid:" not in html
