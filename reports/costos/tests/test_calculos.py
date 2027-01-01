"""Pruebas con datos inventados (el repo es público)."""

import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import render_html  # noqa: E402
from calculos import PANAMA, datos_al_dia, decidir, mes_anterior, nombre_mes, parse_mes  # noqa: E402

DIC = date(2026, 12, 1)


def corte(tipo, fecha_corte, periodo_fin, completas=True, **extra):
    fila = {
        "tipo_corte": tipo,
        "fecha_corte": fecha_corte,
        "periodo_inicio": DIC,
        "periodo_fin": periodo_fin,
        "entregas_completas": completas,
        "dias_sin_entrega": 0 if completas else 3,
        "primer_dia_sin_entrega": None if completas else date(2026, 12, 29),
        "litros_producidos_diario": Decimal("571.0"),
        "litros_minimos_finca": Decimal("416.13"),
        "litros_minimos_por_vaca": Decimal("8.78"),
        "litros_minimos_por_vaca_al_corte": Decimal("10.40"),
        "litros_meta_por_vaca": Decimal("10.78"),
        "vacas_ordeno_promedio": 47.4,
        "vacas_ordeno_al_corte": 40,
        "precio_promedio_litro": Decimal("0.6713"),
        "origen_precio": "Período",
        "costo_diario_insumos": Decimal("24.45"),
        "costo_diario_promedio": Decimal("279.34"),
        "costo_acumulado": Decimal("8659.43"),
        "ingreso_neto_periodo": Decimal("13224.63"),
        "margen_periodo": Decimal("4565.20"),
        "cubre_costos": True,
    }
    fila.update(extra)
    return fila


MENSUAL = corte("Mensual", date(2027, 1, 1), date(2026, 12, 31))
SEMANALES = [corte("Semanal", date(2026, 12, 21), date(2026, 12, 20)), corte("Semanal", date(2026, 12, 28), date(2026, 12, 27))]


def test_parse_y_nombres():
    assert parse_mes("2026-12") == DIC
    assert nombre_mes(DIC) == "diciembre 2026"
    assert mes_anterior(date(2027, 1, 5)) == DIC
    assert mes_anterior(date(2027, 3, 31)) == date(2027, 2, 1)
    with pytest.raises(ValueError):
        parse_mes("2026-13")
    with pytest.raises(ValueError):
        parse_mes("dic")


def test_automatico_completo_envia_el_cierre():
    d = decidir(modo="automatico", mes=DIC, mensual=MENSUAL, semanales=SEMANALES, ya_confirmado=False)
    assert d.accion == "enviar" and d.titulo == "Cierre de diciembre 2026" and d.fila is MENSUAL


def test_automatico_con_entregas_faltantes_solo_avisa():
    incompleto = corte("Mensual", date(2027, 1, 1), date(2026, 12, 31), completas=False)
    d = decidir(modo="automatico", mes=DIC, mensual=incompleto, semanales=[], ya_confirmado=False)
    assert d.accion == "aviso_incompleto"


def test_automatico_no_repite_un_cierre_confirmado_a_mano():
    d = decidir(modo="automatico", mes=DIC, mensual=MENSUAL, semanales=[], ya_confirmado=True)
    assert d.accion == "omitir"


def test_cierre_manual_sale_aunque_falten_entregas():
    incompleto = corte("Mensual", date(2027, 1, 1), date(2026, 12, 31), completas=False)
    d = decidir(modo="cierre", mes=DIC, mensual=incompleto, semanales=[], ya_confirmado=False)
    assert d.accion == "enviar" and d.titulo == "Cierre de diciembre 2026"


def test_cierre_manual_de_un_mes_abierto_es_error():
    d = decidir(modo="cierre", mes=DIC, mensual=None, semanales=SEMANALES, ya_confirmado=False)
    assert d.accion == "error"


def test_demanda_mes_abierto_usa_el_ultimo_lunes():
    d = decidir(modo="demanda", mes=DIC, mensual=None, semanales=SEMANALES, ya_confirmado=False)
    assert d.accion == "enviar"
    assert d.fila["fecha_corte"] == date(2026, 12, 28)
    assert d.titulo == "Avance de diciembre 2026 al 27 (a demanda)"


def test_demanda_mes_cerrado_y_sin_datos():
    d = decidir(modo="demanda", mes=DIC, mensual=MENSUAL, semanales=SEMANALES, ya_confirmado=False)
    assert d.titulo == "Reporte de diciembre 2026 (a demanda)"
    assert decidir(modo="demanda", mes=DIC, mensual=None, semanales=[], ya_confirmado=False).accion == "error"


def test_datos_al_dia():
    carga = datetime(2027, 1, 4, 22, 30, tzinfo=PANAMA)
    assert datos_al_dia(carga, datetime(2027, 1, 5, 7, 0, tzinfo=PANAMA))
    assert not datos_al_dia(carga, datetime(2027, 1, 5, 22, 30, tzinfo=PANAMA))


def test_html_del_cierre_y_avisos():
    actualizado = datetime(2027, 1, 5, 3, 0, tzinfo=timezone.utc)
    html = render_html.cuerpo(finca="Finca <A>", titulo="Cierre de diciembre 2026", fila=MENSUAL,
                              semanales=SEMANALES, nota="Confirmado a mano desde la app.", actualizado=actualizado)
    assert "Finca &lt;A&gt;" in html
    assert "416.1 L por día" in html and "154.9 L por día sobre el mínimo" in html and "Dinero del período" not in html
    assert "La leche cubrió los costos" in html and "Faltan entregas" not in html
    incompleto = corte("Mensual", date(2027, 1, 1), date(2026, 12, 31), completas=False)
    aviso = render_html.aviso_incompleto(finca="Finca A", mes=DIC, fila=incompleto)
    assert "3 día(s), desde el 29 dic 2026" in aviso
    assert "Variables de Indicadores &gt; Reportes" in aviso
    no = render_html.aviso_no_generado(finca="Finca A", mes=DIC, motivo="Diciembre 2026 todavía no tiene corte mensual.")
    assert "no generado" in no and "todavía no tiene corte mensual" in no
