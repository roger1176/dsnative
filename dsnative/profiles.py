"""Local names for Bluetooth controllers."""

import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


def valid_controller_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def clean_name(name):
    name = " ".join(name.split())
    if not name or len(name) > 32:
        raise ValueError("Use um nome de 1 a 32 caracteres.")
    return name


def load_profiles(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if type(data["version"]) is not int or data["version"] != 1 or not isinstance(data["profiles"], dict):
            raise ValueError("Formato inválido")
        profiles = data["profiles"]
        if any(not valid_controller_id(key) or not isinstance(name, str) or clean_name(name) != name
               for key, name in profiles.items()):
            raise ValueError("Perfil inválido")
        return profiles
    except FileNotFoundError:
        return {}
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("O arquivo de perfis está ilegível. Seus dados foram preservados.") from error


def save_profile(path, controller_id, name):
    if not valid_controller_id(controller_id):
        raise ValueError("O controle conectado não pôde ser identificado.")
    name = clean_name(name)
    profiles = load_profiles(path)
    if any(key != controller_id and existing.casefold() == name.casefold() for key, existing in profiles.items()):
        raise ValueError("Esse nome já está em uso. Escolha um nome diferente.")

    profiles[controller_id] = name
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump({"version": 1, "profiles": profiles}, stream, ensure_ascii=False)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return profiles
