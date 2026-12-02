'''本地 OCR：把图片中的文字（含表格截图）转成可检索文本

设计要点：
- 使用 rapidocr_onnxruntime，模型随包分发，完全离线，不依赖 DashScope API Key；
- 引擎单例 + 懒加载，首次识别约 1~2 秒，后续复用；
- 同一张图片的识别结果做 LRU 缓存：上传分块与在线预览会各识别一次，
  缓存后第二次几乎零耗时；
- 按识别框的 y 坐标分行、x 坐标排序，同一行的多个短文本用 ` | ` 连接，
  让表格截图识别结果接近 Markdown 表格，便于阅读与检索。
'''
from functools import lru_cache
from pathlib import Path
import threading

from app.utils.config_handler import multimodal_conf
from app.utils.logger_handler import logger

_engine = None
_engine_lock = threading.Lock()


def _get_engine():
    """懒加载 OCR 引擎（RapidOCR 初始化会加载模型，避免启动时拖慢服务）"""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                from rapidocr_onnxruntime import RapidOCR
                _engine = RapidOCR()
    return _engine


def ocr_enabled() -> bool:
    """图片 OCR 总开关"""
    return bool(multimodal_conf.get("ENABLE_IMAGE_OCR", True))


def recognize_image_bytes(image_bytes: bytes) -> str:
    """识别图片中的文字；返回按阅读顺序排列的文本，表格行用 ` | ` 分隔

    Raises:
        ValueError: 图片超过配置上限，或开关关闭
        RuntimeError: OCR 引擎识别失败
    """
    if not ocr_enabled():
        raise ValueError("图片 OCR 已关闭（ENABLE_IMAGE_OCR=false）")
    max_bytes = int(multimodal_conf.get("OCR_MAX_IMAGE_BYTES", 10 * 1024 * 1024))
    if len(image_bytes) > max_bytes:
        raise ValueError(f"图片超过 {max_bytes // 1024 // 1024} MB 处理上限")

    threshold = float(multimodal_conf.get("OCR_SCORE_THRESHOLD", 0.5))
    try:
        return _recognize_cached(image_bytes, threshold)
    except Exception as e:
        logger.warning(f"[多模态OCR]识别失败：{e}")
        raise RuntimeError(f"图片文字识别失败：{e}") from e


def recognize_image_file(file_path: str | Path) -> str:
    """从文件路径读取图片并识别"""
    return recognize_image_bytes(Path(file_path).read_bytes())


@lru_cache(maxsize=64)
def _recognize_cached(image_bytes: bytes, threshold: float) -> str:
    result, _ = _get_engine()(image_bytes)
    items = []
    for entry in result or []:
        if len(entry) < 2:
            continue
        box, text = entry[0], str(entry[1]).strip()
        score = float(entry[2]) if len(entry) > 2 else 1.0
        if not text or score < threshold:
            continue
        points = [(float(p[0]), float(p[1])) for p in box]
        cy = sum(p[1] for p in points) / len(points)
        cx = sum(p[0] for p in points) / len(points)
        height = max(p[1] for p in points) - min(p[1] for p in points)
        items.append((cy, cx, height, text))
    return _format_rows(items)


def _format_rows(items: list[tuple[float, float, float, str]]) -> str:
    """按行分组：同一行的多个短文本视为表格单元格，用 ` | ` 连接"""
    if not items:
        return ""
    items.sort(key=lambda x: (x[0], x[1]))
    groups: list[tuple[float, list[tuple[float, float, float, str]]]] = []
    for item in items:
        cy, _, height, _ = item
        tolerance = max(8.0, height * 0.6)
        if groups and abs(cy - groups[-1][0]) <= tolerance:
            groups[-1][1].append(item)
        else:
            groups.append((cy, [item]))

    lines: list[str] = []
    for _, group in groups:
        texts = [x[3] for x in sorted(group, key=lambda x: x[1])]
        if len(texts) >= 2 and all(len(t) <= 40 for t in texts):
            lines.append(" | ".join(texts))
        else:
            lines.extend(texts)
    return "\n".join(lines)
