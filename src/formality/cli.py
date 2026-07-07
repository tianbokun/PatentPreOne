#!/usr/bin/env python3
"""
发明初审形式缺陷检查 - CLI 入口

用法:
    python3 -m src.formality.cli /path/to/patent.pdf [-o report.md]
"""
from __future__ import annotations
import sys
import argparse

from .checker import check_patent
from .report import format_report, format_summary


def main():
    parser = argparse.ArgumentParser(description="发明初审形式缺陷检查")
    parser.add_argument("pdf", help="PDF 文件路径（含请求书、说明书、权利要求书、附图等）")
    parser.add_argument("-o", "--output", help="输出文件路径（默认输出到 stdout）")
    args = parser.parse_args()

    print(f"正在检查: {args.pdf}...", file=sys.stderr)
    report = check_patent(args.pdf)
    summary = format_summary(report)
    print(summary, file=sys.stderr)
    print(file=sys.stderr)

    text = format_report(report)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"报告已保存: {args.output}", file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()
