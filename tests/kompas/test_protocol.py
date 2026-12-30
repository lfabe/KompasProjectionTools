"""Offline tests of the command trace across the 512 KiB rollover."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from protocol import watch


class ProtocolTest(unittest.TestCase):
    def test_start_and_end_in_different_logs(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"KptProjection.log"
            path.write_bytes(b"unrelated operation\n")
            messages=watch(path)
            with path.open("ab") as stream:
                stream.write(b"start\n")
            self.assertEqual(messages(),"start\n")
            path.replace(path.with_suffix(".old.log"))
            path.write_bytes(b"stop\n")
            self.assertEqual(messages(),"start\nstop\n")
            with path.open("ab") as stream:
                stream.write(b"additional log data\n")
            self.assertEqual(messages(),"start\nstop\nadditional log data\n")

    def test_missing_log_at_load_and_repeated_reads(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"KptProjection.log"
            path.with_suffix(".old.log").write_bytes(b"old\n")
            messages=watch(path)
            self.assertEqual(messages(),"")
            path.write_bytes(b"first\n")
            self.assertEqual(messages(),"first\n")
            following=watch(path)
            with path.open("ab") as stream:
                stream.write(b"second\n")
            self.assertEqual(following(),"second\n")


if __name__=="__main__":
    unittest.main()
