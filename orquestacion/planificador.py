"""Decide qué corre dbt cada noche, a partir del catálogo de tablas crudas.

Lógica pura: no toca BigQuery ni dbt, para poder probarla con datos
armados a mano (ver orquestacion/tests/test_planificador.py). La parte que
lee INFORMATION_SCHEMA, escribe metadata_ranchos.ctl_catalogo_raw y lanza
dbt vive en orquestacion/correr.py.

Por qué existe
--------------
La copia nocturna (Dataset Copy) ya solo reemplaza las tablas crudas que
cambiaron, pero `dbt build` corría TODO cada noche: ~1.390 consultas,
casi todas pruebas y Elementary, aunque solo 5 de 26 tablas hubieran
cambiado. BigQuery factura un mínimo de 10 MB por consulta, así que el
costo lo pone la cantidad de consultas, no el volumen de datos. Ver
docs/fase_carga_selectiva.md.

Reglas
------
- Corrida completa (como antes, con Elementary) si: es domingo, no hay
  ninguna corrida buena anterior, cambió el código dbt desde la última
  corrida buena, o se forzó con FORZAR_COMPLETO.
- Si no, corrida selectiva: `dbt build --select source:ranchos.X+` solo
  para las tablas declaradas cuyos datos o columnas cambiaron, sin
  Elementary. Si ninguna cambió, corre solo la reconciliación. La
  reconciliación contra la fuente corre todas las noches sobre todas las
  tablas, en los tres modos.
- Una tabla con columnas borradas o con otro tipo, o que desapareció, se
  deja fuera junto con todo lo que depende de ella (en los dos modos),
  para que una sola tabla rota no tumbe el build entero. Sale un aviso.
- Una tabla nueva sin declarar como source no se carga sola: necesita su
  source y su modelo. Sale un aviso con el comando que arma el YAML.
"""

from __future__ import annotations

from dataclasses import dataclass, field

SOURCE_RAW = "ranchos"

# Estados posibles de una tabla en el catálogo.
NUEVA = "nueva"
ESTRUCTURA_ROTA = "estructura_rota"
COLUMNAS_NUEVAS = "columnas_nuevas"
DATOS_CAMBIADOS = "datos_cambiados"
SIN_CAMBIOS = "sin_cambios"
ELIMINADA = "eliminada"

# Lo que se deja fuera en las corridas selectivas de entre semana:
# Elementary compara contra su histórico diario y corre completo el domingo.
EXCLUSIONES_ENTRE_SEMANA = ["package:elementary", "tag:elementary"]

# La reconciliación raw vs fuente operacional corre TODAS las noches sobre
# todas las tablas (26 consultas baratas), aunque nada haya cambiado: es lo
# que detecta que la copia nocturna dejó de traer algo. Si solo corriera
# sobre las tablas "cambiadas", una tabla que la copia dejó de actualizar
# parecería "sin cambios" y nadie se enteraría hasta el domingo.
SELECCION_SIEMPRE = ["test_name:reconciliacion_conteo_raw_vs_operacional"]


@dataclass(frozen=True)
class EstadoTabla:
    """Foto de una tabla cruda en un momento dado."""

    tabla: str
    ultima_modificacion_ms: int
    filas: int
    columnas: dict[str, str]  # nombre -> tipo, en el orden de la tabla


@dataclass
class Plan:
    modo: str  # "completo", "selectivo" o "solo_reconciliacion"
    motivo: str
    seleccion: list[str] = field(default_factory=list)
    exclusiones: list[str] = field(default_factory=list)
    estados: dict[str, str] = field(default_factory=dict)
    excluidas: set[str] = field(default_factory=set)
    avisos: list[str] = field(default_factory=list)

    def argumentos_dbt(self) -> list[str]:
        """Argumentos de `dbt build` (sin el target)."""
        args = ["build"]
        if self.seleccion:
            args += ["--select", *self.seleccion]
        if self.exclusiones:
            args += ["--exclude", *self.exclusiones]
        return args


