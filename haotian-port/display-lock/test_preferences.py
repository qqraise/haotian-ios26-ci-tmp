"""Exercise real helper recovery, old-hook migration, and offline binary plists."""
import importlib.util
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from repair_lock_preferences import DIAGNOSTIC, restore

HERE = Path(__file__).resolve().parent


class RecoveryTests(unittest.TestCase):
    def test_offline_xml_and_binary_preserve_unrelated_settings(self):
        for fmt in (plistlib.FMT_XML, plistlib.FMT_BINARY):
            with self.subTest(fmt=fmt), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'springboard.plist'
                data = dict(DIAGNOSTIC, UserSetting={'enabled': True}, SBShowBatteryPercentage=True)
                original = plistlib.dumps(data, fmt=fmt)
                path.write_bytes(original)
                path.chmod(0o640)
                self.assertTrue(restore(path))
                self.assertEqual(path.read_bytes(), original)
                self.assertTrue(restore(path, True))
                self.assertEqual(plistlib.loads(path.read_bytes()),
                                 {'UserSetting': {'enabled': True}, 'SBShowBatteryPercentage': True})
                self.assertEqual(path.stat().st_mode & 0o777, 0o640)
                self.assertEqual(path.with_name(path.name + '.haotian-autolock-backup').read_bytes(), original)
                self.assertFalse(restore(path, True))

    def test_partial_signature_and_existing_backup_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'springboard.plist'
            path.write_bytes(plistlib.dumps({'SBAutoLockTime': -1}))
            self.assertFalse(restore(path, True))
            original = plistlib.dumps(DIAGNOSTIC)
            path.write_bytes(original)
            backup = path.with_name(path.name + '.haotian-autolock-backup')
            backup.write_bytes(b'previous backup')
            with self.assertRaises(FileExistsError):
                restore(path, True)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(backup.read_bytes(), b'previous backup')

    def test_early_helper_exact_signature_and_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            path = directory / 'springboard.plist'
            backup = path.with_name(path.name + '.haotian-autolock-backup')
            source = HERE.joinpath('restore_lock_preferences.inc').read_text().replace(
                '/private/var/mobile/Library/Preferences/com.apple.springboard.plist', str(path))
            code = '#include <cstdio>\n#include <cstring>\n#include <cerrno>\n#include <unistd.h>\n#include <fcntl.h>\n#include <sys/stat.h>\n'
            code += source + '\nint main() { haotian_restore_lock_preferences(); }\n'
            cpp = directory / 'test.cpp'
            binary = directory / 'test'
            cpp.write_text(code)
            subprocess.run(['clang++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                            '-fsanitize=address,undefined', str(cpp), '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)  # absent file
            # The byte-for-byte plist emitted by the historical helper.
            # plistlib indents values on separate lines; use the original C literals instead.
            import re
            import ast
            literal = source.split('static const char plist[] =', 1)[1].split(';', 1)[0]
            original = ''.join(ast.literal_eval(s) for s in re.findall(r'"(?:[^"\\]|\\.)*"', literal)).encode()
            self.assertEqual(plistlib.loads(original), DIAGNOSTIC)
            path.write_bytes(original + b'\n')
            subprocess.run([str(binary)], check=True)
            self.assertTrue(path.exists())  # edited file must not match
            path.write_bytes(original)
            subprocess.run([str(binary)], check=True)
            self.assertFalse(path.exists())
            self.assertEqual(backup.read_bytes(), original)
            path.write_bytes(original)
            subprocess.run([str(binary)], check=True)
            self.assertEqual(path.read_bytes(), original)  # preserve previous backup

    def test_apply_helper_idempotence_and_old_hook_removal(self):
        path = HERE.parent / 'autoreboot-fix-20261215/scripts/apply_helper.py'
        spec = importlib.util.spec_from_file_location('helper', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        baseline = module.ANCHOR_FUNC + module.ANCHOR_CALL + 'return 0;\n}\n'
        repaired = module.transform(baseline)
        self.assertEqual(module.transform(repaired), repaired)
        old = 'static void\nspringboard_disable_autolock(void)\n{ /* diagnostic */ }\n\n'
        old += baseline.replace(module.ANCHOR_CALL, module.ANCHOR_CALL + '\tspringboard_disable_autolock();\n')
        migrated = module.transform(old)
        self.assertNotIn('springboard_disable_autolock', migrated)
        self.assertIn(module.CALL, migrated)


if __name__ == '__main__':
    unittest.main()
