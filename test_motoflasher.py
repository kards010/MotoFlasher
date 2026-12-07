"""Offline tests. No adb/fastboot commands are sent to hardware."""
import hashlib
import threading
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import motoflasher as m


def step(op='flash', part='boot', name='boot.img', var='', md5='', num=1):
    return dict(operation=op, partition=part, filename=name, var=var, md5=md5, num=num, enabled=True)


class StorageVariantTests(unittest.TestCase):
    def test_capacity_detection_various_sizes(self):
        cases = {"128GB vendor": 128, "256GB SAMSUNG": 256, "512GB vendor": 512,
                 "512 GB": 512, "1TB": 1024, "2 TB device": 2048}
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(m.storage_capacity_gb(value), expected)

    def test_missing_or_ambiguous_storage_is_unknown(self):
        for value in ("", "unknown", "UFS vendor", "0GB", "15GB", "256.5GB",
                      "256GiB", "abc 256GB", "not available"):
            with self.subTest(value=value):
                self.assertIsNone(m.storage_capacity_gb(value))

    def test_256gb_is_reported_but_not_granted_512gb_pinned_profile(self):
        with self.assertRaisesRegex(ValueError, "detected UFS 256 GB"):
            m.reference_storage_check({"ufs": "256GB SAMSUNG"}, "Global conversion")
        self.assertTrue(m.reference_storage_check({"ufs": "512 GB vendor"}, "Global conversion"))

    def test_normal_stock_preflight_not_capacity_gated(self):
        # Generic same-product firmware logic checks model / patch, not UFS.
        for size in (128, 256, 512, 1024):
            with self.subTest(size=size):
                self.assertIsNone(m.flash_preflight(
                    "2026-10-01", "2026-11-01", "device", "explicit XML",
                    "example_product", "example_product", "normal", False))


