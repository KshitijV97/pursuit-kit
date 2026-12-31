"""Allowlisted structured logs and canary privacy checks."""
import io
import json
import logging
import os
import unittest
from unittest.mock import patch

from hosted.logs import (AllowlistFilter, RedactExceptions, EVENT_LOGGER, configure_logging, emit_event,
                         latency_bucket, operation_for_path)


class EventLogging(unittest.TestCase):
    def test_event_fields_are_allowlisted_and_sanitized(self):
        with self.assertLogs(EVENT_LOGGER, level="INFO") as logs:
            emit_event("ready", status=503, duration_ms=35.2, revision="rev-12",
                       correlation_id="0123456789abcdef")
        record = json.loads(logs.output[0].split(":", 2)[2])
        self.assertEqual(set(record), {"operation", "status_class", "latency_bucket",
                                       "revision", "correlation_id"})
        self.assertEqual(record["operation"], "ready")
        self.assertEqual(record["status_class"], "5xx")
        self.assertEqual(record["latency_bucket"], "<50ms")
        self.assertEqual(record["revision"], "rev-12")
        self.assertEqual(record["correlation_id"], "0123456789abcdef")

        with self.assertLogs(EVENT_LOGGER, level="INFO") as logs:
            emit_event("canary-secret/../../token?x=1", status="not-a-number",
                       duration_ms=9000, revision="bad revision canary",
                       correlation_id="canary-not-hex")
        text = logs.output[0]
        self.assertNotIn("canary", text)
        record = json.loads(text.split(":", 2)[2])
        self.assertEqual(record["operation"], "unknown")
        self.assertEqual(record["status_class"], "unknown")
        self.assertEqual(record["latency_bucket"], ">=5000ms")
        self.assertEqual(record["revision"], "unknown")
        self.assertRegex(record["correlation_id"], r"^[0-9a-f]{16}$")

    def test_revision_uses_cloud_run_env_and_buckets_are_bounded(self):
        with patch.dict(os.environ, {"K_REVISION": "pursuit-email-00042-abc"}), \
                self.assertLogs(EVENT_LOGGER, level="INFO") as logs:
            emit_event("mcp", status=200, duration_ms=120)
        record = json.loads(logs.output[0].split(":", 2)[2])
        self.assertEqual(record["revision"], "pursuit-email-00042-abc")
        self.assertEqual(record["status_class"], "2xx")
        self.assertEqual(record["latency_bucket"], "<250ms")
        for value, expected in ((0, "<50ms"), (99, "<100ms"), (250, "<500ms"),
                                (999, "<1000ms"), (5000, ">=5000ms"), (None, "unknown"),
                                (float("nan"), "unknown")):
            self.assertEqual(latency_bucket(value), expected, value)

    def test_operation_mapping_never_uses_path_parameters(self):
        self.assertEqual(operation_for_path("/"), "home")
        self.assertEqual(operation_for_path("/ready"), "readiness")
        self.assertEqual(operation_for_path("/runs/secret-run-id"), "resume_review")
        self.assertEqual(operation_for_path("/download/canary-ticket"), "download")
        self.assertEqual(operation_for_path("/plugins/codex.zip"), "plugin")
        self.assertEqual(operation_for_path("/.well-known/oauth-protected-resource/mcp"), "discovery")
        self.assertEqual(operation_for_path("/canary-secret"), "other")

    def test_filter_drops_library_logs_containing_canaries(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.addFilter(AllowlistFilter())
        logger = logging.getLogger("httpx.test-canary")
        logger.propagate = False
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)
        try:
            logger.warning("GET https://example.test/callback?code=canary-code")
            logger.warning("Authorization: Bearer canary-token")
            self.assertEqual(stream.getvalue(), "")
            safe = logging.getLogger(EVENT_LOGGER)
            record = safe.makeRecord(EVENT_LOGGER, logging.INFO, __file__, 1, "safe", (), None,
                                     extra={"pursuit_safe": True})
            self.assertTrue(handler.filter(record))
        finally:
            logger.removeHandler(handler)

    def test_server_error_log_drops_exception_text_and_traceback(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        logger = logging.getLogger("uvicorn")
        logger.addHandler(handler)
        try:
            configure_logging()
            configure_logging()
            self.assertEqual([type(item) for item in handler.filters], [RedactExceptions])
            logger.error("Started normally")
            try:
                raise RuntimeError("canary-exception?code=canary-code")
            except RuntimeError:
                logging.getLogger("uvicorn.error").error("Exception in ASGI application\n", exc_info=True)
        finally:
            logger.removeHandler(handler)
        output = stream.getvalue()
        self.assertIn("Started normally", output)
        self.assertRegex(output, r"Unhandled exception type=RuntimeError at=test_logs\.py:\d+")
        self.assertNotIn("canary", output)
        self.assertNotIn("Traceback", output)

    def test_configure_logging_calms_noisy_loggers(self):
        configure_logging()
        for name in ("httpx", "httpcore", "mcp", "uvicorn.access", "starlette"):
            self.assertGreaterEqual(logging.getLogger(name).getEffectiveLevel(), logging.WARNING, name)


if __name__ == "__main__":
    unittest.main()
