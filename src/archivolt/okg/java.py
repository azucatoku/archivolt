"""Running Jena's command-line classes directly with the Java named in the
configuration: no Windows wrapper scripts and no PATH, so the same code runs on
Linux.

Every call gets its own temporary folder for Java (``-Djava.io.tmpdir``) and
no performance-data files (``-XX:-UsePerfData``). A call that cannot start
(Java or a jar missing) or that does not end in time gives ``Result.started``
False or ``timed_out`` True; callers report that as an execution failure and
never as a pass. The command line is not printed or stored.
"""

import os
import pathlib
import subprocess
import time


class Result:
    def __init__(self, started, returncode, stdout, stderr, seconds, timed_out=False, error=None):
        self.started = started
        self.returncode = returncode
        self.stdout = stdout          # bytes
        self.stderr = stderr          # text
        self.seconds = seconds
        self.timed_out = timed_out
        self.error = error            # why it did not start or finish, or None

    @property
    def ok(self):
        return self.started and not self.timed_out and self.returncode == 0

    def text(self):
        return self.stdout.decode("utf-8", "replace")

    def failure(self):
        """A short reason when the call did not run to a normal end, else None."""
        if not self.started:
            return self.error or "the program did not start"
        if self.timed_out:
            return f"the program did not end within the time limit ({self.seconds:.0f} s)"
        return None


def fwd(path):
    """Jena reads file names as IRIs: forward slashes on every system."""
    return str(path).replace("\\", "/")


def run_java(cfg, args, tmpdir, timeout=600):
    java = cfg.java
    if not os.path.isfile(java):
        return Result(False, None, b"", "", 0.0, error=f"Java not found at the configured path {java}")
    os.makedirs(tmpdir, exist_ok=True)
    cmd = [java, "-XX:-UsePerfData", f"-Djava.io.tmpdir={tmpdir}"] + [str(a) for a in args]
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=tmpdir,
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as e:
        return Result(True, None, e.stdout or b"", (e.stderr or b"").decode("utf-8", "replace"),
                      time.perf_counter() - t0, timed_out=True)
    except OSError as e:
        return Result(False, None, b"", "", time.perf_counter() - t0, error=f"Java could not be started: {e}")
    return Result(True, p.returncode, p.stdout, p.stderr.decode("utf-8", "replace"), time.perf_counter() - t0)


def jena(cfg, main_class, args, tmpdir, timeout=600):
    """One of Jena's command-line classes (``arq.arq``)."""
    lib = os.path.join(cfg.jena_home, "lib")
    if not os.path.isdir(lib):
        return Result(False, None, b"", "", 0.0, error=f"Jena not found at the configured path {cfg.jena_home}")
    log4j = pathlib.Path(os.path.abspath(os.path.join(cfg.jena_home, "log4j2.properties"))).as_uri()
    args0 = [f"-Dlog4j.configurationFile={log4j}", "-cp", os.path.join(lib, "*"), main_class]
    return run_java(cfg, args0 + list(args), tmpdir, timeout)
