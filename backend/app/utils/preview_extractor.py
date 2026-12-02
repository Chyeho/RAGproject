'''文档预览文本提取

预览接口不能把文件按 UTF-8 文本直接读：pdf / docx / xlsx 都是二进制容器，
强行按文本解码只会得到 "%PDF-1.4 / 1 0 obj / xref" 这类乱码。

这里按扩展名走对应解析库提取正文，并且只取前 MAX_CHARS 个字符就停，
避免大文件（几十 MB 的 PDF）把接口拖住。
'''
import os
import re

from app.service.multimodal.ocr import recognize_image_file
from app.utils.config_handler import multimodal_conf
from app.utils.logger_handler import logger

# 预览返回的最大字符数（与前端展示上限保持一致）
MAX_CHARS = 10000
# 定位模式下的扫描上限：引用片段可能落在文档后段，只看开头 1 万字符定位不到
SCAN_LIMIT = 200_000
# 命中点不在开头时，窗口向前多留的上下文长度
WINDOW_BEFORE = 1500

# 纯文本类：直接读文件
TEXT_EXTS = {"txt", "md", "markdown"}
# 需要解析的二进制格式
PARSED_EXTS = {"pdf", "docx", "xlsx"}
# 图片：通过本地 OCR 识别为文本后预览
IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "bmp"}
# 支持预览的全部格式
SUPPORTED_EXTS = TEXT_EXTS | PARSED_EXTS | IMAGE_EXTS


def extract_preview_text(file_path: str, max_chars: int = MAX_CHARS) -> tuple[str, str]:
    '''提取用于预览的纯文本

    Returns:
        (正文, 提示文案)。提示文案为空字符串表示内容完整可读；
        正文为空且提示非空时，前端应展示提示而不是空白。
    '''
    text, error, truncated = _extract(file_path, max_chars)
    if error:
        return "", error

    notices = [f"内容较长，仅展示前 {max_chars} 字符"] if truncated else []
    ocr_notice = _multimodal_notice(file_path, text)
    if ocr_notice:
        notices.append(ocr_notice)
    return text, "；".join(notices)


def extract_preview_with_highlight(
    file_path: str,
    snippet: str,
    max_chars: int = MAX_CHARS,
    window_before: int = WINDOW_BEFORE,
) -> tuple[str, str, dict]:
    '''提取预览正文，并定位引用片段在正文中的位置（供前端高亮 + 滚动）

    与 `extract_preview_text` 的区别：扫描上限放大到 SCAN_LIMIT 再定位，因为引用片段
    可能落在文档后段；命中位置超过 max_chars 时返回「以命中点为中心的窗口」而不是开头。

    Returns:
        (正文, 提示文案, 定位结果)。定位结果字段：
        - matched：是否在提取到的文本中找到片段
        - start / end：命中区间在**返回正文内**的下标（未命中为 -1）
        - mode：exact（原文精确匹配）/ normalized（忽略空白差异）/ prefix（片段被截断，按前缀定位）/ none
        - windowOffset：返回正文相对全文的起始偏移，用于提示「位于第 N 字符附近」
        - totalChars：全文（截至扫描上限）字符数
    '''
    empty = {"matched": False, "start": -1, "end": -1, "mode": "none",
             "windowOffset": 0, "totalChars": 0}

    text, error, _ = _extract(file_path, SCAN_LIMIT)
    if error:
        return "", error, empty

    total = len(text)
    start, end, mode = _locate(text, snippet)

    # 未命中：退回普通预览（开头 max_chars），前端会提示「未能定位」
    if start < 0:
        content = text[:max_chars]
        notices = [f"内容较长，仅展示前 {max_chars} 字符"] if total > max_chars else []
        ocr_notice = _multimodal_notice(file_path, text)
        if ocr_notice:
            notices.append(ocr_notice)
        return content, "；".join(notices), {**empty, "totalChars": total}

    # 命中落在开头区间：直接展示开头，片段自然在可视范围内
    if start < max_chars:
        content = text[:max_chars]
        notices = [f"内容较长，仅展示前 {max_chars} 字符"] if total > max_chars else []
        ocr_notice = _multimodal_notice(file_path, text)
        if ocr_notice:
            notices.append(ocr_notice)
        return content, "；".join(notices), {
            "matched": True, "start": start, "end": min(end, len(content)),
            "mode": mode, "windowOffset": 0, "totalChars": total,
        }

    # 命中在文档后段：以命中点为中心取窗口，否则用户打开后要滚半天
    window_start = max(0, start - window_before)
    content = text[window_start: window_start + max_chars]
    notices = [f"已定位到命中片段（位于全文第 {start + 1} 字符附近，共 {total} 字符）"]
    ocr_notice = _multimodal_notice(file_path, text)
    if ocr_notice:
        notices.append(ocr_notice)
    return content, "；".join(notices), {
        "matched": True,
        "start": start - window_start,
        "end": min(end - window_start, len(content)),
        "mode": mode,
        "windowOffset": window_start,
        "totalChars": total,
    }


