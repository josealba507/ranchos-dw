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


def test_tres_graficas_png_en_orden():
    hechas = graficas.construir(dias(), FILA)
    assert [g.cid for g in hechas] == ["litros", "por_vaca", "dinero"]
    assert all(g.png.startswith(PNG) and len(g.png) > 5000 for g in hechas)


def test_sin_dias_no_hay_graficas():
    assert graficas.construir([], FILA) == []


def test_sin_precio_ni_minimo_igual_dibuja():
    hechas = graficas.construir(dias(), {"litros_minimos_finca": None, "precio_promedio_litro": None})
    assert len(hechas) == 3


def test_correo_con_imagenes_incrustadas():
    hechas = graficas.construir(dias(), FILA)
    html = render_html.cuerpo(
        finca="Finca A", titulo="Cierre de diciembre 2026",
        fila={"periodo_inicio": date(2026, 12, 1), "periodo_fin": date(2026, 12, 31),
              "precio_promedio_litro": Decimal("0.6713"), "cubre_costos": True},
        semanales=[], nota="", actualizado=datetime(2027, 1, 1, 3, tzinfo=timezone.utc),
        graficas=[(g.cid, g.titulo, g.descripcion) for g in hechas],
    )
    assert 'src="cid:litros"' in html and 'src="cid:dinero"' in html
    assert "$0.6713" in html
    assert html.index("cid:litros") < html.index("Costo por día") < html.index("cid:dinero")

    mensaje = envio.construir(
        remitente="a@ejemplo.com", para=["b@ejemplo.com"], asunto="Prueba",
        html=html, imagenes={g.cid: g.png for g in hechas},
    )
    ids = [p["Content-ID"] for p in mensaje.walk() if p.get_content_type() == "image/png"]
    assert ids == ["<litros>", "<por_vaca>", "<dinero>"]


def test_correo_sin_graficas_sigue_igual():
    html = render_html.cuerpo(
        finca="Finca A", titulo="Cierre", fila={"periodo_inicio": date(2026, 12, 1), "periodo_fin": date(2026, 12, 31)},
        semanales=[], nota="", actualizado=datetime(2027, 1, 1, 3, tzinfo=timezone.utc),
    )
    assert "cid:" not in html
