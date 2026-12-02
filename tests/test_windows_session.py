import asyncio
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from dsnative.windows_session import FilterChanges, FilterState, WindowsSession, WindowsTools, imported_port, physical_instances

GUID = "{00001124-0000-1000-8000-00805f9b34fb}"
NODE = rf"HID\{GUID}_VID&0002054C_PID&0CE6\8&00000000&0&0000"
PARENT = rf"BTHENUM\{GUID}_VID&0002054C_PID&0CE6\7&00000000&0&0"
USB_NODE = r"HID\VID_054C&PID_0CE6&MI_03\4&00000000&0&0000"
SYMBOLIC = rb"\\?\HID#example"
APP = r"C:\Program Files\DSNative\DSNative.exe"
OTHER_APP = r"C:\Program Files\Some Controller App\bridge.exe"


def devices():
    return [{"devices": [{
        "present": True, "symbolicLink": SYMBOLIC.decode(),
        "deviceInstancePath": NODE, "baseContainerDeviceInstancePath": PARENT,
    }]}]


class FakeTools:
    def __init__(self):
        self.attached = None
        self.isolated = True
        self.fail_after_apply = False
        self.enabled = False
        self.inverse = False
        self.hidden = set()
        self.allowed = {OTHER_APP}

    def filter_state(self):
        return FilterState(self.enabled, self.inverse, frozenset(self.hidden), frozenset(self.allowed))

    def devices(self):
        return devices()

    def apply_filter(self, args):
        arguments = iter(args)
        for arg in arguments:
            if arg == "--cloak-on":
                self.enabled = True
            elif arg == "--cloak-off":
                self.enabled = False
            elif arg == "--dev-hide":
                self.hidden.add(next(arguments))
            elif arg == "--dev-unhide":
                self.hidden.discard(next(arguments))
            elif arg == "--app-reg":
                self.allowed.add(next(arguments))
            elif arg == "--app-unreg":
                self.allowed.discard(next(arguments))
            else:
                raise AssertionError(arg)
        if self.fail_after_apply:
            self.fail_after_apply = False
            raise OSError("driver command did not complete")

    def physical_isolated(self, hid_path):
        assert hid_path == SYMBOLIC
        return self.isolated

    def port(self, tcp):
        return 3 if self.attached == tcp else None

    def attach(self, tcp):
        self.attached = tcp

    def detach(self, tcp):
        if tcp == self.attached:
            self.attached = None


class SessionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.tools = FakeTools()
        self.session = WindowsSession(self.tools, self.root, APP)

    async def test_filters_exact_controller_and_restores_on_exit(self):
        self.session.prepare(SYMBOLIC)
        self.assertEqual(self.tools.hidden, {NODE, PARENT})
        self.assertEqual(self.tools.allowed, {APP, OTHER_APP})
        await self.session.attach_when_ready(SimpleNamespace(online=True), 43345)
        self.assertEqual(self.tools.attached, 43345)
        self.session.cleanup()
        self.assertIsNone(self.tools.attached)
        self.assertFalse(self.tools.enabled)
        self.assertEqual(self.tools.allowed, {OTHER_APP})
        self.assertFalse(self.session.journal.exists())

    def test_partial_apply_is_recovered_by_the_next_session(self):
        self.tools.fail_after_apply = True
        with self.assertRaises(OSError):
            self.session.prepare(SYMBOLIC)
        self.assertTrue(self.session.journal.exists())
        restart = WindowsSession(self.tools, self.root, APP)
        restart.recover()
        self.assertFalse(self.tools.enabled)
        self.assertEqual(self.tools.hidden, set())
        self.assertEqual(self.tools.allowed, {OTHER_APP})
        self.assertFalse(restart.journal.exists())

    def test_cleanup_preserves_other_entries_added_while_running(self):
        self.session.prepare(SYMBOLIC)
        self.tools.hidden.add(USB_NODE)
        self.session.cleanup()
        self.assertEqual(self.tools.hidden, {USB_NODE})
        self.assertTrue(self.tools.enabled)

    async def test_cancelled_attach_waits_for_the_driver_before_cleanup(self):
        self.session.prepare(SYMBOLIC)
        entered, release = Event(), Event()
        base_attach = self.tools.attach

        def slow_attach(port):
            entered.set()
            if not release.wait(2):
                raise OSError("attach did not release")
            base_attach(port)

        self.tools.attach = slow_attach
        job = asyncio.create_task(self.session.attach_when_ready(SimpleNamespace(online=True), 43345))
        self.assertTrue(await asyncio.to_thread(entered.wait, 1))
        job.cancel()
        await asyncio.sleep(0)
        self.assertFalse(job.done())
        release.set()
        with self.assertRaises(asyncio.CancelledError):
            await job
        self.session.cleanup()
        self.assertIsNone(self.tools.attached)
        self.assertFalse(self.session.journal.exists())

    def test_disabled_filter_with_another_controller_is_preserved(self):
        self.tools.hidden.add(USB_NODE)
        with self.assertRaises(OSError):
            self.session.prepare(SYMBOLIC)
        self.assertFalse(self.session.journal.exists())
        self.assertFalse(self.tools.enabled)
        self.assertEqual(self.tools.hidden, {USB_NODE})

    def test_unrelated_or_malformed_journal_is_never_executed(self):
        self.session.journal.write_text(
            '{"devices": [], "app": "C:\\\\Windows\\\\System32\\\\cmd.exe", "enabled_cloak": true}',
            encoding="utf-8",
        )
        with self.assertRaises(OSError):
            self.session.recover()
        self.assertTrue(self.session.journal.exists())


class DiscoveryTests(unittest.TestCase):
    def test_driver_tools_do_not_inherit_the_bridge_control_pipe(self):
        result = subprocess.CompletedProcess([], 0, stdout="ok", stderr="")
        with patch.object(subprocess, "CREATE_NO_WINDOW", 0, create=True), \
                patch.object(subprocess, "run", return_value=result) as command:
            self.assertEqual(WindowsTools.run("HidHideCLI.exe", "--dev-gaming"), "ok")
        self.assertEqual(command.call_args.kwargs["stdin"], subprocess.DEVNULL)

    def test_selected_path_uses_only_its_bluetooth_instances(self):
        self.assertEqual(physical_instances(devices(), SYMBOLIC.lower()), (NODE, PARENT))
        rows = devices()
        rows[0]["devices"][0]["baseContainerDeviceInstancePath"] = USB_NODE
        self.assertEqual(physical_instances(rows, SYMBOLIC), (NODE,))
        with self.assertRaises(OSError):
            physical_instances(rows, b"some-other-symlink")

    def test_usbip_port_is_matched_by_exact_url(self):
        sample = """Imported USB devices
Port 01: device in use at Full Speed(12Mbps)
           -> usbip://192.168.1.2:43345/1-1
Port 22: device in use at Full Speed(12Mbps)
           -> usbip://127.0.0.1:43345/1-1
Port 03: device in use at Full Speed(12Mbps)
           -> usbip://127.0.0.1:43346/1-1
"""
        self.assertEqual(imported_port(sample, 43345), 22)
        self.assertEqual(imported_port(sample, 43346), 3)
        self.assertIsNone(imported_port(sample, 3240))

    def test_filter_parse_and_preserve_preexisting_cloak(self):
        state = FilterState.parse(f'--inv-off\n--cloak-on\n--dev-hide "{NODE}"\n--app-reg "{APP}"')
        changes = FilterChanges.plan(state, (NODE, PARENT), APP)
        self.assertEqual(changes.enable(), ["--dev-hide", PARENT])
        self.assertFalse(changes.enabled_cloak)
        self.assertIsNone(changes.app)
        with self.assertRaises(OSError):
            FilterState.parse("--inv-off\n--cloak-on\n--dev-hide invalid")
