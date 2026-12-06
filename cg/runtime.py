"""Start/stop helpers for the threads that make up the one Clutterghast process."""
import threading
import time

import uvicorn


class Server(threading.Thread):
    """uvicorn on a daemon thread, stoppable."""

    def __init__(self, app, port):
        super().__init__(daemon=True, name=f"uvicorn:{port}")
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                                    log_level="warning", lifespan="on"))

    def run(self):
        try:
            self.server.run()
        except SystemExit:   # port in use: uvicorn exits; don't take the program down
            print(f"[clutterghast] port {self.server.config.port} busy; that part is off")

    def stop(self):
        self.server.should_exit = True

    def wait_ready(self, timeout=5):
        t = time.time()
        while not self.server.started and time.time() - t < timeout:
            time.sleep(0.05)
        return self.server.started
