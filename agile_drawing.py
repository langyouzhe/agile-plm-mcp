"""在本机解析一页图纸。保留原文和图像，候选行不作为检验结论。"""
import io
import re

import pypdfium2 as pdfium


DIMENSION = re.compile(
    r"(?:[Øø⌀Φφ±°×]|[+-]\s*0\.\d|(?<!\w)(?:SR|R|M)\s*\d|"
    r"\d\s*(?:mm\b|毫米|[xX]\s*\d)|^\s*\d+(?:[.,]\d+)?\s*$)", re.I)
MATERIAL = re.compile(r"材质|材料|原料|\b(?:materials?|mat['’]?l|resin|steel|ABS|PC|PA\d+|SUS\d+)\b", re.I)
NOTE = re.compile(r"技术(?:要求|条件)|备注|去毛刺|公差|表面|热处理|粗糙度|"
                  r"\b(?:notes?|requirements?|deburr|finish|tolerances?|remove burrs|heat treat)\b", re.I)


def drawing_page(data, page_number):
    if b"%PDF-" not in data[:1024]:
        raise ValueError("附件内容不是 PDF，可能需要重新登录。")
    with pdfium.PdfDocument(data) as document:
        if not 1 <= page_number <= len(document):
            raise ValueError(f"图纸共 {len(document)} 页，请从第 1 页开始选。")
        page = document[page_number - 1]
        text_page = page.get_textpage()
        text = text_page.get_text_bounded()
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        result = {"page": page_number, "pages": len(document), "text": text[:24000],
                  "text_truncated": len(text) > 24000, "image_only": not lines}
        for key, pattern in (("dimensions", DIMENSION), ("materials", MATERIAL),
                             ("technical_requirements", NOTE)):
            hits = []
            for i, line in enumerate(lines):
                if pattern.search(line):
                    # 标题栏与备注的内容可能另起一行，保留上下文供读图核对。
                    hits.append(line if key == "dimensions" else "\n".join(lines[i:i+3]))
            result[key] = [s[:500] for s in dict.fromkeys(hits)][:100]
        buffer = io.BytesIO()
        bitmap = page.render(scale=2400 / max(page.get_size()))
        bitmap.to_pil().convert("RGB").save(buffer, "JPEG", quality=93)
        return result, buffer.getvalue()
