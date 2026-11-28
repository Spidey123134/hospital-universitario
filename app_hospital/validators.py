"""Validaciones compartidas por formularios y servicio, sin acceso a MySQL."""
from __future__ import annotations

import re


_EMAIL_LOCAL = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*")
_DOMAIN_LABEL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?')
MAX_EMAIL_LENGTH = 150  # VARCHAR(150) in personal, pacientes and proveedores.
_EMAIL_MESSAGE = 'Escribe un correo válido con @ y un dominio terminado en .com, por ejemplo nombre@dominio.com.'


def validate_email(value):
    """Devuelve el correo limpio, o None si el campo opcional está vacío.

    Comprueba el formato habitual y el dominio .com, sin consultar DNS ni enviar
    mensajes. El esquema limita el correo a 150 caracteres; los metadatos pueden
    imponer un límite menor. La obligatoriedad del campo se valida en su contexto.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(_EMAIL_MESSAGE)
    value = value.strip()
    if not value:
        return None
    if len(value) > MAX_EMAIL_LENGTH:
        raise ValueError(f'El correo electrónico permite hasta {MAX_EMAIL_LENGTH} caracteres.')
    if any(character.isspace() for character in value) or value.count('@') != 1:
        raise ValueError(_EMAIL_MESSAGE)
    local, domain = value.split('@')
    if len(local) > 64 or not _EMAIL_LOCAL.fullmatch(local) or not domain.lower().endswith('.com'):
        raise ValueError(_EMAIL_MESSAGE)
    try:
        ascii_domain = domain.encode('idna').decode('ascii')
    except UnicodeError:
        raise ValueError(_EMAIL_MESSAGE) from None
    labels = ascii_domain.split('.')
    if (len(labels) < 2 or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels)
            or labels[-1].lower() != 'com'):
        raise ValueError(_EMAIL_MESSAGE)
    return value
