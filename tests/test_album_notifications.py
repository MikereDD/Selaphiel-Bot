import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from album_buffer import AlbumBuffer
from test_forwardbot import forwardbot, message
from test_album_buffer import message as buffer_message


class AlbumNotificationTests(unittest.IsolatedAsyncioTestCase):

    async def test_late_attachment_notification(self):
        msg = message(3)
        bot = AsyncMock()
        buffer = Mock()
        buffer.add.return_value = None

        update = SimpleNamespace(
            effective_message=msg,
            effective_user=msg.from_user,
        )

        context = SimpleNamespace(
            bot=bot,
            application=SimpleNamespace(
                bot_data={"album_buffer": buffer}
            ),
        )

        await forwardbot.handle_forward(update, context)

        msg.reply_text.assert_awaited_once()

        response = msg.reply_text.await_args.args[0]

        self.assertIn("arrived after collection closed", response)
        bot.send_photo.assert_not_awaited()
        bot.send_media_group.assert_not_awaited()

    async def test_duplicate_update_remains_silent(self):
        msg = message(1)
        bot = AsyncMock()
        buffer = Mock()
        buffer.add.return_value = False

        update = SimpleNamespace(
            effective_message=msg,
            effective_user=msg.from_user,
        )

        context = SimpleNamespace(
            bot=bot,
            application=SimpleNamespace(
                bot_data={"album_buffer": buffer}
            ),
        )

        await forwardbot.handle_forward(update, context)

        msg.reply_text.assert_not_awaited()
        bot.send_media_group.assert_not_awaited()

    async def test_completed_album_distinguishes_late_and_duplicate(self):
        publish = AsyncMock()
        buffer = AlbumBuffer(publish, delay=0.01)

        buffer.add(buffer_message(1), None)
        buffer.add(buffer_message(2), None)

        await asyncio.gather(*tuple(buffer.tasks))

        self.assertIs(
            buffer.add(buffer_message(1), None),
            False,
        )

        self.assertIsNone(
            buffer.add(buffer_message(3), None)
        )

        await buffer.close()
        publish.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
