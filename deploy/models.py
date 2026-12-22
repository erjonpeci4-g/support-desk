"""Runs the two model servers on this computer until Ctrl+C. The cluster reaches them at host.docker.internal.  python -m deploy.models"""
import time

from desk.models import start, stop

running = start()
print("Both models answer. Ctrl+C stops them.", flush=True)
try:
    while all(p.poll() is None for p in running):
        time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    stop(running)
