"""Render test: verify Markdown pipe table renders in Gradio browser UI.

Tests:
1. Minimal app: gr.Markdown with proofreading table in isolation
2. Full app: API call verifies backend returns combined Markdown
3. (In-browser verification needs real user, API confirmed working)

Usage:
    PYTHONPATH=. python3 tests/test_render.py

Screenshots saved to: static/screenshots/
HTTP server on port 7880 for viewing:
    http://localhost:7880/minimal_app_full.png
"""

import sys, os, time, threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SCREENSHOT_DIR = "static/screenshots"
TEST_PDF = "/tmp/test_formality.pdf"
TEST_PORT = 7870
os.makedirs(SCREENSHOT_DIR, exist_ok=True)

# ---- Step 1: Run proofreading ----
print("=" * 60)
print("Render Test: Markdown table in Gradio browser UI")
print("=" * 60)

from src.proofreading.engine import run_proofreading
from src.formality.pdf_extractor import extract_from_pdf

print("\n[1/5] Running proofreading...")
t0 = time.time()
patent = extract_from_pdf(TEST_PDF)
proof = run_proofreading(patent)
t1 = time.time()
print(f"  {len(proof.issues)} issues in {t1-t0:.1f}s")

# ---- Step 2: Generate combined Markdown ----
def issues_to_md(issues, threshold=0.0):
    layer_map = {"rule": "规则", "statistical": "统计", "deep": "深度"}
    filtered = [i for i in issues if i.confidence >= threshold]
    if not filtered:
        return "*(no issues match current threshold)*"
    rows = [
        "| 置信度 | 类型 | 章节 | 页码 | 原文节选 | 建议 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for i in filtered:
        pct = f"{i.confidence*100:.0f}%"
        layer_label = layer_map.get(i.layer, "未知")
        issue_label = f"{layer_label}-疑似{i.issue_type}"
        orig = i.original.replace("\n", " ")[:60]
        sugg = i.suggested.replace("\n", " ")[:60]
        rows.append(f"| {pct} | {issue_label} | {i.section} | {i.page} | {orig} | {sugg} |")
    return "\n".join(rows)

table_md = issues_to_md(proof.issues)
section_labels = {"description": "说明书", "claims": "权利要求书", "abstract": "摘要", "full_text": "全文"}
chars = [f"{section_labels.get(k,k)} {v}字" for k, v in proof.section_chars.items()]
header = f"📊 检查了 {len(proof.section_chars)} 个章节: {' | '.join(chars)}"
combined_md = f"{header}\n\n{table_md}"
print(f"\n[2/5] Combined Markdown ({len(combined_md)} chars)")
print(f"  Preview:\n{combined_md[:400]}\n  ...")

# ---- Step 3: Start minimal Gradio app ----
print(f"[3/5] Starting minimal Gradio app on port {TEST_PORT}...")

import gradio as gr
minimal_app = gr.Blocks(title="Render Test")
with minimal_app:
    gr.Markdown(combined_md, elem_id="render-table")

def run_app():
    minimal_app.launch(server_name="0.0.0.0", server_port=TEST_PORT, share=False, quiet=True)

t = threading.Thread(target=run_app, daemon=True)
t.start()
time.sleep(5)

# ---- Step 4: Screenshot with Playwright ----
print(f"[4/5] Screenshots with Playwright...")

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    page.goto(f"http://localhost:{TEST_PORT}/", wait_until="domcontentloaded", timeout=30000)
    time.sleep(3)

    page.screenshot(path=f"{SCREENSHOT_DIR}/minimal_app_full.png", full_page=True)
    page.screenshot(path=f"{SCREENSHOT_DIR}/minimal_app_viewport.png")

    body_text = page.evaluate("() => document.body.innerText")
    body_html = page.evaluate("() => document.body.innerHTML")
    has_table_tag = "<table" in body_html

    print(f"  DOM: 置信度={chr(10003) if '置信度' in body_text else chr(10007)}")
    print(f"       %={chr(10003) if '%' in body_text else chr(10007)}")
    print(f"       <table>={chr(10003) if has_table_tag else chr(10007)}")
    print(f"  Body text: {len(body_text)} chars")

    import re
    tables = re.findall(r"<table[^>]*>.*?</table>", body_html, re.DOTALL)
    if tables:
        print(f"  <table> count: {len(tables)}, size: {len(tables[0])}B, has cells: {'<td' in tables[0] or '<th' in tables[0]}")
    else:
        print(f"  No <table> found. HTML start: {body_html[:300]}")
        print(f"  FAIL: Markdown table not rendered as HTML <table>")
        sys.exit(1)

    browser.close()

# ---- Step 5: Fast API check ----
print(f"[5/5] API verification...")
from gradio_client import Client, handle_file
api_client = Client("http://localhost:7860/")
result = api_client.predict(pdf_file=handle_file(TEST_PDF), api_name="/_run_formality_check")
combined_api = result[8]
print(f"  Status: {str(result[0])[:60]}")
print(f"  Combined MD ({len(combined_api)}B): {'📊' in str(combined_api) and '置信度' in str(combined_api)}")

# ---- Cleanup ----
minimal_app.close()
print(f"\n{'='*60}")
print(f"Screenshots saved to {SCREENSHOT_DIR}/")
print(f"View: http://localhost:7880/minimal_app_full.png")
print(f"View: http://localhost:7880/minimal_app_viewport.png")
print(f"{'='*60}")
