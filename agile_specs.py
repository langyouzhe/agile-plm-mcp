"""工程查询的字段识别、来源记录和进程内短期缓存。"""
import asyncio
import re
from collections import OrderedDict


TITLE_JS = r"""labels => {
  const key = s => (s || '').replace(/[\s:*：]+/g,'').toLowerCase();
  const aliases = new Map();
  for (const [field, names] of Object.entries(labels))
    for (const name of names) aliases.set(key(name), field);
  const hits = {};
  function save(label, value) {
    const field = aliases.get(key(label));
    value = (value || '').trim();
    if (field && value && value !== '--') (hits[field] ??= new Set()).add(value);
  }
  const root = document.querySelector('#rightpanecontent') || document.body;
  for (const e of root.querySelectorAll('dt,th,td,label,span,div,p,b,strong,input,textarea,select')) {
    if (!e.getClientRects().length || e.closest('nav,script,style,[role=dialog]')) continue;
    if (e.matches('input,textarea,select')) {
      if (!e.matches('[type=password],[type=hidden]'))
        save(e.labels?.[0]?.innerText || e.getAttribute('aria-label') || e.closest('tr')?.querySelector('th')?.innerText,
             e.selectedOptions?.[0]?.text || e.value);
      continue;
    }
    if (e.children.length > 4 || e.textContent.length > 5000) continue;
    const text = e.innerText.trim();
    const inline = text.match(/^([^:：\n]{1,40})[:：]\s*([\s\S]+)$/);
    if (inline && !e.querySelector('dt,th,td,div,label') && !inline[2].includes('\n'))
      save(inline[1], inline[2]);
    if (!aliases.has(key(text))) continue;
    const cell = e.closest('dt,th,td') || e;
    const next = cell.nextElementSibling;
    if (next && next.getClientRects().length && !next.matches('dt,th,label')) {
      const ctrl = next.matches('input,textarea,select') ? next : next.querySelector('textarea,input[type=text],select');
      if (ctrl?.type === 'password') continue;
      save(text, ctrl?.selectedOptions?.[0]?.text || ctrl?.value || next.innerText || next.title);
    }
  }
  return Object.fromEntries(Object.entries(hits).filter(([,v]) => v.size === 1).map(([k,v]) => [k,[...v][0]]));
}"""


class SessionCache:
    """实例归属一个 MCP 生命周期。到期主动释放，无磁盘持久化。"""
    def __init__(self, identity):
        self.identity = identity
        self.entries = OrderedDict()

    def clear(self):
        for key in list(self.entries):
            self.drop(key)

    def drop(self, key):
        if key in self.entries:
            self.entries.pop(key)[1].cancel()

    def put(self, key, value, ttl=1800):
        self.drop(key)
        timer = asyncio.get_running_loop().call_later(ttl, self.drop, key)
        self.entries[key] = (value, timer)
        while len(self.entries) > 256:
            self.drop(next(iter(self.entries)))
        pdfs = [k for k in self.entries if k[0] == "pdf"]
        while sum(len(self.entries[k][0][1]) for k in pdfs) > 100 * 1024**2:
            self.drop(pdfs.pop(0))

    def get(self, key):
        if key in self.entries:
            self.entries.move_to_end(key)
            return self.entries[key][0]


TYPE = {"item type", "part type", "type", "subclass", "item class", "物料类型", "类型", "子类", "类别"}
DESC = {"item description", "description", "item name", "part description", "描述", "物料描述", "名称"}
REV = {"rev", "rev.", "item rev", "revision", "item revision", "版本", "版次", "修订版"}
EXCLUDE = re.compile(r"包装|工艺|检验|检查表|作业指导|packag|inspection|work instruction|process spec|quality plan", re.I)
RAW = re.compile(r"\braw[\s_-]*materials?\b|原材料|原料", re.I)
SPEC = re.compile(r"mechanical\s+spec(?:ification)?s?\b|机械规格|机械规范", re.I)
LABEL = re.compile(r"^(?:material(?:s)?|mat['’]?l|材质|材料|原材料)\s*(?:[:：=]\s*|\s+)(.+)$", re.I)


def column(row, names):
    values = {v for k, v in row.items() if k.strip().lower() in names and v}
    return values.pop() if len(values) == 1 else ""


def kind(row):
    category, description = column(row, TYPE), column(row, DESC)
    if EXCLUDE.search(category + " " + description):
        return None
    if SPEC.search(category + " " + description):
        return "spec"
    if RAW.search(category) or (not category and RAW.match(description)):
        return "raw"


def evidence(number, revision, source, field, value, **extra):
    return dict(item_number=number, revision=revision, source=source, field=field, value=value, **extra)


def pdf_evidence(number, revision, entry, pages):
    sources = []
    for page in pages:
        for key in ("materials", "dimensions", "technical_requirements"):
            for snippet in page[key]:
                line = snippet.splitlines()[0]
                field, value = key, line
                if key == "materials":
                    matched = LABEL.match(line)
                    if matched:
                        field, value = "material", matched[1].strip()
                sources.append(evidence(number, revision, "PDF", field, value, page=page["page"],
                                        region_text=line, **entry))
    return sources


def summary(number, revision, fields, sources, warnings):
    materials = {}
    for source in sources:
        if source["field"] == "material":
            value = source["value"]
            materials.setdefault(" ".join(value.casefold().split()), value)
    different = len(materials) > 1
    if different:
        warnings.append("材料候选不同，可能是多材料、别名或冲突，请逐项核对。")
    if not materials:
        warnings.append("未取得明确的材料值，请核对原始资料。")
    specification = fields.get("specification") or fields.get("long_description")
    if not specification:
        specification = [s["value"] for s in sources if s["field"] in ("dimensions", "technical_requirements")] or None
    return dict(item_number=number, revision=revision,
                name=fields.get("name") or fields.get("description"),
                specification=specification,
                material=list(materials.values()), sources=sources, warnings=warnings,
                conflict=True if different else (False if materials else None),
                status="review" if warnings else "ok")
