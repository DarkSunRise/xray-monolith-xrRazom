"""Carry GNS datagrams between two loopbacks, without a Docker network or published ports.

One instance of the bridge per Windows QA client. The only possible Linux
destinations are the map ports chosen when the private QA world starts.
"""
from contextlib import ExitStack, contextmanager
import os
import select
import socket
import struct
import subprocess
import sys
import threading


LOOPBACK = "127.0.0.1"
HEADER = struct.Struct("<BH")  # map index and datagram size


def receive(stream, length):
    result = bytearray()
    while len(result) < length:
        part = stream.read(length - len(result))
        if not part:
            raise EOFError
        result.extend(part)
    return result


def relay(sockets, source, destination, stop, errors, inside):
    # select() on Windows does not support stdin/stdout pipes.
    peers = [None] * len(sockets)

    def pipe_to_udp():
        try:
            while not stop.is_set():
                index, size = HEADER.unpack(receive(source, HEADER.size))
                data = receive(source, size)
                if inside:
                    sockets[index].send(data)
                elif peers[index] is not None:
                    sockets[index].sendto(data, peers[index])
        except EOFError:
            pass
        except Exception as error:
            errors.append(error)
        finally:
            stop.set()

    reader = threading.Thread(target=pipe_to_udp, daemon=True)
    reader.start()
    try:
        while not stop.is_set():
            for sock in select.select(sockets, [], [], .1)[0]:
                data, peer = sock.recvfrom(65535)
                index = sockets.index(sock)
                if not inside:
                    if peer[0] != LOOPBACK:
                        continue
                    peers[index] = peer
                destination.write(HEADER.pack(index, len(data)) + data)
                destination.flush()
    except Exception as error:
        if not stop.is_set():
            errors.append(error)
    finally:
        stop.set()
        reader.join(timeout=1)


def endpoints(stack, port, count, inside):
    if count not in (1, 2) or not 1024 <= port <= 65536 - count:
        raise ValueError("invalid QA ports")
    sockets = []
    for i in range(count):
        sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        if inside:
            sock.connect((LOOPBACK, port + i))
        else:
            if os.name == "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((LOOPBACK, port + i))
        sockets.append(sock)
    return sockets


@contextmanager
def bridge(name, port, count):
    with ExitStack() as stack:
        sockets = endpoints(stack, port, count, False)
        command = ["docker", "exec", "-i", name, "python3", "-Bu", "/qa/bridge.py", str(port), str(count)]
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            stop, errors = threading.Event(), []
            worker = threading.Thread(target=relay, args=(sockets, proc.stdout, proc.stdin, stop, errors, False))
            worker.start()
            try:
                yield stop
            finally:
                stop.set()
                proc.stdin.close()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
                worker.join(timeout=5)
            if errors:
                raise RuntimeError("QA loopback bridge failed") from errors[0]
            if proc.returncode:
                raise RuntimeError(f"docker exec exited with {proc.returncode}")


if __name__ == "__main__":
    with ExitStack() as stack:
        sockets = endpoints(stack, int(sys.argv[1]), int(sys.argv[2]), True)
        errors = []
        relay(sockets, sys.stdin.buffer, sys.stdout.buffer, threading.Event(), errors, True)
        if errors:
            raise errors[0]
