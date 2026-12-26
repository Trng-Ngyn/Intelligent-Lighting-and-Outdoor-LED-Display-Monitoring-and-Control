"""SCRUM-61. Local production bundle + Vite proxy + real API + disposable PostgreSQL.

Uses tests/w5/conftest.py only. No staging URLs, MQTT dispatcher or real devices.
Run with RUN_W8_FE=1 after npm ci && npm run build in src/frontend/pccom-frontend.
"""

import os
import shutil
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_W8_FE") != "1", reason="Opt-in W8 FE browser tests"
)
FE = Path(__file__).resolve().parents[2] / "src/frontend/pccom-frontend"


def loopback_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def local_services(main):
    import uvicorn

    api_port = loopback_port()
    web_port = loopback_port()
    while web_port == api_port:
        web_port = loopback_port()
    backend = f"http://127.0.0.1:{api_port}"
    origin = f"http://127.0.0.1:{web_port}"
    server = uvicorn.Server(
        uvicorn.Config(main.app, host="127.0.0.1", port=api_port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    vite = subprocess.Popen(
        [
            shutil.which("node"),
            "node_modules/vite/bin/vite.js",
            "preview",
            "--host",
            "127.0.0.1",
            "--port",
            str(web_port),
            "--strictPort",
        ],
        cwd=FE,
        env={**os.environ, "STAGING_PROXY_TARGET": backend},
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(150):
            try:
                with urlopen(origin, timeout=1) as response:
                    if response.status == 200 and server.started:
                        break
            except OSError:
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError("Cannot start local Vite / API")
        yield origin
    finally:
        vite.terminate()
        vite.wait(timeout=10)
        server.should_exit = True
        thread.join(timeout=10)


def seed(db):
    from test_ingestion import store
    from test_w7_staging_api import LIGHT_ID, SITE_ID, TENANT_ID

    from ingestion.publish_demo import encode, packet, topic_for
    from ingestion.worker import Delivery

    now = datetime.now(UTC)
    batch = []
    for i, age in enumerate((120, 60, 1), start=1):
        data = packet("lighting", uuid4(), i, now - timedelta(seconds=age), i * 0.5, 60)
        batch.append(Delivery(topic_for("lighting"), encode(data)))
    assert store(db).save_batch(batch) == (3, 0, 0)
    for i, severity in enumerate(("CRITICAL", "HIGH", "WARNING", "INFO"), start=1):
        db.execute(
            """
            INSERT INTO lighting.ai_alerts
                (tenant_id, site_id, asset_id, source_message_id, correlation_id, fault_code,
                 severity, message, source_time, details)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,now(),'{"taxonomy":"at06-v1"}'::jsonb)
        """,
            (
                TENANT_ID,
                SITE_ID,
                LIGHT_ID,
                f"w8-{i}",
                uuid4(),
                f"F0{i}",
                severity,
                f"Kiểm thử F0{i}",
            ),
        )


def test_w8_browser(db, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from playwright.sync_api import expect, sync_playwright
    from test_w7_staging_api import _provision_rbac_users

    from staging_api import main
    from staging_api.security_utils import totp_code

    assert db.info.host == "127.0.0.1" and db.info.dbname == "postgres"
    assert (FE / "dist/index.html").exists()
    monkeypatch.setattr(main.dispatcher, "start", lambda: None)
    monkeypatch.setattr(main.dispatcher, "stop", lambda: None)
    with TestClient(main.app) as client:
        users = _provision_rbac_users(client)
        preflight = client.options(
            "/api/v1/emergency/broadcast",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type,x-tenant-id,x-site-id,idempotency-key",
            },
        )
        assert preflight.status_code == 200
        assert (
            preflight.headers["access-control-allow-origin"] == "http://localhost:5173"
        )
    seed(db)
    errors, warnings, requests = [], [], []
    with local_services(main) as origin, sync_playwright() as pw:
        chromium = os.getenv("CHROMIUM_PATH")
        browser = pw.chromium.launch(executable_path=chromium, headless=True)
        page = browser.new_page(
            viewport={"width": 1440, "height": 1020}, timezone_id="Asia/Ho_Chi_Minh"
        )
        page.set_default_timeout(8000)
        expect.set_options(timeout=8500)
        # Keep the test local even for the map. The two assets, status and coordinates are from the API.
        tile = '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#23364d"/></svg>'

        def route(r):
            url = r.request.url
            if url in {origin + "/test-1.png", origin + "/test-2.png"}:
                # Serve two existing local UI captures as the playlist's image fixtures.
                picture = "energy" if url.endswith("2.png") else "alerts"
                r.fulfill(path=tmp_path / f"{picture}.png", content_type="image/png")
            elif url.startswith(origin + "/"):
                r.continue_()
            elif url.startswith("https://tile.openstreetmap.org/"):
                r.fulfill(body=tile, content_type="image/svg+xml")
            else:
                errors.append("External request blocked")
                r.abort()

        page.route("**/*", route)
        page.on("pageerror", lambda e: errors.append(str(e.stack or e)[:500]))
        page.on(
            "console",
            lambda m: (
                (errors if m.type == "error" else warnings).append(m.text[:180])
                if m.type in ("error", "warning")
                else None
            ),
        )

        def log_response(res):
            if "/api/" in res.url:
                path = res.url.split("?")[0].split("/api/v1/")[-1]
                requests.append((res.request.method, path, res.status))
                if res.status >= 400:
                    errors.append(f"{path}: HTTP {res.status}")

        page.on("response", log_response)

        def button(text):
            return page.get_by_role("button", name=text, exact=True)

        def label(text):
            return page.get_by_label(text, exact=True)

        def goto(path):
            link = page.locator(f'aside a[href="/{path}"]')
            link.click()
            expect(link).to_have_attribute("aria-current", "page")

        def signin(role):
            label("Tài khoản").fill(role.lower())
            label("Mật khẩu").fill(users[role]["password"])
            button("Đăng nhập").click()
            expect(button("Đăng xuất")).to_be_visible()
            expect(page.locator(".top .good")).to_be_visible()

        def logout():
            with page.expect_response("**/api/v1/auth/logout") as response:
                button("Đăng xuất").click()
            assert response.value.ok
            expect(button("Đăng nhập")).to_be_visible()

        def snapshot(name):
            # Wait for the new route to lay out before measuring the document.
            page.evaluate(
                "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))"
            )
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"
            ), name
            page.screenshot(path=tmp_path / f"{name}.png", full_page=True)

        def select_content():
            goto("led")
            page.locator(".playlist-item").filter(
                has_text="Playlist tuần 8"
            ).first.click()

        def status(text):
            expect(page.locator(".led-layout .section-title .badge")).to_have_text(text)

        def cancel():
            button("Hủy phát khẩn cấp").click()
            label("Lý do hủy").fill("Kết thúc diễn tập cục bộ")
            button("Xác nhận hủy phát khẩn cấp").click()
            expect(page.locator(".emergency-banner")).to_have_count(0)
            expect(button("⚠ Kích hoạt phát khẩn cấp")).to_be_enabled()

        try:
            page.goto(origin)
            signin("CONTENT_AUTHOR")
            goto("gis")
            expect(page.locator("tbody .online")).to_have_count(1)
            expect(page.locator("tbody .offline")).to_have_count(1)
            expect(page.locator(".leaflet-overlay-pane svg path")).to_have_count(3)
            snapshot("gis-online")
            db.execute("""UPDATE lighting.telemetry_lighting
                SET details=jsonb_set(details,'{metrics,driver_fault_code}',
                '{"quality":"measured","value":"E01"}'::jsonb)""")
            expect(page.locator("tbody .degraded")).to_have_count(1)
            label("Trạng thái").select_option("degraded")
            expect(page.locator("tbody tr")).to_have_count(1)
            expect(page.locator("tbody")).to_contain_text("E01")
            snapshot("gis")
            goto("alerts")
            expect(page.locator("tbody tr")).to_have_count(4)
            expect(page.locator(".badge.high")).to_have_text("Cao")
            assert page.locator(".fault-grid .big").all_text_contents() == ["1"] * 4
            snapshot("alerts")
            goto("energy")
            expect(page.locator(".recharts-wrapper")).to_have_count(2)
            expect(page.get_by_text("0.003 kWh", exact=True)).to_be_visible()
            snapshot("energy")
            goto("led")
            button("+ Tạo nội dung").click()
            label("Tiêu đề").fill("Playlist tuần 8")
            button("+ Thêm tệp").click()
            for i in (1, 2):
                label(f"Tên mục {i}").fill(f"Mục phát {i}")
                label(f"Đường dẫn media {i}").fill(f"{origin}/test-{i}.png")
                page.get_by_role("combobox", name=f"Định dạng {i}").select_option(
                    "image/png"
                )
            button("Lên").last.click()
            now = datetime.now(UTC) + timedelta(hours=7)
            label("Bắt đầu").fill(
                (now - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M")
            )
            label("Kết thúc").fill(
                (now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
            )
            page.get_by_label("Mã bản quyền", exact=False).fill("DEMO-LOCAL-ONLY")
            snapshot("playlist-create")
            button("Tạo bản nháp").click()
            status("Bản nháp")
            expect(
                page.get_by_role("combobox", name="Danh sách phát")
                .locator("option")
                .first
            ).to_contain_text("Mục phát 2")
            button("Tải bản xem trước").first.click()
            preview = page.locator(".led-frame img").first
            expect(preview).to_have_attribute("src", origin + "/test-2.png")
            expect(preview).to_be_visible()
            assert preview.evaluate(
                "img => img.decode().then(() => img.naturalWidth > 0)"
            )
            snapshot("playlist-preview")
            button("Kiểm tra kỹ thuật").click()
            expect(page.locator(".validation .good")).to_be_visible()
            button("Gửi duyệt").click()
            button("Xác nhận gửi duyệt").click()
            status("Chờ duyệt")
            expect(button("Duyệt")).to_be_disabled()
            snapshot("review")
            logout()
            signin("CONTENT_APPROVER")
            select_content()
            button("Từ chối").click()
            page.locator(".inline-panel textarea").fill("Chỉnh nội dung")
            button("Xác nhận từ chối").click()
            status("Bản nháp")
            logout()
            signin("CONTENT_AUTHOR")
            select_content()
            button("Sửa").click()
            label("Mô tả").fill("Đã chỉnh sửa")
            button("Lưu thay đổi").click()
            status("Bản nháp")
            button("Gửi duyệt").click()
            button("Xác nhận gửi duyệt").click()
            status("Chờ duyệt")
            logout()
            signin("CONTENT_APPROVER")
            select_content()
            button("Duyệt").click()
            button("Xác nhận duyệt").click()
            status("Đã duyệt")
            expect(button("Xuất bản / lập lịch")).to_be_disabled()
            logout()
            signin("CONTENT_PUBLISHER")
            select_content()
            button("Xuất bản / lập lịch").click()
            label("Lập lịch bắt đầu").check()
            page.locator(".inline-panel input[type=datetime-local]").fill(
                (now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M")
            )
            button("Lập lịch xuất bản").click()
            status("Đã lên lịch")
            snapshot("scheduled")
            button("Thu hồi").click()
            page.locator(".inline-panel textarea").fill("Thu hồi để kiểm thử")
            button("Xác nhận thu hồi").click()
            status("Đã thu hồi")
            logout()
            signin("OPERATOR")
            goto("emergency")
            for method in ("totp", "dual"):
                button("⚠ Kích hoạt phát khẩn cấp").click()
                label("Tiêu đề cảnh báo").fill("Diễn tập nội bộ")
                page.get_by_label("Thông điệp hiển thị", exact=False).fill(
                    "Kiểm thử trên máy cục bộ"
                )
                label("Lý do / căn cứ ra lệnh").fill("Kiểm thử tính năng phát khẩn cấp")
                label("Cơ quan / người có thẩm quyền ra lệnh").fill("Nhóm thử nghiệm")
                page.get_by_role("checkbox", name="W5_LED_001").check()
                page.get_by_role("combobox", name="Phương thức xác thực").select_option(
                    method
                )
                if method == "totp":
                    snapshot("emergency-form")
                    code = totp_code(users["OPERATOR"]["mfa_secret"])
                    label("Mã TOTP 6 chữ số").fill(code[:3] + " " + code[3:])
                else:
                    label("Tài khoản xác nhận").fill("content_approver")
                    label("Mật khẩu xác nhận").fill(
                        users["CONTENT_APPROVER"]["password"]
                    )
                page.get_by_role("checkbox", name="Tôi xác nhận").check()
                button("PHÁT KHẨN CẤP NGAY").click()
                expect(page.locator(".emergency-active")).to_be_visible()
                expect(page.locator(".countdown-large")).to_contain_text(":")
                expect(page.locator(".emergency-active tbody")).to_contain_text(
                    "W5_LED_001"
                )
                snapshot("broadcast-" + method)
                cancel()
            goto("diagnostics")
            button("Chạy kiểm tra").click()
            expect(page.locator("textarea.report")).to_be_visible()
            assert (
                page.locator("tbody tr td:nth-child(3)").all_text_contents()
                == ["200"] * 6
            )
            snapshot("diagnostics")
            logout()
            signin("AUDITOR")
            goto("audit")
            button("Kiểm tra toàn vẹn").click()
            expect(page.get_by_role("status")).to_contain_text("Nhật ký hợp lệ")
            expect(page.locator("tbody tr").first).to_be_visible()
            snapshot("audit")
            page.set_viewport_size({"width": 390, "height": 844})
            for path in ("gis", "alerts", "energy", "led", "emergency", "audit"):
                goto(path)
                expect(page.locator("main section").first).to_be_visible()
                if path == "gis":
                    expect(
                        page.locator(".leaflet-overlay-pane svg path")
                    ).to_have_count(3)
                    expect(page.locator("tbody tr")).to_have_count(2)
                if path == "alerts":
                    expect(page.locator("tbody tr")).to_have_count(4)
                if path == "energy":
                    expect(page.locator(".recharts-wrapper")).to_have_count(2)
                if path == "led":
                    label("Hiện nội dung đã kết thúc").check()
                    select_content()
                    status("Đã thu hồi")
                    expect(page.locator(".validation .good")).to_be_visible()
                    expect(
                        page.get_by_text("revoked", exact=True).first
                    ).to_be_visible()
                if path == "audit":
                    expect(page.locator("tbody tr").first).to_be_visible()
                snapshot("mobile-" + path)
            assert not errors, errors
            print(
                f"E2E HTTP={len(requests)} console/page/HTTP errors={len(errors)} warnings={len(warnings)}"
            )
            print("WARN", sorted(set(warnings))[:3])
            print(
                "E2E local: GIS, F01-F04, kWh, LED preview, reject/edit, approve, schedule, revoke, "
                "TOTP, dual control, cancel, diagnostics, audit, mobile, CORS preflight"
            )
        except Exception:
            print("Stage ", page.url, "last calls", requests[-6:])
            print("Browser errors", errors[:6])
            print(
                "Browser notices",
                page.locator("[role=alert], .bad").all_text_contents()[-3:],
            )
            print("Screenshot directory", tmp_path)
            raise
        finally:
            browser.close()
