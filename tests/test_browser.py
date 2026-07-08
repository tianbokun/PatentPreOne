"""
端到端浏览器测试：验证完整 App（端口 7860）中形式缺陷检查表格正确渲染。

========================================================================
设计思路（2026-07-07）
========================================================================

【本测试要解决的问题】
App 中形式缺陷检查的 proofreading 表格（~410 行）在 Gradio 6.19 中
不显示。已有 API 测试（test_proofreading_ui.py）证明后端函数返回正确，
但前端不渲染。需要端到端测试来捕获这种前后端脱节的问题。

【测试原则】
1. 必须针对真实 App（端口 7860），而非独立测试应用。
   - 之前 test_render.py 启动了最小化测试 App（端口 7870），截图来自
     非真实应用 —— 那是假证据，已经被废弃。
2. 必须模拟真实用户操作流：上传文件 → 点击 → 等待 → 验证结果。
3. 每一步失败时必须有截图保留现场，便于定位。
4. 必须验证 DOM 中的实际渲染内容（`置信度`、`<table>` 等），而非函数返回值。
5. 测试结果必须反映用户**在浏览器中实际看到**的内容。

【测试策略】
- 用 Playwright headless Chromium 打开真实 App
- 切换到形式缺陷检查 Tab
- 上传 PDF，点击「开始检查」
- 轮询页面文本等待结果（最长 10 分钟）
- 结果出现后截图，验证表格表头、诊断信息

【为什么不用 gradio_client？】
gradio_client 直连后端 Python 函数，绕过前端 Svelte 渲染管线。
它只能验证函数返回值正确，不能验证用户浏览器中是否真的显示。
因此 gradio_client 只用作快速调试辅助，不作为质量门禁。

【为什么不用 wait_for_function 加一次超时？】
Gradio 6.19 的 WebSocket 事件系统在 headless Chrome 中可能因前端
Svelte 渲染竞争条件导致事件丢失。轮询 + 阶段性截图能兼顾可靠性和可诊断性。

【之前踩过的坑】
1. test_render.py 用最小化 App 测试 gr.Markdown 渲染 —— 截图漂亮但
   跟真实 App 无关，属于假通过。
2. wait_for_function("检查完成") 永不到达 —— 因为后端 bug（错误 handler
   返回值数量不匹配 12 vs 13）导致 Gradio 静默丢弃所有事件更新。
3. 错误 handler 不写日志 —— 异常被吞掉，没有任何线索。
   #1096: 加上了 /tmp/formality_error.log

【质量标准】
- 测试必须通过：`python tests/test_browser.py` 返回 0
- 截图保存在 static/screenshots/，方便人工核验
- 任何步骤失败时，截图保留现场，且错误信息可读
"""

import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TEST_PDF = "/tmp/test_formality.pdf"
APP_URL = "http://localhost:7860/"
SCREENSHOT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "static", "screenshots")

passed = 0
failed = 0

