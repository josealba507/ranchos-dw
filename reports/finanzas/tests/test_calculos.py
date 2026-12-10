"""Pruebas con datos inventados (el repo es público)."""

import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import load_workbook  # noqa: E402

import envio  # noqa: E402
import render_excel  # noqa: E402
import render_html  # noqa: E402
from calculos import (  # noqa: E402
    PANAMA,
    Movimiento,
    datos_al_dia,
    del_periodo,
    meses_del_anio,
    por_categoria,
    resumen_mes,
)


def mov(identificador, fecha, tipo, monto, categoria="General", detalle=""):
    return Movimiento(
        identificador, fecha, tipo, categoria, "Clase", "", detalle, Decimal(monto)
    )


HISTORIA = [
    mov("a", date(2026, 3, 10), "Entrada", "1000"),
    mov("b", date(2026, 3, 11), "Salida", "300"),
    mov("c", date(2026, 4, 5), "Entrada", "500", "Leche"),
    mov("d", date(2026, 4, 20), "Salida", "100", "Alimento"),
    mov("e", date(2026, 5, 2), "Inversion", "50", "Equipo"),
    mov("f", date(2026, 5, 9), "Salida", "40", "Alimento"),
    mov("g", date(2026, 5, 31), "Entrada", "700", "Leche"),
]


def test_resumen_usa_toda_la_historia_para_el_saldo_inicial():
    mayo = resumen_mes(HISTORIA, date(2026, 5, 1))
    assert mayo.saldo_inicio == Decimal("1100")  # 1000 - 300 + 500 - 100
    assert (mayo.gasto, mayo.inversion, mayo.egresos) == (40, 50, 90)
    # Incluye lo fechado después del corte, igual que la app.
    assert mayo.ingresos == 700
    assert mayo.balance == Decimal("1710")


def test_balance_de_un_mes_es_el_saldo_inicial_del_siguiente():
    abril = resumen_mes(HISTORIA, date(2026, 4, 1))
    mayo = resumen_mes(HISTORIA, date(2026, 5, 1))
    assert abril.balance == mayo.saldo_inicio


def test_categoria_mes_actual_mes_pasado_y_promedio_de_meses_cerrados():
    filas = por_categoria(HISTORIA, date(2026, 5, 10))
    alimento = next(f for f in filas if f.categoria == "Alimento")
    assert (alimento.actual, alimento.mes_pasado) == (40, 100)
    # Marzo y abril cerrados: (0 + 100) / 2. Mayo no entra.
    assert alimento.promedio == Decimal("50.00")
    assert alimento.por_mes == (0, 100, 40)


def test_totales_por_tipo():
    filas = por_categoria(HISTORIA, date(2026, 5, 10), nivel="tipo")
    salida = next(f for f in filas if f.tipo == "Salida")
    assert (salida.actual, salida.mes_pasado, salida.promedio) == (40, 100, Decimal("200.00"))


def test_en_el_primer_mes_del_anio_no_hay_promedio():
    enero = [*HISTORIA, mov("z", date(2027, 1, 5), "Salida", "5")]
    filas = por_categoria(enero, date(2027, 1, 10))
    assert meses_del_anio(enero, date(2027, 1, 10)) == [date(2027, 1, 1)]
    assert all(f.promedio is None for f in filas)


def test_detalle_solo_mes_actual_y_anterior():
    assert [m.id_registro for m in del_periodo(HISTORIA, date(2026, 5, 10))] == list("gfedc")


def test_datos_al_dia_exige_la_carga_de_anoche():
    envio = datetime(2026, 5, 12, 6, 0, tzinfo=PANAMA)
    assert datos_al_dia(datetime(2026, 5, 11, 22, 10, tzinfo=PANAMA), envio)
    assert not datos_al_dia(datetime(2026, 5, 10, 22, 10, tzinfo=PANAMA), envio)


def test_texto_de_usuario_no_se_interpreta_como_formula_ni_html(tmp_path):
    malicioso = mov("x", date(2026, 5, 3), "Salida", "1", detalle='=HYPERLINK("x")<b>')
    resumen = resumen_mes([malicioso], date(2026, 5, 1))
    destino = tmp_path / "r.xlsx"
    render_excel.escribir(
        destino,
        actual=resumen,
        anterior=resumen,
        meses=[resumen],
        categorias=[],
        clases=[],
        movimientos=[malicioso],
    )
    celda = load_workbook(destino)["Movimientos"]["F2"]
    assert celda.data_type == "s" and celda.value == '=HYPERLINK("x")<b>'
    categoria = mov("y", date(2026, 5, 3), "Salida", "1", categoria="<b>")
    pagina = render_html.cuerpo(
        finca="Finca de prueba",
        actualizado=datetime(2026, 5, 3, 22, 10, tzinfo=PANAMA),
        corte=date(2026, 5, 3),
        actual=resumen,
        anterior=resumen,
        meses=[resumen],
        categorias=por_categoria([categoria], date(2026, 5, 3)),
        totales=por_categoria([categoria], date(2026, 5, 3), nivel="tipo"),
    )
    assert "&lt;b&gt;" in pagina


def test_mensaje_lleva_html_excel_y_destinatarios(tmp_path):
    adjunto = tmp_path / "finanzas.xlsx"
    adjunto.write_bytes(b"x")
    para = envio.destinatarios(" a@example.com, b@example.com, ")
    mensaje = envio.construir(
        remitente="r@example.com", para=para, asunto="Asunto", html="<p>hola</p>", adjunto=adjunto
    )
    assert mensaje["To"] == "a@example.com, b@example.com"
    assert [p.get_filename() for p in mensaje.iter_attachments()] == ["finanzas.xlsx"]
    assert "<p>hola</p>" in mensaje.get_body(("html",)).get_content()


def test_clave_con_espacios_y_salto_de_linea(monkeypatch):
    usadas = []

    class Falso:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, usuario, clave):
            usadas.append(clave)

        def send_message(self, mensaje):
            return {}

    monkeypatch.setattr(envio.smtplib, "SMTP_SSL", Falso)
    envio.enviar(object(), remitente="r@example.com", clave="abcd efgh\r\n")
    assert usadas == ["abcdefgh"]
