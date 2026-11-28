import importlib
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telegram import (
    InputMediaPhoto,
    InputMediaVideo,
    InputMediaDocument,
    InputMediaAudio,
    MessageOriginChannel,
)


with tempfile.TemporaryDirectory() as directory:
    config = Path(directory) / "test_config.py"
    config.write_text(
        'BOT_TOKEN = "123456:TEST_TOKEN"\n'
        'TARGET_CHANNEL = "@test_destination"\n'
        'ALLOWED_USER_IDS = {200}\n'
        'ADMIN_USERS = {200}\n'
        f'STATE_FILE = {str(Path(directory) / "state.json")!r}\n'
    )

    with patch.dict(os.environ, {
        "SELAPHIEL_CONFIG": str(config)
    }):
        forwardbot = importlib.import_module("forwardbot")


def message(source_id=1, kind="photo", caption="",
            username="originalchannel", group="album-1",
            user_id=200):

    origin = unittest.mock.MagicMock(
        spec=MessageOriginChannel
    )
    origin.chat = SimpleNamespace(
        id=-100300,
        username=username,
    )
    origin.message_id = source_id

    msg = SimpleNamespace(
        message_id=source_id + 1000,
        chat_id=100,
        from_user=SimpleNamespace(id=user_id),
        media_group_id=group,
        forward_origin=origin,
        text_html="",
        caption_html=caption,
        photo=None,
        video=None,
        animation=None,
        document=None,
        audio=None,
        voice=None,
        reply_text=AsyncMock(),
    )

    attachment = SimpleNamespace(
        file_id=f"{kind}-{source_id}"
    )

    if kind == "photo":
        msg.photo = [attachment]
    elif kind == "text":
        msg.text_html = caption
        msg.caption_html = ""
    else:
        setattr(msg, kind, attachment)

    return msg


class ForwardBotTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.bot = AsyncMock()

    async def test_photo_album(self):
        messages = [
            message(1, caption="<b>Original caption</b>"),
            message(2),
            message(3),
        ]

        await forwardbot.publish_album(messages, self.bot)

        self.bot.send_media_group.assert_awaited_once()

        media = self.bot.send_media_group.await_args.kwargs["media"]

        self.assertEqual(len(media), 3)
        self.assertTrue(
            all(isinstance(m, InputMediaPhoto) for m in media)
        )
        self.assertIn("<b>Original caption</b>", media[0].caption)
        self.assertIn(
            "https://t.me/originalchannel/1",
            media[0].caption,
        )
        self.assertIsNone(media[1].caption)
        self.assertIsNone(media[2].caption)

        self.bot.send_photo.assert_not_awaited()
        messages[0].reply_text.assert_awaited_once()
        messages[1].reply_text.assert_not_awaited()
        messages[2].reply_text.assert_not_awaited()

    async def test_mixed_photo_video_album(self):
        messages = [
            message(1, kind="photo"),
            message(2, kind="video"),
        ]

        await forwardbot.publish_album(messages, self.bot)

        media = self.bot.send_media_group.await_args.kwargs["media"]

        self.assertIsInstance(media[0], InputMediaPhoto)
        self.assertIsInstance(media[1], InputMediaVideo)

    async def test_video_album(self):
        await forwardbot.publish_album([
            message(1, kind="video"),
            message(2, kind="video"),
        ], self.bot)

        media = self.bot.send_media_group.await_args.kwargs["media"]

        self.assertTrue(
            all(isinstance(m, InputMediaVideo) for m in media)
        )

    async def test_document_album(self):
        await forwardbot.publish_album([
            message(1, kind="document"),
            message(2, kind="document"),
        ], self.bot)

        media = self.bot.send_media_group.await_args.kwargs["media"]

        self.assertTrue(
            all(isinstance(m, InputMediaDocument) for m in media)
        )

    async def test_audio_album(self):
        await forwardbot.publish_album([
            message(1, kind="audio"),
            message(2, kind="audio"),
        ], self.bot)

        media = self.bot.send_media_group.await_args.kwargs["media"]

        self.assertTrue(
            all(isinstance(m, InputMediaAudio) for m in media)
        )

    async def test_source_link_exactly_once(self):
        await forwardbot.publish_album([
            message(1, caption="First caption"),
            message(2, caption="Second caption"),
            message(3, caption="Third caption"),
        ], self.bot)

        media = self.bot.send_media_group.await_args.kwargs["media"]

        captions = "\n".join(m.caption or "" for m in media)

        self.assertEqual(captions.count(">Source</a>"), 1)
        self.assertIn("First caption", captions)
        self.assertIn("Second caption", captions)
        self.assertIn("Third caption", captions)

    async def test_clean_source_links(self):
        await forwardbot.publish_album([
            message(
                1,
                caption=(
                    '<b>News</b> '
                    '<a href="https://t.me/originalchannel">Join</a> '
                    '<a href="https://example.com">External</a>'
                ),
            ),
            message(2),
        ], self.bot)

        media = self.bot.send_media_group.await_args.kwargs["media"]
        caption = media[0].caption

        self.assertNotIn(">Join</a>", caption)
        self.assertIn("<b>News</b>", caption)
        self.assertIn("https://example.com", caption)

    async def test_private_source_channel(self):
        await forwardbot.publish_album([
            message(1, username=None, caption="Private post"),
            message(2, username=None),
        ], self.bot)

        media = self.bot.send_media_group.await_args.kwargs["media"]

        self.assertEqual(media[0].caption, "Private post")
        self.assertIsNone(media[1].caption)

    async def test_incomplete_album_not_split(self):
        msg = message(1)

        await forwardbot.publish_album([msg], self.bot)

        self.bot.send_media_group.assert_not_awaited()
        self.bot.send_photo.assert_not_awaited()
        msg.reply_text.assert_awaited_once()

    async def test_oversized_album_rejected(self):
        messages = [message(i) for i in range(1, 12)]

        await forwardbot.publish_album(messages, self.bot)

        self.bot.send_media_group.assert_not_awaited()

    async def test_publication_failure_no_retry(self):
        self.bot.send_media_group.side_effect = TimeoutError(
            "Simulated network timeout"
        )

        messages = [message(1), message(2)]

        await forwardbot.publish_album(messages, self.bot)

        self.bot.send_media_group.assert_awaited_once()
        self.bot.send_photo.assert_not_awaited()

        response = messages[0].reply_text.await_args.args[0]

        self.assertIn("failed", response.lower())

    async def test_album_handler_routing(self):
        msg = message(1)
        buffer = unittest.mock.Mock()

        update = SimpleNamespace(
            effective_message=msg,
            effective_user=msg.from_user,
        )

        context = SimpleNamespace(
            bot=self.bot,
            application=SimpleNamespace(
                bot_data={"album_buffer": buffer}
            ),
        )

        await forwardbot.handle_forward(update, context)

        buffer.add.assert_called_once_with(msg, self.bot)
        self.bot.send_photo.assert_not_awaited()
        self.bot.send_media_group.assert_not_awaited()

    async def test_unauthorized_sender(self):
        msg = message(1, user_id=999)
        buffer = unittest.mock.Mock()

        update = SimpleNamespace(
            effective_message=msg,
            effective_user=msg.from_user,
        )

        context = SimpleNamespace(
            bot=self.bot,
            application=SimpleNamespace(
                bot_data={"album_buffer": buffer}
            ),
        )

        await forwardbot.handle_forward(update, context)

        buffer.add.assert_not_called()
        self.bot.send_media_group.assert_not_awaited()
        msg.reply_text.assert_not_awaited()

    async def test_single_message_regression(self):
        for kind in (
            "photo", "video", "animation", "document",
            "audio", "voice", "text",
        ):
            with self.subTest(kind=kind):
                self.bot.reset_mock()

                msg = message(
                    1,
                    kind=kind,
                    caption="Original content",
                    group=None,
                )

                update = SimpleNamespace(
                    effective_message=msg,
                    effective_user=msg.from_user,
                )

                context = SimpleNamespace(bot=self.bot)

                await forwardbot.handle_forward(update, context)

                method = (
                    "send_message" if kind == "text"
                    else f"send_{kind}"
                )

                getattr(self.bot, method).assert_awaited_once()
                self.bot.send_media_group.assert_not_awaited()
                msg.reply_text.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
