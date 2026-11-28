import asyncio
import unittest
from unittest.mock import AsyncMock

from album_buffer import AlbumBuffer
from test_forwardbot import forwardbot, message
from test_album_buffer import message as buffer_message


class CaptionEdgeCases(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.bot = AsyncMock()

    async def test_actual_caption_separator(self):
        await forwardbot.publish_album([
            message(1, caption="Original caption"),
            message(2),
        ], self.bot)

        media = self.bot.send_media_group.await_args.kwargs["media"]

        self.assertTrue(
            media[0].caption.startswith(
                "Original caption\n\n"
            )
        )

    async def test_full_first_caption(self):
        await forwardbot.publish_album([
            message(1, caption="A" * 1024),
            message(2),
        ], self.bot)

        self.bot.send_media_group.assert_awaited_once()

        media = self.bot.send_media_group.await_args.kwargs["media"]

        self.assertEqual(media[0].caption, "A" * 1024)
        self.assertIn(">Source</a>", media[1].caption)

    async def test_all_captions_full(self):
        await forwardbot.publish_album([
            message(1, caption="A" * 1024),
            message(2, caption="B" * 1024),
        ], self.bot)

        self.bot.send_media_group.assert_not_awaited()

    async def test_overlong_caption(self):
        await forwardbot.publish_album([
            message(1, caption="A" * 1025),
            message(2),
        ], self.bot)

        self.bot.send_media_group.assert_not_awaited()

    async def test_incompatible_attachment_types(self):
        await forwardbot.publish_album([
            message(1, kind="photo"),
            message(2, kind="document"),
        ], self.bot)

        self.bot.send_media_group.assert_not_awaited()

    async def test_unsupported_attachment(self):
        await forwardbot.publish_album([
            message(1, kind="animation"),
            message(2),
        ], self.bot)

        self.bot.send_media_group.assert_not_awaited()

    def test_html_caption_length(self):
        self.assertEqual(
            forwardbot.caption_length("<b>A &amp; B</b>"),
            5,
        )

    def test_emoji_caption_length(self):
        self.assertEqual(
            forwardbot.caption_length("😀"),
            2,
        )

    async def test_maximum_album_size(self):
        await forwardbot.publish_album([
            message(i) for i in range(1, 11)
        ], self.bot)

        self.bot.send_media_group.assert_awaited_once()

        media = self.bot.send_media_group.await_args.kwargs["media"]

        self.assertEqual(len(media), 10)


class BufferEdgeCases(unittest.IsolatedAsyncioTestCase):

    def test_nonfinite_delay(self):
        for value in (
            float("inf"),
            float("-inf"),
            float("nan"),
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    AlbumBuffer(AsyncMock(), delay=value)

    def test_invalid_retention_limit(self):
        for value in (0, -1, True, 1.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    AlbumBuffer(
                        AsyncMock(),
                        sealed_limit=value,
                    )

    async def test_bounded_retention(self):
        publish = AsyncMock()

        buffer = AlbumBuffer(
            publish,
            delay=0.01,
            sealed_limit=2,
        )

        for group in ("A", "B", "C"):
            buffer.add(buffer_message(1, group), None)
            buffer.add(buffer_message(2, group), None)

            await asyncio.gather(*tuple(buffer.tasks))

        await buffer.close()

        self.assertEqual(publish.await_count, 3)
        self.assertEqual(len(buffer.sealed), 2)

        retained = {key[-1] for key in buffer.sealed}

        self.assertEqual(retained, {"B", "C"})

    async def test_duplicate_during_publication(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def publish(messages, bot):
            started.set()
            await release.wait()

        buffer = AlbumBuffer(
            publish,
            delay=0.01,
        )

        buffer.add(buffer_message(1), None)
        buffer.add(buffer_message(2), None)

        try:
            await asyncio.wait_for(started.wait(), 1)

            self.assertFalse(
                buffer.add(buffer_message(1), None)
            )
            self.assertIsNone(
                buffer.add(buffer_message(3), None)
            )
        finally:
            release.set()
            await buffer.close()

        self.assertFalse(buffer.pending)
        self.assertFalse(buffer.publishing)
        self.assertEqual(len(buffer.sealed), 1)


if __name__ == "__main__":
    unittest.main()
