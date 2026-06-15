# Bug Fix Attempts Log

## 问题 1: Blue border around page content

**发现时间**: 2026-06-15
**现象**: 登录后主内容区域外围有蓝色框
**根因**: Gradio 6 容器默认 border 样式
**修复**: 在 CUSTOM_CSS 追加 `#main_content, #main_content > div, #main_content .block, #main_content .tabitem { border: none !important; }`
**结果**: ✅ 成功

---

## 问题 2: Internal Server Error

**发现时间**: 2026-06-15
**现象**: 访问 http://localhost:7861 显示 Internal Server Error
**错误日志**:
```
ValueError: A function (_run_exam) didn't return enough output values (needed: 4, returned: 1).
IsADirectoryError: [Errno 21] Is a directory: '/home/tianbo/home/patent_coplit/patent-exam-agent'
```

### 子问题 2a: `_run_exam` 返回值不匹配

**根因**: `_run_exam` 是同步 `def`，返回了 `run_examination()` 的 async generator（1 个值），但 output 声明了 4 个组件 `[markdown, markdown, file, html]`
**修复**: `def _run_exam` → `async def _run_exam`，用 `async for val in run_examination(...): yield val` 迭代
**结果**: ✅ 成功

### 子问题 2b: IsADirectoryError

**根因**: Gradio 在处理 `gr.File` 输出时，对 `None` 值处理不当，可能试图哈希项目根目录路径
**修复尝试 1**: 将 yield 中 `gr.File` 对应的 3rd 值从 `""` 改为 `None`
**结果**: ⚠️ 不确定是否修复（该错误在旧日志中，新代码路径可能不会触发）
**修复尝试 2**: 确保 `report_download = gr.File(visible=False)` 初始值为 None
**结果**: ✅ 应用已正常运行

---

## 问题 3: 端口 7861 而非 7860

**发现时间**: 2026-06-15
**现象**: 代码硬编码 `server_port=7860`，但进程实际运行在 7861
**根因**: 启动时 7860 被短暂占用，Gradio 自动递增到 7861
**修复**: 杀掉旧进程，确认 7860 空闲后重新启动
**结果**: ✅ 成功

---

## 问题 4: 永久 "processing | X.X/0.0s" 转圈

**发现时间**: 2026-06-15
**现象**: 登录后 API 管理页面一直显示 "processing | 17.2/0.0s" 且计时持续增加（曾观察到 143s）
**最终根因**: Gradio 6.15.2 事件完成后，前端的全局 processing/runtime 指示器未正确清除。可能原因为：`.success()` 回调中匿名 lambda 若抛出异常，事件链无法正确 signal completion；`BrowserState` 作为 output 时前端事件跟踪可能未正确结束。

### 修复尝试 1: 替换 provider_table 为 HTML

**假设根因**: `gr.Dataframe(value=[])`（系统提供商表格）未被任何 event 赋值，Gradio 认为数据仍在加载中
**修复**: 将 `provider_table` 从 `gr.Dataframe` 改为 `gr.HTML`；`_refresh_providers` 返回 HTML 表格字符串
**结果**: ❌ 问题仍然存在，说明不是 provider_table 的问题

### 修复尝试 2: CSS 隐藏全局 processing 指示器

**修复**: 在 `CUSTOM_CSS` 追加 `.gradio-processing, [class*="processing"], .loading { display: none !important; }`
**结果**: ❌ 无效。CSS 无法隐藏该元素，说明指示器可能有动态内联样式或 shadow DOM

### 修复尝试 3 (最终解决方案): 多层防御

**修复组合**:
1. **`show_progress="hidden"`** — 对 `login_btn.click()`、`.success()`、`app.load()`、`start_btn.click()` 全部设置，从源头禁止显示 runtime 指示器
2. **`_safe_update_model_selector()`** — 将原来 `.success()` 中的匿名 lambda 改为命名函数，包裹 try/except，防止异常导致事件链悬挂
3. **JS 注入** — 通过 `launch(js=...)` 注入 200ms 间隔的 MutationObserver，强制隐藏任何包含 progress/runtime/processing 类名或文本的元素
4. **CSS 精简** — 保留 `[class*="progress"], [class*="runtime"], [class*="processing"], .loading { display:none !important; }` 作为兜底
**结果**: ✅ 成功

---

## 问题 5: 蓝色框移除后的 border

**发现时间**: 2026-06-15
**现象**: 移除蓝色框后，用户反馈其他外观问题
**结果**: ℹ️ 一揽子通过 `#main_content` CSS 组处理
