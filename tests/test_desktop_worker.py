import asyncio
import os
import sys
from threading import Event, Thread
import unittest

from dsnative.desktop import Exited, WorkerProcess
from dsnative.desktop_worker import supervise, watch_parent
from dsnative.session_status import Phase, Status


class StatusTests(unittest.TestCase):
    def test_status_round_trip_and_reject_unknown_state(self):
        signal = Status(Phase.READY, 20, False, 91)
        self.assertEqual(Status.decode(signal.encode()), signal)
        for message in (
            '{"phase": "unrecognized"}',
            '{"phase": "ready", "battery": 101}',
            '{"phase": "ready", "haptics": -1}',
            '{"phase": "ready", "charging": 123}',
            "[]",
        ):
            with self.subTest(message=message), self.assertRaises(ValueError):
                Status.decode(message)

    def test_pipe_close_also_requests_cleanup(self):
        reader, writer = os.pipe()
        stopped = Event()
        thread = Thread(target=watch_parent, args=(reader, stopped))
        thread.start()
        os.close(writer)
        thread.join(1)
        os.close(reader)
        self.assertTrue(stopped.is_set())

    def test_window_sends_stop_and_waits_for_exit_status(self):
        code = (
            "from dsnative.session_status import Phase, Status\n"
            "import sys\n"
            "print(Status(Phase.READY, 35).encode(), flush=True)\n"
            "assert sys.stdin.readline().strip() == 'stop'\n"
            "print(Status(Phase.STOPPED).encode(), flush=True)\n"
        )
        worker = WorkerProcess([sys.executable, "-c", code])
        try:
            self.assertEqual(worker.events.get(timeout=5), Status(Phase.READY, 35))
            worker.stop()
            self.assertEqual(worker.events.get(timeout=5), Status(Phase.STOPPED))
            self.assertEqual(worker.events.get(timeout=5), Exited(0))
        finally:
            worker.stop()
            worker.process.wait(timeout=5)


class SupervisorTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_waits_for_operation_cleanup(self):
        ended = asyncio.Event()
        received = []
        stopped = Event()

        async def connection():
            try:
                stopped.set()
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0)
                ended.set()

        await asyncio.wait_for(supervise(connection(), stopped, received.append), 1)
        self.assertTrue(ended.is_set())
        self.assertEqual(received, [Status(Phase.STOPPING)])

    async def test_failure_during_cleanup_remains_visible(self):
        stopped = Event()

        async def connection():
            try:
                stopped.set()
                await asyncio.Event().wait()
            finally:
                raise OSError("could not restore filter")

        with self.assertRaisesRegex(OSError, "could not restore filter"):
            await asyncio.wait_for(supervise(connection(), stopped, lambda _: None), 1)
