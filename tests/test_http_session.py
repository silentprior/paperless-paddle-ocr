"""TimeoutSession applies a default timeout to every paperless API call."""

from unittest.mock import patch

import requests

import ocr_worker


def test_session_injects_default_timeout():
    session = ocr_worker.TimeoutSession((10.0, 300.0))
    with patch.object(requests.Session, "request", return_value="ok") as base_request:
        session.get("http://paperless.test/api/")
    assert base_request.call_args.kwargs["timeout"] == (10.0, 300.0)


def test_session_respects_explicit_timeout():
    session = ocr_worker.TimeoutSession((10.0, 300.0))
    with patch.object(requests.Session, "request", return_value="ok") as base_request:
        session.get("http://paperless.test/api/", timeout=5)
    assert base_request.call_args.kwargs["timeout"] == 5


def test_module_session_uses_configured_timeout():
    assert isinstance(ocr_worker.SESSION, ocr_worker.TimeoutSession)
    assert ocr_worker.SESSION.default_timeout == (
        ocr_worker.HTTP_CONNECT_TIMEOUT,
        ocr_worker.Config.PAPERLESS_HTTP_TIMEOUT,
    )
