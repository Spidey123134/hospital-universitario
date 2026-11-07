"""Validaciones compartidas por formularios y servicio, sin acceso a MySQL."""
from __future__ import annotations

import re


_EMAIL_LOCAL = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*")
_DOMAIN_LABEL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?')
_EMAIL_MESSAGE = 'Escribe un correo válido con @ y dominio, por ejemplo nombre@dominio.com.'


def validate_email(value):
    """Devuelve el correo limpio, o None si el campo opcional está vacío.

    Comprueba el formato habitual, sin consultar DNS ni enviar mensajes. La
    obligatoriedad y longitud del campo corresponden a sus metadatos.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(_EMAIL_MESSAGE)
    value = value.strip()
    if not value:
        return None
    if any(character.isspace() for character in value) or value.count('@') != 1:
        raise ValueError(_EMAIL_MESSAGE)
    local, domain = value.split('@')
    if not _EMAIL_LOCAL.fullmatch(local):
        raise ValueError(_EMAIL_MESSAGE)
    try:
        ascii_domain = domain.encode('idna').decode('ascii')
    except UnicodeError:
        raise ValueError(_EMAIL_MESSAGE) from None
    labels = ascii_domain.split('.')
    if (len(labels) < 2 or any(not _DOMAIN_LABEL.fullmatch(label) for label in labels)
            or len(labels[-1]) < 2 or not re.search('[A-Za-z]', labels[-1])):
        raise ValueError(_EMAIL_MESSAGE)
    return value
