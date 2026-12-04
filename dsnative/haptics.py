"""Four-channel USB PCM to Bluetooth actuator samples."""

from collections import deque
from struct import iter_unpack

from .reports import checksum

FRAMES = 32
PERIOD = FRAMES / 3000
SILENCE = bytes(FRAMES * 2)
SILENT_BLOCKS = 24


class PcmConverter:
    def __init__(self, intensity=100):
        self.intensity = intensity
        self.left = self.right = self.frames = 0
        self.block = bytearray()

    def _quantize(self, total):
        magnitude = (abs(total) * self.intensity + 204800) // 409600
        sample = min(127, magnitude) if total >= 0 else -min(128, magnitude)
        return sample & 255

    def push(self, pcm):
        for _, _, left, right in iter_unpack("<hhhh", pcm):
            self.left += left
            self.right += right
            self.frames += 1
            if self.frames != 16:
                continue
            self.block.extend((self._quantize(self.left), self._quantize(self.right)))
            self.left = self.right = self.frames = 0
            if len(self.block) == len(SILENCE):
                yield bytes(self.block)
                self.block.clear()


def encode_haptics(samples, sequence, counter):
    if len(samples) != len(SILENCE):
        raise ValueError("Expected 32 stereo actuator samples")
    body = bytearray(138)
    body[:13] = bytes((0x32, (sequence & 15) << 4, 0x91, 7, 0xFE, 0, 0, 0,
                       0, 0x20, counter & 255, 0x92, len(samples)))
    body[13:77] = samples
    return bytes(body) + checksum(0xA2, body)


class HapticsStream:
    def __init__(self, intensity=100):
        self.pcm = PcmConverter(intensity)
        self.blocks = deque(maxlen=4)
        self.drops = 0
        self.next_report = 0
        self.counter = 0
        self.silence_left = 0

    def submit(self, pcm):
        for block in self.pcm.push(pcm):
            block = block if any(1 < sample < 255 for sample in block) else SILENCE
            if self.active or block != SILENCE:
                self.drops += len(self.blocks) == self.blocks.maxlen
                self.blocks.append(block)

    @property
    def active(self):
        return bool(self.silence_left or self.blocks)

    def poll(self, now, sequence):
        if now < self.next_report or not self.active:
            return None
        samples = self.blocks.popleft() if self.blocks else SILENCE
        if samples != SILENCE:
            self.silence_left = SILENT_BLOCKS
        elif self.silence_left:
            samples = SILENCE
            self.silence_left -= 1
        else:
            self.counter = 0
            return None
        result = encode_haptics(samples, sequence, self.counter)
        self.next_report = (
            max(now + PERIOD * 0.75, self.next_report + PERIOD) if self.counter else now + PERIOD
        )
        self.counter = self.counter + 1 if self.active else 0
        return result
