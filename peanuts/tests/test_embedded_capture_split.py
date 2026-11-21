"""The embedded bootstrap must not turn any other split mismatch into a temporary shader waiver."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / 'android/app/src'
PACKAGE = 'java/dev/nxnative/android'


@unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
class EmbeddedCaptureSplitTest(unittest.TestCase):
    def test_shipped_three_houses_bootstrap(self):
        with tempfile.TemporaryDirectory() as classes:
            subprocess.run(['javac', '-d', classes, SRC / 'ondevice' / PACKAGE / 'EmbeddedCaptureSplit.java',
                            SRC / 'jvmtest' / PACKAGE / 'EmbeddedCaptureSplitJvmTest.java'], check=True)
            subprocess.run(['java', '-cp', classes, 'dev.nxnative.android.EmbeddedCaptureSplitJvmTest',
                            REPO / 'dm/games/010055D009F78000/shader_map.tsv'], check=True)
