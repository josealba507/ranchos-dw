"""Pruebas del planificador con fotos armadas a mano (sin BigQuery)."""

from orquestacion.planificador import (
    COLUMNAS_NUEVAS, DATOS_CAMBIADOS, ELIMINADA, ESTRUCTURA_ROTA, NUEVA, SIN_CAMBIOS,
    EstadoTabla, clasificar, planificar,
)

COLS = {"id_registro": "STRING", "timestamp_registro": "TIMESTAMP", "litros": "INT64"}


def foto(tabla, ms=1000, filas=10, columnas=None):
    return EstadoTabla(tabla, ms, filas, dict(columnas or COLS))


def base_normal(*tablas):
    return {t: foto(t) for t in tablas}


def plan_de(actuales, bases, declaradas=None, **kw):
    opciones = {"hay_corrida_buena": True, "codigo_cambio": False, "es_domingo": False}
    opciones.update(kw)
    return planificar(actuales, bases, declaradas or set(actuales) | set(bases), **opciones)


# --- clasificar -----------------------------------------------------------

def test_sin_cambios():
    assert clasificar(foto("a"), foto("a")) == SIN_CAMBIOS


def test_datos_cambiados_por_fecha_o_filas():
    assert clasificar(foto("a", ms=2000), foto("a")) == DATOS_CAMBIADOS
    assert clasificar(foto("a", filas=11), foto("a")) == DATOS_CAMBIADOS


def test_columna_nueva():
    assert clasificar(foto("a", columnas={**COLS, "nota": "STRING"}), foto("a")) == COLUMNAS_NUEVAS


def test_columna_borrada_o_con_otro_tipo():
    sin_litros = {k: v for k, v in COLS.items() if k != "litros"}
    assert clasificar(foto("a", columnas=sin_litros), foto("a")) == ESTRUCTURA_ROTA
    assert clasificar(foto("a", columnas={**COLS, "litros": "FLOAT64"}), foto("a")) == ESTRUCTURA_ROTA


def test_nueva_y_eliminada():
    assert clasificar(foto("a"), None) == NUEVA
    assert clasificar(None, foto("a")) == ELIMINADA


# --- planificar -----------------------------------------------------------

RECONCILIACION = "test_name:reconciliacion_conteo_raw_vs_operacional"


def test_nada_cambio_corre_solo_la_reconciliacion():
    plan = plan_de(base_normal("a", "b"), base_normal("a", "b"))
    assert plan.modo == "solo_reconciliacion"
    assert plan.seleccion == [RECONCILIACION]
    assert "tag:elementary" in plan.exclusiones


def test_selectivo_solo_lo_cambiado_y_sin_elementary():
    actuales = {"a": foto("a", ms=2000), "b": foto("b")}
    plan = plan_de(actuales, base_normal("a", "b"))
    assert plan.modo == "selectivo"
    assert plan.seleccion == ["source:ranchos.a+", RECONCILIACION]
    assert "tag:elementary" in plan.exclusiones and "package:elementary" in plan.exclusiones
    assert plan.argumentos_dbt()[:3] == ["build", "--select", "source:ranchos.a+"]


def test_domingo_corre_completo_con_elementary():
    plan = plan_de(base_normal("a"), base_normal("a"), es_domingo=True)
    assert plan.modo == "completo"
    assert plan.seleccion == [] and plan.exclusiones == []
    assert plan.argumentos_dbt() == ["build"]


def test_primera_corrida_y_cambio_de_codigo_corren_completo():
    assert plan_de(base_normal("a"), {}, hay_corrida_buena=False).modo == "completo"
    assert plan_de(base_normal("a"), base_normal("a"), codigo_cambio=True).modo == "completo"
    assert plan_de(base_normal("a"), base_normal("a"), forzar_completo=True).modo == "completo"


def test_estructura_rota_queda_fuera_con_sus_dependientes():
    actuales = {"a": foto("a", ms=2000), "b": foto("b", columnas={"id_registro": "STRING"})}
    plan = plan_de(actuales, base_normal("a", "b"))
    assert plan.modo == "selectivo"
    assert plan.seleccion == ["source:ranchos.a+", RECONCILIACION]
    assert "source:ranchos.b+" in plan.exclusiones
    assert plan.excluidas == {"b"}
    assert any("b:" in a for a in plan.avisos)


def test_estructura_rota_tambien_fuera_el_domingo():
    actuales = {"b": foto("b", columnas={"id_registro": "STRING"})}
    plan = plan_de(actuales, base_normal("b"), es_domingo=True)
    assert plan.modo == "completo"
    assert plan.exclusiones == ["source:ranchos.b+"]


def test_con_codigo_nuevo_la_tabla_rota_se_reintenta():
    actuales = {"b": foto("b", columnas={"id_registro": "STRING"})}
    plan = plan_de(actuales, base_normal("b"), codigo_cambio=True)
    assert plan.modo == "completo"
    assert plan.exclusiones == [] and plan.excluidas == set()


def test_tabla_nueva_sin_declarar_solo_avisa():
    actuales = {**base_normal("a"), "tb_fact_entrega_leche": foto("tb_fact_entrega_leche")}
    plan = plan_de(actuales, base_normal("a"), declaradas={"a"})
    assert plan.modo == "solo_reconciliacion"
    assert plan.estados["tb_fact_entrega_leche"] == NUEVA
    assert any("tb_fact_entrega_leche" in a and "detectar_tablas_nuevas" in a for a in plan.avisos)


def test_columnas_nuevas_se_cargan_y_avisan():
    actuales = {"a": foto("a", columnas={**COLS, "nota": "STRING"})}
    plan = plan_de(actuales, base_normal("a"))
    assert plan.seleccion == ["source:ranchos.a+", RECONCILIACION]
    assert plan.avisos


def test_tabla_declarada_eliminada_queda_fuera():
    plan = plan_de({"a": foto("a", ms=2000)}, base_normal("a", "b"))
    assert plan.estados["b"] == ELIMINADA
    assert "source:ranchos.b+" in plan.exclusiones
