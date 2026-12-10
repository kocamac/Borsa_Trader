"""Keep blocking provider work off the server's event loop.

The server runs every tool on ONE asyncio loop. A provider method declared ``async`` whose body never
awaits (it calls borsapy / yfinance, which are synchronous) holds that loop for the whole call: a cold
company profile takes 40-80 s, and during that time no other request, not even /health, is served.
``offload`` runs such a method on a worker thread instead. Only for bodies without ``await`` (checked
at call time: an ``await`` inside raises, it is never silently dropped).
"""

import asyncio
import functools


def offload(fn):
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        def run():
            coro = fn(*args, **kwargs)
            try:
                coro.send(None)
            except StopIteration as done:
                return done.value
            coro.close()
            raise RuntimeError(f"{fn.__qualname__} awaits; @offload is only for bodies that never await")

        return await asyncio.to_thread(run)

    return wrapper
