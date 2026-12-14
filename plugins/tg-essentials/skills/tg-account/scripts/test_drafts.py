"""Offline draft checks with real Telegram request serialization."""
import asyncio
import contextlib
import datetime as dt
import io
import pathlib
import runpy
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from telethon import TelegramClient, errors, functions, types
from telethon.extensions import BinaryReader

import tg_write
import tgsess


DATE = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)
CHAT = types.User(id=42, first_name="Example")
TEXT = "**Hello**\n\n[💭](tg://emoji?id=12345678) __Sent by an agent__"


class Client:
    def __init__(self, draft=None, failure=None, after=None):
        self.draft, self.failure, self.after = draft, failure, after
        self.requests = []
        self.get_me = AsyncMock(return_value=types.User(id=7))
        self.get_input_entity = AsyncMock(return_value=types.InputPeerUser(42, 0))
        self.disconnect = AsyncMock()
        self._request_retries = 5
        self.flood_sleep_threshold = 60
        self.saves = 0
        self.dialog_peer = types.PeerUser(42)

    async def __call__(self, request):
        self.requests.append(request)
        with BinaryReader(bytes(request)) as reader:
            wire = reader.tgread_object()
        if isinstance(wire, functions.messages.GetPeerDialogsRequest):
            draft = self.after if self.saves and self.after is not None else self.draft
            if isinstance(draft, Exception):
                raise draft
            dialog = types.Dialog(self.dialog_peer, 0, 0, 0, 0, 0, 0, 0,
                                  types.PeerNotifySettings(), draft=draft)
            return SimpleNamespace(dialogs=[dialog])
        if not isinstance(wire, functions.messages.SaveDraftRequest):
            raise AssertionError(f"draft must not send, schedule or mark read: {type(wire).__name__}")
        self.saves += 1
        self.draft = types.DraftMessage(wire.message, DATE, no_webpage=wire.no_webpage,
                                       entities=wire.entities)
        if self.failure:
            raise self.failure
        return True


