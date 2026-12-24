import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('preflight', Path(__file__).with_name('preflight.py'))
preflight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preflight)


class PreflightTest(unittest.TestCase):
    def test_missing_startup_parameters_and_firmware_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            result = preflight.check(Path(d), 'pcie=10')
        self.assertFalse(result['ok'])
        self.assertTrue(any('pcie_power=1' in error for error in result['errors']))
        self.assertTrue(any('main firmware' in error for error in result['errors']))

    def test_explicit_bdf_and_linux_mode_do_not_silently_fall_back(self):
        with tempfile.TemporaryDirectory() as d:
            fw = Path(d)
            names = ['amss.bin', 'm3.bin', 'bd_p81.elf', 'regdb.bin', 'tmel.bin', 'aux_ucode.bin',
                     'qdss_trace_config.bin']
            for name in names:
                (fw / name).write_bytes(b'fixture')
            base = 'pcie=10 pcie_power=1'
            self.assertTrue(preflight.check(fw, base)['ok'])
            self.assertFalse(preflight.check(fw, base + ' pcie_fw=3')['ok'])
            self.assertFalse(preflight.check(fw, base + ' pcie_bdf=explicit.elf')['ok'])
            self.assertFalse(preflight.check(fw, base + ' wifi=1')['ok'])
            self.assertFalse(preflight.check(fw, base + ' pcie=0')['ok'])
            # PEACH does not reach FW_READY without any one of these
            for name in names:
                (fw / name).rename(fw / 'aside')
                self.assertFalse(preflight.check(fw, base)['ok'], name)
                (fw / 'aside').rename(fw / name)

    def test_android_names_come_first_and_the_options_are_named(self):
        with tempfile.TemporaryDirectory() as d:
            fw = Path(d)
            for name in ['amss20.bin', 'amss.bin', 'phy_ucode20.elf', 'tmel_peach_20.elf', 'aux_ucode20.elf',
                         'aux_ucode.bin', 'qdss_trace_config_v2.cfg', 'bdwlan.elf', 'regdb.bin']:
                (fw / name).write_bytes(b'fixture')
            result = preflight.check(fw, 'pcie=10 pcie_power=1')
            self.assertTrue(result['ok'])
            self.assertEqual(result['selected']['aux ucode'], 'aux_ucode20.elf')
            self.assertEqual(len(result['warnings']), 4)
            full = 'pcie=10 pcie_power=1 wifi_mlo=1 wifi_station=1 fb_haotian=1 wifi_mac=02:00:00:00:00:01'
            self.assertEqual(preflight.check(fw, full)['warnings'], [])

    def test_bluetooth_needs_its_own_files_and_the_enable(self):
        with tempfile.TemporaryDirectory() as d:
            fw = Path(d)
            for name in ['amss20.bin', 'phy_ucode20.elf', 'tmel_peach_20.elf', 'aux_ucode20.elf',
                         'qdss_trace_config_v2.cfg', 'bdwlan.elf', 'regdb.bin']:
                (fw / name).write_bytes(b'fixture')
            base = ('pcie=10 pcie_power=1 bt=3 pcie_sleep_clock=board pcie_smps_hpm=1 '
                    'pcie_aop_pdc=1')
            # flags and at least one complete firmware set are required
            self.assertFalse(preflight.check(fw, base + ' pcie_bt_en=1')['ok'])
            for key in ('pcie_sleep_clock=board', 'pcie_smps_hpm=1', 'pcie_aop_pdc=1'):
                bad = base.replace(key, '').replace('  ', ' ')
                self.assertFalse(preflight.check(fw, bad + ' pcie_bt_en=1')['ok'], key)
            (fw / 'gngbtfw20.mbn').write_bytes(b'fixture')
            (fw / 'gngbtnv20.bin').write_bytes(b'fixture')
            self.assertTrue(preflight.check(fw, base + ' pcie_bt_en=1')['ok'])
            self.assertFalse(preflight.check(fw, base)['ok'])

    def test_peri_firmware_set_is_required_when_brh_files_are_present(self):
        with tempfile.TemporaryDirectory() as d:
            fw = Path(d)
            for name in ['amss20.bin', 'phy_ucode20.elf', 'tmel_peach_20.elf', 'aux_ucode20.elf',
                         'qdss_trace_config_v2.cfg', 'bdwlan.elf', 'regdb.bin']:
                (fw / name).write_bytes(b'fixture')
            cmd = ('pcie=10 pcie_power=1 bt=3 pcie_bt_en=1 pcie_sleep_clock=board '
                   'pcie_smps_hpm=1 pcie_aop_pdc=1')
            (fw / 'brhperifw20.tlv').write_bytes(b'fixture')
            self.assertFalse(preflight.check(fw, cmd)['ok'])
            for name in ['brhperinv20.bin', 'brhbtfw20.tlv', 'brhbtnv20.bin']:
                (fw / name).write_bytes(b'fixture')
            result = preflight.check(fw, cmd)
            self.assertTrue(result['ok'], result)
            self.assertEqual(result['selected']['Bluetooth'], 'WCN7861 PERI (brh*)')
            (fw / 'brhbtnv20.bin').unlink()
            (fw / 'brhbtnv20.b02').write_bytes(b'fixture')
            self.assertTrue(preflight.check(fw, cmd)['ok'])


if __name__ == '__main__':
    unittest.main()
