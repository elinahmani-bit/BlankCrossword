"""The command-line tools at least compile (they have no tests of their own)."""

import glob
import os
import py_compile
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestTools(unittest.TestCase):
    def test_tools_compile(self):
        scripts = glob.glob(os.path.join(ROOT, 'tools', '*.py')) + [os.path.join(ROOT, 'helper', 'hint-server.py')]
        self.assertTrue(scripts)
        with tempfile.TemporaryDirectory() as tmp:
            for path in scripts:
                with self.subTest(os.path.basename(path)):
                    py_compile.compile(path, cfile=os.path.join(tmp, 'x.pyc'), doraise=True)


if __name__ == '__main__':
    unittest.main()