def _extract(file_path: str, limit: int) -> tuple[str, str, bool]:
    '''按扩展名提取文本，返回 (正文, 错误提示, 是否被截断)

    多读 1 个字符用于判断「还有没有后续内容」，正文仍只返回 limit 个字符，
    否则调用方拿到的长度永远等于上限，无法区分「刚好读完」和「被截断」。
    '''
    ext = os.path.splitext(file_path)[1].lower().lstrip(".")
    probe = limit + 1

    try:
        if ext in TEXT_EXTS:
            text, _ = _read_text(file_path, probe)
        elif ext == "pdf":
            text, _ = _read_pdf(file_path, probe)
            # 扫描件没有文本层：用本地 OCR 逐页识别兜底（只在预览时做，不改入库链路）
            if not text.strip():
                text = _ocr_pdf_preview(file_path, probe)
        elif ext in IMAGE_EXTS:
            text = recognize_image_file(file_path)
        elif ext == "docx":
            text, _ = _read_docx(file_path, probe)
        elif ext == "xlsx":
            text, _ = _read_xlsx(file_path, probe)
        elif ext == "doc":
            # 老版 Word（OLE 二进制）python-docx 读不了，只能提示下载
            return "", "旧版 .doc 格式不支持在线预览，请下载后查看", False
        else:
            return "", f"暂不支持 .{ext or '未知'} 格式在线预览，请下载后查看", False
    except Exception as e:
        logger.warning(f"[文档预览]解析 {os.path.basename(file_path)} 失败：{e}")
        if ext in IMAGE_EXTS:
            return "", "图片文字识别失败，请下载后查看", False
        return "", "预览解析失败，请下载后查看", False

    text = (text or "").strip()
    if not text:
        if ext in IMAGE_EXTS:
            return "", "图片未识别到文字，请下载后查看", False
        if ext == "pdf":
            return "", "未提取到文本内容（可能是扫描件/图片型 PDF），请下载后查看", False
        return "", "该文档未提取到文本内容，请下载后查看", False

    return text[:limit], "", len(text) > limit


def _ocr_pdf_preview(file_path: str, limit: int) -> str:
    """扫描件 PDF 预览兜底：渲染前 N 页做 OCR，识别文本带页码标记"""
    import pymupdf

    from app.service.multimodal.ocr import recognize_image_bytes, ocr_enabled

    if not ocr_enabled():
        return ""
    page_limit = int(multimodal_conf.get("PDF_PREVIEW_OCR_PAGE_LIMIT", 3))
    parts: list[str] = []
    with pymupdf.open(file_path) as pdf:
        for index, page in enumerate(pdf):
            if index >= page_limit:
                break
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
            text = recognize_image_bytes(pixmap.tobytes("png")).strip()
            if text:
                parts.append(f"[图片识别 · 第{index + 1}页]\n{text}")
            if sum(len(p) for p in parts) >= limit:
                break
    return "\n\n".join(parts)[:limit]


def _multimodal_notice(file_path: str, text: str) -> str:
    """给前端的 OCR 提示：让用户知道正文来自图片识别而非原始文本层"""
    ext = os.path.splitext(file_path)[1].lower().lstrip(".")
    if ext in IMAGE_EXTS:
        return "图片内容已通过本地 OCR 识别（表格按行排列）"
    if "[图片识别 · 第" in text:
        return "扫描页已通过本地 OCR 识别"
    return ""


