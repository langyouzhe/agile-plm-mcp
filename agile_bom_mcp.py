"""Oracle Agile PLM 第一层 BOM 查询原型，使用本地虚构数据。

直接预览：python agile_bom_mcp.py --demo A
MCP 客户端启动参数：agile_bom_mcp.py（解释器需安装 mcp==1.30.0）
"""

import argparse


# 每条记录都是“一套支架装配”所需的直接子件及其数量。
ASSEMBLY = "DEMO-ASM-001"
BASE = {"item_number": "DEMO-BASE", "name": "支架底座", "quantity": 1, "unit": "件"}
BOMS = {
    (ASSEMBLY, "A"): {
        "status": "已发布",
        "rows": [BASE, {"item_number": "DEMO-M4", "name": "M4 螺钉", "quantity": 4, "unit": "颗"}],
    },
    (ASSEMBLY, "B"): {
        "status": "草稿",
        "rows": [BASE, {"item_number": "DEMO-M4", "name": "M4 螺钉", "quantity": 6, "unit": "颗"}],
    },
}


def read_demo_bom(item_number: str, revision: str, profile: str) -> dict:
    """读取虚构数据。接真实 PLM 时，在这里使用当前用户的授权会话。"""
    item_number = item_number.strip().upper()
    revision = revision.strip().upper()
    bom = BOMS.get((item_number, revision))
    if bom is None:
        raise ValueError("查不到指定料号与修订版的可见记录，请核对输入。")

    rows = bom["rows"]
    if profile == "limited":
        rows = [row for row in rows if row["item_number"] == "DEMO-M4"]

    return {
        "source": "本地虚构数据",
        "item_number": item_number,
        "revision": revision,
        "status": bom["status"],
        "scope": "每套装配的第一层 BOM，仅列出当前演示身份可见的子件",
        "rows": rows,
    }


def serve(profile: str) -> None:
    from mcp.server.fastmcp import FastMCP
    from mcp.types import ToolAnnotations

    server = FastMCP("agile-bom-demo")

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def get_bom(item_number: str, revision: str) -> dict[str, object]:
        """按装配料号和指定修订版读取可见的第一层 BOM。演示料号 DEMO-ASM-001，版本 A 或 B。"""
        return read_demo_bom(item_number, revision, profile)

    server.run(transport="stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", metavar="修订版", help="在终端预览示例装配")
    parser.add_argument("--profile", choices=["engineer", "limited"], default="engineer",
                        help="启动时选定演示身份，limited 仅可见螺钉")
    args = parser.parse_args()

    if args.demo is None:
        serve(args.profile)
    else:
        try:
            result = read_demo_bom(ASSEMBLY, args.demo, args.profile)
        except ValueError as error:
            parser.exit(1, f"{error}\n")
        print(result["source"], result["item_number"], result["revision"], result["status"])
        print(result["scope"])
        for row in result["rows"]:
            print(f'{row["item_number"]}  {row["name"]}  {row["quantity"]} {row["unit"]}')
