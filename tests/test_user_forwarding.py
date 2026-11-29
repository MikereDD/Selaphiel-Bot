import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telegram import (
    User,
    MessageOriginUser,
    MessageOriginHiddenUser,
    MessageEntity,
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
        text=None if group else "Original content https://t.me/example",
        caption="Original caption" if group else None,
        photo=[SimpleNamespace(file_id="photo")] if group else None,
        entities=(),
        caption_entities=(),
        link_preview_options=None,
        show_caption_above_media=None,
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

        self.bot.edit_message_caption.assert_not_awaited()
        self.bot.edit_message_text.assert_not_awaited()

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

    async def test_text_destination_permalink(self):
        msg = user_message()

        await self.forward(msg)

        self.bot.edit_message_text.assert_awaited_once()

        args = self.bot.edit_message_text.await_args.kwargs

        self.assertEqual(
            args["text"],
            msg.text + "\n\nThe Forward Spot 👽",
        )

        self.assertEqual(args["message_id"], 501)
        self.assertEqual(len(args["entities"]), 1)

        link = args["entities"][0]

        self.assertEqual(
            link.url,
            "https://t.me/testdestination/501",
        )

        self.assertNotIn("🔗 Source", args["text"])
        self.bot.edit_message_caption.assert_not_awaited()

    async def test_original_entities_preserved(self):
        msg = user_message()
        msg.text = "👽 Original content"

        original = MessageEntity(
            type=MessageEntity.BOLD,
            offset=3,
            length=8,
        )

        msg.entities = (original,)

        await self.forward(msg)

        args = self.bot.edit_message_text.await_args.kwargs

        self.assertEqual(args["entities"][0], original)

        link = args["entities"][-1]

        self.assertEqual(
            link.offset,
            len((msg.text + "\n\n").encode("utf-16-le")) // 2,
        )

        self.assertEqual(
            link.length,
            len("The Forward Spot 👽".encode("utf-16-le")) // 2,
        )

    async def test_video_without_caption(self):
        msg = user_message()
        msg.text = None
        msg.video = SimpleNamespace(file_id="video")

        await self.forward(msg)

        self.bot.edit_message_caption.assert_awaited_once()

        args = self.bot.edit_message_caption.await_args.kwargs

        self.assertEqual(
            args["caption"],
            "The Forward Spot 👽",
        )

        self.assertEqual(
            args["caption_entities"][0].offset,
            0,
        )

        self.assertEqual(
            args["caption_entities"][0].url,
            "https://t.me/testdestination/501",
        )

        self.bot.edit_message_text.assert_not_awaited()

    async def test_media_caption_preserved(self):
        msg = user_message()
        msg.text = None
        msg.photo = [SimpleNamespace(file_id="photo")]
        msg.caption = "Original 👽 caption"

        original = MessageEntity(
            type=MessageEntity.BOLD,
            offset=0,
            length=8,
        )

        msg.caption_entities = (original,)

        await self.forward(msg)

        args = self.bot.edit_message_caption.await_args.kwargs

        self.assertEqual(
            args["caption"],
            msg.caption + "\n\nThe Forward Spot 👽",
        )

        self.assertEqual(
            args["caption_entities"][0],
            original,
        )

        self.assertNotIn("🔗 Source", args["caption"])

    async def test_single_album_destination_tag(self):
        first = user_message(101, group="branded-album")
        second = user_message(102, group="branded-album")

        await self.forward(second)
        await self.forward(first)
        await self.buffer.close()

        self.bot.copy_messages.assert_awaited_once()
        self.bot.edit_message_caption.assert_awaited_once()

        args = self.bot.edit_message_caption.await_args.kwargs

        self.assertEqual(args["message_id"], 501)

        self.assertEqual(
            args["caption"],
            first.caption + "\n\nThe Forward Spot 👽",
        )

        self.assertEqual(
            args["caption_entities"][-1].url,
            "https://t.me/testdestination/501",
        )

    async def test_album_uses_available_caption(self):
        first = user_message(101, group="full-caption")
        second = user_message(102, group="full-caption")

        first.caption = "x" * 1024

        await self.forward(first)
        await self.forward(second)
        await self.buffer.close()

        self.bot.edit_message_caption.assert_awaited_once()

        args = self.bot.edit_message_caption.await_args.kwargs

        self.assertEqual(args["message_id"], 502)

        self.assertEqual(
            args["caption_entities"][-1].url,
            "https://t.me/testdestination/501",
        )

    async def test_full_caption_not_truncated(self):
        msg = user_message()
        msg.text = None
        msg.photo = [SimpleNamespace(file_id="photo")]
        msg.caption = "x" * 1024

        await self.forward(msg)

        self.bot.copy_message.assert_awaited_once()
        self.bot.edit_message_caption.assert_not_awaited()

        self.assertIn(
            "Destination tag could not be added",
            msg.reply_text.await_args.args[0],
        )

    async def test_full_text_not_truncated(self):
        msg = user_message()
        msg.text = "x" * 4096

        await self.forward(msg)

        self.bot.copy_message.assert_awaited_once()
        self.bot.edit_message_text.assert_not_awaited()

    async def test_tag_failure_does_not_republish(self):
        self.bot.edit_message_text.side_effect = (
            TimeoutError("Simulated tag timeout")
        )

        msg = user_message()

        await self.forward(msg)

        self.bot.copy_message.assert_awaited_once()
        self.bot.edit_message_text.assert_awaited_once()
        self.assert_no_reconstruction()

        self.assertIn(
            "Destination tag could not be added",
            msg.reply_text.await_args.args[0],
        )

    async def test_private_destination(self):
        with patch.object(
            forwardbot,
            "ACTIVE_USERNAME",
            None,
        ):
            msg = user_message()
            await self.forward(msg)

        self.bot.copy_message.assert_awaited_once()
        self.bot.edit_message_text.assert_not_awaited()

        msg.reply_text.assert_awaited_once_with(
            "✓ Reposted."
        )

    async def test_unsupported_edit_preserves_message(self):
        msg = user_message()
        msg.text = None
        msg.sticker = SimpleNamespace(file_id="sticker")

        await self.forward(msg)

        self.bot.copy_message.assert_awaited_once()
        self.bot.edit_message_text.assert_not_awaited()
        self.bot.edit_message_caption.assert_not_awaited()

    async def test_non_forwarded_message_rejected(self):
        msg = user_message()
        msg.forward_origin = None

        await self.forward(msg)

        self.bot.copy_message.assert_not_awaited()
        self.bot.copy_messages.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
