"""Background worker: activation, retries and expiry. Run several replicas safely (SKIP LOCKED)."""

import asyncio
import logging
import signal

from prometheus_client import start_http_server

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import dispose_engine, sessionmaker
from app.services.activation import BankClient, refresh_queue_metrics, run_due_jobs

log = logging.getLogger("worker")


async def main() -> None:
    s = get_settings()
    configure_logging(s.log_level)
    start_http_server(s.worker_metrics_port)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows dev run
            pass
    sm, bank = sessionmaker(), BankClient()
    log.info("worker started")
    tick = 0
    while not stop.is_set():
        try:
            processed = await run_due_jobs(sm, bank)
            if tick % 5 == 0:
                await refresh_queue_metrics(sm)
            tick += 1
        except Exception:
            log.exception("worker loop error")
            processed = 0
        if not processed:
            try:
                await asyncio.wait_for(stop.wait(), timeout=s.worker_poll_seconds)
            except TimeoutError:
                pass
    await dispose_engine()
    log.info("worker stopped")


if __name__ == "__main__":
    asyncio.run(main())
