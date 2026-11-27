"""Loopback TLS relay for the native client's slow-link regression."""
import asyncio


class SlowLink:
    def __init__(self, target):
        self.target = target
        self.interrupt_downlink = False
        self.connections = set()

    async def listen(self):
        self.server = await asyncio.start_server(self.forward, "127.0.0.1", 0)
        return self.server.sockets[0].getsockname()[1]

    async def pipe(self, reader, writer, down):
        loop = asyncio.get_running_loop()
        tail = 0
        sequence = 0
        queue = asyncio.Queue(maxsize=128)

        async def deliver():
            while item := await queue.get():
                due, data = item
                await asyncio.sleep(max(0, due - loop.time()))
                writer.write(data)
                await writer.drain()

        delivery = asyncio.create_task(deliver())
        try:
            while data := await reader.read(1024):
                jitter = (sequence % 4) * .005
                tail = max(loop.time() + .050 + jitter, tail) + len(data)/8000
                if down and self.interrupt_downlink:
                    tail += .350
                    self.interrupt_downlink = False
                await queue.put((tail,data))
                sequence += 1
            await queue.put(None)
            await delivery
        finally:
            delivery.cancel()
            await asyncio.gather(delivery, return_exceptions=True)
            writer.close()

    async def forward(self, reader, writer):
        task = asyncio.current_task()
        self.connections.add(task)
        try:
            peer, remote = await asyncio.open_connection("127.0.0.1", self.target)
            await asyncio.gather(self.pipe(reader,remote,False), self.pipe(peer,writer,True))
        except (OSError, ConnectionError):
            pass
        finally:
            self.connections.discard(task)

    async def close(self):
        self.server.close()
        await self.server.wait_closed()
        for task in self.connections:
            task.cancel()
        await asyncio.gather(*self.connections,return_exceptions=True)