def _locate(text: str, snippet: str) -> tuple[int, int, str]:
    '''在 text 中定位片段，返回 (start, end, mode)；未命中返回 (-1, -1, "none")

    片段来自检索命中块，可能带两类「原文里没有」的东西：
    1. 分块时注入的合成前缀 `[文档 > 章节]`（chunking/strategy.py 加的）；
    2. 200 字符截断，可能断在词中间。
    因此按「原始 → 去前缀 → 前缀」逐级降级，准确度从高到低。
    '''
    raw = (snippet or "").strip()
    if not raw:
        return -1, -1, "none"

    cleaned = _strip_context_header(raw)
    # dict.fromkeys 去重且保序：先去原始（精确匹配优先级最高），再去前缀版
    candidates = [c for c in dict.fromkeys([raw, cleaned]) if c]

    for cand in candidates:
        pos = text.find(cand)
        if pos >= 0:
            return pos, pos + len(cand), "exact"

    norm_text, mapping = _normalize_with_map(text)

    for cand in candidates:
        norm_target = _normalize_with_map(cand)[0].strip()
        if not norm_target:
            continue
        pos = norm_text.find(norm_target)
        if pos >= 0:
            return mapping[pos], mapping[pos + len(norm_target) - 1] + 1, "normalized"

    # 前缀兜底：片段被截断时用开头定位，再用尾部尝试延伸，尽量圈住整段
    for cand in candidates:
        norm_target = _normalize_with_map(cand)[0].strip()
        for plen in (24, 16, 10):
            if len(norm_target) < plen:
                continue
            prefix = norm_target[:plen]
            pos = norm_text.find(prefix)
            if pos < 0:
                continue

            tail = norm_target[-16:]
            tail_pos = norm_text.find(tail, pos + len(prefix)) if len(tail) >= 8 else -1
            if tail_pos >= 0:
                end = mapping[tail_pos + len(tail) - 1] + 1
            else:
                end = mapping[pos + len(prefix) - 1] + 1
            return mapping[pos], end, "prefix"

    return -1, -1, "none"


def _strip_context_header(snippet: str) -> str:
    '''去掉分块注入的合成前缀，如 `[采购与付款流程规范 > 三、审批权限]`

    这段前缀是检索时给模型看的上下文，原文里并不存在；留着会让精确匹配必然失败。
    '''
    return re.sub(r"^\[[^\]]{1,160}\]\s*", "", snippet.strip()).strip()


def _normalize_with_map(text: str) -> tuple[str, list[int]]:
    '''连续空白压成单个空格，并记录「归一化下标 → 原文下标」映射'''
    chars: list[str] = []
    mapping: list[int] = []
    i, n = 0, len(text)
    while i < n:
        if text[i].isspace():
            chars.append(" ")
            mapping.append(i)
            while i < n and text[i].isspace():
                i += 1
        else:
            chars.append(text[i])
            mapping.append(i)
            i += 1
    return "".join(chars), mapping


# ---------------- 各格式读取实现 ----------------
def _read_text(file_path: str, limit: int) -> tuple[str, bool]:
    '''txt / md：按 UTF-8 读，乱码率过高时回退 GB18030'''
    raw = ""
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read(limit * 4)
    except OSError as e:
        logger.warning(f"[文档预览]读取文本文件失败：{e}")
        return "", False

    if raw and raw.count("\ufffd") > len(raw) * 0.05:
        try:
            with open(file_path, "r", encoding="gb18030", errors="replace") as f:
                raw = f.read(limit * 4)
        except OSError:
            pass
    return raw[:limit], len(raw) > limit


def _read_pdf(file_path: str, limit: int) -> tuple[str, bool]:
    '''PDF：逐页取文本层，够字数就停（扫描件没有文本层，会返回空串）'''
    import pymupdf

    parts: list[str] = []
    total = 0
    with pymupdf.open(file_path) as pdf:
        for page in pdf:
            page_text = page.get_text()
            if not page_text or not page_text.strip():
                continue
            parts.append(page_text.strip())
            total += len(page_text)
            if total >= limit:
                break
    return "\n\n".join(parts)[:limit], total > limit


def _read_docx(file_path: str, limit: int) -> tuple[str, bool]:
    '''docx：段落 + 表格（表格按行拼接，单元格用 | 分隔）'''
    import docx

    document = docx.Document(file_path)
    parts: list[str] = []
    total = 0
    for para in document.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        parts.append(text)
        total += len(text)
        if total >= limit:
            return "\n".join(parts)[:limit], True

    # 正文不够时再补表格内容
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if not any(cells):
                continue
            line = " | ".join(cells)
            parts.append(line)
            total += len(line)
            if total >= limit:
                return "\n".join(parts)[:limit], True
    return "\n".join(parts)[:limit], total > limit


def _read_xlsx(file_path: str, limit: int) -> tuple[str, bool]:
    '''xlsx：按工作表输出，每行单元格用制表符分隔'''
    from openpyxl import load_workbook

    parts: list[str] = []
    total = 0
    workbook = load_workbook(file_path, read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets:
            header = f"【{sheet.title}】"
            parts.append(header)
            total += len(header)
            for row in sheet.iter_rows(values_only=True):
                cells = ["" if v is None else str(v) for v in row]
                if not any(c.strip() for c in cells):
                    continue
                line = "\t".join(cells).rstrip()
                parts.append(line)
                total += len(line)
                if total >= limit:
                    return "\n".join(parts)[:limit], True
    finally:
        workbook.close()
    return "\n".join(parts)[:limit], total > limit
