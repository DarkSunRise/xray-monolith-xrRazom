"""Real processes on the system where this runs, and numbers of Linux from files."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from travel import processes

SLEEP = [sys.executable, "-c", "import time; time.sleep(60)"]


def exe_of(child):
    """A virtual environment starts another file than it was asked for."""
    return Path(os.readlink(f"/proc/{child.pid}/exe")) if not processes.WINDOWS else Path(sys.executable)


class Found(unittest.TestCase):
    def setUp(self):
        self.child = subprocess.Popen(SLEEP, **processes.APART)
        self.addCleanup(self.child.wait)
        self.addCleanup(self.child.kill)
        time.sleep(0.2)

    def test_running(self):
        found = processes.find(self.child.pid, exe_of(self.child))
        self.assertIsNone(found.poll())
        with self.assertRaises(subprocess.TimeoutExpired):
            found.wait(0.05)
        found.kill()
        self.assertNotEqual(found.wait(10), None)
        self.assertIsNotNone(found.poll())
        found.kill()  # again, when it has gone

    def test_another_file_with_this_number(self):
        self.assertIsNone(processes.find(self.child.pid, Path(tempfile.gettempdir()) / "other.exe"))

    def test_nobody_has_this_number(self):
        exe = exe_of(self.child)
        self.child.kill()
        self.child.wait()
        self.assertIsNone(processes.find(self.child.pid, exe))

    def test_usage(self):
        seconds, private = processes.usage(os.getpid())
        self.assertGreater(seconds, 0)
        self.assertGreater(private, 0)
        self.assertGreater(processes.available_mib(), 0)

    @unittest.skipIf(processes.WINDOWS, "Windows does not replace the file of a running process")
    def test_replaced_while_it_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder).resolve() / "game"
            shutil.copy(shutil.which("sleep"), exe)
            child = subprocess.Popen([exe, "60"])
            try:
                time.sleep(0.2)
                exe.unlink()
                shutil.copy(shutil.which("sleep"), exe)
                self.assertIsNotNone(processes.find(child.pid, exe))
            finally:
                child.kill()
                child.wait()


class Limits(unittest.TestCase):
    def available(self, total_kib, *groups):
        """Groups from the inner one out, each with its limit, use and page cache in bytes, or without a limit."""
        with tempfile.TemporaryDirectory() as folder:
            proc, root = Path(folder) / "proc", Path(folder) / "cgroup"
            (proc / "self").mkdir(parents=True)
            (proc / "meminfo").write_text(f"MemTotal: 9 kB\nMemAvailable: {total_kib} kB\n")
            inner = root / "/".join(f"g{n}" for n in range(len(groups)))
            inner.mkdir(parents=True)
            (proc / "self/cgroup").write_text(f"0::/{inner.relative_to(root).as_posix()}\n")
            for group in groups:
                if group:
                    limit, used, cache = group
                    (inner / "memory.max").write_text(f"{limit}\n")
                    (inner / "memory.current").write_text(f"{used}\n")
                    (inner / "memory.stat").write_text(f"anon 1\ninactive_file {cache}\nactive_file 0\n")
                inner = inner.parent
            return processes._linux_available(proc, root)

    def test_no_limit(self):
        self.assertEqual(self.available(1000), 1000 * 1024)
        self.assertEqual(self.available(1000, None, ("max", 5, 0)), 1000 * 1024)

    def test_the_tightest_one_counts(self):
        self.assertEqual(self.available(1000, (900, 500, 100), (10000, 9900, 0)), 100)
        self.assertEqual(self.available(1000, (900, 500, 100)), 500)
        self.assertEqual(self.available(1000, (900, 1000, 0)), 0)


if __name__ == "__main__":
    unittest.main()
