"""Integration test for proofreading UI (formality check Tab 7).

Tests that after clicking "开始检查", the Dataframe shows issues.

Usage:
    PYTHONPATH=. python3 tests/test_proofreading_ui.py
"""

import sys, os, json, time, traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TEST_PDF = "/tmp/test_formality.pdf"
APP_URL = "http://localhost:7860/"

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


def test_via_gradio_client():
    """Test the formality check via Gradio client API."""
    print("\n[Test 1] Gradio client integration test")
    from gradio_client import Client, handle_file

    if not os.path.exists(TEST_PDF):
        check(f"Test PDF exists at {TEST_PDF}", False, f"File not found")
        return

    try:
        client = Client(APP_URL)
        print(f"  Connected to {APP_URL}")
    except Exception as e:
        check(f"Connect to Gradio app", False, str(e))
        return

    print("  Calling /_run_formality_check...")
    try:
        result = client.predict(
            pdf_file=handle_file(TEST_PDF),
            api_name="/_run_formality_check",
        )
    except Exception as e:
        check("/_run_formality_check call succeeds", False, traceback.format_exc())
        return

    check(f"Result is a tuple of {len(result)} elements", len(result) >= 10,
          f"Got {len(result)} elements: {[type(r).__name__ for r in result]}")
    if len(result) < 10:
        return

    status = result[0]
    combined_md = result[8]

    check("Status shows completion",
          "检查完成" in str(status) or "通过" in str(status), str(status))

    check("Combined Markdown has diagnostic header",
          bool(combined_md) and "📊" in str(combined_md),
          f"Got: {str(combined_md)[:100] if combined_md else 'EMPTY'}")

    check("Combined Markdown is a non-empty string",
          isinstance(combined_md, str) and len(combined_md) > 0,
          f"Type: {type(combined_md).__name__}, len: {len(str(combined_md))}")

    check("Markdown table has header '置信度'",
          "置信度" in str(combined_md),
          f"Got: {str(combined_md)[:100]}")

    check("Markdown table has pipe separator row",
          "|---" in str(combined_md) or ":---" in str(combined_md),
          f"Got: {str(combined_md)[:100]}")


def test_filter_proofreading():
    """Test threshold filtering of proofreading results."""
    print("\n[Test 2] Filter proofreading via slider endpoint")
    from gradio_client import Client, handle_file

    try:
        client = Client(APP_URL)
    except Exception as e:
        check("Connect to Gradio app", False, str(e))
        return

    try:
        result = client.predict(
            pdf_file=handle_file(TEST_PDF),
            api_name="/_run_formality_check",
        )
        check("Initial run succeeds for filter test", bool(result), "")
    except Exception as e:
        check("Initial run for filter test", False, str(e))
        return

    try:
        filter_result = client.predict(
            threshold=0.0,
            api_name="/_filter_proofreading",
        )
    except Exception as e:
        check("Filter call succeeds", False, traceback.format_exc())
        return

    check("Filter result is a non-empty string",
          isinstance(filter_result, str) and len(filter_result) > 0,
          f"Type: {type(filter_result).__name__}, len: {len(str(filter_result))}")

    check("Filter Markdown contains '置信度'", "置信度" in str(filter_result),
          f"Got: {str(filter_result)[:100] if filter_result else 'EMPTY'}")


def test_on_proof_select():
    """Verify combined Markdown contains both header and table."""
    print("\n[Test 3] Combined Markdown has header + table")
    from gradio_client import Client, handle_file

    try:
        client = Client(APP_URL)
    except Exception as e:
        check("Connect to Gradio app", False, str(e))
        return

    try:
        result = client.predict(
            pdf_file=handle_file(TEST_PDF),
            api_name="/_run_formality_check",
        )
        combined_md = result[8]
    except Exception as e:
        check("Initial run for combined test", False, str(e))
        return

    check("Combined Markdown is a non-empty string",
          isinstance(combined_md, str) and len(combined_md) > 0,
          f"Type: {type(combined_md).__name__}, len: {len(str(combined_md))}")

    check("Combined contains header '📊'", "📊" in str(combined_md),
          f"Got: {str(combined_md)[:100]}")

    check("Combined contains table header '置信度'", "置信度" in str(combined_md),
          f"Got: {str(combined_md)[:100]}")


if __name__ == "__main__":
    print("=" * 60)
    print("Proofreading UI Integration Tests")
    print("=" * 60)
    print(f"App URL: {APP_URL}")
    print(f"Test PDF: {TEST_PDF}")

    if not os.path.exists(TEST_PDF):
        print(f"\nTest PDF not found. Attempting to create...")
        import glob
        pdfs = (glob.glob("/tmp/gradio/**/*.pdf", recursive=True)
                or glob.glob("/home/user/**/*.pdf", recursive=True))
        if pdfs:
            import shutil
            shutil.copy2(pdfs[0], TEST_PDF)
            print(f"  Copied {pdfs[0]} -> {TEST_PDF}")
        else:
            print("  No PDFs found - tests will fail")

    test_via_gradio_client()
    test_filter_proofreading()
    test_on_proof_select()

    print("\n" + "=" * 60)
    print(f"Results: {passed} passed, {failed} failed")
    print("=" * 60)
    sys.exit(0 if failed == 0 else 1)