def check(description, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✅ {description}")
    else:
        failed += 1
        print(f"  ❌ {description}")
        if detail:
            for line in detail.split("\n"):
                print(f"      {line}")


def run_test():
    from playwright.sync_api import sync_playwright

    print("\n" + "=" * 60)
    print("端到端浏览器测试：形式缺陷检查表格渲染")
    print(f"  目标 App: {APP_URL}")
    print(f"  测试 PDF: {TEST_PDF}")
    print(f"  截图目录: {SCREENSHOT_DIR}/")
    print("=" * 60)

    os.makedirs(SCREENSHOT_DIR, exist_ok=True)

    if not os.path.exists(TEST_PDF):
        check(f"测试 PDF 存在 ({TEST_PDF})", False, f"文件不存在。请先准备测试 PDF。")
        return

    check(f"测试 PDF 存在 ({TEST_PDF})", True)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-gpu'],
        )
        context = browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            accept_downloads=True,
        )
        page = context.new_page()

        # ── 步骤 1: 加载 App ──
        print("\n[步骤 1/6] 加载 App ...")
        try:
            page.goto(APP_URL, wait_until='domcontentloaded', timeout=60000)
            page.wait_for_timeout(5000)
            check("App 加载成功", True)
            page.screenshot(path=os.path.join(SCREENSHOT_DIR, "e2e_01_loaded.png"))
        except Exception as e:
            check("App 加载成功", False, str(e))
            context.close()
            browser.close()
            return

        # ── 步骤 2: 切换到形式缺陷检查 Tab ──
        print("\n[步骤 2/6] 切换到形式缺陷检查 Tab ...")
        try:
            tabs = page.query_selector_all('[role="tab"]')
            tab_clicked = False
            for t in tabs:
                if '形式缺陷' in t.inner_text():
                    t.click()
                    tab_clicked = True
                    break
            check("Tab 6（形式缺陷检查）点击成功", tab_clicked)
            page.wait_for_timeout(3000)
            page.screenshot(path=os.path.join(SCREENSHOT_DIR, "e2e_02_tab6.png"))
        except Exception as e:
            check("Tab 6（形式缺陷检查）点击成功", False, str(e))
            context.close()
            browser.close()
            return

        # ── 步骤 3: 上传 PDF ──
        print("\n[步骤 3/6] 上传 PDF ...")
        try:
            file_input = page.locator('input[type="file"][accept=".pdf"]')
            count = file_input.count()
            if count == 0:
                check("PDF 上传", False, f"未找到 accept=.pdf 的文件输入 (共 {count} 个)")
                context.close()
                browser.close()
                return
            file_input.set_input_files(TEST_PDF)
            page.wait_for_timeout(5000)
            # 验证上传成功：检查 Gradio 是否显示文件名
            body = page.evaluate('() => document.body.innerText')
            upload_ok = "test_formality" in body or ".pdf" in body
            check("PDF 上传成功（set_input_files）", upload_ok)
        except Exception as e:
            check("PDF 上传失败", False, str(e))
            page.screenshot(path=os.path.join(SCREENSHOT_DIR, "e2e_03_upload_fail.png"))
            context.close()
            browser.close()
            return

        page.screenshot(path=os.path.join(SCREENSHOT_DIR, "e2e_03_uploaded.png"))

        # ── 步骤 4: 点击「开始检查」按钮 ──
        print("\n[步骤 4/6] 点击「开始检查」...")
        try:
            check_btn = page.get_by_text("开始检查").first
            # Note: 不使用 scroll_into_view_if_needed() — 会导致点击落在上层的
            # 文件上传区域按钮上。Playwright 的 click() 会自动滚动到可视区域。
            check_btn.click()
            print(f"  按钮点击成功")
            check("「开始检查」按钮点击成功", True)
        except Exception as e:
            check("「开始检查」按钮点击失败", False, str(e))
            page.screenshot(path=os.path.join(SCREENSHOT_DIR, "e2e_04_click_fail.png"))
            context.close()
            browser.close()
            return

        page.screenshot(path=os.path.join(SCREENSHOT_DIR, "e2e_04_clicked.png"))

        # ── 步骤 5: 等待结果（轮询，最长 10 分钟）──
        print("\n[步骤 5/6] 等待检查完成（轮询，最长 10 分钟）...")
        # 注意：Gradio 的 gr.Textbox 更新存储在 <textarea> value 中，
        # document.body.innerText 不包含 textarea 的值。
        # 但 gr.Markdown 渲染为实际 DOM 文本，诊断信息 "📊 检查了"
        # 会出现在 body.innerText 中。
        # 找到 "📊 检查了" 就说明 _run_formality_check 已经执行完毕。
        MAX_WAIT = 600  # 10 分钟
        start = time.time()
        status_found = False
        last_screenshot_time = 0

        while time.time() - start < MAX_WAIT:
            elapsed = int(time.time() - start)
            body_text = page.evaluate('() => document.body.innerText')

            # 诊断 Markdown 包含 "📊 检查了"（在 DOM 文本中，非 textarea）
            if '📊 检查了' in body_text or '📊检查了' in body_text:
                status_found = True
                print(f"  ⏱ 检查完成，用时 {elapsed}s")
                break

            # 备选：检查文本框中是否有"检查完成"或"检查失败"
            status_value = page.evaluate('''() => {
                const tas = document.querySelectorAll('textarea');
                for (const ta of tas) {
                    if (ta.value && (ta.value.includes("检查完成") || ta.value.includes("检查失败")))
                        return ta.value;
                }
                return '';
            }''')
            if '检查完成' in status_value or '检查失败' in status_value:
                status_found = True
                print(f"  ⏱ 检查完成（从 textarea，用时 {elapsed}s）")
                break

            # 每 30 秒截一次图
            if elapsed - last_screenshot_time >= 30 or last_screenshot_time == 0:
                page.screenshot(path=os.path.join(SCREENSHOT_DIR, f"e2e_05_wait_{elapsed}s.png"))
                last_screenshot_time = elapsed
                if elapsed % 60 < 5:
                    print(f"  ... 已等待 {elapsed}s ...")

            time.sleep(5)

        page.screenshot(path=os.path.join(SCREENSHOT_DIR, "e2e_05_result.png"))
        check(f"页面出现形式缺陷检查结果（{MAX_WAIT}s 内）", status_found)

        if not status_found:
            print("  ⚠️ 超时未检测到结果。检查错误日志:")
            error_log = "/tmp/formality_error.log"
            if os.path.exists(error_log):
                with open(error_log) as f:
                    print(f"  {f.read()[:1000]}")
            else:
                print("  错误日志不存在 — 说明异常未被触发，可能是 Gradio 事件完全没执行。")
            context.close()
            browser.close()
            return

        # ── 步骤 6: 验证表格内容 ──
        print("\n[步骤 6/6] 验证页面中的表格内容 ...")
        time.sleep(3)  # 等前端渲染完成
        body_text = page.evaluate('() => document.body.innerText')
        body_html = page.evaluate('() => document.body.innerHTML')

        # 6a. 诊断信息
        has_diag = '📊 检查了' in body_text or '检查了' in body_text
        check("诊断信息（📊 检查了 N 个章节）可见", has_diag,
              f"body 前 500 字: {body_text[:500]}")

        # 6b. 表格表头
        # 注意：body_text 中 "置信度" 会出现两次：
        #   1. 滑块的 "置信度阈值" — 假阳性
        #   2. 表格表头 "置信度" — 真正的表头
        # 我们检查 "置信度" 的整体出现次数, 加上 "原文节选" 的联合
        has_original = '原文节选' in body_text
        check("表格表头「原文节选」可见", has_original)

        has_confidence = body_text.count('置信度') >= 2
        check("表格表头「置信度」可见（≥2 次出现，排除 slider）", has_confidence)

        has_type = '类型' in body_text and '原文节选' in body_text
        check("表格表头「类型」+「原文节选」同时可见", has_type)

        # 6c. 是否成功渲染为 <table>
        tables = page.query_selector_all('table')
        table_count = len(tables)
        check(f"页面中有 <table> 元素（{table_count} 个）", table_count > 0)
        if table_count > 0:
            for i, tbl in enumerate(tables):
                tbl_html = tbl.inner_html()
                check(f"  Table #{i} 尺寸: {len(tbl_html)} 字节", True, f"  has <td>: {'<td' in tbl_html}")
                tbl_text = tbl.inner_text()
                if '原文节选' in tbl_text or '置信度' in tbl_text:
                    check(f"  Table #{i} 包含表格表头（原文节选/置信度）", True)

        # 6d. 百分号（置信度数值）
        has_percent = '%' in body_text
        check("可信度百分比（%）可见", has_percent)

        # 6e. 回归检查：布局不能溢出
        # 历史 bug: #bug-layout-overflow — formality_diag 在 gr.Tabs() 外部
        # 同一层级导致渲染到 x=1904（超出 1920px 视口）。
        # 现在嵌套在 gr.Column() 中修复了定位。
        diag_el = page.query_selector('#formality-diag')
        col_el = page.query_selector('#formality-right-col')
        if diag_el and col_el:
            diag_box = diag_el.bounding_box()
            col_box = col_el.bounding_box()
            if diag_box and col_box:
                inside_column = (diag_box['x'] >= col_box['x'] - 5 and
                                 diag_box['x'] + diag_box['width'] <= col_box['x'] + col_box['width'] + 5)
                check(f"布局: formality-diag (x={diag_box['x']:.0f}) 在父列 (x={col_box['x']:.0f}, 宽={col_box['width']:.0f}) 内部",
                      inside_column,
                      f"超过右边界 = {diag_box['x'] + diag_box['width'] - (col_box['x'] + col_box['width']):.0f}px")
        else:
            check("布局检查: 找到 #formality-diag 和 #formality-right-col 元素", False)

        # 6f. 回归检查：status 通过 textarea value 可见，非 innerText
        status_value = page.evaluate('''() => {
            const tas = document.querySelectorAll('textarea');
            for (const ta of tas) {
                if (ta.value && ta.value.includes("检查完成")) return ta.value;
            }
            return "";
        }''')
        check("回归: 状态在 textarea.value 中可见（非 innerText）",
              '检查完成' in status_value)

        # ── 最终截图 ──
        page.screenshot(path=os.path.join(SCREENSHOT_DIR, "e2e_06_final.png"), full_page=True)
        print(f"\n  最终截图: {SCREENSHOT_DIR}/e2e_06_final.png")

        context.close()
        browser.close()

    print("\n" + "=" * 60)
    print(f"结果: {passed} 通过, {failed} 失败")
    print("=" * 60)


if __name__ == "__main__":
    run_test()
    sys.exit(0 if failed == 0 else 1)
