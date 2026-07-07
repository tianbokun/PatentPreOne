## src/proofreading/ - 三层文本质量校对系统
#
# 设计原则:
#   全部检测结果标注为"疑似"，供人工核查，不自动修改原文
#   三层从快到慢: 规则引擎→统计N-gram→深度序列标注
#   每层结果统一合并输出，带置信度分数
#
# 架构:
#   Layer 1: 规则引擎 (硬编码模式匹配, <1s)
#     - bracket.py: 栈式括号配对
#     - boundary.py: 段落边界完整性
#     - typos.py: 错字词典 + 拼音/形近模糊匹配
#   Layer 2: 统计语言模型 (pycorrector混淆集 + 专利领域n-gram, ~5s)
#     - statistical.py: 混淆集检测 + 领域频率模型
#   Layer 3: 深度序列标注 (MacBERT, ~2-5min, 可选)
#     - deep.py: MacBERT4CSC 模型封装
#   engine.py: 三层调度器，合并结果
#   merge.py: 结果合并、去重、置信度排序
#   report.py: Markdown/JSON 格式化输出
#   models.py: 统一数据模型
