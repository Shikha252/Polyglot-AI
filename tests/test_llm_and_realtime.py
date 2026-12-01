import types
from unittest.mock import MagicMock, patch

import services.llm as llm
from services.realtime import (
    fetch_live_context,
    fetch_news_headlines,
    fetch_weather_summary,
    fetch_web_snippets,
)
from tests.base import BasePolyglotTestCase


class TestLLMServiceAndRealtime(BasePolyglotTestCase):
    def test_google_genai_generate_and_model_fallback(self):
        calls = []

        class FakeModels:
            def generate_content(self, model, contents):
                calls.append((model, contents))
                if model == "model-404":
                    raise RuntimeError("404 model not found")
                if model == "model-429":
                    raise RuntimeError("429 RESOURCE_EXHAUSTED")
                return types.SimpleNamespace(text="  Hello from google-genai!  ")

        fake_client = types.SimpleNamespace(models=FakeModels())
        fake_genai = types.SimpleNamespace(Client=MagicMock(return_value=fake_client))
        fake_types = types.SimpleNamespace(HttpOptions=MagicMock(return_value="http_opts"))

        with (
            patch.object(llm, "HAS_GOOGLE_GENAI", True),
            patch.object(llm, "google_genai", fake_genai),
            patch.object(llm, "google_genai_types", fake_types),
        ):
            out = llm.generate_with_gemini(
                "Hi!",
                api_key="dummy-key",
                models=["model-404", "model-429", "model-ok"],
                timeout=15,
            )

        self.assertEqual(out, "Hello from google-genai!")
        self.assertEqual([m for m, _ in calls], ["model-404", "model-429", "model-ok"])
        fake_types.HttpOptions.assert_called_once_with(
            api_version="v1beta", timeout=15000
        )

    def test_google_genai_stream_and_non_retryable_error(self):
        class FakeModels:
            def generate_content_stream(self, model, contents):
                if model == "model-429":
                    raise RuntimeError("429 rate limit exceeded")
                if model == "model-bad":
                    raise ValueError("Invalid argument: bad input")
                return iter(
                    [
                        types.SimpleNamespace(text="Chunk 1 "),
                        types.SimpleNamespace(text=""),
                        types.SimpleNamespace(text="Chunk 2"),
                    ]
                )

        fake_client = types.SimpleNamespace(models=FakeModels())
        fake_genai = types.SimpleNamespace(Client=MagicMock(return_value=fake_client))
        fake_types = types.SimpleNamespace(HttpOptions=MagicMock(return_value="http_opts"))

        with (
            patch.object(llm, "HAS_GOOGLE_GENAI", True),
            patch.object(llm, "google_genai", fake_genai),
            patch.object(llm, "google_genai_types", fake_types),
        ):
            pieces = list(
                llm.stream_with_gemini(
                    "Stream please",
                    api_key="dummy-key",
                    models=["model-429", "model-ok"],
                )
            )
            self.assertEqual(pieces, ["Chunk 1 ", "Chunk 2"])
            fake_types.HttpOptions.assert_called_with(
                api_version="v1beta", timeout=30000
            )

            with self.assertRaises(ValueError):
                list(
                    llm.stream_with_gemini(
                        "Stream please",
                        api_key="dummy-key",
                        models=["model-bad", "model-ok"],
                    )
                )

    def test_real_google_genai_sdk_types_and_client_compatibility(self):
        self.assertTrue(llm.HAS_GOOGLE_GENAI)
        import json
        import httpx2
        from google.genai import errors as genai_errors

        seen_requests = []

        def fake_httpx2_send(_client_self, request, **_kwargs):
            url = str(request.url)
            seen_requests.append((url, request.extensions.get("timeout")))
            if "missing-model" in url:
                return httpx2.Response(
                    404,
                    json={
                        "error": {
                            "code": 404,
                            "message": "Model not found",
                            "status": "NOT_FOUND",
                        }
                    },
                    request=request,
                )
            if "overloaded-model" in url:
                return httpx2.Response(
                    503,
                    json={
                        "error": {
                            "code": 503,
                            "message": "Service overloaded",
                            "status": "UNAVAILABLE",
                        }
                    },
                    request=request,
                )
            if "bad-key-model" in url:
                return httpx2.Response(
                    400,
                    json={
                        "error": {
                            "code": 400,
                            "message": "API key invalid",
                            "status": "INVALID_ARGUMENT",
                        }
                    },
                    request=request,
                )
            if ":streamGenerateContent" in url:
                sse = (
                    "data: "
                    + json.dumps({"candidates": [{"content": {"parts": [{"text": "Part A "}]}}]})
                    + "\n\n"
                    + "data: "
                    + json.dumps({"candidates": [{"content": {"parts": []}}]})
                    + "\n\n"
                    + "data: "
                    + json.dumps({"candidates": [{"content": {"parts": [{"text": "Part B"}]}}]})
                    + "\n\n"
                )
                return httpx2.Response(
                    200,
                    content=sse.encode("utf-8"),
                    headers={"content-type": "text/event-stream"},
                    request=request,
                )
            return httpx2.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "  Real SDK response  "}]}}]},
                request=request,
            )

        with patch("httpx2.Client.send", autospec=True, side_effect=fake_httpx2_send):
            out = llm.generate_with_gemini(
                "Hello SDK",
                api_key="dummy-key",
                models=["missing-model", "overloaded-model", "gemini-flash-latest"],
                timeout=12,
            )
            self.assertEqual(out, "Real SDK response")

            pieces = list(
                llm.stream_with_gemini(
                    "Stream SDK",
                    api_key="dummy-key",
                    models=["missing-model", "gemini-flash-latest"],
                    timeout=12,
                )
            )
            self.assertEqual(pieces, ["Part A ", "Part B"])

            # Non-retryable 400 ClientError must propagate immediately without fallback
            with self.assertRaises(genai_errors.ClientError) as ctx:
                llm.generate_with_gemini(
                    "Bad key",
                    api_key="dummy-key",
                    models=["bad-key-model", "gemini-flash-latest"],
                    timeout=12,
                )
            self.assertEqual(ctx.exception.code, 400)

        self.assertTrue(
            all(
                t == {"connect": 12.0, "read": 12.0, "write": 12.0, "pool": 12.0}
                for _, t in seen_requests
            )
        )
        self.assertTrue(all("/v1beta/models/" in url for url, _ in seen_requests))
        self.assertIn("/v1beta/models/missing-model:generateContent", seen_requests[0][0])
        self.assertIn("/v1beta/models/gemini-flash-latest:generateContent", seen_requests[2][0])

    def test_default_model_fallback_order_and_api_version_resolution(self):
        import os
        import httpx2

        self.assertEqual(
            llm._resolve_models(),
            ["gemini-flash-lite-latest", "gemini-flash-latest", "gemini-3.8-flash"],
        )

        with patch.dict(os.environ, {"GEMINI_MODEL": "gemini-3.8-flash"}):
            self.assertEqual(
                llm._resolve_models(),
                ["gemini-3.8-flash", "gemini-flash-lite-latest", "gemini-flash-latest"],
            )

        with patch.dict(os.environ, {"GEMINI_API_VERSION": ""}):
            self.assertEqual(llm._resolve_api_version(), "v1beta")

        self.assertEqual(llm._resolve_api_version("v1"), "v1")

        seen_urls = []

        def fake_httpx2_send(_client_self, request, **_kwargs):
            url = str(request.url)
            seen_urls.append(url)
            if "gemini-flash-lite-latest" in url or "gemini-flash-latest" in url:
                return httpx2.Response(
                    404,
                    json={"error": {"code": 404, "message": "Not found", "status": "NOT_FOUND"}},
                    request=request,
                )
            return httpx2.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "Fallback ok"}]}}]},
                request=request,
            )

        with (
            patch.dict(os.environ, {"GEMINI_MODEL": ""}),
            patch("httpx2.Client.send", autospec=True, side_effect=fake_httpx2_send),
        ):
            out = llm.generate_with_gemini("Hi", api_key="dummy-key", timeout=20)

        self.assertEqual(out, "Fallback ok")
        self.assertEqual(len(seen_urls), 3)
        self.assertIn("/v1beta/models/gemini-flash-lite-latest:generateContent", seen_urls[0])
        self.assertIn("/v1beta/models/gemini-flash-latest:generateContent", seen_urls[1])
        self.assertIn("/v1beta/models/gemini-3.8-flash:generateContent", seen_urls[2])

    @patch("services.realtime.requests.get")
    def test_weather_strips_temporal_suffix_and_fetches(self, mock_get):
        mock_get.return_value = types.SimpleNamespace(
            status_code=200, text="New Delhi: Clear, +24C"
        )
        res = fetch_weather_summary("Weather in New Delhi today")
        self.assertEqual(res, "Live Weather: New Delhi: Clear, +24C")
        called_url = mock_get.call_args[0][0]
        self.assertIn("New+Delhi", called_url)
        self.assertNotIn("today", called_url.lower())

    @patch("services.realtime.requests.get")
    def test_news_rss_parsing(self, mock_get):
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item><title>AI Milestone Announced</title><pubDate>Sun, 29 Nov 2026 08:00:00 GMT</pubDate></item>
          <item><title>Python 3.14 Released</title></item>
        </channel></rss>"""
        mock_get.return_value = types.SimpleNamespace(status_code=200, text=rss_xml)
        headlines = fetch_news_headlines("latest AI news")
        self.assertEqual(len(headlines), 2)
        self.assertIn("AI Milestone Announced", headlines[0])

    @patch("services.realtime.requests.post")
    def test_web_snippets_parsing(self, mock_post):
        html = """
        <div class="result">
          <a class="result__a" href="https://example.com">Example Price</a>
          <a class="result__snippet">Current price is $100.</a>
        </div>"""
        mock_post.return_value = types.SimpleNamespace(status_code=200, text=html)
        snippets = fetch_web_snippets("current price of example")
        self.assertEqual(snippets, ["- Example Price: Current price is $100."])

        with patch("services.realtime.fetch_web_snippets", return_value=snippets):
            ctx = fetch_live_context("What is the current price of example?")
            self.assertIn("Live Web Search Results:", ctx)
            self.assertIn("$100", ctx)

    def test_transcribe_audio_with_gemini_sends_audio_part(self):
        import httpx2

        seen_bodies = []

        def fake_send(self_client, request, **kwargs):
            seen_bodies.append(request.content.decode("utf-8", errors="ignore"))
            return httpx2.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "Namaste duniya"}]}}]},
                request=request,
            )

        with patch("httpx2.Client.send", autospec=True, side_effect=fake_send):
            out = llm.transcribe_audio_with_gemini(
                b"RIFF0000WAVE",
                mime_type="audio/webm;codecs=opus",
                lang_hint="Hindi",
                api_key="dummy-key",
            )

        self.assertEqual(out, "Namaste duniya")
        self.assertEqual(len(seen_bodies), 1)
        self.assertIn("audio/webm", seen_bodies[0])
        self.assertIn("Hindi", seen_bodies[0])
        self.assertIn("NEVER answer questions", seen_bodies[0])
