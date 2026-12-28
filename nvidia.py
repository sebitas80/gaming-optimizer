"""
Ajustes globales del Panel de control de NVIDIA, con su API oficial (NVAPI DRS).
Los identificadores vienen de los encabezados publicos github.com/NVIDIA/nvapi.

Cada cambio se guarda en el back up y se puede deshacer.
"""
from __future__ import annotations

import ctypes
from contextlib import contextmanager
from ctypes import c_int, c_uint32, c_void_p

_IDS = {"Initialize": 0x0150E828, "CreateSession": 0x0694D52E, "DestroySession": 0xDAD9CFF8,
        "LoadSettings": 0x375DBD6B, "SaveSettings": 0xFCBC7E14, "GetBaseProfile": 0xDA8466A0,
        "SetSetting": 0x577DD202, "GetSetting": 0x73BF8338, "DeleteProfileSetting": 0xE4A26362}
_ARGS = {"Initialize": (), "CreateSession": (c_void_p,), "DestroySession": (c_void_p,),
         "LoadSettings": (c_void_p,), "SaveSettings": (c_void_p,),
         "GetBaseProfile": (c_void_p, c_void_p), "SetSetting": (c_void_p, c_void_p, c_void_p),
         "GetSetting": (c_void_p, c_void_p, c_uint32, c_void_p),
         "DeleteProfileSetting": (c_void_p, c_void_p, c_uint32)}
_NOT_FOUND = -160          # NVAPI_SETTING_NOT_FOUND


class _Value(ctypes.Union):
    _fields_ = [("number", c_uint32), ("raw", ctypes.c_uint8 * 4100)]


class _Setting(ctypes.Structure):          # NVDRS_SETTING_V1
    _fields_ = [("version", c_uint32), ("name", ctypes.c_uint16 * 2048), ("id", c_uint32),
                ("type", c_uint32), ("location", c_uint32), ("is_current_predefined", c_uint32),
                ("is_predefined_valid", c_uint32), ("predefined", _Value), ("current", _Value)]


def _new_setting() -> _Setting:
    setting = _Setting()
    setting.version = ctypes.sizeof(_Setting) | (1 << 16)
    return setting


_api: dict | None = None


def _load() -> dict:
    global _api
    if _api is None:
        dll = ctypes.CDLL("nvapi64.dll")
        query = dll.nvapi_QueryInterface
        query.restype, query.argtypes = c_void_p, [c_uint32]
        functions = {}
        for name, ident in _IDS.items():
            address = query(ident)
            if not address:
                raise RuntimeError(f"el driver de NVIDIA no ofrece {name}")
            functions[name] = ctypes.CFUNCTYPE(c_int, *_ARGS[name])(address)
        _api = functions
        _call("Initialize")
    return _api


def _call(name: str, *args, allow: tuple = ()) -> int:
    status = _load()[name](*args)
    if status and status not in allow:
        raise RuntimeError(f"NVIDIA rechazó {name} (código {status})")
    return status


def available() -> bool:
    try:
        _load()
        return True
    except (OSError, RuntimeError, AttributeError):
        return False


@contextmanager
def session():
    """(sesion, perfil base). Nada queda escrito sin llamar a save()."""
    handle, profile = c_void_p(), c_void_p()
    _call("CreateSession", ctypes.byref(handle))
    try:
        _call("LoadSettings", handle)
        _call("GetBaseProfile", handle, ctypes.byref(profile))
        yield handle, profile
    finally:
        _call("DestroySession", handle)


def read(current, ident: int) -> int | None:
    """Valor fijado en el perfil base, o None si esta por defecto."""
    handle, profile = current
    setting = _new_setting()
    if _call("GetSetting", handle, profile, ident, ctypes.byref(setting), allow=(_NOT_FOUND,)):
        return None
    # location 0 = propio del perfil; si es heredado o de fabrica, no lo fijo nadie
    if setting.location or setting.is_current_predefined:
        return None
    return setting.current.number


def write(current, ident: int, value: int | None):
    """Fija el valor, o con None lo devuelve a su estado por defecto."""
    handle, profile = current
    if value is None:
        _call("DeleteProfileSetting", handle, profile, ident, allow=(_NOT_FOUND,))
        return
    setting = _new_setting()
    setting.id, setting.type, setting.current.number = ident, 0, value
    _call("SetSetting", handle, profile, ctypes.byref(setting))


def get(ident: int) -> int | None:
    with session() as current:
        return read(current, ident)


def put(ident: int, value: int | None):
    with session() as current:
        write(current, ident, value)
        _call("SaveSettings", current[0])
