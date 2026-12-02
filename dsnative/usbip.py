"""USB/IP server for one local USB device, implementing protocol 0x0111."""

import asyncio
import logging
import socket
import struct
from dataclasses import dataclass

from .device import CAPTURE_BYTES, CAPTURE_EP, INPUT_EP, OUTPUT_EP, PACKET_BYTES, PLAYBACK_EP, STALL
from .reports import PID, VID

VERSION = 0x0111
BUS_ID = b"1-1"
HOST = "127.0.0.1"
MAX_PENDING = 64
MAX_ISO_PACKETS = 64
MAX_TRANSFER = MAX_ISO_PACKETS * PACKET_BYTES
IO_TIMEOUT = 5
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Transfer:
    sequence: int
    direction: int
    endpoint: int
    length: int
    frame: int
    count: int
    setup: bytes
    data: bytes
    packets: tuple


def device_info(device):
    return struct.pack(">256s32sIIIHHHBBBBBB", b"/sys/devices/dsnative", BUS_ID,
                       1, 1, 2, VID, PID, 0x0100, 0, 0, 0,
                       1, 1, len(device.interfaces))


class ProtocolError(Exception):
    pass


async def read_packet(reader, size):
    return await asyncio.wait_for(reader.readexactly(size), IO_TIMEOUT)


async def read_transfer(reader, header, sequence, direction, endpoint):
    length, frame, count = struct.unpack_from(">iii", header, 24)
    if (
        direction not in (0, 1)
        or endpoint > 15
        or not 0 <= length <= MAX_TRANSFER
        or not -1 <= count <= MAX_ISO_PACKETS
    ):
        raise ProtocolError("Invalid URB header")
    data = await read_packet(reader, length) if direction == 0 and length else b""
    packets = ()
    if count > 0:
        raw = await read_packet(reader, 16 * count)
        packets = tuple((offset, size) for offset, size, _, _ in struct.iter_unpack(">IIII", raw))
        end = 0
        for offset, size in packets:
            if offset < end or offset + size > length or size > PACKET_BYTES:
                raise ProtocolError("Invalid isochronous packet boundary")
            end = offset + size
    return Transfer(sequence, direction, endpoint, length, frame, count, header[40:], data, packets)


class ImportSession:
    def __init__(self, device, writer):
        self.device = device
        self.writer = writer
        self.pending = {}
        self.tasks = set()

    async def run(self, reader):
        try:
            while True:
                # Idle between requests is legal. Bound the time to finish a partial header.
                first = await reader.readexactly(1)
                header = first + await read_packet(reader, 47)
                command, sequence, _, direction, endpoint = struct.unpack_from(">IIIII", header)
                if command == 2:
                    await self.unlink(sequence, struct.unpack_from(">I", header, 20)[0])
                    continue
                if command != 1 or sequence in self.pending:
                    raise ProtocolError("Unexpected USB/IP command or repeated sequence")
                transfer = await read_transfer(reader, header, sequence, direction, endpoint)
                if len(self.tasks) >= MAX_PENDING:
                    if (endpoint, direction) == (PLAYBACK_EP, 0):
                        self.device.audio_lost_packets += max(transfer.count, 0)
                    await self.finish(transfer, -11)
                    continue
                task = asyncio.create_task(self.complete(transfer))
                self.pending[sequence] = task
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)
        finally:
            tasks = tuple(self.tasks)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def unlink(self, sequence, target):
        task = self.pending.pop(target, None)
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.writer.write(struct.pack(">IIIIIi24x", 4, sequence, 0, 0, 0, -104 if task else 0))
        await asyncio.wait_for(self.writer.drain(), IO_TIMEOUT)

    async def complete(self, transfer):
        try:
            status, payload, actual = await self.dispatch(transfer)
            # Claim the completion before writing. UNLINK can now only report already completed.
            self.pending.pop(transfer.sequence)
            await self.finish(transfer, status, payload, actual)
        except (ConnectionError, OSError, TimeoutError):
            self.writer.close()
        except asyncio.CancelledError:
            raise
        except Exception:
            LOG.exception("Falha no processamento de uma URB")
            self.writer.close()

    async def dispatch(self, transfer):
        device = self.device
        if transfer.count > 0:
            return await self.audio(transfer)
        if transfer.endpoint == 0:
            kind, _, _, _, length = struct.unpack("<BBHHH", transfer.setup)
            if bool(kind & 0x80) != bool(transfer.direction) and length != 0:
                return STALL, b"", 0
            status, data = device.control(transfer.setup, transfer.data)
            return status, data, transfer.length if not transfer.direction and status == 0 else 0
        if transfer.endpoint == INPUT_EP and transfer.direction == 1:
            return 0, await device.inputs.get(), 0
        if transfer.endpoint == OUTPUT_EP and transfer.direction == 0:
            status = device.output(transfer.data)
            return status, b"", transfer.length if status == 0 else 0
        return STALL, b"", 0

    async def audio(self, transfer):
        device = self.device
        endpoint = transfer.endpoint
        playback = (endpoint, transfer.direction) == (PLAYBACK_EP, 0)
        capture = (endpoint, transfer.direction) == (CAPTURE_EP, 1)
        if not (playback or capture) or not device.audio_alt[endpoint]:
            return STALL, b"", 0
        if playback and any(size % 8 for _, size in transfer.packets):
            device.audio_lost_packets += transfer.count
            return STALL, b"", 0
        if capture and any(size % 4 or size > 196 for _, size in transfer.packets):
            return STALL, b"", 0
        stream = device.haptics
        generation = device.audio_generation[endpoint]
        loop = asyncio.get_running_loop()
        now = loop.time()
        start = max(now, device.audio_until[endpoint])
        if start - now > 0.100:
            if playback:
                device.audio_lost_packets += transfer.count
            return -11, b"", 0
        end = start + transfer.count / 1000
        device.audio_until[endpoint] = end
        # Consume the accepted PCM at its frame boundary, rather than completing a stream
        # of USB writes as fast as the client can submit them.
        await asyncio.sleep(max(0, end - now))
        if generation != device.audio_generation[endpoint]:
            if playback:
                device.audio_lost_packets += transfer.count
            return -104, b"", 0
        if capture:
            device.capture_packets += transfer.count
            # Preserve capture topology. The physical Bluetooth mic is not opened.
            return 0, bytes(sum(min(size, CAPTURE_BYTES) for _, size in transfer.packets)), 0
        if device.haptics is stream and device.online:
            device.audio_urbs += 1
            for offset, size in transfer.packets:
                if size:
                    device.submit_audio(transfer.data[offset:offset + size])
                else:
                    device.audio_lost_packets += 1
                    # Keep the 1 ms interval without counting synthetic silence as game PCM.
                    stream.submit(bytes(48 * 8))
        else:
            device.audio_lost_packets += transfer.count
        return 0, b"", sum(size for _, size in transfer.packets)

    async def finish(self, transfer, status, payload=b"", actual=0):
        payload = payload[:transfer.length] if transfer.direction == 1 else b""
        if transfer.direction == 1:
            actual = len(payload)
        packets = bytearray()
        for offset, size in transfer.packets:
            transferred = 0 if status else size
            if transfer.direction == 1:
                transferred = min(transferred, CAPTURE_BYTES)
            packets.extend(struct.pack(">IIIi", offset, size, transferred, status))
        header = struct.pack(">IIIIIiiiii8x", 3, transfer.sequence, 0, 0, 0,
                             status, actual, transfer.frame if packets else 0,
                             transfer.count, transfer.count if status and packets else 0)
        self.writer.write(header + payload + packets)
        await asyncio.wait_for(self.writer.drain(), IO_TIMEOUT)