class Drafts(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = pathlib.Path(self.temp.name) / "draft.md"
        self.file.write_text(TEXT, encoding="utf-8")
        self.args = SimpleNamespace(chat="42", account=7, file=str(self.file), replace=False)
        self.output, self.stderr = io.StringIO(), io.StringIO()

    async def write(self, client, entity=CHAT):
        with patch.object(tg_write, "a", self.args, create=True), \
             patch.object(tg_write, "open_chat", AsyncMock(return_value=(client, entity, 7))), \
             contextlib.redirect_stdout(self.output), contextlib.redirect_stderr(self.stderr):
            await tg_write.in_chat(tg_write.draft)

    async def test_roundtrip_and_rerun_preserve_formatting_without_sending_or_marking_read(self):
        client = Client(types.DraftMessageEmpty())
        await self.write(client)
        await self.write(client)
        self.assertEqual(client.saves, 1)
        self.assertEqual(len(client.requests), 4)  # read, save, verify, then read-only reuse
        request = next(r for r in client.requests if isinstance(r, functions.messages.SaveDraftRequest))
        self.assertEqual(request.peer.user_id, 42)
        self.assertEqual(request.message, "Hello\n\n💭 Sent by an agent")
        self.assertTrue(request.no_webpage)
        self.assertIsNone(request.reply_to)
        self.assertIsNone(request.media)
        bold, emoji, italic = request.entities
        self.assertIsInstance(bold, types.MessageEntityBold)
        self.assertIsInstance(emoji, types.MessageEntityCustomEmoji)
        self.assertEqual((emoji.offset, emoji.length, emoji.document_id), (7, 2, 12345678))
        self.assertIsInstance(italic, types.MessageEntityItalic)
        self.assertIn("draft=saved verified", self.output.getvalue())
        self.assertIn("draft=unchanged verified", self.output.getvalue())
        self.assertIn("account=7 chat='Example' (42)", self.output.getvalue())
        self.assertNotIn("message=", self.output.getvalue())

    async def test_existing_text_reply_or_media_requires_explicit_replacement(self):
        message, entities = tg_write.parse_message(TEXT)
        for existing in (
            types.DraftMessage("Owner's unfinished text", DATE),
            types.DraftMessage("", DATE, reply_to=types.InputReplyToMessage(9)),
            types.DraftMessage("", DATE, media=types.InputMediaEmpty()),
            types.DraftMessage(message, DATE, no_webpage=True),
            types.DraftMessage(message, DATE, no_webpage=True, entities=entities, effect=123),
        ):
            with self.subTest(draft=existing.to_dict()):
                client = Client(existing)
                with self.assertRaisesRegex(SystemExit, "existing draft"):
                    await self.write(client)
                self.assertEqual(client.saves, 0)
                self.assertIs(client.draft, existing)
                client.disconnect.assert_awaited_once()

    async def test_explicit_replacement_is_verified(self):
        client = Client(types.DraftMessage("Approved replacement", DATE))
        self.args.replace = True
        await self.write(client)
        self.assertEqual(client.saves, 1)
        self.assertIn("draft=saved verified", self.output.getvalue())

    async def test_saved_messages_groups_and_channels_keep_the_correct_peer(self):
        cases = (
            ("me", types.User(id=7, is_self=True), types.InputPeerSelf(), types.PeerUser(7)),
            ("-42", types.Chat(42, "Group", types.ChatPhotoEmpty(), 1, DATE, 1),
             types.InputPeerChat(42), types.PeerChat(42)),
            ("-1000000000042", types.Channel(42, "Channel", types.ChatPhotoEmpty(), DATE),
             types.InputPeerChannel(42, 0), types.PeerChannel(42)),
        )
        for chat, entity, target, dialog_peer in cases:
            with self.subTest(chat=chat):
                client = Client()
                self.args.chat = chat
                client.get_input_entity.return_value = target
                client.dialog_peer = dialog_peer
                await self.write(client, entity)
                saved = next(r for r in client.requests if isinstance(r, functions.messages.SaveDraftRequest))
                self.assertEqual(bytes(saved.peer), bytes(target))
                self.assertEqual(client.saves, 1)

    async def test_wrong_account_bot_target_or_forum_cannot_write(self):
        cases = []
        for me in (None, types.User(id=8), types.User(id=7, bot=True)):
            client = Client()
            client.get_me.return_value = me
            cases.append((client, CHAT))
        client = Client()
        client.get_input_entity.return_value = types.InputPeerUser(43, 0)
        cases.append((client, CHAT))
        cases.append((Client(), types.User(id=43)))
        cases.append((Client(), types.Channel(42, "Forum", types.ChatPhotoEmpty(), DATE, forum=True)))
        for client, entity in cases:
            with self.subTest(entity=entity.id, me=client.get_me.return_value):
                with self.assertRaises(SystemExit):
                    await self.write(client, entity)
                self.assertEqual(client.requests, [])
                client.disconnect.assert_awaited_once()

    async def test_empty_file_cannot_clear_a_draft(self):
        self.file.write_text(" \n ", encoding="utf-8")
        client = Client(types.DraftMessage("Keep this", DATE))
        self.args.replace = True
        with self.assertRaisesRegex(SystemExit, "nonblank"):
            await self.write(client)
        self.assertEqual(client.requests, [])

    async def test_accepted_save_with_lost_response_is_read_back_without_retry(self):
        client = Client(failure=TimeoutError())
        await self.write(client)
        self.assertEqual(client.saves, 1)
        self.assertIn("draft=saved verified", self.output.getvalue())

    async def test_unconfirmed_save_does_not_retry_or_restore_over_another_edit(self):
        for after in (types.DraftMessage("Concurrent edit", DATE),
                      types.DraftMessageEmpty(), errors.ServerError(None, "INTERNAL", 500)):
            with self.subTest(after=type(after).__name__):
                client = Client(after=after)
                with self.assertRaises(SystemExit) as result:
                    await self.write(client)
                self.assertEqual(result.exception.code, 2)
                self.assertEqual(client.saves, 1)
                self.assertIn("UNKNOWN", self.stderr.getvalue())

    async def test_telethon_does_not_retry_rpc_failure_over_a_concurrent_edit(self):
        fixture = Client(failure=errors.ServerError(None, "INTERNAL", 500),
                         after=types.DraftMessage("Concurrent edit", DATE))
        client = TelegramClient(None, 1, "offline", raise_last_call_error=True)
        client.get_me, client.get_input_entity = fixture.get_me, fixture.get_input_entity
        client.disconnect = fixture.disconnect
        client._sender = SimpleNamespace(send=lambda request, ordered=False: asyncio.create_task(fixture(request)))
        with patch("telethon.client.users.asyncio.sleep", AsyncMock()), \
             self.assertLogs("telethon.client.users", level="WARNING"):
            with self.assertRaises(SystemExit) as result:
                await self.write(client)
        self.assertEqual(result.exception.code, 2)
        self.assertEqual(fixture.saves, 1)
        self.assertEqual(len(fixture.requests), 3)

    async def test_draft_client_does_not_replay_pending_writes_after_disconnect(self):
        (pathlib.Path(self.temp.name) / "7.session").touch()
        with patch.object(tgsess, "ROOT", pathlib.Path(self.temp.name)), \
             patch.object(tgsess, "credentials", return_value=(1, "offline")):
            client = tgsess.client_for(7, auto_reconnect=False)
        self.addCleanup(client.session.close)
        sender = client._sender
        sender._user_connected = True
        sender._connection = SimpleNamespace(disconnect=AsyncMock())
        sender._connect = AsyncMock()
        sender._disconnect = AsyncMock()
        sender._send_queue = Mock()
        sender._pending_state[123] = object()
        with self.assertLogs("telethon.network.mtprotosender", level="ERROR"):
            await sender._reconnect(ConnectionError("lost response"))
        sender._connect.assert_not_awaited()
        sender._send_queue.extend.assert_not_called()
        sender._disconnect.assert_awaited_once()

    async def test_wrong_dialog_is_not_assumed_empty(self):
        client = Client()
        client.dialog_peer = types.PeerUser(43)
        with self.assertRaises(SystemExit):
            await self.write(client)
        self.assertEqual(client.saves, 0)


class DraftCLI(unittest.TestCase):
    def test_explicit_account_is_required_and_send_options_are_rejected(self):
        for flags in ([], ["--account", "0"], ["--account", "7", "--pin"],
                      ["--account", "7", "--schedule-at", "2099-01-01T10:00:00+00:00"],
                      ["--account", "7", "--topic", "37"]):
            with self.subTest(flags=flags), \
                 patch.object(sys, "argv", ["tg_write.py", "draft", "42", "file", *flags]), \
                 patch("tgsess.session_lock", Mock(side_effect=AssertionError("no session access"))), \
                 contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as result:
                    runpy.run_path(tg_write.__file__, run_name="__main__")
                self.assertEqual(result.exception.code, 2)

    def test_normal_cli_entry_uses_session_lock_and_draft_only(self):
        with TemporaryDirectory() as temp:
            file = pathlib.Path(temp) / "draft.md"
            file.write_text(TEXT, encoding="utf-8")
            client = Client()
            with patch.object(sys, "argv", ["tg_write.py", "draft", "42", str(file), "--account", "7"]), \
                 patch("tgsess.session_lock", return_value=contextlib.nullcontext()) as lock, \
                 patch("tgsess.open_chat", AsyncMock(return_value=(client, CHAT, 7))) as open_chat, \
                 patch("tgsess.accounts", Mock(side_effect=AssertionError("explicit account required"))), \
                 contextlib.redirect_stdout(io.StringIO()) as output:
                runpy.run_path(tg_write.__file__, run_name="__main__")
            lock.assert_called_once()
            open_chat.assert_awaited_once_with("42", 7, auto_reconnect=False)
            self.assertEqual(client.saves, 1)
            self.assertIn("draft=saved verified", output.getvalue())


if __name__ == "__main__":
    unittest.main()
