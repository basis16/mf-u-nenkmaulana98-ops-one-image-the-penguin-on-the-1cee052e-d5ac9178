"""Grader-style checks: the program writes one valid, deterministic
1024x1024 PNG within the 1 MiB cap, using only the standard library."""

import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import main


class EntryImageTest(unittest.TestCase):
    def test_png_is_valid_1024_square_and_under_cap(self):
        data = main.render().png_bytes()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertLessEqual(len(data), 1024 * 1024)
        width, height = struct.unpack(">II", data[16:24])
        self.assertEqual((width, height), (1024, 1024))
        self.assertEqual(data[24], 8)   # bit depth
        self.assertEqual(data[25], 2)   # colour type: truecolour RGB

    def test_render_is_byte_identical_across_runs(self):
        self.assertEqual(main.render().png_bytes(),
                         main.render().png_bytes())

    def test_main_writes_entry_png_to_output_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("MAKEFUN_OUTPUT_DIR")
            os.environ["MAKEFUN_OUTPUT_DIR"] = tmp
            try:
                self.assertEqual(main.main(), 0)
            finally:
                if old is None:
                    del os.environ["MAKEFUN_OUTPUT_DIR"]
                else:
                    os.environ["MAKEFUN_OUTPUT_DIR"] = old
            path = os.path.join(tmp, "entry.png")
            with open(path, "rb") as fh:
                data = fh.read()
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(data), 10000)  # a real picture, not blank


if __name__ == "__main__":
    unittest.main()
