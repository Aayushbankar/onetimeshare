"""
capture_real_run.py - Automated browser automation to capture real screenshots & telemetry
"""

import os
import time
import shutil
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:5000"
OUTPUT_DIR = "/mnt/work/projects/onetimeshare/docs/images/real_run"
ARTIFACT_IMG_DIR = "/home/legion/.gemini/antigravity-cli/brain/7be928c6-d55a-4e11-884b-1bf241194dd5/images"

os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(ARTIFACT_IMG_DIR, exist_ok=True)

# Create a sample secret file
SAMPLE_FILE = "/tmp/confidential_production_secrets.txt"
with open(SAMPLE_FILE, "w") as f:
    f.write("PROD_DATABASE_URL=postgresql://admin:TopSecretKey2026@db.internal:5432/main\n")
    f.write("AWS_S3_VAULT_KEY=AKIAIOSFODNN7EXAMPLE_CHACHA20\n")
    f.write("CIPHER_MODE=ChaCha20Poly1305_Streaming_AEAD\n")
    f.write("ATOMIC_DESTRUCTION=Enabled_On_Stream_Termination\n")

print("Launching Chromium via Playwright...")
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path="/usr/bin/chromium", headless=True)
    context = browser.new_context(viewport={"width": 1280, "height": 850}, device_scale_factor=1.5)
    page = context.new_page()

    # 1. Home Page
    print("Navigating to Home Page...")
    page.goto(f"{BASE_URL}/")
    page.wait_for_selector("#drop-zone")
    time.sleep(1)
    p1 = os.path.join(OUTPUT_DIR, "01_home_page.png")
    page.screenshot(path=p1)
    print("Captured 01_home_page.png")

    # 2. Select file and upload
    print("Selecting file and uploading...")
    page.set_input_files("#file-input", SAMPLE_FILE)
    page.wait_for_selector("#file-name")
    time.sleep(0.5)

    # Click upload
    page.click("#upload-btn")
    page.wait_for_selector("#success-section:not(.hidden)", timeout=10000)
    time.sleep(1)

    p2 = os.path.join(OUTPUT_DIR, "02_upload_success.png")
    page.screenshot(path=p2)
    print("Captured 02_upload_success.png")

    # Extract one-time download link
    share_link = page.input_value("#share-link")
    print(f"Generated One-Time Link: {share_link}")

    # 3. Recipient Download Page
    print("Navigating to recipient download page...")
    page.goto(share_link)
    page.wait_for_selector(".download-ready")
    time.sleep(1)

    p3 = os.path.join(OUTPUT_DIR, "03_download_page.png")
    page.screenshot(path=p3)
    print("Captured 03_download_page.png")

    # 4. Trigger download & burn
    print("Triggering download and atomic burn...")
    with page.expect_download() as download_info:
        page.click("a.btn.btn-primary")
    download = download_info.value
    download_path = f"/tmp/downloaded_{download.suggested_filename}"
    download.save_as(download_path)
    print(f"File downloaded to {download_path}")

    # Verify content decrypted matches
    with open(download_path, "r") as f:
        downloaded_content = f.read()
    print("Decrypted Content Verified:", "PROD_DATABASE_URL" in downloaded_content)

    # Navigate to the same link again -> Must show 410 GONE
    print("Re-visiting burned link to demonstrate 410 GONE...")
    page.goto(share_link)
    time.sleep(1)
    p4 = os.path.join(OUTPUT_DIR, "04_atomic_burn_verification.png")
    page.screenshot(path=p4)
    print("Captured 04_atomic_burn_verification.png")

    # 5. Admin Login
    print("Logging into Admin Dashboard...")
    page.goto(f"{BASE_URL}/admin/login")
    page.fill("#username", "admin")
    page.fill("#password", "AdminSecret123!")
    page.click("button[type='submit']")
    page.wait_for_selector(".admin-dashboard")
    time.sleep(1)

    p5 = os.path.join(OUTPUT_DIR, "05_admin_dashboard.png")
    page.screenshot(path=p5)
    print("Captured 05_admin_dashboard.png")

    # 6. FaaS Telemetry & Cgroups Monitor
    print("Navigating to FaaS Telemetry Monitor...")
    page.goto(f"{BASE_URL}/admin/telemetry")
    page.wait_for_selector("#btn-run-benchmark")
    time.sleep(1)

    # Run Benchmark
    print("Clicking Real-Time Comparative Benchmark...")
    page.click("#btn-run-benchmark")
    # Wait for benchmark to complete
    page.wait_for_selector("#benchmark-status:has-text('Benchmark complete')", timeout=15000)
    time.sleep(2.5)  # Wait for page reload

    p6 = os.path.join(OUTPUT_DIR, "06_faas_telemetry_live.png")
    page.screenshot(path=p6)
    print("Captured 06_faas_telemetry_live.png")

    browser.close()

# Copy all images to artifact directory for embedding
for img_name in os.listdir(OUTPUT_DIR):
    if img_name.endswith(".png"):
        src = os.path.join(OUTPUT_DIR, img_name)
        dst = os.path.join(ARTIFACT_IMG_DIR, img_name)
        shutil.copyfile(src, dst)
        print(f"Copied {img_name} -> {dst}")

print("\n🎉 ALL SCREENSHOTS SUCCESSFULLY CAPTURED AND COPIED!")
