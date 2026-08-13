#!/usr/bin/env python3
"""由 jieba dict.txt 词频聚合生成常用汉字集（静态嵌入，运行期零依赖）。

用法: python scripts/gen_han_chars.py [前N字] [输出路径]
默认: N=4000，输出 src/parser/han_chars.py
"""
import collections
import os
import sys

import jieba

N = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "src", "parser", "han_chars.py")

DICT = os.path.join(os.path.dirname(jieba.__file__), "dict.txt")
freq = collections.Counter()
with open(DICT, encoding="utf-8") as f:
    for line in f:
        parts = line.split(" ")
        word, count = parts[0], int(parts[1])
        for c in word:
            if "\u4e00" <= c <= "\u9fff":
                freq[c] += count
top = [c for c, _ in freq.most_common(N)]
chars = "".join(top)

with open(OUT, "w", encoding="utf-8") as f:
    f.write("# -*- coding: utf-8 -*-\n")
    f.write('"""由 scripts/gen_han_chars.py 依据 jieba dict.txt 词频生成。\n')
    f.write("\n")
    f.write("运行期零依赖（无 jieba）。用作 .doc 内嵌二进制解码残留的\n")
    f.write("生僻字检测参照集：真实正文汉字几乎都命中，而二进制乱码字\n")
    f.write("（如 鹨顮溞漀嬀嬔）排名在 7000+，不会命中。\n")
    f.write('"""\n\n')
    f.write('COMMON_HAN_CHARS = "' + chars + '"  # noqa: E501\n')
    f.write("\n")
    f.write("COMMON_HAN = frozenset(COMMON_HAN_CHARS)\n")

print(f"wrote {OUT}: {len(top)} chars ({len(chars.encode('utf-8'))} bytes)")
