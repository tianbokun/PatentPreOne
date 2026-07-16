"""Test PDF highlight rendering with a real patent PDF and full pipeline."""
import sys, os, re, base64
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import fitz
from src.proofreading.engine import run_proofreading
from src.formality.pdf_extractor import extract_from_pdf, render_pdf_pages_html


def main():
    # Use the real test PDF from earlier confirmed working
    pdf = "/home/user/桌面/26318781111046827545-7812167049688.pdf"
    if not os.path.exists(pdf):
        print("❌ Test PDF not found")
        return False

    print(f"=== Direct highlight test ===")
    
    # Step 1: Create mock issues with real text from the PDF
    doc = fitz.open(pdf)
    page = doc[0]
    text = page.get_text()
    doc.close()
    
    lines = [l.strip() for l in text.split('\n') if l.strip()]
    snippet = lines[0] if lines else ""
    print(f"Using snippet: {repr(snippet)}")
    
    # Create mock issue dict
    issue_dicts = [{"page": 1, "original": snippet}]
    
    # Step 2: Render with highlight
    html = render_pdf_pages_html(pdf, scale=1.2, issues=issue_dicts)
    print(f"HTML generated: {len(html)} chars")
    
    # Step 3: Extract base64 images
    images = re.findall(r"src=['\"]data:image/png;base64,([^'\"]+)['\"]", html)
    print(f"Images found: {len(images)}")
    
    if not images:
        print("❌ No images in HTML!")
        return False
    
    # Step 4: Save first image and scan for yellow
    b64 = images[0]
    png_bytes = base64.b64decode(b64)
    
    # Write to temp file then open with fitz (which can read PNG)
    tmp = "/tmp/hl_test.png"
    with open(tmp, "wb") as f:
        f.write(png_bytes)
    
    # Open as document (PyMuPDF supports PNG)
    img_doc = fitz.open(tmp)
    img_page = img_doc[0]
    img_pix = img_page.get_pixmap()
    
    print(f"Image: {img_pix.width}x{img_pix.height}")
    
    # Scan for yellow
    yellow_pixels = []
    samples = img_pix.samples
    w, h, n = img_pix.width, img_pix.height, img_pix.n
    
    for y in range(h):
        for x in range(w):
            idx = (y * w + x) * n
            if idx + 3 <= len(samples):
                r, g, b = samples[idx:idx+3]
                if r == 255 and g == 242 and b == 102:
                    yellow_pixels.append((x, y))
                    if len(yellow_pixels) >= 10:
                        break
        if len(yellow_pixels) >= 10:
            break
    
    print(f"Yellow pixels found: {len(yellow_pixels)}")
    if yellow_pixels:
        print(f"First few: {yellow_pixels[:5]}")
        print("\n✅ PASS: Highlights visible in output HTML")
    else:
        print("\n❌ FAIL: No yellow pixels detected in image")
        # Debug: check if the snippet was found
        doc2 = fitz.open(pdf)
        p0 = doc2[0]
        rects = p0.search_for(snippet)
        print(f"search_for: {len(rects)} matches for snippet")
        for r in rects:
            print(f"  Rect: {r}")
        doc2.close()
    
    img_doc.close()
    os.remove(tmp)
    
    return len(yellow_pixels) > 0


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
