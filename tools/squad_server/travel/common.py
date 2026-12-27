import time


class WaitTimeout(RuntimeError):
    """No reply. The other side may still have acted, so assume nothing."""


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def insist(action, seconds=2):
    """Another program can have a file open for a moment, and Windows then refuses to replace or delete it."""
    until = time.monotonic() + seconds
    while True:
        try:
            return action()
        except OSError:
            if time.monotonic() >= until:
                raise
            time.sleep(0.02)


def discard(path):
    insist(lambda: path.unlink(missing_ok=True))


def wait_for(predicate, label, timeout=90, interval=0.25):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    raise WaitTimeout("timeout waiting for " + label)