class ADBDetectionTests(unittest.TestCase):
    def test_adb_states_preserve_authorization_and_daemon_banner(self):
        output = "* daemon started successfully\nList of devices attached\nABC123\tdevice product:foo\n"
        self.assertEqual(m.adb_device_states(output), [("ABC123", "device")])
        self.assertEqual(m.adb_device_states("List of devices attached\nABC123 unauthorized\n"),
                         [("ABC123", "unauthorized")])
        self.assertEqual(m.adb_device_states("ABC123 offline\n"), [("ABC123", "offline")])

    def test_no_ambiguous_adb_selection(self):
        app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
        app._log = Mock()
        app._run_subprocess = Mock(return_value=(0, "List of devices attached\nONE device\nTWO unauthorized\n"))
        with patch.object(m.Path, "is_file", return_value=False):
            binary, serial, ambiguous, states = app._probe_adb_connection("fake-adb")
        self.assertEqual(binary, "fake-adb")
        self.assertIsNone(serial)
        self.assertTrue(ambiguous)
        self.assertEqual(len(states), 2)

    def test_known_adb_fallback(self):
        app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
        app._log = Mock()
        app._run_subprocess = Mock(side_effect=[
            (0, "List of devices attached\n"),
            (0, "List of devices attached\nONE device\n")])
        with patch.object(m.Path, "is_file", return_value=True):
            binary, serial, ambiguous, states = app._probe_adb_connection("fake-adb", silent=True)
        self.assertEqual(binary.replace(chr(92), "/").casefold(), "c:/adb/adb.exe")
        self.assertEqual(serial, "ONE")
        self.assertFalse(ambiguous)

    def test_missing_tool_and_unauthorized_report(self):
        app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
        app._log = Mock()
        app._run_subprocess = Mock(return_value=(0, "List of devices attached\nPHONE unauthorized\n"))
        with patch.object(m.Path, "is_file", return_value=False):
            _, serial, ambiguous, states = app._probe_adb_connection("fake-adb")
        self.assertIsNone(serial)
        self.assertFalse(ambiguous)
        self.assertEqual(states, [("PHONE", "unauthorized")])


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name).resolve()
        self.image = self.folder / 'boot.img'
        self.image.write_bytes(b'test image')
        self.md5 = hashlib.md5(self.image.read_bytes()).hexdigest()

    def test_calendar(self):
        self.assertIsNone(m.parse_security_patch_tuple('2026-02-31'))
        self.assertIsNone(m.parse_security_patch_tuple('2026-02'))
        self.assertIsNone(m.is_lower_security_patch('unknown', '2026-10-01'))
        self.assertEqual(m.parse_security_patch_tuple('2024-02-29'), (2024, 2, 29))

    def test_boot_headers(self):
        for version in range(5):
            with self.subTest(version=version):
                h = bytearray(1600)
                h[:8] = b'ANDROID!'
                struct.pack_into('<I', h, 40, version)
                struct.pack_into('<I', h, 16 if version >= 3 else 44, (26 << 4) | 10)
                self.image.write_bytes(h)
                self.assertEqual(m.decode_android_boot_image_patch(self.image), '2026-10-01')
        self.image.write_bytes(b'VNDRBOOT' + bytes(1600))
        self.assertIsNone(m.decode_android_boot_image_patch(self.image))

    def test_avb(self):
        key, val = b'com.android.build.system.security_patch', b'2026-10-05'
        payload = struct.pack('>QQ', len(key), len(val)) + key + b'\0' + val + b'\0'
        payload += bytes((-len(payload)) % 8)
        desc = struct.pack('>QQ', 0, len(payload)) + payload
        h = bytearray(256)
        h[:4] = b'AVB0'
        struct.pack_into('>QQ', h, 12, 0, len(desc))
        struct.pack_into('>QQ', h, 96, 0, len(desc))
        self.image.write_bytes(h + desc)
        self.assertEqual(m.avb_system_patches(self.image), {'2026-10-05'})
        self.image.write_bytes(h + desc[:-1])
        self.assertEqual(m.avb_system_patches(self.image), set())

    def test_paths(self):
        self.assertEqual(m.safe_image_path(self.folder, 'boot.img'), self.image)
        for name in ('../boot.img', 'C:\\boot.img', '/boot.img', '--slot=a', 'missing.img'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                m.safe_image_path(self.folder, name)

    def test_operations(self):
        self.assertEqual(m.step_args(step(), self.folder), ['flash', 'boot', str(self.image)])
        self.assertEqual(m.step_args(step('oem', '', '', 'fb_mode_set'), self.folder), ['oem','fb_mode_set'])
        for s in (step('oem','','','lock'), step('erase','modemst1',''), step('flash','--slot','boot.img'), step('flashing','','','unlock')):
            with self.assertRaises(ValueError):
                m.step_args(s, self.folder)
        self.assertTrue(m.protected_step(step(part='bootloader_a')))

    def test_patch_sources_and_product(self):
        args = ['2026-10-01','2026-10-05','device','explicit XML','demo','demo','normal',False]
        m.flash_preflight(*args)
        for index, value in ((0,'unknown'), (1,'2026-09-01'),(2,'estimate'),(3,'boot month'),(5,'other'),(6,'disable_verity'),(7,True)):
            bad = args.copy(); bad[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                m.flash_preflight(*bad)

    def test_props(self):
        self.assertEqual(m.normalized_props('(bootloader) product: demo\nsecurity-patch[0]: 2026-10-05')['security-patch'], '2026-10-05')
        self.assertEqual(m.fastboot_serials('A fastboot\nB fastbootd'), ['A','B'])

    def worker(self, dry=False, rc=0, abort=False, md5=None, present=True):
        app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
        app.root = Mock()
        app._log = Mock()
        app._finish_flash = Mock()
        app._target_present = Mock(return_value=present)
        app.abort_requested = abort
        app.device_patch_cache = {}
        app._save_patch_cache = Mock()
        def fake(args, **kwargs):
            return (0, 'product: demo') if 'getvar' in args else (rc, 'FAILED' if rc else 'OKAY')
        app._run_subprocess = Mock(side_effect=fake)
        a = step(md5=self.md5 if md5 is None else md5)
        b = step(md5=self.md5, num=2)
        app._flash_worker([a,b], dry, self.folder, 'fake-fastboot', 'SERIAL1', 'normal', 'demo')
        return app

    def test_dry_run_never_runs_commands(self):
        app = self.worker(dry=True)
        app._run_subprocess.assert_not_called()
        self.assertIn('Dry-run complete', app._finish_flash.call_args.args[0])

    def test_failure_stops_and_targets_serial(self):
        app = self.worker(rc=1)
        calls = [c.args[0] for c in app._run_subprocess.call_args_list]
        self.assertEqual(len(calls), 2)  # product check, first flash; no second flash
        self.assertEqual(calls[1][:4], ['fake-fastboot','-s','SERIAL1','flash'])
        self.assertIn('Failed', app._finish_flash.call_args.args[0])

    def test_bad_checksum_and_abort_no_commands(self):
        for kwargs in ({'md5':'0'*32}, {'abort':True}, {'present':False}):
            app = self.worker(**kwargs)
            app._run_subprocess.assert_not_called()
            self.assertNotIn('completed', app._finish_flash.call_args.args[0])

    def test_success(self):
        app = self.worker()
        self.assertEqual(app._run_subprocess.call_count, 3)
        self.assertIn('Commands completed', app._finish_flash.call_args.args[0])

    def test_streaming_and_failed_output(self):
        app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
        app._log = Mock()
        rc, out = app._run_subprocess([sys.executable, '-c', 'print("FAILED (remote: test)")'], timeout=5)
        self.assertNotEqual(rc, 0)
        self.assertIn('FAILED', out)


class LegacyTests(unittest.TestCase):
    setUp = SafetyTests.setUp
    # Separate tests of the restored mode; no real device/tool calls.
    def test_lock_state_and_avr_identity(self):
        props = m.normalized_props("(bootloader) product: avr\n(bootloader) sku: XT2611-1\n(bootloader) securestate: flashing_locked:SDP\n(bootloader) ro.build.fingerprint[0]: Lenovo/avr_cn/avr:17/A171WWH.42-35\n(bootloader) ro.build.fingerprint[1]: -16/id:user/release-keys")
        self.assertEqual(props['ro.build.fingerprint'], 'Lenovo/avr_cn/avr:17/A171WWH.42-35-16/id:user/release-keys')
        self.assertEqual(m.bootloader_state(props), 'LOCKED')
        with self.assertRaises(ValueError):
            m.legacy_preflight(props, 'avr_g')
        props['securestate'] = 'flashing_unlocked:SDP'
        m.legacy_preflight(props, 'avr_g')
        props['sku'] = 'unrelated'
        with self.assertRaises(ValueError):
            m.legacy_preflight(props, 'avr_g')
        self.assertEqual(m.bootloader_state({'unlocked':'yes','securestate':'flashing_locked:SDP'}), 'UNKNOWN')
        self.assertEqual(m.bootloader_state({'iswarrantyvoid':'yes'}), 'UNKNOWN')

    def test_legacy_profile(self):
        for part in ('partition', 'bootloader', 'abl_a'):
            self.assertTrue(m.legacy_skip_reason(step(part=part), 'disable_verity'))
        self.assertFalse(m.legacy_skip_reason(step(), 'disable_verity')) # original retains boot flash
        vb = step(part='vbmeta_system')
        self.assertTrue(m.legacy_skip_reason(vb, 'skip'))
        self.assertFalse(m.legacy_skip_reason(vb, 'disable_verity'))
        self.assertEqual(m.step_args(vb, self.folder, 'disable_verity'), ['--disable-verity','--disable-verification','flash','vbmeta_system',str(self.image)])
        self.assertEqual(m.step_args(vb, self.folder), ['flash','vbmeta_system',str(self.image)])
        self.assertFalse(m.legacy_skip_reason(step('erase','apdp',''), 'normal'))
        self.assertFalse(m.legacy_skip_reason(step('erase','userdata',''), 'normal'))
        self.assertFalse(m.legacy_skip_reason(step('erase','modemst1',''), 'normal'))

    def test_auto_mode_and_manual_choice(self):
        app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
        app.is_flashing = False
        app.steps = [step()]
        app.loaded_xml = self.folder / 'flashfile.xml'
        app.device_serial = 'fake'
        app.device_sec_patch = '2026-10-01'
        app.fw_patch_var = Mock(); app.fw_patch_var.get.return_value = 'FW Patch: 2026-08-01'
        app.arb_safe_var = Mock(); app.vbmeta_mode_var = Mock()
        app._log = Mock(); app._recompute_step_states = Mock()
        app._evaluate_auto_arb()
        app.arb_safe_var.set.assert_called_once_with(True)
        app.vbmeta_mode_var.set.assert_called_once_with('disable_verity')
        app._evaluate_auto_arb()
        self.assertEqual(app.vbmeta_mode_var.set.call_count, 1)
        app.device_sec_patch = '2026-07-01'
        app._evaluate_auto_arb()
        app.arb_safe_var.set.assert_called_with(False)
        app.vbmeta_mode_var.set.assert_called_with('normal')

    def test_legacy_worker_fresh_lock_and_flags(self):
        for lock in ('flashing_locked:SDP','flashing_unlocked:SDP'):
            with self.subTest(lock=lock):
                app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
                app.root=Mock(); app._log=Mock(); app._finish_flash=Mock()
                app._target_present=Mock(return_value=True); app.abort_requested=False
                app.device_patch_cache={}; app._save_patch_cache=Mock()
                def fake(args, **kwargs):
                    if 'all' in args:
                        return 0, f'product: avr\nsku: XT2611-1\nsecurestate: {lock}\nro.build.fingerprint: Lenovo/avr_cn/avr:17/build/id:user/release-keys'
                    if 'getvar' in args:
                        return 0, 'product: avr'
                    return 0, 'OKAY'
                app._run_subprocess=Mock(side_effect=fake)
                a=step(part='vbmeta',md5=self.md5)
                app._flash_worker([a], False, self.folder, 'fake-fastboot','SERIAL1','disable_verity','avr',True,'avr_g')
                writes=[c.args[0] for c in app._run_subprocess.call_args_list if 'flash' in c.args[0]]
                if lock == 'flashing_locked:SDP':
                    self.assertEqual(writes,[])
                    self.assertIn('Failed',app._finish_flash.call_args.args[0])
                else:
                    self.assertEqual(writes,[['fake-fastboot','-s','SERIAL1','--disable-verity','--disable-verification','flash','vbmeta',str(self.image)]])
                    self.assertIn('Commands completed',app._finish_flash.call_args.args[0])

    def test_legacy_dry_run_has_no_device_calls(self):
        app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
        app.root=Mock(); app._log=Mock(); app._finish_flash=Mock()
        app.abort_requested=False; app._run_subprocess=Mock()
        app._flash_worker([step(part='vbmeta',md5=self.md5)], True, self.folder, 'fake-fastboot','SERIAL1','disable_verity','avr',True,'avr_g')
        app._run_subprocess.assert_not_called()
        self.assertIn('Dry-run complete',app._finish_flash.call_args.args[0])
        self.assertTrue(any('--disable-verity --disable-verification flash vbmeta' in c.args[0] for c in app._log.call_args_list))


class DeviceRefreshTests(unittest.TestCase):
    def app(self):
        app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
        app.root = Mock()
        app.root.after.return_value = 'timer'
        app._log = Mock()
        app.is_flashing = app.quick_busy = False
        app.refresh_busy = True
        app._poll_after_id = None
        app._pending_read = None
        app.conn_mode = 'FASTBOOT'
        app.device_serial = 'SERIAL1'
        app.fastboot_path = 'fake-fastboot'
        app.fastboot_bin_var = Mock()
        app.fastboot_bin_var.get.return_value = 'fake-fastboot'
        return app

    def test_read_queued_during_refresh(self):
        app = self.app()
        app._quick_target = Mock()
        cb = Mock()
        app._run_quick_cmd(['oem', 'get_unlock_data'], cb)
        self.assertEqual(app._pending_read, ('fake-fastboot', 'SERIAL1', ['oem','get_unlock_data'], cb))
        app._quick_target.assert_not_called()
        app._run_quick_cmd = Mock()
        app._finish_device_refresh()
        app._run_quick_cmd.assert_called_once_with(['oem','get_unlock_data'], cb)
        self.assertFalse(app.refresh_busy)
        self.assertIsNone(app._pending_read)
        app.root.after.assert_called_once_with(15000, app._poll_device_loop)

    def test_changed_target_cancels_read(self):
        for attr, val in [('device_serial','SERIAL2'), ('conn_mode','OFFLINE')]:
            app = self.app()
            app._run_quick_cmd(['getvar','all'])
            setattr(app, attr, val)
            app._run_quick_cmd = Mock()
            app._finish_device_refresh()
            app._run_quick_cmd.assert_not_called()
            self.assertIsNone(app._pending_read)

    def test_mutations_never_queued(self):
        app = self.app()
        app._run_subprocess = Mock()
        with patch.object(m.messagebox, 'showinfo') as info:
            for args in (['reboot'], ['oem','unlock','TEST'], ['erase','carrier']):
                app._run_quick_cmd(args)
                self.assertIsNone(app._pending_read)
            info.assert_not_called()
        app._run_subprocess.assert_not_called()
        self.assertEqual(app._log.call_count, 3)

    def test_poll_skips_active_operation(self):
        app = self.app()
        app._refresh_device_worker = Mock()
        app._poll_device_loop()
        app._refresh_device_worker.assert_not_called()
        app.root.after.assert_called_once_with(2000, app._poll_device_loop)

    def test_single_device_still_required(self):
        app = self.app()
        for out, expected in [('SERIAL1 fastboot',True), ('SERIAL1 fastboot\nSERIAL2 fastboot',False), ('SERIAL2 fastboot',False), ('',False)]:
            app._run_subprocess = Mock(return_value=(0,out))
            self.assertEqual(app._target_present('fake-fastboot','SERIAL1'), expected)

    def test_device_parser_accepts_windows_spacing_and_dedupes(self):
        self.assertEqual(m.fastboot_serials("SERIAL1\tfastboot\r\nSERIAL1 fastboot\n"), ["SERIAL1"])
        self.assertEqual(m.fastboot_serials("SERIAL1 FASTBOOT\nSERIAL2 fastbootd\n"), ["SERIAL1", "SERIAL2"])
        self.assertEqual(m.fastboot_serials("List of devices attached\nerror: not found"), [])

    def test_stale_connection_triggers_read_only_refresh_without_write(self):
        app = self.app()
        app.refresh_busy = False
        app.conn_mode = "OFFLINE"
        app.device_serial = "N/A"
        app._refresh_device_worker = Mock()
        app._run_subprocess = Mock()
        with patch.object(m.messagebox, "showinfo") as info:
            self.assertIsNone(app._quick_target())
        app._refresh_device_worker.assert_called_once_with(silent=False)
        app._run_subprocess.assert_not_called()
        info.assert_not_called()
        self.assertIn("Read-only refresh requested", app._log.call_args.args[0])

    def test_adb_mode_does_not_start_refresh_or_show_repeat_popup(self):
        app = self.app()
        app.refresh_busy = False
        app.conn_mode = "ADB"
        app.device_serial = "ONE"
        app._refresh_device_worker = Mock()
        app._run_subprocess = Mock()
        with patch.object(m.messagebox, "showinfo") as info:
            for _ in range(2):
                self.assertIsNone(app._quick_target())
        info.assert_not_called()
        app._refresh_device_worker.assert_not_called()
        app._run_subprocess.assert_not_called()
        self.assertIn("Android (ADB) mode", app._log.call_args.args[0])

    def test_fastboot_mode_hint_is_contextual(self):
        self.assertIn("Enter Fastboot", m.fastboot_mode_hint("ADB", "LOCKED"))
        self.assertIn("already LOCKED", m.fastboot_mode_hint("FASTBOOT", "LOCKED"))
        self.assertIn("manual lock", m.fastboot_mode_hint("FASTBOOT", "UNLOCKED"))
        self.assertIn("Refresh Device", m.fastboot_mode_hint("OFFLINE", "UNKNOWN"))

    def test_reboot_bootloader_from_adb_routes_to_confirmed_adb_flow(self):
        app = self.app()
        app.conn_mode = "ADB"
        app.enter_fastboot_from_adb = Mock()
        app._run_quick_cmd = Mock()
        app._quick_target = Mock()
        app.reboot_to_bootloader()
        app.enter_fastboot_from_adb.assert_called_once_with()
        app._run_quick_cmd.assert_not_called()
        app._quick_target.assert_not_called()

    def test_reboot_bootloader_from_fastboot_uses_fastboot_target(self):
        app = self.app()
        app.conn_mode = "FASTBOOT"
        app.enter_fastboot_from_adb = Mock()
        app._run_quick_cmd = Mock()
        app.reboot_to_bootloader()
        app._run_quick_cmd.assert_called_once_with(["reboot-bootloader"])
        app.enter_fastboot_from_adb.assert_not_called()

    def test_reboot_bootloader_from_offline_does_not_queue_reboot(self):
        app = self.app()
        app.conn_mode = "OFFLINE"
        app.enter_fastboot_from_adb = Mock()
        app._run_quick_cmd = Mock()
        app._quick_target = Mock(return_value=None)
        app.reboot_to_bootloader()
        app._quick_target.assert_called_once_with()
        app._run_quick_cmd.assert_not_called()
        app.enter_fastboot_from_adb.assert_not_called()

    def test_enter_fastboot_from_adb_requires_explicit_confirmation(self):
        app = self.app()
        app.refresh_busy = False
        app.conn_mode = "ADB"
        app.device_serial = "ONE"
        app.adb_path = "fake-adb"
        app._run_subprocess = Mock()
        with patch.object(m.messagebox, "askyesno", return_value=False) as ask, \
             patch.object(m.threading, "Thread") as thread:
            app.enter_fastboot_from_adb()
        ask.assert_called_once()
        thread.assert_not_called()
        app._run_subprocess.assert_not_called()

    def test_enter_fastboot_from_adb_targets_only_authorized_device(self):
        for devices, should_reboot in [
            ("List of devices attached\nONE\tdevice\n", True),
            ("List of devices attached\nONE\tunauthorized\n", False),
            ("List of devices attached\nONE\tdevice\nTWO\tdevice\n", False),
        ]:
            with self.subTest(devices=devices):
                app = self.app()
                app.refresh_busy = False
                app.conn_mode = "ADB"
                app.device_serial = "ONE"
                app.adb_path = "fake-adb"
                app._set_offline = Mock()
                app._finish_quick_command = Mock()
                app._run_subprocess = Mock(side_effect=lambda cmd, **kw:
                    (0, devices) if cmd == ["fake-adb", "devices"] else (0, ""))
                app.root.after.side_effect = lambda _ms, fn: fn()
                with patch.object(m.messagebox, "askyesno", return_value=True), \
                     patch.object(m.threading, "Thread") as thread:
                    app.enter_fastboot_from_adb()
                    worker = thread.call_args.kwargs["target"]
                    worker()
                commands = [call.args[0] for call in app._run_subprocess.call_args_list]
                reboot = ["fake-adb", "-s", "ONE", "reboot", "bootloader"]
                self.assertEqual(reboot in commands, should_reboot)
                app._finish_quick_command.assert_called_once()

    def test_changed_fastboot_path_triggers_recheck_no_write(self):
        app = self.app()
        app.refresh_busy = False
        app.detected_fastboot_path = "some-other-fastboot.exe"
        app._refresh_device_worker = Mock()
        app._run_subprocess = Mock()
        with patch.object(m.messagebox, "showinfo") as info:
            self.assertIsNone(app._quick_target())
        info.assert_not_called()
        app._refresh_device_worker.assert_called_once_with(silent=False)
        app._run_subprocess.assert_not_called()

    def test_known_fastboot_fallback_is_read_only_and_unambiguous(self):
        app = self.app()
        app._log = Mock()
        app._run_subprocess = Mock(side_effect=[
            (0, ""), (0, "SERIAL1\tfastboot")])
        with patch.object(m.Path, "is_file", return_value=True):
            binary, serial, ambiguous = app._probe_fastboot_connection("fake-fastboot", silent=True)
        self.assertFalse(ambiguous)
        self.assertEqual(serial, "SERIAL1")
        self.assertEqual(binary.replace("\\", "/").casefold(), "c:/adb/fastboot.exe")
        self.assertEqual([c.args[0][-1] for c in app._run_subprocess.call_args_list], ["devices", "devices"])

    def test_empty_fastboot_list_is_not_logged_as_failure(self):
        app = self.app()
        app._log = Mock()
        app._run_subprocess = Mock(return_value=(0, ""))
        with patch.object(m.Path, "is_file", return_value=False):
            _, serial, ambiguous = app._probe_fastboot_connection("fake-fastboot", silent=False)
        self.assertIsNone(serial)
        self.assertFalse(ambiguous)
        self.assertFalse(any("Trying another known tool" in c.args[0]
                             for c in app._log.call_args_list))
        app._log.assert_not_called()

    def test_android_adb_mode_report_after_empty_fastboot(self):
        app = self.app()
        app._log = Mock()
        app._probe_fastboot_connection = Mock(return_value=("fake-fastboot", None, False))
        app.adb_path = "fake-adb"
        app.restoration_receipts = {}
        app.relock_session_blocks = set()
        app.device_patch_cache = {}
        app.last_logged_device_key = None
        def fake(cmd, **kwargs):
            if cmd == ["fake-adb", "devices"]:
                return 0, "List of devices attached\nTESTDEVICE\tdevice\n"
            if cmd[-2:] == ["getprop", "ro.boot.flash.locked"]:
                return 0, "1"
            return 0, ""
        app._run_subprocess = Mock(side_effect=fake)
        app._refresh_device_impl("fake-fastboot", silent=False)
        self.assertTrue(any("Android (ADB) detected." in c.args[0]
                            for c in app._log.call_args_list))
        self.assertTrue(any("fake-adb" == c.args[0][0]
                            for c in app._run_subprocess.call_args_list))
        self.assertFalse(any("fastboot" in c.args[0][0].lower()
                             for c in app._run_subprocess.call_args_list))

    def test_multiple_devices_prevents_fallback(self):
        app = self.app()
        app._log = Mock()
        app._run_subprocess = Mock(return_value=(0, "SERIAL1 fastboot\nSERIAL2 fastboot"))
        with patch.object(m.Path, "is_file", return_value=True):
            _, serial, ambiguous = app._probe_fastboot_connection("fake-fastboot")
        self.assertTrue(ambiguous)
        self.assertIsNone(serial)
        app._run_subprocess.assert_called_once()

    def test_locked_state_parsed_separately_from_detection(self):
        output = "(bootloader) product: avr\n(bootloader) securestate: flashing_locked:SDP"
        self.assertEqual(m.bootloader_state(m.normalized_props(output)), "LOCKED")
        self.assertEqual(m.fastboot_serials("SERIAL1\tfastboot"), ["SERIAL1"])


class ClassicUpdateTests(unittest.TestCase):
    def test_carrier_hint_no_guesses(self):
        self.assertEqual(m.infer_carrier('AVR_G_TELEU_CFC.xml', ''), 'teleu')
        self.assertEqual(m.infer_carrier('AVR_G_CFC.xml', ''), '')
        self.assertEqual(m.infer_carrier('AVR_G_TELEU', 'carrier=retus'), '')

    def test_ril_parse(self):
        self.assertEqual(m.parse_ril('(bootloader) NOTE: vbmeta RIL is 0.\n(bootloader) RIL #0 = 5\n(bootloader) RIL #2 = 5\n(bootloader) RIL #3 - #31 = 0'), {0:5,2:5})
        self.assertEqual(m.parse_ril('not found'), {})

    def test_log_redaction(self):
        for line in ('(bootloader) imei: SECRET', '(bootloader) esimid/.auto_detected: SECRET', '(bootloader) uid: SECRET', 'SECRET fastboot', '> fastboot -s SECRET getvar all', 'Detected Fastboot device: SECRET (avr)'):
            self.assertNotIn('SECRET', m.redact_log_line(line))
        self.assertEqual(m.redact_log_line('(bootloader) product: avr'), '(bootloader) product: avr')

    def test_checksum_states(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'test.img'; p.write_bytes(b'test')
            event = threading.Event()
            expected = hashlib.md5(b'test').hexdigest()
            self.assertEqual(m.image_checksum(p,expected,event),'MD5 OK')
            self.assertEqual(m.image_checksum(p,'0'*32,event),'MD5 FAILED')
            self.assertEqual(m.image_checksum(p,'bad',event),'MD5 INVALID')
            self.assertEqual(m.image_checksum(p,'',event),'No MD5')
            event.set()
            self.assertEqual(m.image_checksum(p,expected,event),'Canceled')

    def test_manual_profile_not_overwritten(self):
        app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
        app.is_flashing=False; app.steps=[step()]; app._manual_profile=True
        app.arb_safe_var=Mock(); app.vbmeta_mode_var=Mock()
        app._evaluate_auto_arb()
        app.arb_safe_var.set.assert_not_called()
        app.vbmeta_mode_var.set.assert_not_called()


class StockXMLRevisionTests(unittest.TestCase):
    def test_known_cleanup_arguments(self):
        for part in ('debug_token', 'carrier', 'ddr', 'apdp', 'apdpb'):
            self.assertEqual(m.step_args(step('erase', part, ''), '.'), ['erase', part])
        for field in ('console', 'cmdl'):
            self.assertEqual(m.step_args(step('oem', '', '', 'config unset '+field), '.'), ['oem','config','unset',field])

    def test_unknown_operations_still_rejected(self):
        for s in (step('erase','persist',''), step('erase','modemst2',''), step('oem','','','config unset other'), step('oem','','','config unset console extra')):
            with self.assertRaises(ValueError):
                m.step_args(s, '.')

    def test_queue_modes(self):
        for service in (False, True):
            for legacy in (False, True):
                app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
                app.is_flashing = False
                app.loaded_xml = Path('servicefile.xml' if service else 'flashfile.xml')
                app.arb_safe_var = Mock(); app.arb_safe_var.get.return_value = legacy
                app.vbmeta_mode_var = Mock(); app.vbmeta_mode_var.get.return_value = 'normal'
                app.steps = [step('erase', part, '') for part in ('userdata','metadata','debug_token','carrier','ddr','apdp','apdpb')]
                app.steps += [step('oem','','','config unset '+field) for field in ('console','cmdl')]
                app._render_queue_tree = Mock()
                app._recompute_step_states()
                self.assertEqual([s['enabled'] for s in app.steps[:2]], [not service]*2)
                self.assertEqual([s['enabled'] for s in app.steps[2:]], [True]*7)
                self.assertTrue(all(s['status']=='Ready (stock cleanup)' for s in app.steps[2:]))


    def test_legacy_cleanup_worker(self):
        steps = [step('erase', part, '', num=i) for i, part in enumerate(sorted(m.STOCK_CONFIG_ERASE), 1)]
        steps += [step('oem', '', '', var, num=i) for i, var in enumerate(sorted(m.STOCK_CONFIG_OEM), 6)]
        for dry, locked in ((True, False), (False, True), (False, False)):
            with self.subTest(dry=dry, locked=locked):
                app = m.MotoFlasherApp.__new__(m.MotoFlasherApp)
                app.root = Mock(); app._log = Mock(); app._finish_flash = Mock()
                app._target_present = Mock(return_value=True); app.abort_requested = False
                app.device_patch_cache = {}; app._save_patch_cache = Mock()
                def fake(args, **kwargs):
                    if 'all' in args:
                        return 0, 'product: avr\nsku: XT2611-1\nsecurestate: flashing_' + ('locked' if locked else 'unlocked') + ':SDP\nro.build.fingerprint: Lenovo/avr_cn/avr:17/build/id:user/release-keys'
                    if 'getvar' in args:
                        return 0, 'product: avr'
                    return 0, 'OKAY'
                app._run_subprocess = Mock(side_effect=fake)
                app._flash_worker(steps, dry, Path('.'), 'fake-fastboot', 'SERIAL1', 'normal', 'avr', True, 'avr_g')
                calls = [c.args[0][3:] for c in app._run_subprocess.call_args_list if c.args[0][3] in ('erase','oem')]
                self.assertEqual(calls, [] if dry or locked else [m.step_args(s, '.') for s in steps])
                if dry:
                    app._run_subprocess.assert_not_called()
                if locked:
                    self.assertIn('Failed', app._finish_flash.call_args.args[0])


class ManualLockDev5Tests(unittest.TestCase):
    def setUp(self):
        self.props = {"cpu": "SM8845 1.0", "is-userspace": "no",
                      "securestate": "flashing_unlocked:SDP",
                      "product": "avr", "cid": "0x000b",
                      "ro.carrier": "teleu",
                      "ro.build.fingerprint": "motorola/avr_g/avr:17/A171WWH.15-43/inc:user/release-keys"}

    def test_qualcomm_lock_without_firmware_or_session_evidence(self):
        self.assertEqual(m.manual_lock_action(self.props, "oem lock"), ("oem", "lock"))
        self.assertEqual(m.manual_lock_action(self.props, "flashing lock"), ("flashing", "lock"))
        different = dict(self.props, product="other", cid="0x9876", **{
            "ro.carrier": "other", "ro.build.fingerprint": "modified"})
        self.assertEqual(m.manual_lock_action(different, "oem lock"), ("oem", "lock"))

    def test_only_detected_mediatek_cpu_is_processor_block(self):
        for cpu in ("MT6989", "MediaTek Dimensity 9300", "Qualcomm MT6893",
                    "MTK", "Kompanio 1200", "Helio G99"):
            with self.subTest(cpu=cpu), self.assertRaises(ValueError):
                m.manual_lock_action(dict(self.props, cpu=cpu), "oem lock")
        for cpu in ("", "unknown", "Exynos 2400", "Tensor G4", "SM8845 1.0"):
            with self.subTest(cpu=cpu):
                props = dict(self.props, cpu=cpu)
                self.assertEqual(m.manual_lock_action(props, "oem lock"), ("oem", "lock"))
                self.assertEqual(m.manual_lock_chipset(props),
                                 "qualcomm" if cpu.startswith("SM8845") else "unidentified")
        with self.assertRaises(ValueError):
            m.manual_lock_action(dict(self.props, **{"is-userspace": "yes"}), "oem lock")
        with self.assertRaises(ValueError):
            m.manual_lock_action(self.props, "oem unlock")
        with self.assertRaises(ValueError):
            m.manual_lock_action(dict(self.props, securestate="flashing_locked:SDP"), "oem lock")
        with self.assertRaises(ValueError):
            m.manual_lock_action(dict(self.props, cpu="SM8845 1.0",
                                      chipset="MediaTek Dimensity"), "oem lock")

    def test_locked_boot_reference_report(self):
        data = {"sys.boot_completed": "1", "ro.boot.flash.locked": "1",
                "ro.boot.verifiedbootstate": "green",
                "ro.build.fingerprint": "motorola/avr_g/avr:17/A171WWH.15-43/df80dd-0d84a8:user/release-keys",
                "ro.carrier": "teleu", "ro.boot.slot_suffix": "_a"}
        result = m.locked_boot_report(data)
        self.assertIn("PASS: Android reports booted, locked and green Verified Boot", result)
        self.assertIn("MATCH: studied Global A171WWH.15-43 / teleu", result)
        self.assertNotIn("IMEI", result)
        for k,v in (("ro.boot.flash.locked", "0"), ("ro.boot.verifiedbootstate", "orange"),
                    ("sys.boot_completed", "0")):
            with self.subTest(key=k):
                output = m.locked_boot_report(dict(data, **{k:v}))
                self.assertIn("NOT VERIFIED", output)
        self.assertIn("NOT MATCHED", m.locked_boot_report(dict(data, **{"ro.carrier":"retcn"})))
        self.assertIn("INVALID", m.locked_boot_report(dict(data, **{"ro.carrier":"teleu\ninjected"})))


class RelockPreflightTests(unittest.TestCase):
    def setUp(self):
        self.original = {"product": "demo", "sku": "XT0000-1", "cid": "0x0032", "ro.carrier": "retus"}
        self.props = dict(self.original, **{"cpu": "SM8650", "securestate": "flashing_unlocked:SDP",
                                           "is-userspace": "no", "verity": "enforcing"})

    def test_approved_command_mapping(self):
        self.assertEqual(m.relock_identity(self.props, self.original, "oem lock"), ("oem", "lock"))
        self.assertEqual(m.relock_identity(self.props, self.original, "flashing lock"), ("flashing", "lock"))
        with self.assertRaises(ValueError):
            m.relock_identity(self.props, self.original, "oem unlock")

    def test_reject_unknown_or_mediatek(self):
        for cpu in ("unknown", "", "MT6989", "MediaTek Dimensity", "Qualcomm MT6893"):
            with self.subTest(cpu=cpu), self.assertRaises(ValueError):
                m.relock_identity(dict(self.props, cpu=cpu), self.original, "oem lock")

    def test_reject_cross_region_and_identity_mismatch(self):
        for key, value in (("ro.carrier", "teleu"), ("sku", "XT0000-2"), ("cid", "0x0000"), ("product", "other"), ("sku", "unknown")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.relock_identity(dict(self.props, **{key: value}), self.original, "oem lock")

    def test_reject_lock_and_fastbootd_and_verity(self):
        for change in ({"securestate": "locked"}, {"unlocked": "no"}, {"is-userspace": "yes"},
                       {"is-userspace": ""}, {"verity": "disabled"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                m.relock_identity(dict(self.props, **change), self.original, "oem lock")

    def test_flash_dry_run_does_not_block_manual_lock_check(self):
        # The flash-only simulate option must not suppress the separately
        # requested manual lock check; no command is sent before confirmation.
        app = Mock()
        app.dry_run_var.get.return_value = True
        app._quick_target.return_value = ("fastboot", "TEST")
        with patch.object(m.threading, "Thread") as thread:
            m.MotoFlasherApp.safe_relock_bootloader(app)
        app._quick_target.assert_called_once()
        app._run_subprocess.assert_not_called()
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()
        app.dry_run_var.get.assert_not_called()

    def test_manual_lock_action_not_restricted_by_prior_flash(self):
        # The manual lock primitive has no session or flash-history input.
        props = {"cpu": "SM8845 1.0", "is-userspace": "no",
                 "securestate": "flashing_unlocked:SDP",
                 "ro.carrier": "teleu", "cid": "0x000b"}
        self.assertEqual(m.manual_lock_action(props, "oem lock"), ("oem", "lock"))


class AvrRestorationTests(unittest.TestCase):
    def setUp(self):
        self.source = dict(m.AVR_CN_ORIGINAL, **{"ro.carrier": "teleu", "cpu": "SM8845 1.0",
            "ufs": "512GB vendor", "securestate": "flashing_unlocked:SDP", "is-userspace": "no",
            "verity-state": "enforcing (0)", "ro.build.fingerprint": "motorola/avr_g/avr:16/BUILD/inc:user/release-keys"})
        self.steps = [step(md5="a" * 32) for _ in range(51)] + [step("erase", "userdata", ""), step("erase", "metadata", "")] + [step("oem", "", "", "fb_mode_clear") for _ in range(10)]

    def test_reference_source_identity(self):
        self.assertTrue(m.avr_restore_identity(self.source, {0: 2, 2: 2}))
        self.assertTrue(m.avr_restore_identity(self.source, {0: 5, 2: 5}))

    def test_reject_unverified_source(self):
        for changes in ({"sku": "XT2611-3"}, {"ufs": "256GB vendor"}, {"cpu": "MT6989"},
                        {"cid": "0x0032"}, {"ro.carrier": "retcn"}, {"is-userspace": "yes"},
                        {"ro.build.fingerprint": "unknown"}, {"securestate": "locked"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                m.avr_restore_identity(dict(self.source, **changes), {0: 2, 2: 2})

    def test_reject_missing_or_higher_rollback(self):
        for ril in ({}, {0: 2}, {0: 6, 2: 5}, {0: 5, 2: 6}):
            with self.subTest(ril=ril), self.assertRaises(ValueError):
                m.avr_restore_identity(self.source, ril)

    def test_reference_plan(self):
        m.avr_restore_plan(m.AVR_CN_MANIFEST, "avr_cn", self.steps, "normal", False)
        for args in (("other", "avr_cn", self.steps, "normal", False),
                     (m.AVR_CN_MANIFEST, "avr_g", self.steps, "normal", False),
                     (m.AVR_CN_MANIFEST, "avr_cn", self.steps[:-1], "normal", False),
                     (m.AVR_CN_MANIFEST, "avr_cn", self.steps, "skip", False),
                     (m.AVR_CN_MANIFEST, "avr_cn", self.steps, "normal", True)):
            with self.subTest(args=args[:2]), self.assertRaises(ValueError):
                m.avr_restore_plan(*args)

    def test_reference_target_requires_build_region_and_verity(self):
        target = dict(self.source, **{"ro.carrier": "retcn", "ro.build.fingerprint":
            f"Lenovo/avr_cn/avr:17/{m.AVR_CN_BUILD}/inc:user/release-keys"})
        self.assertTrue(m.avr_restored_target(target))
        for change in ({"ro.carrier": "teleu"}, {"ro.build.fingerprint": "unknown"},
                       {"verity-state": "disabled"}, {"verity-state": ""}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                m.avr_restored_target(dict(target, **change))

    def test_rollback_warning_even_when_okay(self):
        self.assertTrue(m.rollback_warning("(bootloader) WARNING: vbmeta_a anti rollback downgrade, 2 vs 5\nOKAY"))
        self.assertTrue(m.rollback_warning("WARNING: anti-rollback downgrade"))
        self.assertFalse(m.rollback_warning("Writing 'vbmeta_a' OKAY"))

    def test_manual_lock_not_dependent_on_restoration_receipt(self):
        # Flash receipts are used for diagnostic ADB observations, not manual
        # Qualcomm lock authorization in dev.5.
        props = {"cpu": "SM8845 1.0", "is-userspace": "no",
                 "securestate": "flashing_unlocked:SDP",
                 "ro.carrier": "retcn", "cid": "0x000b"}
        self.assertEqual(m.manual_lock_action(props, "oem lock"), ("oem", "lock"))


class AvrGlobalConversionTests(unittest.TestCase):
    def setUp(self):
        self.source = dict(m.AVR_CN_ORIGINAL, **{"cpu": "SM8845 1.0", "ufs": "512GB vendor",
            "radio": "PRC", "securestate": "flashing_unlocked:SDP", "is-userspace": "no",
            "verity-state": "enforcing (0)", "snapshot-update-status": "none", "current-slot": "a",
            "ro.build.fingerprint": "Lenovo/avr_cn/avr:17/A171WWH.42-35-16/inc:user/release-keys"})

    def test_exact_source_and_reject_unknown(self):
        self.assertTrue(m.avr_global_identity(self.source, {0: 5, 2: 5}))
        for changes in ({"sku": "XT2611-3"}, {"ufs": "256GB"}, {"cid": "0x0032"},
                        {"securestate": "locked"}, {"cpu": "MT6989"}, {"radio": "APEMEA"},
                        {"is-userspace": "yes"}, {"snapshot-update-status": "merging"},
                        {"ro.build.fingerprint": "unknown"}, {"ro.carrier": "teleu"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                m.avr_global_identity(dict(self.source, **changes), {0: 5, 2: 5})
        for ril in ({}, {0: 5}, {0: 6, 2: 5}, {0: 5, 2: 2}):
            with self.assertRaises(ValueError):
                m.avr_global_identity(self.source, ril)

    def test_full_reference_plan_only(self):
        steps = [step(part="partition", name="gpt.bin"), step(part="bootloader", name="bootloader.img")]
        steps += [step() for _ in range(12)]
        steps += [step(part="super", name=f"super.img_sparsechunk.{i}") for i in range(26)]
        steps += [step("erase", "userdata", ""), step("erase", "metadata", "")]
        steps += [step("oem", "", "", "fb_mode_clear") for _ in range(10)]
        m.avr_global_plan(m.AVR_GLOBAL_MANIFEST, "avr_g", steps, "normal", False)
        for args in (("wrong", "avr_g", steps, "normal", False),
                     (m.AVR_GLOBAL_MANIFEST, "avr_g", steps[:-1], "normal", False),
                     (m.AVR_GLOBAL_MANIFEST, "avr_g", steps, "skip", False),
                     (m.AVR_GLOBAL_MANIFEST, "avr_g", steps, "normal", True),
                     (m.AVR_GLOBAL_MANIFEST, "avr_g", list(reversed(steps)), "normal", False)):
            with self.assertRaises(ValueError):
                m.avr_global_plan(*args)

    def test_sparse_structure_and_capacity(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "super.img"
            header = struct.pack("<I4H4I", 0xed26ff3a, 1, 0, 28, 12, 4096, 2, 2, 0)
            payload = struct.pack("<2H2I", 0xcac2, 0, 1, 16) + b"\0"*4
            payload += struct.pack("<2H2I", 0xcac3, 0, 1, 12)
            path.write_bytes(header + payload)
            self.assertEqual(m.sparse_expanded_size(path, 8192), 8192)
            with self.assertRaises(ValueError):
                m.sparse_expanded_size(path, 4096)
            path.write_bytes(header + payload[:-1])
            with self.assertRaises(ValueError):
                m.sparse_expanded_size(path, 8192)

    def test_fastboot_numeric_is_unambiguous(self):
        self.assertEqual(m.fastboot_numeric("partition-size:super: 0x500000000", "partition-size:super"), 20*1024**3)
        self.assertEqual(m.fastboot_numeric("max-sparse-size: 268435456", "max-sparse-size"), 256*1024**2)
        with self.assertRaises(ValueError):
            m.fastboot_numeric("max-sparse-size: 1\nmax-sparse-size: 2", "max-sparse-size")

    def test_converted_prc_relock_block_even_if_carrier_changed(self):
        m.reject_nonoriginal_avr_relock(self.source)
        for carrier in ("retcn", "teleu"):
            converted = dict(self.source, **{"ro.carrier": carrier, "ro.build.fingerprint":
                "motorola/avr_g/avr:17/A171WWH.15-43/inc:user/release-keys"})
            with self.assertRaises(ValueError):
                m.reject_nonoriginal_avr_relock(converted)


class AvrGlobalRefreshTests(unittest.TestCase):
    def setUp(self):
        self.props = dict(m.AVR_CN_ORIGINAL, **{
            "ro.carrier": "teleu", "cpu": "SM8845 1.0", "ufs": "512GB SAMSUNG",
            "radio": "PRC", "securestate": "flashing_unlocked:SDP",
            "is-userspace": "no", "verity-state": "enforcing (0)",
            "snapshot-update-status": "none", "current-slot": "a",
            "version-bootloader": "MBM-3.0-avr_g-example-261006",
            "ro.build.fingerprint": "motorola/avr_g/avr:17/A171WWH.15-43/inc:user/release-keys"
        })

    def test_exact_existing_global_identity(self):
        self.assertTrue(m.avr_global_refresh_identity(self.props, {0: 5, 2: 5}, m.AVR_GLOBAL_SUPER))

    def test_wrong_hardware_identity_or_firmware_rejected(self):
        for change in ({"product": "other"}, {"sku": "XT2611-3"}, {"cid": "0x0032"},
                       {"ro.carrier": "retcn"}, {"cpu": "MT6989"}, {"ufs": "256GB"},
                       {"radio": "APEMEA"}, {"securestate": "flashing_locked:SDP"},
                       {"is-userspace": "yes"}, {"verity-state": "disabled"},
                       {"snapshot-update-status": "merging"}, {"current-slot": "unknown"},
                       {"version-bootloader": "MBM-3.0-avr_cn-example-261109"},
                       {"ro.build.fingerprint": "motorola/avr_g/avr:17/A171WWH.XX-00/inc:user/release-keys"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                m.avr_global_refresh_identity(dict(self.props, **change), {0: 5, 2: 5}, m.AVR_GLOBAL_SUPER)

    def test_rollback_super_requirements(self):
        for ril, size in (({}, m.AVR_GLOBAL_SUPER), ({0: 6, 2: 5}, m.AVR_GLOBAL_SUPER),
                          ({0: 5, 2: 5}, m.AVR_CN_SUPER)):
            with self.assertRaises(ValueError):
                m.avr_global_refresh_identity(self.props, ril, size)


class AvrGlobalRelockTests(unittest.TestCase):
    def setUp(self):
        self.props = dict(m.AVR_CN_ORIGINAL, **{"ro.carrier": "teleu", "cpu": "SM8845 1.0",
            "ufs": "512GB vendor", "radio": "PRC", "securestate": "flashing_unlocked:SDP",
            "is-userspace": "no", "verity-state": "enforcing (0)", "snapshot-update-status": "none",
            "current-slot": "a", "ro.build.fingerprint": "motorola/avr_g/avr:17/A171WWH.15-43/inc:user/release-keys"})
        self.receipt = {"profile": "avr_global", "boot_verified": True, "boot_slot": "a"}

    def test_fresh_adb_boot_observation_after_restart(self):
        devices = "List of devices attached\nTEST123\tdevice\n\n"
        receipt = m.fresh_global_adb_receipt(devices, "TEST123", "1",
            "motorola/avr_g/avr:17/A171WWH.15-43/inc:user/release-keys", "teleu", "0", "_a")
        self.assertTrue(m.global_relock_receipt_valid(receipt))
        self.assertEqual(receipt["source"], "fresh_adb")
        self.assertEqual(receipt["boot_slot"], "a")
        self.assertEqual(m.avr_global_relock_target(self.props, {0: 5, 2: 5},
            m.AVR_GLOBAL_SUPER, receipt, "oem lock"), ("oem", "lock"))

    def test_reject_unauthorized_or_mismatched_adb_boot(self):
        base = ["List of devices attached\nTEST123\tdevice\n", "TEST123", "1",
                "motorola/avr_g/avr:17/A171WWH.15-43/inc:user/release-keys",
                "teleu", "0", "_a"]
        changes = ((0, "List of devices attached\nTEST123\tunauthorized\n"),
                   (0, "List of devices attached\nTEST123\tdevice\nOTHER\tdevice\n"),
                   (1, "OTHER"), (2, "0"), (3, "motorola/avr_cn/avr:17/A171WWH.42-35-16/inc:user/release-keys"),
                   (3, "motorola/avr_g/avr:17/A171WWH.15-43/inc:user/test-keys"),
                   (4, "retcn"), (5, "1"), (6, "_c"))
        for index, value in changes:
            with self.subTest(field=index, value=value), self.assertRaises(ValueError):
                candidate = list(base)
                candidate[index] = value
                m.fresh_global_adb_receipt(*candidate)

    def test_exact_global_relock(self):
        self.assertEqual(m.avr_global_relock_target(self.props, {0: 5, 2: 5}, m.AVR_GLOBAL_SUPER,
                                                  self.receipt, "oem lock"), ("oem", "lock"))

    def test_receipt_and_command_required(self):
        for receipt in (None, {}, {"profile": "avr_cn", "boot_verified": True, "boot_slot": "a"},
                        dict(self.receipt, boot_verified=False), dict(self.receipt, boot_slot="")):
            with self.assertRaises(ValueError):
                m.avr_global_relock_target(self.props, {0: 5, 2: 5}, m.AVR_GLOBAL_SUPER, receipt, "oem lock")
        with self.assertRaises(ValueError):
            m.avr_global_relock_target(self.props, {0: 5, 2: 5}, m.AVR_GLOBAL_SUPER, self.receipt, "flashing lock")

    def test_reject_incompatible_target(self):
        for change in ({"cpu": "MT6989"}, {"sku": "XT2611-3"}, {"cid": "0x0032"}, {"ufs": "256GB"},
                       {"radio": "APEMEA"}, {"ro.carrier": "retcn"}, {"verity-state": "disabled"},
                       {"current-slot": "b"}, {"snapshot-update-status": "merging"}, {"securestate": "locked"},
                       {"ro.build.fingerprint": "unknown"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                m.avr_global_relock_target(dict(self.props, **change), {0: 5, 2: 5}, m.AVR_GLOBAL_SUPER,
                                           self.receipt, "oem lock")

    def test_fresh_rollback_and_capacity_required(self):
        for ril, size in (({}, m.AVR_GLOBAL_SUPER), ({0: 6, 2: 5}, m.AVR_GLOBAL_SUPER),
                          ({0: 5, 2: 5}, m.AVR_CN_SUPER)):
            with self.assertRaises(ValueError):
                m.avr_global_relock_target(self.props, ril, size, self.receipt, "oem lock")


if __name__ == '__main__':
    unittest.main()
