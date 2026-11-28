import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from test_forwardbot import forwardbot, message


class DestinationManagementTests(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.state_file = Path(directory.name) / "state.json"

        settings = {
            "STATE_FILE": self.state_file,
            "ACTIVE_TARGET": -100111,
            "ACTIVE_USERNAME": "existingchannel",
            "ACTIVE_TITLE": "Existing Channel",
            "ADMIN_USERS": {200},
            "FORWARDERS": {200, 300},
        }

        patcher = patch.multiple(forwardbot, **settings)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.bot = AsyncMock()

        self.bot.get_chat.return_value = SimpleNamespace(
            id=-100222,
            username="newchannel",
            title="New Channel",
        )

        self.bot.get_me.return_value = SimpleNamespace(
            id=9999,
        )

        self.bot.get_chat_member.return_value = SimpleNamespace(
            status="administrator",
            can_post_messages=True,
        )

        self.buffer = SimpleNamespace(
            pending={},
            publishing={},
        )

        self.context = SimpleNamespace(
            bot=self.bot,
            args=["@newchannel"],
            application=SimpleNamespace(
                bot_data={"album_buffer": self.buffer}
            ),
        )

    def make_update(self, user_id=200):
        msg = message(1, user_id=user_id)

        return SimpleNamespace(
            effective_message=msg,
            effective_user=msg.from_user,
        )

    async def test_join_updates_destination(self):
        update = self.make_update()

        await forwardbot.cmd_join(update, self.context)

        self.assertEqual(forwardbot.ACTIVE_TARGET, -100222)
        self.assertEqual(forwardbot.ACTIVE_USERNAME, "newchannel")
        self.assertEqual(forwardbot.ACTIVE_TITLE, "New Channel")

        saved = json.loads(self.state_file.read_text())

        self.assertEqual(saved["target"], -100222)
        self.assertEqual(saved["username"], "newchannel")

    async def test_leave_persists_unbound_destination(self):
        await forwardbot.cmd_leave(
            self.make_update(),
            self.context,
        )

        self.assertIsNone(forwardbot.ACTIVE_TARGET)
        self.assertIsNone(forwardbot.ACTIVE_USERNAME)

        saved = forwardbot.load_state()

        self.assertIsNone(saved["target"])

    async def test_unauthorized_join(self):
        await forwardbot.cmd_join(
            self.make_update(300),
            self.context,
        )

        self.bot.get_chat.assert_not_awaited()
        self.assertEqual(forwardbot.ACTIVE_TARGET, -100111)
        self.assertFalse(self.state_file.exists())

    async def test_unauthorized_leave(self):
        await forwardbot.cmd_leave(
            self.make_update(300),
            self.context,
        )

        self.assertEqual(forwardbot.ACTIVE_TARGET, -100111)
        self.assertFalse(self.state_file.exists())

    async def test_join_without_post_permission(self):
        self.bot.get_chat_member.return_value.can_post_messages = False

        await forwardbot.cmd_join(
            self.make_update(),
            self.context,
        )

        self.assertEqual(forwardbot.ACTIVE_TARGET, -100111)
        self.assertFalse(self.state_file.exists())

    async def test_join_blocked_during_collection(self):
        self.buffer.pending["album"] = object()

        await forwardbot.cmd_join(
            self.make_update(),
            self.context,
        )

        self.assertEqual(forwardbot.ACTIVE_TARGET, -100111)
        self.assertFalse(self.state_file.exists())

    async def test_leave_blocked_during_publication(self):
        self.buffer.publishing["album"] = object()

        await forwardbot.cmd_leave(
            self.make_update(),
            self.context,
        )

        self.assertEqual(forwardbot.ACTIVE_TARGET, -100111)
        self.assertFalse(self.state_file.exists())

    async def test_join_state_failure_preserves_binding(self):
        with patch.object(
            forwardbot,
            "save_state",
            side_effect=OSError("Simulated disk failure"),
        ):
            await forwardbot.cmd_join(
                self.make_update(),
                self.context,
            )

        self.assertEqual(forwardbot.ACTIVE_TARGET, -100111)
        self.assertEqual(
            forwardbot.ACTIVE_USERNAME,
            "existingchannel",
        )

    async def test_leave_state_failure_preserves_binding(self):
        with patch.object(
            forwardbot,
            "save_state",
            side_effect=OSError("Simulated disk failure"),
        ):
            await forwardbot.cmd_leave(
                self.make_update(),
                self.context,
            )

        self.assertEqual(forwardbot.ACTIVE_TARGET, -100111)

    async def test_status_reports_destination(self):
        update = self.make_update()

        await forwardbot.cmd_status(update, self.context)

        response = update.effective_message.reply_text.await_args.args[0]

        self.assertIn("-100111", response)

    def test_forwarder_permissions(self):
        self.assertTrue(
            forwardbot.can_forward(SimpleNamespace(id=200))
        )
        self.assertTrue(
            forwardbot.can_forward(SimpleNamespace(id=300))
        )
        self.assertFalse(
            forwardbot.can_forward(SimpleNamespace(id=999))
        )

    def test_state_roundtrip(self):
        forwardbot.save_state(
            -100333,
            "savedchannel",
            "Saved Channel",
        )

        self.assertEqual(
            forwardbot.load_state(),
            {
                "target": -100333,
                "username": "savedchannel",
                "title": "Saved Channel",
            },
        )

    def test_failed_atomic_replace_preserves_original(self):
        forwardbot.save_state(-100111)

        original = self.state_file.read_bytes()

        with patch.object(
            forwardbot.os,
            "replace",
            side_effect=OSError("Simulated replacement failure"),
        ):
            with self.assertRaises(OSError):
                forwardbot.save_state(-100222)

        self.assertEqual(
            self.state_file.read_bytes(),
            original,
        )

        self.assertEqual(
            list(self.state_file.parent.iterdir()),
            [self.state_file],
        )


if __name__ == "__main__":
    unittest.main()
