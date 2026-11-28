import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from test_forwardbot import forwardbot, message


class AlbumBrandingTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.bot = AsyncMock()

        self.bot.send_media_group.return_value = [
            SimpleNamespace(message_id=501),
            SimpleNamespace(message_id=502),
        ]

        settings = {
            "ACTIVE_TARGET": -100123456,
            "ACTIVE_USERNAME": "testdestination",
            "ACTIVE_TITLE": "Test Destination",
            "CHANNEL_TAG": "Test Channel",
        }

        patcher = patch.multiple(forwardbot, **settings)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_single_destination_tag(self):
        messages = [
            message(1, caption="Original caption"),
            message(2),
        ]

        await forwardbot.publish_album(messages, self.bot)

        self.bot.send_media_group.assert_awaited_once()
        self.bot.edit_message_caption.assert_awaited_once()

        edit = self.bot.edit_message_caption.await_args.kwargs

        self.assertEqual(edit["chat_id"], -100123456)
        self.assertEqual(edit["message_id"], 501)

        self.assertIn(
            "https://t.me/testdestination/501",
            edit["caption"],
        )

        self.assertEqual(
            edit["caption"].count(">Source</a>"),
            1,
        )

        self.assertEqual(
            edit["caption"].count(">Test Channel</a>"),
            1,
        )

        messages[0].reply_text.assert_awaited_once()

    async def test_active_destination_used(self):
        await forwardbot.publish_album([
            message(1),
            message(2),
        ], self.bot)

        args = self.bot.send_media_group.await_args.kwargs

        self.assertEqual(
            args["chat_id"],
            -100123456,
        )

    async def test_private_destination_no_tag(self):
        with patch.object(
            forwardbot,
            "ACTIVE_USERNAME",
            None,
        ):
            await forwardbot.publish_album([
                message(1),
                message(2),
            ], self.bot)

        self.bot.send_media_group.assert_awaited_once()
        self.bot.edit_message_caption.assert_not_awaited()

    async def test_tag_edit_failure_no_republication(self):
        self.bot.edit_message_caption.side_effect = (
            TimeoutError("Simulated edit timeout")
        )

        messages = [message(1), message(2)]

        await forwardbot.publish_album(messages, self.bot)

        self.bot.send_media_group.assert_awaited_once()
        self.bot.edit_message_caption.assert_awaited_once()

        response = messages[0].reply_text.await_args.args[0]

        self.assertIn("Reposted album", response)
        self.assertIn("tag could not be added", response)

    async def test_unbound_destination(self):
        with patch.object(
            forwardbot,
            "ACTIVE_TARGET",
            None,
        ):
            await forwardbot.publish_album([
                message(1),
                message(2),
            ], self.bot)

        self.bot.send_media_group.assert_not_awaited()
        self.bot.edit_message_caption.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
