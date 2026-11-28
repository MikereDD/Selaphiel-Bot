import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from album_buffer import AlbumBuffer


def message(source_id, group="album-1", chat_id=100,
            user_id=200, source_chat_id=-100300):
    return SimpleNamespace(
        chat_id=chat_id,
        from_user=SimpleNamespace(id=user_id),
        media_group_id=group,
        forward_origin=SimpleNamespace(
            chat=SimpleNamespace(id=source_chat_id),
            message_id=source_id,
        ),
    )


class AlbumBufferTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.publish = AsyncMock()
        self.bot = object()
        self.buffer = AlbumBuffer(
            publish=self.publish,
            delay=0.05,
        )

    async def asyncTearDown(self):
        await self.buffer.close()

    async def test_collect_multiple_attachments(self):
        self.buffer.add(message(1), self.bot)
        self.buffer.add(message(2), self.bot)
        self.buffer.add(message(3), self.bot)

        await self.buffer.close()

        self.publish.assert_awaited_once()
        messages, bot = self.publish.await_args.args

        self.assertEqual(len(messages), 3)
        self.assertIs(bot, self.bot)

    async def test_preserve_source_order(self):
        for source_id in (30, 10, 20):
            self.buffer.add(message(source_id), self.bot)

        await self.buffer.close()

        messages, _ = self.publish.await_args.args

        self.assertEqual(
            [m.forward_origin.message_id for m in messages],
            [10, 20, 30],
        )

    async def test_duplicate_attachment(self):
        self.assertTrue(
            self.buffer.add(message(1), self.bot)
        )
        self.assertFalse(
            self.buffer.add(message(1), self.bot)
        )
        self.assertTrue(
            self.buffer.add(message(2), self.bot)
        )

        await self.buffer.close()

        messages, _ = self.publish.await_args.args
        self.assertEqual(len(messages), 2)

    async def test_independent_albums(self):
        self.buffer.add(message(1, group="A"), self.bot)
        self.buffer.add(message(3, group="B"), self.bot)
        self.buffer.add(message(2, group="A"), self.bot)
        self.buffer.add(message(4, group="B"), self.bot)

        await self.buffer.close()

        self.assertEqual(self.publish.await_count, 2)

        groups = {
            tuple(m.forward_origin.message_id for m in call.args[0])
            for call in self.publish.await_args_list
        }

        self.assertEqual(groups, {(1, 2), (3, 4)})

    async def test_independent_senders(self):
        for user_id in (100, 200):
            self.buffer.add(
                message(1, user_id=user_id), self.bot
            )
            self.buffer.add(
                message(2, user_id=user_id), self.bot
            )

        await self.buffer.close()

        self.assertEqual(self.publish.await_count, 2)

    async def test_independent_source_channels(self):
        for source_id in (-100300, -100400):
            self.buffer.add(
                message(1, source_chat_id=source_id), self.bot
            )
            self.buffer.add(
                message(2, source_chat_id=source_id), self.bot
            )

        await self.buffer.close()

        self.assertEqual(self.publish.await_count, 2)

    async def test_late_attachment_not_published_separately(self):
        self.buffer.add(message(1), self.bot)
        self.buffer.add(message(2), self.bot)

        await asyncio.wait_for(
            asyncio.shield(next(iter(self.buffer.tasks))),
            timeout=1,
        )

        self.assertIsNone(
            self.buffer.add(message(3), self.bot)
        )

        await self.buffer.close()
        self.publish.assert_awaited_once()

    async def test_shutdown_drains_pending_album(self):
        self.buffer.add(message(1), self.bot)
        self.buffer.add(message(2), self.bot)

        await self.buffer.close()

        self.publish.assert_awaited_once()
        self.assertFalse(self.buffer.pending)

    async def test_reject_updates_after_shutdown(self):
        await self.buffer.close()

        with self.assertRaises(RuntimeError):
            self.buffer.add(message(1), self.bot)

    async def test_invalid_delay(self):
        with self.assertRaises(ValueError):
            AlbumBuffer(self.publish, delay=0)


if __name__ == "__main__":
    unittest.main()
