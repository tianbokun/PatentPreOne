## src/proofreading/rules/__init__.py
#
# Layer 1: 规则引擎 — 硬编码模式匹配与启发式检查
#
# 包含模块:
#   bracket.py  - 栈式括号配对 (DESC-11)
#   boundary.py - 段落边界完整性 (DESC-12)
#   typos.py    - 错字词典 (扩充自初审55条缺陷)
#
# 所有规则置信度: 0.5-0.7
# 运行时间: <1s (全文扫描)
