import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telegram import (
    User,
    MessageOriginUser,
    MessageOriginHiddenUser,
)

from album_buffer import AlbumBuffer
from test_forwardbot import forwardbot


def user_message(
    message_id=101,
    hidden=False,
    group=None,
    sender_id=200,
):
    date = datetime.now(timezone.utc)

    if hidden:
        origin = MessageOriginHiddenUser(
            date=date,
            sender_user_name="Hidden Sender",
        )
    else:
        origin = MessageOriginUser(
            date=date,
            sender_user=User(
                id=900,
                first_name="Original Sender",
                is_bot=False,
            ),
        )

    return SimpleNamespace(
        message_id=message_id,
        chat_id=100,
        from_user=SimpleNamespace(id=sender_id),
        forward_origin=origin,
        media_group_id=group,
        reply_text=AsyncMock(),
        text="Original content https://t.me/example",
        caption="Original caption",
    )


class UserForwardingTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.bot = AsyncMock()

        self.bot.copy_message.return_value = (
            SimpleNamespace(message_id=501)
        )

        self.bot.copy_messages.return_value = [
            SimpleNamespace(message_id=501),
            SimpleNamespace(message_id=502),
        ]

        settings = {
            "ACTIVE_TARGET": -100123456,
            "ACTIVE_USERNAME": "testdestination",
            "ACTIVE_TITLE": "The Forward Spot",
            "CHANNEL_TAG": "The Forward Spot 👽",
            "CHANNEL_TAG_EMOJI": "👽",
            "FORWARDERS": {200},
            "EXTRA_BLOCKED": {"example"},
        }

        patcher = patch.multiple(forwardbot, **settings)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.buffer = AlbumBuffer(
            publish=forwardbot.publish_album,
            delay=0.02,
        )

        self.addAsyncCleanup(self.buffer.close)

        self.context = SimpleNamespace(
            bot=self.bot,
            application=SimpleNamespace(
                bot_data={"album_buffer": self.buffer}
            ),
        )

    async def forward(self, msg):
        update = SimpleNamespace(
            effective_message=msg,
            effective_user=msg.from_user,
        )

        await forwardbot.handle_forward(
            update,
            self.context,
        )

    def assert_no_reconstruction(self):
        for method in (
            "send_message",
            "send_photo",
            "send_video",
            "send_document",
            "send_audio",
            "send_animation",
            "send_voice",
            "send_media_group",
            "edit_message_text",
            "edit_message_caption",
            "forward_message",
            "forward_messages",
        ):
            getattr(self.bot, method).assert_not_awaited()

    async def test_visible_user_forward(self):
        msg = user_message()

        await self.forward(msg)

        self.bot.copy_message.assert_awaited_once_with(
            chat_id=-100123456,
            from_chat_id=100,
            message_id=101,
        )

        self.assert_no_reconstruction()

        msg.reply_text.assert_awaited_once_with(
            "✓ Reposted."
        )

    async def test_hidden_user_forward(self):
        msg = user_message(hidden=True)

        await self.forward(msg)

        self.bot.copy_message.assert_awaited_once_with(
            chat_id=-100123456,
            from_chat_id=100,
            message_id=101,
        )

        self.assert_no_reconstruction()

    async def test_content_cleaning_bypassed(self):
        with patch.object(
            forwardbot,
            "strip_self_links",
            side_effect=AssertionError(
                "User content must never be cleaned"
            ),
        ):
            await self.forward(user_message())

        self.bot.copy_message.assert_awaited_once()
        self.assert_no_reconstruction()

    async def test_user_album(self):
        first = user_message(101, group="album-1")
        second = user_message(102, group="album-1")

        await self.forward(first)
        await self.forward(second)
        await self.buffer.close()

        self.bot.copy_messages.assert_awaited_once_with(
            chat_id=-100123456,
            from_chat_id=100,
            message_ids=[101, 102],
        )

        self.bot.copy_message.assert_not_awaited()
        self.assert_no_reconstruction()

        first.reply_text.assert_awaited_once_with(
            "✓ Reposted album (2 attachments)."
        )

        second.reply_text.assert_not_awaited()

    async def test_hidden_user_album(self):
        first = user_message(
            101, hidden=True, group="album-2"
        )

        second = user_message(
            102, hidden=True, group="album-2"
        )

        await self.forward(first)
        await self.forward(second)
        await self.buffer.close()

        self.bot.copy_messages.assert_awaited_once()
        self.assert_no_reconstruction()

    async def test_album_order_preserved(self):
        await self.forward(
            user_message(102, group="album-3")
        )

        await self.forward(
            user_message(101, group="album-3")
        )

        await self.buffer.close()

        args = self.bot.copy_messages.await_args.kwargs

        self.assertEqual(
            args["message_ids"],
            [101, 102],
        )

    async def test_duplicate_album_update(self):
        first = user_message(101, group="album-4")
        second = user_message(102, group="album-4")

        await self.forward(first)
        await self.forward(first)
        await self.forward(second)

        await self.buffer.close()

        self.bot.copy_messages.assert_awaited_once_with(
            chat_id=-100123456,
            from_chat_id=100,
            message_ids=[101, 102],
        )

        first.reply_text.assert_awaited_once()

    async def test_partial_album_copy(self):
        self.bot.copy_messages.return_value = [
            SimpleNamespace(message_id=501)
        ]

        first = user_message(101, group="album-5")
        second = user_message(102, group="album-5")

        await self.forward(first)
        await self.forward(second)
        await self.buffer.close()

        self.bot.copy_messages.assert_awaited_once()
        self.bot.copy_message.assert_not_awaited()

        response = first.reply_text.await_args.args[0]

        self.assertIn("Album incomplete", response)
        self.assertIn("1 of 2", response)
        self.assertNotIn("✓", response)

    async def test_incomplete_album_not_split(self):
        msg = user_message(101, group="album-6")

        await self.forward(msg)
        await self.buffer.close()

        self.bot.copy_messages.assert_not_awaited()
        self.bot.copy_message.assert_not_awaited()

        msg.reply_text.assert_awaited_once()

    async def test_unauthorized_user_forward(self):
        msg = user_message(sender_id=999)

        await self.forward(msg)

        self.bot.copy_message.assert_not_awaited()
        self.bot.copy_messages.assert_not_awaited()
        msg.reply_text.assert_not_awaited()

    async def test_unauthorized_user_album(self):
        msg = user_message(
            group="album-7",
            sender_id=999,
        )

        await self.forward(msg)

        self.assertFalse(self.buffer.pending)
        self.bot.copy_messages.assert_not_awaited()

    async def test_unbound_destination(self):
        with patch.object(
            forwardbot,
            "ACTIVE_TARGET",
            None,
        ):
            msg = user_message()
            await self.forward(msg)

        self.bot.copy_message.assert_not_awaited()

        self.assertIn(
            "No channel bound",
            msg.reply_text.await_args.args[0],
        )

    async def test_single_copy_failure_no_retry(self):
        self.bot.copy_message.side_effect = (
            TimeoutError("Simulated copy timeout")
        )

        msg = user_message()

        await self.forward(msg)

        self.bot.copy_message.assert_awaited_once()
        self.assert_no_reconstruction()

        self.assertIn(
            "Repost failed",
            msg.reply_text.await_args.args[0],
        )

    async def test_album_copy_failure_no_retry(self):
        self.bot.copy_messages.side_effect = (
            TimeoutError("Simulated album timeout")
        )

        first = user_message(101, group="album-8")
        second = user_message(102, group="album-8")

        await self.forward(first)
        await self.forward(second)
        await self.buffer.close()

        self.bot.copy_messages.assert_awaited_once()
        self.bot.copy_message.assert_not_awaited()

        self.assertIn(
            "Album repost failed",
            first.reply_text.await_args.args[0],
        )

    async def test_non_forwarded_message_rejected(self):
        msg = user_message()
        msg.forward_origin = None

        await self.forward(msg)

        self.bot.copy_message.assert_not_awaited()
        self.bot.copy_messages.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
