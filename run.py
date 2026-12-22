"""The desk on one computer: the two model servers and the page. start.py calls this."""
import uvicorn

from app import PORT, app
from desk.models import start, stop

if __name__ == "__main__":
    running = start()
    try:
        uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
    finally:
        stop(running)
