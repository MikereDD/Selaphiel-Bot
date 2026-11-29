"""Asynchronous collection of incoming Telegram media groups."""

import asyncio
import logging
import math
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Awaitable, Callable

from telegram import MessageOriginUser, MessageOriginHiddenUser

log = logging.getLogger(__name__)


@dataclass
class PendingAlbum:
    messages: dict = field(default_factory=dict)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None


class AlbumBuffer:
    def __init__(
        self,
        publish: Callable[..., Awaitable[None]],
        delay: float = 2.0,
        sealed_limit: int = 10000,
    ):
        if not math.isfinite(delay) or delay <= 0:
            raise ValueError(
                "Album collection delay must be finite and positive"
            )

        if (
            isinstance(sealed_limit, bool)
            or not isinstance(sealed_limit, int)
            or sealed_limit <= 0
        ):
            raise ValueError("Sealed album limit must be positive")

        self.sealed_limit = sealed_limit

        self.publish = publish
        self.delay = delay
        self.pending = {}
        self.sealed = OrderedDict()
        self.publishing = {}
        self.tasks = set()
        self.closed = False

    def add(self, message, bot):
        if self.closed:
            raise RuntimeError("Album buffer is closed")

        origin = message.forward_origin

        if isinstance(
            origin,
            (MessageOriginUser, MessageOriginHiddenUser),
        ):
            origin_key = ("native-user",)
            source_id = message.message_id
        else:
            origin_key = origin.chat.id
            source_id = origin.message_id

        key = (
            message.chat_id,
            message.from_user.id if message.from_user else None,
            origin_key,
            str(message.media_group_id),
        )

        if key in self.publishing or key in self.sealed:
            known = (
                self.publishing[key]
                if key in self.publishing
                else self.sealed[key]
            )

            if source_id not in known:
                log.warning(
                    "Late album attachment: %s, source message %s",
                    key,
                    source_id,
                )
                return None

            return False

        album = self.pending.get(key)

        if album is None:
            album = PendingAlbum()
            self.pending[key] = album

        if source_id in album.messages:
            return False

        album.messages[source_id] = message
        album.changed.set()

        if album.task is None:
            album.task = asyncio.create_task(
                self._collect(key, album, bot),
                name=f"selaphiel-album-{message.media_group_id}",
            )
            self.tasks.add(album.task)
            album.task.add_done_callback(self._task_done)

        return True

    def _task_done(self, task):
        self.tasks.discard(task)

        if not task.cancelled():
            error = task.exception()
            if error is not None:
                log.error(
                    "Album task failed",
                    exc_info=(type(error), error, error.__traceback__),
                )

    async def _collect(self, key, album, bot):
        try:
            while True:
                album.changed.clear()

                try:
                    await asyncio.wait_for(
                        album.changed.wait(),
                        timeout=self.delay,
                    )
                except TimeoutError:
                    break

            messages = [
                album.messages[source_id]
                for source_id in sorted(album.messages)
            ]

            # Seal before publication to prevent duplicate or concurrent sends.
            self.publishing[key] = frozenset(album.messages)
            self.pending.pop(key, None)

            try:
                await self.publish(messages, bot)
            finally:
                self.sealed[key] = self.publishing[key]
                self.sealed.move_to_end(key)

                while len(self.sealed) > self.sealed_limit:
                    self.sealed.popitem(last=False)

                self.publishing.pop(key, None)

        finally:
            self.pending.pop(key, None)

    async def close(self):
        self.closed = True

        if self.tasks:
            await asyncio.gather(
                *tuple(self.tasks),
                return_exceptions=True,
            )
