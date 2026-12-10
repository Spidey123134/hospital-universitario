"""Lectura de la conexión protegida de escritorio para el mismo usuario de Windows."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys

from app_hospital.db import Settings


class ConnectionProfileError(ValueError):
    pass


class DataBlob(ctypes.Structure):
    _fields_ = [('length', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def _unprotect(ciphertext):
    crypt32 = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    unprotect = crypt32.CryptUnprotectData
    unprotect.argtypes = (ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob))
    unprotect.restype = wintypes.BOOL
    free = kernel32.LocalFree
    free.argtypes = (ctypes.c_void_p,)
    free.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(ciphertext)
    source = DataBlob(len(ciphertext), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = DataBlob()
    try:
        if not unprotect(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
            raise ConnectionProfileError('Windows no pudo abrir la conexión protegida con este usuario.')
        if not result.data or not 1 <= result.length <= 65536:
            raise ConnectionProfileError('La conexión protegida no tiene un formato válido.')
        return bytearray(ctypes.string_at(result.data, result.length))
    finally:
        if result.data:
            ctypes.memset(result.data, 0, result.length)
            free(ctypes.cast(result.data, ctypes.c_void_p))


def read_profile(path):
    if not path.is_file():
        return None
    if sys.platform != 'win32':
        raise ConnectionProfileError('Esta conexión protegida requiere Windows.')
    try:
        with path.open('rb') as file:
            ciphertext = file.read(65537)
        if not 1 <= len(ciphertext) <= 65536:
            raise ValueError
        plaintext = _unprotect(ciphertext)
        try:
            values = json.loads(plaintext)
            if not isinstance(values, dict) or set(values) != {'host', 'port', 'database', 'user', 'password'}:
                raise ValueError
            if type(values['port']) is not int or not all(
                    isinstance(values[field], str) for field in ('host', 'database', 'user', 'password')):
                raise ValueError
            return Settings(**values)
        finally:
            plaintext[:] = bytes(len(plaintext))
    except ConnectionProfileError:
        raise
    except (OSError, ValueError, TypeError) as error:
        raise ConnectionProfileError('No se pudo leer la conexión protegida del Hospital.') from error


def desktop_profile_path():
    workspace = Path(__file__).resolve().parents[2]
    return workspace / 'reparacion-mysql-2026-11-04' / 'credencial_mysql.dpapi'
