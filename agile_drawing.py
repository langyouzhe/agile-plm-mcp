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


def extract(page, page_number, total):
    text_page = page.get_textpage()
    text = text_page.get_text_bounded()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    result = {"page": page_number, "pages": total, "text": text[:24000],
              "text_truncated": len(text) > 24000, "image_only": not lines}
    for key, pattern in (("dimensions", DIMENSION), ("materials", MATERIAL),
                         ("technical_requirements", NOTE)):
        hits = []
        for i, line in enumerate(lines):
            if pattern.search(line):
                # 标题栏与备注的内容可能另起一行，保留上下文供读图核对。
                hits.append(line if key == "dimensions" else "\n".join(lines[i:i+3]))
        result[key] = [s[:500] for s in dict.fromkeys(hits)][:100]
    return result


def drawing_pages(data):
    """逐页取文本，批量模式不渲染全页位图。"""
    with pdfium.PdfDocument(data) as document:
        for i in range(len(document)):
            page = document[i]
            try:
                yield extract(page, i + 1, len(document))
            finally:
                page.close()


def drawing_page(data, page_number, region_text="", image=True):
    if b"%PDF-" not in data[:1024]:
        raise ValueError("附件内容不是 PDF，可能需要重新登录。")
    with pdfium.PdfDocument(data) as document:
        if not 1 <= page_number <= len(document):
            raise ValueError(f"图纸共 {len(document)} 页，请从第 1 页开始选。")
        page = document[page_number - 1]
        result = extract(page, page_number, len(document))
        if not image:
            return result, None
        bitmap = page.render(scale=(3600 if region_text else 2400) / max(page.get_size()))
        picture = bitmap.to_pil().convert("RGB")
        if region_text:
            text = page.get_textpage()
            search = text.search(region_text)
            match = search.get_next()
            if match and not search.get_next() and text.count_rects(*match):
                conv = bitmap.get_posconv(page)
                points = []
                for i in range(text.count_rects(*match)):
                    left, bottom, right, top = text.get_rect(i)
                    points.extend((conv.to_bitmap(left, bottom), conv.to_bitmap(right, top)))
                x, y = zip(*points)
                bounds = (max(0, min(x)-120), max(0, min(y)-90),
                          min(picture.width, max(x)+320), min(picture.height, max(y)+180))
                picture = picture.crop(bounds)
                result.update(crop_pixels=bounds, region_text=region_text)
            else:
                result["region_warning"] = "原文缺失或出现多次，返回整页供核对。"
        buffer = io.BytesIO()
        picture.save(buffer, "JPEG", quality=93)
        return result, buffer.getvalue()
