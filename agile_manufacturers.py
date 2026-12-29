"""Map visible AML columns. Keep item lifecycle separate from manufacturer part lifecycle."""
import re

TAB = re.compile(r"^(?:Manufacturers?|Approved Manufacturers|制造商|制造商清单|原厂)(?:\s*[(（]\d+[)）])?$", re.I)
ITEM_PHASE = {"item_lifecycle": ["Lifecycle Phase", "Lifecycle Status", "Item Lifecycle Phase",
                                  "生命周期阶段", "生命周期状态", "物料生命周期", "生命周期"]}
LABELS = {
    "manufacturer": ["Mfr Name", "Manufacturer Name", "Manufacturer", "Mfr", "原厂", "原厂名称", "制造商", "制造商名称"],
    "manufacturer_part_number": ["Mfr Part Number", "Manufacturer Part Number", "Mfr Part No",
                                 "Manufacturer Part No", "MPN", "原厂料号", "制造商部件编号", "制造商料号", "制造商零件编号"],
    "manufacturer_description": ["Mfr Part Description", "Manufacturer Part Description", "Mfr Part Desc",
                                 "Mfr Part Specification", "原厂规格描述", "制造商部件描述", "制造商零件描述", "原厂描述"],
    "manufacturer_part_lifecycle": ["Mfr Part Lifecycle Phase", "Manufacturer Part Lifecycle Phase",
                                    "Manufacturer Part Status", "Mfr Part Status", "原厂零件生命周期", "制造商部件生命周期阶段"],
    "preferred_status": ["Preferred Status", "Preference", "Preferred", "首选状态", "是否首选", "优选状态"],
    "supplier": ["Mfr Supplier", "Manufacturer Supplier", "Supplier Name", "Supplier", "供应商", "供应商名称"],
    "preferred_supplier": ["Preferred Supplier", "Preferred Supplier Name", "首选供应商", "首选供应商名称"],
}
FLAGS = {"preferred", "yes", "true", "首选", "是", "优选"}
NEGATIVE = {"not preferred", "non-preferred", "no", "false", "否", "非首选"}


def key(label):
    return re.sub(r"[\s.:：*▲▼↑↓]+", "", label).casefold()


ALIASES = {key(label): field for field, labels in LABELS.items() for label in labels}


def columns(headers):
    mapping = {}
    for header in headers:
        field = ALIASES.get(key(header))
        if field:
            if field in mapping:
                raise ValueError("制造商表出现含义相同的多列，无法确定对应关系。")
            mapping[field] = header
    return mapping


def normalize(record, mapping):
    row = {field: record.get(mapping.get(field), "").strip() or None for field in LABELS}
    for field, value in row.items():
        if value in ("--", "—"):
            row[field] = None
    # A preferred AML row may lack a supplier. Never substitute the manufacturer name.
    status = (row["preferred_status"] or "").casefold()
    explicit = (row["preferred_supplier"] or "").casefold()
    if explicit in FLAGS | NEGATIVE:
        row["preferred_supplier"] = None
        status = explicit
        row["preferred_status"] = row["preferred_status"] or record[mapping["preferred_supplier"]]
    if row["preferred_supplier"]:
        row["preference_source"] = mapping["preferred_supplier"]
    elif status in FLAGS and row["supplier"]:
        row["preferred_supplier"] = row["supplier"]
        row["preference_source"] = "首选行的供应商"
    else:
        row["preference_source"] = None
    return row
