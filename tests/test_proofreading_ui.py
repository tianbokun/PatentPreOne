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

    check(f"Result is a tuple of {len(result)} elements", len(result) >= 14,
          f"Got {len(result)} elements: {[type(r).__name__ for r in result]}")

    status = result[0]
    diag_md = result[8]
    proof_html = result[9]

    check("Status shows completion",
          "检查完成" in str(status) or "通过" in str(status), str(status))

    check("Diagnostic header is present",
          bool(diag_md) and "📊" in str(diag_md),
          f"Got: {str(diag_md)[:100] if diag_md else 'EMPTY'}")

    check("Proofreading HTML result is a string",
          isinstance(proof_html, str) and len(proof_html) > 0,
          f"Type: {type(proof_html).__name__}, len: {len(str(proof_html))}")

    check("HTML table contains '置信度'",
          "置信度" in str(proof_html),
          f"Got: {str(proof_html)[:100]}")

    check("HTML table has rows",
          "<tr>" in str(proof_html),
          f"Got: {str(proof_html)[:100]}")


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

    check("Filter result is a tuple of 2", len(filter_result) == 2,
          f"Got {len(filter_result)} elements")
    diag, filter_data = filter_result

    check("Filter returns diagnostic text", bool(diag),
          f"Got: {str(diag)[:100] if diag else 'EMPTY'}")
    check("Filter HTML is a string", isinstance(filter_data, str),
          f"Type: {type(filter_data).__name__}")

    check("Filter HTML contains '置信度'", "置信度" in str(filter_data),
          f"Got: {str(filter_data)[:100] if filter_data else 'EMPTY'}")


def test_on_proof_select():
    """Verify the Dataframe has data for select interaction."""
    print("\n[Test 3] On proof select - Dataframe structure check")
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
        proof_html = result[9]
    except Exception as e:
        check("Initial run for HTML test", False, str(e))
        return

    check("Proofreading HTML result is a non-empty string",
          isinstance(proof_html, str) and len(proof_html) > 0,
          f"Type: {type(proof_html).__name__}, len: {len(str(proof_html))}")

    check("HTML contains '置信度' header",
          "置信度" in str(proof_html),
          f"Got: {str(proof_html)[:100]}")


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
