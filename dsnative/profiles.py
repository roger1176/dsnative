"""Local Bluetooth devices and their configuration profiles."""

import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from .device_options import settings


def valid_controller_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def clean_name(name):
    name = " ".join(name.split())
    if not name or len(name) > 32:
        raise ValueError("Use um nome de 1 a 32 caracteres.")
    return name


def new_device(name):
    return {"name": name, "active": "Padrão", "profiles": {"Padrão": 100}}


def _valid_name(name):
    return isinstance(name, str) and clean_name(name) == name


def load_devices(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        version = data["version"]
        if type(version) is not int or version not in (1, 2):
            raise ValueError("Formato inválido")
        devices = data["profiles"] if version == 1 else data["devices"]
        if not isinstance(devices, dict) or not all(valid_controller_id(key) for key in devices):
            raise ValueError("Dispositivo inválido")
        if version == 1:
            if not all(_valid_name(name) for name in devices.values()):
                raise ValueError("Nome inválido")
            return {key: new_device(name) for key, name in devices.items()}
        for device in devices.values():
            profiles = device["profiles"]
            if not (_valid_name(device["name"]) and isinstance(profiles, dict)
                    and device["active"] in profiles
                    and all(_valid_name(name) for name in profiles)):
                raise ValueError("Perfil inválido")
            for value in profiles.values():
                settings(value)
        return devices
    except FileNotFoundError:
        return {}
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("O arquivo de perfis está ilegível. Seus dados foram preservados.") from error


def _write_devices(path, devices):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump({"version": 2, "devices": devices}, stream, ensure_ascii=False)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return devices


def save_device(path, controller_id, name):
    if not valid_controller_id(controller_id):
        raise ValueError("O controle conectado não pôde ser identificado.")
    name = clean_name(name)
    devices = load_devices(path)
    if any(key != controller_id and device["name"].casefold() == name.casefold()
           for key, device in devices.items()):
        raise ValueError("Esse nome de controle já está em uso.")
    devices.setdefault(controller_id, new_device(name))["name"] = name
    return _write_devices(path, devices)


def save_configuration(path, controller_id, name, intensity=None, *, create=False, rename=None):
    devices = load_devices(path)
    if not isinstance(controller_id, str) or controller_id not in devices:
        raise ValueError("Selecione um controle cadastrado.")
    if not isinstance(name, str):
        raise ValueError("Selecione um perfil válido.")
    name = clean_name(name)
    device = devices[controller_id]
    profiles = device["profiles"]
    if rename is not None and rename not in profiles:
        raise ValueError("Selecione o perfil a renomear.")
    if create or rename is not None:
        if any(existing.casefold() == name.casefold() for existing in profiles if existing != rename):
            raise ValueError("Já existe um perfil com esse nome neste controle.")
        if intensity is None and rename is None:
            raise ValueError("Informe a intensidade da háptica.")
    elif name not in profiles:
        raise ValueError("Selecione um perfil válido.")
    if rename is not None:
        profiles[name] = profiles.pop(rename)
    if intensity is not None:
        settings(intensity)
        profiles[name] = intensity
    device["active"] = name
    return _write_devices(path, devices)


def save_battery_alert(path, controller_id, enabled):
    devices = load_devices(path)
    if controller_id not in devices:
        raise ValueError("Cadastre o controle para salvar o aviso.")
    devices[controller_id]["battery_alert"] = enabled
    return _write_devices(path, devices)
