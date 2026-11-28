import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from album_buffer import AlbumBuffer
from test_forwardbot import forwardbot, message
from test_album_buffer import message as buffer_message


class AlbumLifecycleTests(unittest.IsolatedAsyncioTestCase):

    async def test_inactivity_window_resets(self):
        publish = AsyncMock()
        buffer = AlbumBuffer(publish, delay=0.20)

        try:
            buffer.add(buffer_message(1), None)
            await asyncio.sleep(0.12)

            buffer.add(buffer_message(2), None)
            await asyncio.sleep(0.12)

            publish.assert_not_awaited()

            buffer.add(buffer_message(3), None)

            await buffer.close()

            publish.assert_awaited_once()

            messages, _ = publish.await_args.args

            self.assertEqual(len(messages), 3)
        finally:
            await buffer.close()

    async def test_cancelled_publication_is_sealed(self):
        started = asyncio.Event()
        calls = []

        async def publish(messages, bot):
            calls.append(messages)
            started.set()
            await asyncio.Event().wait()

        buffer = AlbumBuffer(publish, delay=0.01)

        buffer.add(buffer_message(1), None)
        buffer.add(buffer_message(2), None)

        await asyncio.wait_for(started.wait(), 1)

        task = next(iter(buffer.tasks))
        task.cancel()

        await asyncio.gather(
            task,
            return_exceptions=True,
        )

        self.assertEqual(len(calls), 1)
        self.assertFalse(buffer.pending)
        self.assertFalse(buffer.publishing)
        self.assertEqual(len(buffer.sealed), 1)

        self.assertIs(
            buffer.add(buffer_message(1), None),
            False,
        )

        await buffer.close()

    async def test_complete_forwarding_pipeline(self):
        bot = AsyncMock()

        buffer = AlbumBuffer(
            forwardbot.publish_album,
            delay=0.01,
        )

        context = SimpleNamespace(
            bot=bot,
            application=SimpleNamespace(
                bot_data={"album_buffer": buffer}
            ),
        )

        messages = [
            message(3, kind="video"),
            message(1, caption="<b>Complete album</b>"),
            message(2),
        ]

        for msg in messages:
            update = SimpleNamespace(
                effective_message=msg,
                effective_user=msg.from_user,
            )

            await forwardbot.handle_forward(update, context)

        await buffer.close()

        bot.send_media_group.assert_awaited_once()
        bot.send_photo.assert_not_awaited()
        bot.send_video.assert_not_awaited()
        bot.send_message.assert_not_awaited()

        media = bot.send_media_group.await_args.kwargs["media"]

        self.assertEqual(
            [item.media for item in media],
            ["photo-1", "photo-2", "video-3"],
        )

        self.assertIn(
            "<b>Complete album</b>\n\n",
            media[0].caption,
        )

        captions = "\n".join(
            item.caption or "" for item in media
        )

        self.assertEqual(captions.count(">Source</a>"), 1)

        self.assertEqual(
            sum(msg.reply_text.await_count for msg in messages),
            1,
        )


if __name__ == "__main__":
    unittest.main()
