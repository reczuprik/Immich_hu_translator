"""Running the service: listen until told to stop, and end the process if the main loop freezes."""

import asyncio
import faulthandler
import logging
import signal

from aiohttp import web

from hu_search.config import Settings
from hu_search.proxy import Rewrite, keep, make_runner

log = logging.getLogger('hu_search')


async def watch_the_clock(limit: float) -> None:
    """A frozen loop cannot re-arm the timer; faulthandler's own thread then ends the process."""
    try:
        while True:
            faulthandler.dump_traceback_later(limit, exit=True)
            await asyncio.sleep(limit / 4)
    finally:
        faulthandler.cancel_dump_traceback_later()


async def serve(settings: Settings, rewrite: Rewrite = keep) -> None:
    stop = asyncio.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(signum, stop.set)
    runner = make_runner(settings, rewrite)
    await runner.setup()
    watchdog = asyncio.create_task(watch_the_clock(settings.freeze_limit))
    try:
        await web.TCPSite(runner, settings.host, settings.port).start()
        log.info('listening on port %s', runner.addresses[0][1])
        await stop.wait()
    finally:
        watchdog.cancel()
        await runner.cleanup()
