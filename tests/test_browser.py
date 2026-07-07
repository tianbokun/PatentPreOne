"""Browser-level test for formality check proofreading display.

Tests with real Chromium that the result table is visible
after clicking "开始检查".

Usage:
    PYTHONPATH=. python3 tests/test_browser.py
"""

import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TEST_PDF = "/tmp/test_formality.pdf"
APP_URL = "http://localhost:7860/"
SCREENSHOT_DIR = "/tmp/formality_test_screenshots"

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
    print("\n[Browser Test] Formality check proofreading display")
    print(f"  App: {APP_URL}")
    print(f"  PDF: {TEST_PDF}")

    from playwright.sync_api import sync_playwright, expect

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

        # 1. Navigate to the app
        try:
            page.goto(APP_URL, wait_until='domcontentloaded', timeout=60000)
            time.sleep(10)
            check("App loads successfully", True)
        except Exception as e:
            check("App loads successfully", False, str(e))
            context.close()
            browser.close()
            return

        # 2. Click Tab 7 (形式缺陷检查)
        try:
            tabs = page.query_selector_all('[role="tab"]')
            tab_found = False
            for t in tabs:
                if '形式缺陷' in t.inner_text():
                    t.click()
                    tab_found = True
                    time.sleep(3)
                    break
            check("Tab 7 found and clicked", tab_found)
        except Exception as e:
            check("Tab 7 found and clicked", False, str(e))
            context.close()
            browser.close()
            return

        page.screenshot(path=f"{SCREENSHOT_DIR}/01_tab7.png", full_page=True)

        # 3. Upload file via input element
        try:
            file_input = page.query_selector('input[type="file"]')
            if file_input:
                file_input.set_input_files(TEST_PDF)
                time.sleep(2)
                check("File upload succeeds", True)
            else:
                check("File upload succeeds", False, "File input not found")
                context.close()
                browser.close()
                return
        except Exception as e:
            check("File upload succeeds", False, str(e))

        page.screenshot(path=f"{SCREENSHOT_DIR}/02_after_upload.png", full_page=True)

        # 4. Check file name is displayed (confirms upload worked)
        body_text = page.evaluate('() => document.body.innerText')
        check("File name visible in page (upload confirmed)",
              'test_formality.pdf' in body_text or '递交合并文档' in body_text)

        # 5. Click 开始检查 button
        try:
            buttons = page.query_selector_all('button')
            btn_found = False
            for b in buttons:
                if '开始检查' in b.inner_text():
                    b.click()
                    btn_found = True
                    break
            check("Button '开始检查' found and clicked", btn_found)
        except Exception as e:
            check("Button '开始检查' found and clicked", False, str(e))
            context.close()
            browser.close()
            return

        # 6. Wait for result status (can take 5+ minutes on slow machine)
        print("  Waiting for check to complete (may take 5+ minutes)...")
        status_ok = False
        try:
            page.wait_for_function(
                '() => document.querySelector("body").innerText.includes("检查完成")',
                timeout=360000,  # 6 minutes
            )
            status_ok = True
        except Exception:
            pass
        
        check("Status shows '检查完成'", status_ok,
              "Check may still be running or timed out")
        
        if not status_ok:
            # Wait a bit more and check again
            print("  Still waiting...")
            time.sleep(60)
            body_text = page.evaluate('() => document.body.innerText')
            if '检查完成' in body_text:
                check("Status shows '检查完成' (after extended wait)", True)
                status_ok = True

        # Take screenshot regardless
        time.sleep(2)
        page.screenshot(path=f"{SCREENSHOT_DIR}/03_after_check.png", full_page=True)

        # 7. Check DOM for proofreading results
        body_text = page.evaluate('() => document.body.innerText')
        body_html = page.evaluate('() => document.body.innerHTML')

        # Diagnostic header
        has_diag = '疑似问题' in body_text
        check("Diagnostic header is visible in page", has_diag)

        # Table header
        has_confidence = '置信度' in body_text
        check("Table header '置信度' is visible in page", has_confidence,
              "This is the minimum requirement - the result table should show")

        # Percentage values (issue confidence)
        has_percent = '%' in body_text
        check("Percentage values (%) visible in page text", has_percent)

        # Check the right column (formality-right-col) specifically
        right_col = page.query_selector('#formality-right-col')
        if right_col:
            right_text = right_col.inner_text()
            check("Right column exists", True)
            check("Right column contains '置信度'", '置信度' in right_text)
            check("Right column contains % values", '%' in right_text)
            # Log what's in right column
            print(f"  Right column text (first 600 chars): {right_text[:600]}")

        # Check for specific table element
        tables = page.query_selector_all('table')
        check(f"Found {len(tables)} <table> elements", len(tables) > 0)
        if tables:
            first_table_html = tables[0].inner_html()
            check("Table has rows (td elements)", '<td' in first_table_html)

        # Take final screenshot
        page.screenshot(path=f"{SCREENSHOT_DIR}/04_final.png", full_page=True)
        print(f"  Screenshots: {SCREENSHOT_DIR}/")

        context.close()
        browser.close()


if __name__ == "__main__":
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)

    if not os.path.exists(TEST_PDF):
        print("Test PDF not found. Copying from available PDFs...")
        import glob, shutil
        pdfs = (glob.glob("/tmp/gradio/**/*.pdf", recursive=True)
                or glob.glob("/home/user/**/*.pdf", recursive=True))
        if pdfs:
            shutil.copy2(pdfs[0], TEST_PDF)
            print(f"  Copied {pdfs[0]} -> {TEST_PDF}")
        else:
            print("  No PDFs found - tests will fail")

    print("=" * 60)
    print("Formality Check Browser Test (Chromium)")
    print("=" * 60)

    run_test()

    print("\n" + "=" * 60)
    print(f"Results: {passed} passed, {failed} failed")
    print("=" * 60)
    sys.exit(0 if failed == 0 else 1)
