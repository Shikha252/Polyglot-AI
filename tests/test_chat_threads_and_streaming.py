import io
import json
from unittest.mock import patch

from extensions import db
from models import ChatMessage, Conversation, ConversationDocument, User
from services.chat_service import build_chat_prompt, maybe_update_conversation_summary
from services.realtime import fetch_live_context
from tests.base import BasePolyglotTestCase


class TestChatThreadsAndStreaming(BasePolyglotTestCase):
    def test_multi_chat_crud_and_isolation(self):
        # Register & login User A
        c_a = self.app.test_client()
        self.register_user("user_a", "Password123", client=c_a)
        self.login_user("user_a", "Password123", client=c_a)
        csrf_a = self.get_csrf(c_a, "/")

        # Create two conversations
        r1 = c_a.post(
            "/conversations",
            json={"title": "Python Help"},
            headers={"X-CSRF-Token": csrf_a},
        )
        self.assertEqual(r1.status_code, 201)
        conv1 = r1.get_json()

        r2 = c_a.post(
            "/conversations",
            json={"title": "Travel Plan"},
            headers={"X-CSRF-Token": csrf_a},
        )
        self.assertEqual(r2.status_code, 201)
        conv2 = r2.get_json()

        listed = c_a.get("/conversations").get_json()
        self.assertEqual(len(listed), 2)

        # Rename conv1
        ren = c_a.patch(
            f"/conversations/{conv1['id']}",
            json={"title": "Python Async Notes"},
            headers={"X-CSRF-Token": csrf_a},
        )
        self.assertEqual(ren.status_code, 200)
        self.assertEqual(ren.get_json()["title"], "Python Async Notes")

        # Register & login User B and verify isolation
        c_b = self.app.test_client()
        self.register_user("user_b", "Password123", client=c_b)
        self.login_user("user_b", "Password123", client=c_b)
        csrf_b = self.get_csrf(c_b, "/")

        self.assertEqual(
            c_b.get(f"/history?conversation_id={conv1['id']}").status_code, 404
        )
        self.assertEqual(
            c_b.patch(
                f"/conversations/{conv1['id']}",
                json={"title": "Hacked"},
                headers={"X-CSRF-Token": csrf_b},
            ).status_code,
            404,
        )
        self.assertEqual(
            c_b.delete(
                f"/conversations/{conv1['id']}",
                headers={"X-CSRF-Token": csrf_b},
            ).status_code,
            404,
        )

        # User A deletes conv2
        del_r = c_a.delete(
            f"/conversations/{conv2['id']}",
            headers={"X-CSRF-Token": csrf_a},
        )
        self.assertEqual(del_r.status_code, 200)
        self.assertEqual(len(c_a.get("/conversations").get_json()), 1)

    @patch("routes.chat.generate_with_gemini", return_value="Mocked **Markdown** reply")
    def test_chat_json_and_delete_individual_message(self, mock_gen):
        self.register_user("alice", "Password123")
        self.login_user("alice", "Password123")
        csrf = self.get_csrf(path="/")

        resp = self.client.post(
            "/chat",
            json={"message": "Explain decorators in Python", "lang": "en"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["reply"], "Mocked **Markdown** reply")
        self.assertIsNotNone(data["conversation_id"])
        self.assertIn("Explain decorators", data["conversation_title"])
        mock_gen.assert_called_once()

        # Delete individual bot message
        del_msg = self.client.delete(
            f"/messages/{data['bot_message_id']}",
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(del_msg.status_code, 200)
        hist = self.client.get(
            f"/history?conversation_id={data['conversation_id']}"
        ).get_json()
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["sender"], "user")

    @patch("routes.chat.stream_with_gemini")
    def test_chat_streaming_sse(self, mock_stream):
        mock_stream.return_value = iter(["Hello ", "world ", "from stream!"])
        self.register_user("alice", "Password123")
        self.login_user("alice", "Password123")
        csrf = self.get_csrf(path="/")

        resp = self.client.post(
            "/chat",
            json={"message": "Say hello", "lang": "en", "stream": True},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/event-stream", resp.content_type)
        body = resp.data.decode("utf-8")
        self.assertIn("event: meta", body)
        self.assertIn("event: chunk", body)
        self.assertIn("Hello ", body)
        self.assertIn("event: done", body)

        with self.app.app_context():
            msgs = ChatMessage.query.order_by(ChatMessage.id.asc()).all()
            self.assertEqual(len(msgs), 2)
            self.assertEqual(msgs[1].text, "Hello world from stream!")

    @patch("services.realtime.fetch_web_snippets", return_value=[])
    def test_realtime_word_boundary_and_clock(self, mock_web):
        # "know" contains "now" as substring, should NOT trigger realtime search
        self.assertEqual(fetch_live_context("Do you know Python?"), "")
        mock_web.assert_not_called()

        # Clock-only query returns server clock without hitting DuckDuckGo
        clock_ctx = fetch_live_context("What is the current time and date?")
        self.assertIn("Server Clock:", clock_ctx)
        mock_web.assert_not_called()

    def test_prefs_and_clear_single_conversation(self):
        self.register_user("alice", "Password123")
        self.login_user("alice", "Password123")
        csrf = self.get_csrf(path="/")

        # Update valid prefs + ignore invalid values
        resp = self.client.post(
            "/prefs",
            json={"theme": "dark", "preferred_lang": "hi"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(resp.status_code, 200)
        self.client.post(
            "/prefs",
            json={"theme": "neon", "preferred_lang": "klingon"},
            headers={"X-CSRF-Token": csrf},
        )
        with self.app.app_context():
            u = User.query.filter_by(username="alice").first()
            self.assertEqual(u.theme, "dark")
            self.assertEqual(u.preferred_lang, "hi")

        # Create 2 conversations, populate both, clear only c1
        c1 = self.client.post(
            "/conversations", json={"title": "C1"}, headers={"X-CSRF-Token": csrf}
        ).get_json()["id"]
        c2 = self.client.post(
            "/conversations", json={"title": "C2"}, headers={"X-CSRF-Token": csrf}
        ).get_json()["id"]

        with self.app.app_context():
            u = User.query.filter_by(username="alice").first()
            db.session.add_all(
                [
                    ChatMessage(user_id=u.id, conversation_id=c1, sender="user", text="m1"),
                    ChatMessage(user_id=u.id, conversation_id=c2, sender="user", text="m2"),
                    ConversationDocument(
                        user_id=u.id, conversation_id=c1, filename="a.txt", content="abc"
                    ),
                ]
            )
            db.session.commit()

        clr = self.client.post(
            "/history/clear",
            json={"conversation_id": c1},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(clr.status_code, 200)
        self.assertEqual(self.client.get(f"/history?conversation_id={c1}").get_json(), [])
        self.assertEqual(len(self.client.get(f"/history?conversation_id={c2}").get_json()), 1)

    @patch("services.chat_service.generate_with_gemini", return_value="User likes Python and lives in Pune.")
    def test_rolling_conversation_summary_at_24_and_odd_counts(self, mock_summary_llm):
        self.register_user("alice", "Password123")
        with self.app.app_context():
            u = User.query.filter_by(username="alice").first()
            conv = Conversation(user_id=u.id, title="Long Chat")
            db.session.add(conv)
            db.session.flush()
            for i in range(24):
                db.session.add(
                    ChatMessage(
                        user_id=u.id,
                        conversation_id=conv.id,
                        sender="user" if i % 2 == 0 else "bot",
                        text=f"Message number {i}",
                    )
                )
            db.session.commit()

            maybe_update_conversation_summary(conv)
            self.assertEqual(conv.summary, "User likes Python and lives in Pune.")
            mock_summary_llm.assert_called_once()

            prompt = build_chat_prompt(u.id, conv, "What do I like?", "en")
            self.assertIn("Earlier conversation summary:\nUser likes Python and lives in Pune.", prompt)

            # Simulate deleting 1 message then adding 5 more -> 28 total (modulo 8 == 0), triggers refresh
            first_msg = ChatMessage.query.filter_by(conversation_id=conv.id).first()
            db.session.delete(first_msg)
            for i in range(5):
                db.session.add(
                    ChatMessage(
                        user_id=u.id,
                        conversation_id=conv.id,
                        sender="user",
                        text=f"Extra {i}",
                    )
                )
            db.session.commit()
            maybe_update_conversation_summary(conv)
            self.assertEqual(mock_summary_llm.call_count, 2)

    @patch("routes.chat.transcribe_audio_with_gemini", return_value="Hello from voice")
    def test_transcribe_endpoint_and_validation(self, mock_transcribe):
        # Unauthenticated returns 401
        self.assertEqual(self.client.post("/transcribe").status_code, 401)

        self.register_user("alice", "Password123")
        self.login_user("alice", "Password123")
        csrf = self.get_csrf(path="/")

        # Empty recording rejected
        bad = self.client.post(
            "/transcribe",
            data={"audio": (io.BytesIO(b""), "voice.webm")},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad.status_code, 400)

        # Valid audio transcribed
        ok = self.client.post(
            "/transcribe",
            data={"audio": (io.BytesIO(b"fake-webm-bytes"), "voice.webm"), "lang": "hi"},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.get_json()["text"], "Hello from voice")
        mock_transcribe.assert_called_once()
