"""多模态 OCR：图片入库与预览的离线单测（不调用真实 OCR 模型）"""
import pytest

from app.routers.documents import ALLOWED_TYPES
from app.service.multimodal import ocr
from app.service.rag.chunking.image_chunker import SUPPORTED_IMAGE_EXTS
from app.service.rag.chunking.strategy import chunk_file
from app.utils import preview_extractor


def test_allowed_types_include_images():
    assert SUPPORTED_IMAGE_EXTS <= ALLOWED_TYPES
    assert "png" in ALLOWED_TYPES


def test_format_rows_groups_table_cells():
    # 同一行的两个短文本应合并为表格行，不同行保持独立
    items = [
        (10.0, 20.0, 12.0, "姓名"),
        (10.5, 120.0, 12.0, "张三"),
        (40.0, 20.0, 12.0, "部门"),
        (40.5, 120.0, 12.0, "技术部"),
    ]
    assert ocr._format_rows(items) == "姓名 | 张三\n部门 | 技术部"


def test_recognize_image_bytes_respects_limit_and_threshold(monkeypatch):
    calls = []

    def fake_cached(data: bytes, threshold: float) -> str:
        calls.append((data, threshold))
        return "识别结果"

    monkeypatch.setattr(ocr, "_recognize_cached", fake_cached)
    assert ocr.recognize_image_bytes(b"img") == "识别结果"
    assert calls[0][1] == pytest.approx(0.5)

    with pytest.raises(ValueError, match="处理上限"):
        ocr.recognize_image_bytes(b"x" * (10 * 1024 * 1024 + 1))


def test_chunk_image_adds_section_prefix(monkeypatch, tmp_path):
    # 图片分块走与文档一致的章节前缀规则，保证引用定位仍能剥离
    monkeypatch.setattr(
        "app.service.rag.chunking.image_chunker.recognize_image_file",
        lambda _path: "差旅报销管理办法\n住宿标准：一线城市每晚 500 元\n审批流程：提交-审批-打款",
    )
    image_path = tmp_path / "policy.png"
    image_path.write_bytes(b"fake-image")

    docs = chunk_file(str(image_path))
    assert docs
    assert docs[0].page_content.startswith("[图片识别 · policy.png]")
    assert "住宿标准" in docs[0].page_content
    assert docs[0].metadata["content_type"] == "image"


def test_chunk_image_empty_text_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.service.rag.chunking.image_chunker.recognize_image_file",
        lambda _path: "   ",
    )
    image_path = tmp_path / "blank.png"
    image_path.write_bytes(b"fake-image")
    with pytest.raises(ValueError, match="未识别到文字"):
        chunk_file(str(image_path))


def test_preview_image_returns_ocr_notice(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.utils.preview_extractor.recognize_image_file",
        lambda _path: "姓名 | 张三\n部门 | 技术部",
    )
    image_path = tmp_path / "table.jpg"
    image_path.write_bytes(b"fake-image")

    content, notice = preview_extractor.extract_preview_text(str(image_path))
    assert "张三" in content
    assert "OCR" in notice


def test_preview_image_highlight_still_works(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.utils.preview_extractor.recognize_image_file",
        lambda _path: "住宿标准：一线城市每晚 500 元",
    )
    image_path = tmp_path / "policy.png"
    image_path.write_bytes(b"fake-image")

    content, notice, spot = preview_extractor.extract_preview_with_highlight(
        str(image_path), "住宿标准：一线城市每晚 500 元"
    )
    assert spot["matched"] is True
    assert spot["mode"] == "exact"
    assert "OCR" in notice
