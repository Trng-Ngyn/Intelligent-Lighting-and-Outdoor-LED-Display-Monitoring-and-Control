import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import Badge from "../assets/components/Badge";

type AiAlert = {
  alert_id: number;
  asset_id: string;
  asset_code: string;
  source_message_id: string;
  fault_code: "F01" | "F02" | "F03" | "F04";
  severity: "CRITICAL" | "HIGH" | "WARNING" | "INFO";
  message: string;
  fault_name?: string;
  anomaly_score: number | null;
  source_time: string | null;
  received_at: string;
};

const faultNames: Record<AiAlert["fault_code"], string> = {
  F01: "Mất nguồn hoặc hỏng driver",
  F02: "Kẹt trạng thái dimming",
  F03: "Quá nhiệt kéo dài",
  F04: "Mất kết nối telemetry",
};

function formatTime(value: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("vi-VN");
}

export default function AiAlertsLivePanel() {
  const [username, setUsername] = useState("staging-operator");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState("");
  const [alerts, setAlerts] = useState<AiAlert[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [connected, setConnected] = useState(false);

  const loadAlerts = useCallback(async (accessToken: string) => {
    const response = await fetch("/api/v1/console/ai-alerts?limit=100", {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    if (!response.ok) {
      throw new Error(response.status === 401 ? "Phiên đăng nhập hết hạn hoặc thông tin không hợp lệ." : `Backend trả HTTP ${response.status}.`);
    }
    const body = await response.json();
    setAlerts(Array.isArray(body.items) ? body.items : []);
    setConnected(true);
  }, []);

  // Refresh the authenticated alert feed periodically while this panel is connected.
  useEffect(() => {
    if (!token) return;
    let active = true;
    const timer = window.setInterval(() => {
      void loadAlerts(token).catch((reason) => {
        if (!active) return;
        setConnected(false);
        setError(reason instanceof Error ? reason.message : "Không thể làm mới cảnh báo AI.");
      });
    }, 15000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [token, loadAlerts]);

  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/v1/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      if (!response.ok) throw new Error("Đăng nhập Staging thất bại. Kiểm tra tài khoản/mật khẩu do nhóm cấp.");
      const body = await response.json();
      const accessToken = String(body.access_token || "");
      if (!accessToken) throw new Error("Backend không trả access token.");
      await loadAlerts(accessToken);
      setToken(accessToken);
      setPassword("");
    } catch (reason) {
      setConnected(false);
      setError(reason instanceof Error ? reason.message : "Không kết nối được Backend.");
    } finally {
      setBusy(false);
    }
  }

  async function refresh() {
    if (!token) return;
    setBusy(true);
    setError("");
    try {
      await loadAlerts(token);
    } catch (reason) {
      setConnected(false);
      setToken("");
      setError(reason instanceof Error ? reason.message : "Không tải được cảnh báo AI.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel ai-live-panel" aria-label="Cảnh báo AI từ Backend Staging">
      <div className="panel-heading ai-live-heading">
        <div>
          <h2>Cảnh báo AI trực tiếp · F01–F04</h2>
          <p className="muted">Cảnh báo theo bộ mã AT 06, đọc trực tiếp từ Backend Staging.</p>
        </div>
        <Badge tone={connected ? "green" : "amber"}>{connected ? "Đã kết nối Backend" : "Chưa kết nối"}</Badge>
      </div>
      {!token ? (
        <form className="ai-live-login" onSubmit={connect}>
          <label>Tài khoản Staging<input value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" required /></label>
          <label>Mật khẩu Staging<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required /></label>
          <button className="btn btn--primary" disabled={busy}>{busy ? "Đang kết nối…" : "Đăng nhập & tải cảnh báo"}</button>
        </form>
      ) : (
        <div className="ai-live-toolbar">
          <span className="muted">Đã tải {alerts.length} cảnh báo gần nhất.</span>
          <button className="btn" onClick={refresh} disabled={busy}>{busy ? "Đang tải…" : "Làm mới"}</button>
        </div>
      )}
      {error && <p className="ai-live-error" role="alert">{error}</p>}
      {connected && (
        <div className="table-scroll ai-live-table-wrap">
          <table className="alarm-table ai-live-table">
            <thead><tr><th>Mã lỗi</th><th>Thiết bị</th><th>Mô tả</th><th>Mức độ</th><th>Thời gian nhận</th></tr></thead>
            <tbody>
              {alerts.map((alert) => (
                <tr key={alert.alert_id}>
                  <td><strong>{alert.fault_code}</strong><small>{alert.fault_name || faultNames[alert.fault_code]}</small></td>
                  <td>{alert.asset_code}</td>
                  <td>{alert.message}</td>
                  <td><Badge tone={alert.severity === "CRITICAL" ? "red" : "amber"}>{alert.severity}</Badge></td>
                  <td>{formatTime(alert.received_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!alerts.length && <p className="empty-state">Backend chưa ghi nhận cảnh báo AT 06 gần đây.</p>}
        </div>
      )}
      <small className="muted">Tự động làm mới mỗi 15 giây. Mật khẩu không được lưu ở trình duyệt; access token chỉ được giữ trong bộ nhớ của trang này.</small>
    </section>
  );
}
