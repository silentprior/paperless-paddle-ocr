import os

import ocr_worker


def test_env_bool_true_values(monkeypatch):
    for value in ("1", "true", "True", "TRUE", "yes", "on"):
        monkeypatch.setenv("SOME_FLAG", value)
        assert ocr_worker._env_bool("SOME_FLAG", False) is True


def test_env_bool_false_values(monkeypatch):
    for value in ("0", "false", "False", "no", "off", ""):
        monkeypatch.setenv("SOME_FLAG", value)
        assert ocr_worker._env_bool("SOME_FLAG", True) is False


def test_env_bool_uses_default_when_unset(monkeypatch):
    monkeypatch.delenv("SOME_FLAG", raising=False)
    assert ocr_worker._env_bool("SOME_FLAG", True) is True
    assert ocr_worker._env_bool("SOME_FLAG", False) is False


def test_processed_tag_name_prefers_new_environment_variable(monkeypatch):
    monkeypatch.setenv("PAPERLESS_PROCESSED_TAG", "paddle_ocr")
    monkeypatch.setenv("PAPERLESS_TRACKING_TAG", "legacy_processed")
    assert ocr_worker._processed_tag_name() == "paddle_ocr"


def test_processed_tag_name_supports_legacy_environment_variable(monkeypatch):
    monkeypatch.delenv("PAPERLESS_PROCESSED_TAG", raising=False)
    monkeypatch.setenv("PAPERLESS_TRACKING_TAG", "legacy_processed")
    assert ocr_worker._processed_tag_name() == "legacy_processed"


def test_config_defaults_are_sane():
    assert ocr_worker.Config.OCR_TIER == "small"
    assert ocr_worker.Config.OCR_ENGINE == "paddle"
    assert ocr_worker.Config.PAPERLESS_RUN_MODE == "daemon"
    assert ocr_worker.Config.PAPERLESS_HEALTH_PORT == 8080


def test_paddlex_cache_uses_current_environment_variable():
    assert os.environ["PADDLE_PDX_CACHE_HOME"] == str(ocr_worker.Config.OCR_CACHE_DIR / "paddlex")


def test_doc_preprocessing_defaults_on():
    assert ocr_worker.Config.OCR_DOC_ORIENTATION is True
    assert ocr_worker.Config.OCR_DOC_UNWARPING is True


def _build_engine_kwargs(monkeypatch, orientation: bool, unwarping: bool) -> dict:
    monkeypatch.setattr(ocr_worker, "_OCR_ENGINE", None)
    monkeypatch.setattr(ocr_worker.Config, "OCR_DOC_ORIENTATION", orientation)
    monkeypatch.setattr(ocr_worker.Config, "OCR_DOC_UNWARPING", unwarping)
    # conftest's fake PaddleOCR records the kwargs it was built with.
    return ocr_worker.get_ocr_engine().kwargs


def test_doc_preprocessing_flags_passed_to_paddleocr(monkeypatch):
    kwargs = _build_engine_kwargs(monkeypatch, orientation=True, unwarping=False)
    assert kwargs["use_doc_orientation_classify"] is True
    assert kwargs["use_doc_unwarping"] is False


def test_doc_preprocessing_both_disabled(monkeypatch):
    kwargs = _build_engine_kwargs(monkeypatch, orientation=False, unwarping=False)
    assert kwargs["use_doc_orientation_classify"] is False
    assert kwargs["use_doc_unwarping"] is False
    assert kwargs["use_textline_orientation"] is True
