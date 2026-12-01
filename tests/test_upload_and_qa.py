import io
import os
from unittest.mock import patch

from models import ConversationDocument
from services.documents import resolve_document_target_language
from tests.base import BasePolyglotTestCase


class TestUploadAndDocumentQA(BasePolyglotTestCase):
    def test_upload_validation_and_temp_cleanup(self):
        self.register_user("alice", "Password123")
        self.login_user("alice", "Password123")
        csrf = self.get_csrf(path="/")

        # Unsupported extension
        bad_ext = self.client.post(
            "/upload",
            data={"file": (io.BytesIO(b"abc"), "malware.exe")},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_ext.status_code, 400)

        # Empty TXT file
        empty_txt = self.client.post(
            "/upload",
            data={"file": (io.BytesIO(b"   \n  "), "empty.txt")},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(empty_txt.status_code, 400)
        self.assertEqual(os.listdir(self.upload_dir), [])

    def test_auto_language_resolution_for_upload(self):
        resolved = resolve_document_target_language(
            "auto",
            "This is a technical architecture document describing Flask services and SQLite migrations.",
        )
        self.assertNotIn("user's message", resolved)
        self.assertEqual(resolved, "English")

    @patch("services.documents.generate_with_gemini")
    @patch("routes.chat.generate_with_gemini")
    def test_large_txt_chunked_summary_and_followup_qa(self, mock_chat_llm, mock_doc_llm):
        def fake_doc_llm(prompt, **_kwargs):
            if "Combine these section summaries" in prompt:
                return "- Project Alpha launches in Q3.\n- Budget is 42000 USD.\n- Lead: Priya Sharma."
            return "Section summary: Project Alpha Q3 launch, budget 42000 USD, lead Priya Sharma."

        mock_doc_llm.side_effect = fake_doc_llm
        mock_chat_llm.return_value = "The lead engineer is Priya Sharma and the budget is 42000 USD."

        self.register_user("alice", "Password123")
        self.login_user("alice", "Password123")
        csrf = self.get_csrf(path="/")

        large_text = (
            ("Project Alpha overview and schedule details for Q3 launch. " * 100)
            + "\n\n"
            + ("Budget allocation is 42000 USD with zero debt obligations. " * 100)
            + "\n\n"
            + ("The lead engineer assigned to Project Alpha is Priya Sharma. " * 40)
        )
        self.assertGreater(len(large_text), 6000)

        up_resp = self.client.post(
            "/upload",
            data={"file": (io.BytesIO(large_text.encode("utf-8")), "alpha_plan.txt")},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(up_resp.status_code, 200)
        up_data = up_resp.get_json()
        self.assertIn("Priya Sharma", up_data["summary"])
        self.assertGreaterEqual(mock_doc_llm.call_count, 3)

        # Temp uploaded file must be cleaned up
        self.assertEqual(os.listdir(self.upload_dir), [])

        # Document metadata endpoint lists uploaded doc
        docs_resp = self.client.get(
            f"/conversations/{up_data['conversation_id']}/documents"
        )
        self.assertEqual(docs_resp.status_code, 200)
        self.assertEqual(docs_resp.get_json()[0]["filename"], "alpha_plan.txt")

        # Follow-up Q&A in chat injects retrieved chunks into LLM prompt
        qa_resp = self.client.post(
            "/chat",
            json={
                "message": "Who is the lead engineer and what is the budget?",
                "conversation_id": up_data["conversation_id"],
            },
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(qa_resp.status_code, 200)
        prompt_sent = mock_chat_llm.call_args[0][0]
        self.assertIn("Uploaded document context for Q&A", prompt_sent)
        self.assertIn("Priya Sharma", prompt_sent)
        self.assertIn("42000 USD", prompt_sent)

    @patch("services.documents.PyPDF2.PdfReader")
    @patch("services.documents.generate_with_gemini", return_value="- PDF bullet summary")
    def test_pdf_upload_extracts_and_cleans_temp_file(self, _mock_doc_llm, mock_reader):
        class FakePage:
            def extract_text(self):
                return "Quarterly revenue grew 25 percent in 2026."

        mock_reader.return_value.pages = [FakePage()]

        self.register_user("alice", "Password123")
        self.login_user("alice", "Password123")
        csrf = self.get_csrf(path="/")

        resp = self.client.post(
            "/upload",
            data={"file": (io.BytesIO(b"%PDF-1.4 fake bytes"), "report.pdf")},
            headers={"X-CSRF-Token": csrf},
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["summary"], "- PDF bullet summary")
        self.assertEqual(os.listdir(self.upload_dir), [])

        with self.app.app_context():
            doc = ConversationDocument.query.first()
            self.assertIsNotNone(doc)
            self.assertIn("Quarterly revenue", doc.content)
