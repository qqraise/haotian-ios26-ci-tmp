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
            for name in ['amss.bin', 'm3.bin', 'bd_p81.elf', 'regdb.bin']:
                (fw / name).write_bytes(b'fixture')
            base = 'pcie=10 pcie_power=1'
            self.assertTrue(preflight.check(fw, base)['ok'])
            self.assertFalse(preflight.check(fw, base + ' pcie_fw=3')['ok'])
            self.assertFalse(preflight.check(fw, base + ' pcie_bdf=explicit.elf')['ok'])
            self.assertFalse(preflight.check(fw, base + ' pcie_qdss=1')['ok'])
            self.assertFalse(preflight.check(fw, base + ' pcie=0')['ok'])


if __name__ == '__main__':
    unittest.main()
