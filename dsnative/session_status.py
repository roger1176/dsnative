"""Typed messages for the desktop and bridge process."""

from dataclasses import asdict, dataclass
from enum import StrEnum
import json

from .profiles import valid_controller_id


class Phase(StrEnum):
    WAITING = "waiting"
    SELECTING = "selecting"
    WAITING_PROFILE = "waiting_profile"
    SEARCHING = "searching"
    BLINKING = "blinking"
    CONFIRMED = "confirmed"
    FILTERING = "filtering"
    RECONNECT = "reconnect"
    ATTACHING = "attaching"
    READY = "ready"
    LINK_LOST = "link_lost"
    USB_LOST = "usb_lost"
    STOPPING = "stopping"
    STOPPED = "stopped"
    ERROR = "error"


@dataclass(frozen=True)
class Status:
    phase: Phase
    battery: int | None = None
    charging: bool = False
    haptics: int = 0
    detail: str = ""
    controller_id: str | None = None
    position: int = 0
    total: int = 0
    rumble: int = 0
    usb_audio: int = 0

    def encode(self):
        return json.dumps(asdict(self), ensure_ascii=True)

    @classmethod
    def decode(cls, line):
        record = json.loads(line)
        if not isinstance(record, dict):
            raise ValueError("Invalid status message")
        phase = Phase(record["phase"])
        battery = record.get("battery")
        haptics = record.get("haptics", 0)
        charging = record.get("charging", False)
        detail = record.get("detail", "")
        controller_id = record.get("controller_id")
        position = record.get("position", 0)
        total = record.get("total", 0)
        rumble = record.get("rumble", 0)
        usb_audio = record.get("usb_audio", 0)
        if not (
            (battery is None or type(battery) is int and 0 <= battery <= 100)
            and type(haptics) is int and haptics >= 0
            and type(charging) is bool and isinstance(detail, str)
            and (controller_id is None or valid_controller_id(controller_id))
            and type(position) is int and type(total) is int and 0 <= position <= total
            and type(rumble) is int and rumble >= 0 and type(usb_audio) is int and usb_audio >= 0
        ):
            raise ValueError("Invalid status values")
        return cls(phase, battery, charging, haptics, detail, controller_id, position, total, rumble, usb_audio)