def clasificar(actual: EstadoTabla | None, base: EstadoTabla | None) -> str:
    """Compara la foto de hoy de una tabla con la de la última corrida buena."""
    if actual is None:
        return ELIMINADA
    if base is None:
        return NUEVA
    for nombre, tipo in base.columnas.items():
        if actual.columnas.get(nombre) != tipo:
            return ESTRUCTURA_ROTA  # columna borrada o con otro tipo
    if set(actual.columnas) - set(base.columnas):
        return COLUMNAS_NUEVAS
    if actual.ultima_modificacion_ms > base.ultima_modificacion_ms or actual.filas != base.filas:
        return DATOS_CAMBIADOS
    return SIN_CAMBIOS


def planificar(
    actuales: dict[str, EstadoTabla],
    bases: dict[str, EstadoTabla],
    declaradas: set[str],
    *,
    hay_corrida_buena: bool,
    codigo_cambio: bool,
    es_domingo: bool,
    forzar_completo: bool = False,
) -> Plan:
    """Arma el plan de la noche.

    actuales: tablas crudas que existen hoy (solo BASE TABLE).
    bases: foto de cada tabla en su última corrida buena en la que se procesó.
    declaradas: tablas declaradas bajo el source `ranchos` en dbt.
    """
    estados: dict[str, str] = {}
    for tabla in sorted(set(actuales) | set(bases)):
        estados[tabla] = clasificar(actuales.get(tabla), bases.get(tabla))

    # Una tabla rota se deja fuera solo mientras el código dbt siga igual.
    # Cuando alguien ajusta su staging (cambia el código) o se fuerza la
    # corrida, dbt la vuelve a intentar: si quedó bien, su foto nueva pasa a
    # ser la base; si no, el build falla y salta la alarma de siempre.
    excluir_rotas = hay_corrida_buena and not codigo_cambio and not forzar_completo

    avisos: list[str] = []
    excluidas: set[str] = set()
    for tabla, estado in estados.items():
        declarada = tabla in declaradas
        if estado == ESTRUCTURA_ROTA and declarada:
            if excluir_rotas:
                excluidas.add(tabla)
                avisos.append(
                    f"{tabla}: se borró o cambió de tipo una columna. Queda fuera del build, "
                    "con todo lo que depende de ella, hasta que se ajuste su staging."
                )
            else:
                avisos.append(f"{tabla}: se borró o cambió de tipo una columna; se reintenta con el código nuevo.")
        elif estado == ELIMINADA and declarada:
            if excluir_rotas:
                excluidas.add(tabla)
            avisos.append(f"{tabla}: ya no existe en la réplica." + (" Queda fuera del build." if excluir_rotas else ""))
        elif estado == COLUMNAS_NUEVAS and declarada:
            avisos.append(f"{tabla}: tiene columnas nuevas. Se carga igual; revisar si conviene modelarlas.")
        elif estado == NUEVA and not declarada and hay_corrida_buena:
            avisos.append(
                f"{tabla}: tabla nueva en la réplica, sin declarar como source. "
                "No se carga sola; correr scripts/detectar_tablas_nuevas.py para el YAML sugerido."
            )

    exclusiones = [f"source:{SOURCE_RAW}.{t}+" for t in sorted(excluidas)]

    motivo_completo = None
    if forzar_completo:
        motivo_completo = "forzado con FORZAR_COMPLETO"
    elif not hay_corrida_buena:
        motivo_completo = "no hay una corrida buena anterior en el catálogo"
    elif codigo_cambio:
        motivo_completo = "cambió el código dbt desde la última corrida buena"
    elif es_domingo:
        motivo_completo = "domingo: build completo con Elementary"

    if motivo_completo:
        return Plan("completo", motivo_completo, [], exclusiones, estados, excluidas, avisos)

    cambiadas = sorted(
        t
        for t, e in estados.items()
        if e in (DATOS_CAMBIADOS, COLUMNAS_NUEVAS, NUEVA) and t in declaradas and t not in excluidas
    )
    if not cambiadas:
        return Plan(
            "solo_reconciliacion", "ninguna tabla declarada cambió",
            list(SELECCION_SIEMPRE), exclusiones + EXCLUSIONES_ENTRE_SEMANA, estados, excluidas, avisos,
        )

    seleccion = [f"source:{SOURCE_RAW}.{t}+" for t in cambiadas] + SELECCION_SIEMPRE
    return Plan(
        "selectivo",
        f"{len(cambiadas)} tablas cambiaron",
        seleccion,
        exclusiones + EXCLUSIONES_ENTRE_SEMANA,
        estados,
        excluidas,
        avisos,
    )
