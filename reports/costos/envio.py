"""Envío del reporte por SMTP de Gmail, con una contraseña de aplicación.

Copia de reports/finanzas/envio.py, más las imágenes incrustadas de las
gráficas: cada reporte es una imagen propia (un
fallo de uno no afecta al otro), así que no comparten módulos.
"""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

SERVIDOR, PUERTO = "smtp.gmail.com", 465
TIPO_XLSX = "vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def destinatarios(texto: str) -> list[str]:
    """Lista separada por comas, sin vacíos."""
    return [d.strip() for d in texto.split(",") if d.strip()]


def construir(
    *,
    remitente: str,
    para: list[str],
    asunto: str,
    html: str,
    adjunto: Path | None = None,
    imagenes: dict[str, bytes] | None = None,
) -> EmailMessage:
    """imagenes: PNG incrustados en el HTML, por su cid (el HTML los pide con
    src="cid:<nombre>")."""
    if not para:
        raise ValueError("No hay destinatarios.")
    mensaje = EmailMessage()
    mensaje["From"] = f"RanchOS <{remitente}>"
    mensaje["To"] = ", ".join(para)
    mensaje["Subject"] = asunto
    mensaje.set_content("Este reporte se lee en un correo con formato (HTML).")
    mensaje.add_alternative(html, subtype="html")
    if imagenes:
        parte_html = mensaje.get_payload()[-1]
        for cid, png in imagenes.items():
            parte_html.add_related(png, maintype="image", subtype="png", cid=f"<{cid}>", filename=f"{cid}.png")
    if adjunto:
        mensaje.add_attachment(
            adjunto.read_bytes(),
            maintype="application",
            subtype=TIPO_XLSX,
            filename=adjunto.name,
        )
    return mensaje


def enviar(mensaje: EmailMessage, *, remitente: str, clave: str) -> None:
    # Google muestra la contraseña de aplicación en bloques con espacios, y al
    # guardarla desde una consola suele quedar un salto de línea al final.
    clave = "".join(clave.replace("\ufeff", "").split())
    contexto = ssl.create_default_context()
    with smtplib.SMTP_SSL(SERVIDOR, PUERTO, context=contexto, timeout=60) as smtp:
        smtp.login(remitente, clave)
        rechazados = smtp.send_message(mensaje)
    if rechazados:
        raise RuntimeError(f"Gmail rechazó a {len(rechazados)} destinatario(s).")
