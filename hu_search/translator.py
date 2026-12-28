"""Main-process side of the translator process: start it, ask it, and end it when it fails (ADR-0002, points 1 and 3)."""

import asyncio
import json
import logging
import sys

log = logging.getLogger('hu_search')


class Unavailable(Exception):
    """The translator failed a short time ago and is not tried again yet."""


def worker_command(model_dir: str) -> list[str]:
    return [sys.executable, '-m', 'hu_search.worker', model_dir]


class Translator:
    """``limit``: seconds for one answer, start included. ``pause``: seconds without a new try after a failure.
    ``idle``: seconds without a search after which the process is ended, which gives its memory back."""

    def __init__(self, command: list[str], limit: float, pause: float, idle: float):
        self.command, self.limit, self.pause, self.idle = command, limit, pause, idle
        self.unloading = None  # timer that ends the idle process
        self.process = None
        self.exchange = None  # the running or last one, for close()
        self.blocked_until = 0
        self.one_at_a_time = asyncio.Lock()

    async def __call__(self, text: str) -> str | None:
        """The English text, or None for "leave it". Raises on any failure; the caller then forwards the original."""
        await self.one_at_a_time.acquire()
        self._stay()
        # A task of its own: when the caller gives up, the answer is still read, or the next search would get it
        self.exchange = exchange = asyncio.create_task(self._ask(text))
        exchange.add_done_callback(self._finished)
        await asyncio.wait([exchange])
        return exchange.result()

    def _finished(self, exchange: asyncio.Task) -> None:
        self.one_at_a_time.release()
        if self.process:
            self.unloading = asyncio.get_running_loop().call_later(self.idle, self._unload)
        if not exchange.cancelled():
            exchange.exception()  # seen, also when nobody waits any more

    async def _ask(self, text: str) -> str | None:
        clock = asyncio.get_running_loop().time
        if clock() < self.blocked_until:
            raise Unavailable
        try:
            async with asyncio.timeout(self.limit):
                if self.process is None or self.process.returncode is not None:
                    await self._start()
                self.process.stdin.write(json.dumps(text).encode() + b'\n')
                await self.process.stdin.drain()
                line = await self.process.stdout.readline()
            answer = json.loads(line)  # an empty line, the process ended, fails here
            if not isinstance(answer, str | None):
                raise TypeError
            return answer
        except Exception as failure:
            self.kill()
            self.blocked_until = clock() + self.pause
            log.warning('translator failed (%s), next try in %g s', type(failure).__name__, self.pause)
            raise

    async def _start(self) -> None:
        self.process = await asyncio.create_subprocess_exec(
            *self.command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            start_new_session=True,  # Ctrl-C reaches the main process only, which then ends this one
        )

    def _unload(self) -> None:
        log.info('translator idle for %g s, ended', self.idle)
        self.kill()

    def _stay(self) -> None:
        if self.unloading:
            self.unloading.cancel()

    def kill(self) -> None:
        self._stay()
        process, self.process = self.process, None
        if process and process.returncode is None:
            process.kill()

    async def close(self) -> None:
        process = self.process
        if self.exchange:
            self.exchange.cancel()
            await asyncio.wait([self.exchange])
        self.kill()
        if process:
            await asyncio.wait([asyncio.ensure_future(process.wait())], timeout=2)