class LoopbackServer:
    def __init__(self, device):
        self.device = device
        self.server = None
        self.importer = None
        self.connections = {}
        self.closing = False

    async def start(self, port):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind((HOST, port))
            listener.listen(8)
            listener.setblocking(False)
            self.server = await asyncio.start_server(self.accept, sock=listener, limit=2 * MAX_TRANSFER)
        except BaseException:
            listener.close()
            raise
        return listener.getsockname()[1]

    async def close(self):
        self.closing = True
        self.server.close()
        connections = tuple(self.connections.items())
        for task, writer in connections:
            writer.transport.abort()
            task.cancel()
        await asyncio.gather(*(task for task, _ in connections), return_exceptions=True)
        await self.server.wait_closed()

    async def accept(self, reader, writer):
        if self.closing or len(self.connections) >= 4:
            writer.close()
            return
        task = asyncio.current_task()
        self.connections[task] = writer
        try:
            writer.get_extra_info("socket").setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            version, command, status = struct.unpack(">HHI", await read_packet(reader, 8))
            if version != VERSION or status != 0:
                raise ProtocolError("Invalid USB/IP negotiation")
            if command == 0x8005:
                devices = b""
                if self.device.online:
                    interfaces = b"".join(bytes((*interface, 0)) for interface in self.device.interfaces)
                    devices = device_info(self.device) + interfaces
                writer.write(struct.pack(">HHII", VERSION, 5, 0, int(bool(devices))) + devices)
                await asyncio.wait_for(writer.drain(), IO_TIMEOUT)
                return
            if command != 0x8003:
                raise ProtocolError("Unexpected USB/IP negotiation command")
            bus = await read_packet(reader, 32)
            if bus.rstrip(b"\0") != BUS_ID or self.importer is not None or not self.device.online:
                writer.write(struct.pack(">HHI", VERSION, 3, 1))
                await asyncio.wait_for(writer.drain(), IO_TIMEOUT)
                return
            self.importer = writer
            self.device.reset_usb()
            writer.write(struct.pack(">HHI", VERSION, 3, 0) + device_info(self.device))
            await asyncio.wait_for(writer.drain(), IO_TIMEOUT)
            LOG.info("USB/IP conectado | barramento 1-1")
            await ImportSession(self.device, writer).run(reader)
        except (ProtocolError, asyncio.IncompleteReadError, TimeoutError, OSError) as exc:
            LOG.debug("Sessão USB/IP encerrada: %s", type(exc).__name__)
        finally:
            if self.importer is writer:
                self.importer = None
                self.device.reset_usb()
                LOG.info("USB/IP desconectado | barramento 1-1")
            writer.close()
            self.connections.pop(task)
