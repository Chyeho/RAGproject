'''图片分块器：OCR 识别图片文字（含表格截图），作为可检索分块入库

图片不会替换原有文本/ PDF / DOCX 链路，只是新增一种输入格式。
识别文本与在线预览共用 `ocr.recognize_image_bytes`，保证引用片段能定位回预览正文。
'''
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.service.multimodal.ocr import ocr_enabled, recognize_image_file
from app.utils.config_handler import retrieval_conf

SUPPORTED_IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "bmp"}


def chunk_image(file_path: str) -> list[Document]:
    """识别图片文字并按常规 chunk_size 切块"""
    if not ocr_enabled():
        raise ValueError("图片 OCR 已关闭，无法向量化图片")

    text = recognize_image_file(file_path).strip()
    if not text:
        raise ValueError("图片未识别到文字，无法向量化")

    chunking_conf = retrieval_conf.get("chunking", {})
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=int(chunking_conf.get("chunk_size", 500)),
        chunk_overlap=int(chunking_conf.get("chunk_overlap", 50)),
        separators=["\n", "。", "！", "？", " ", ""],
    )
    pieces = splitter.split_text(text)
    section_path = f"图片识别 · {Path(file_path).name}"

    return [
        Document(
            page_content=piece,
            metadata={
                "section_path": section_path,
                "content_type": "image",
                "split_index": i,
                "split_total": len(pieces),
            },
        )
        for i, piece in enumerate(pieces)
    ]
