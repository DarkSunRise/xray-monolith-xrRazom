import time


class WaitTimeout(RuntimeError):
    """No reply. The other side may still have acted, so assume nothing."""


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def wait_for(predicate, label, timeout=90, interval=0.25):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    raise WaitTimeout("timeout waiting for " + label)
