"""Validated per-device settings for the DualSense bridge."""

import math
import re


FACE_BUTTONS = {"Quadrado": 0x10, "X": 0x20, "Círculo": 0x40, "Triângulo": 0x80}


def settings(value=100):
    if type(value) is int:
        value = {"haptics": value}
    if not isinstance(value, dict):
        raise ValueError("Ajustes do perfil inválidos.")

    def level(number, maximum=100):
        if type(number) is not int or not 0 <= number <= maximum:
            raise ValueError("Valor de ajuste fora do intervalo.")
        return number

    remaps = value.get("remaps", {})
    if not isinstance(remaps, dict) or any(
        source not in FACE_BUTTONS or not isinstance(target, str) or target not in FACE_BUTTONS
        for source, target in remaps.items()
    ):
        raise ValueError("Mapeamento de botões inválido.")
    sticks = value.get("sticks", {})
    triggers = value.get("triggers", {})
    if not isinstance(sticks, dict) or not isinstance(triggers, dict):
        raise ValueError("Ajustes de entrada inválidos.")
    color = value.get("color")
    if color is not None and (not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color)):
        raise ValueError("Cor inválida.")
    game = value.get("game", "")
    if not isinstance(game, str) or len(game) > 260:
        raise ValueError("Nome do jogo inválido.")
    result = {
        "haptics": level(value.get("haptics", 100)), "remaps": dict(remaps),
        "sticks": {}, "triggers": {}, "color": color, "brightness": level(value.get("brightness", 100)),
        "game": game,
    }
    for side in ("left", "right"):
        trigger = triggers.get(side, {})
        if not isinstance(trigger, dict) or trigger.get("mode", "game") not in ("game", "light", "firm"):
            raise ValueError("Modo do gatilho inválido.")
        result["sticks"][side] = level(sticks.get(side, 0), 40)
        result["triggers"][side] = {
            "point": level(trigger.get("point", 0)), "mode": trigger.get("mode", "game"),
        }
    return result


def _stick(x, y, deadzone):
    vector = ((x - 128) / (127 if x >= 128 else 128), (y - 128) / (127 if y >= 128 else 128))
    distance = math.hypot(*vector)
    if distance <= deadzone:
        return 128, 128
    factor = (distance - deadzone) / ((1 - deadzone) * distance)
    return tuple(max(0, min(255, round(128 + axis * factor * (127 if axis >= 0 else 128)))) for axis in vector)


def apply_input(report, options):
    result = bytearray(report)
    original = report[8]
    for source in options["remaps"]:
        result[8] &= ~FACE_BUTTONS[source]
    for source, target in options["remaps"].items():
        if original & FACE_BUTTONS[source]:
            result[8] |= FACE_BUTTONS[target]
    for index, side in enumerate(("left", "right")):
        deadzone = options["sticks"][side]
        start = 1 + 2 * index
        if deadzone:
            result[start:start + 2] = _stick(*report[start:start + 2], deadzone / 100)
        point = round(options["triggers"][side]["point"] * 255 / 100)
        if point:
            pressed = report[5 + index] >= point
            result[5 + index] = (255 if point == 255 else round((report[5 + index] - point) * 255 / (255 - point))) if pressed else 0
            mask = 4 << index
            result[9] = (result[9] & ~mask) | (mask if pressed else 0)
    return bytes(result)


def apply_output(report, options):
    result = bytearray(report)
    if options["color"] is not None:
        result[2] |= 4
        color = bytes.fromhex(options["color"][1:])
        result[45:48] = bytes(round(channel * options["brightness"] / 100) for channel in color)
    for side, mask, offset in (("right", 4, 11), ("left", 8, 22)):
        mode = options["triggers"][side]["mode"]
        if mode != "game":
            result[1] |= mask
            result[offset:offset + 11] = bytes((1, 48, 45 if mode == "light" else 105)) + bytes(8)
    return bytes(result)
