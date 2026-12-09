CREATE TABLE IF NOT EXISTS lighting.ai_alerts (
    alert_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant_id uuid NOT NULL,
    site_id uuid NOT NULL,
    asset_id uuid NOT NULL,
    source_message_id text NOT NULL,
    correlation_id uuid NOT NULL,
    fault_code text NOT NULL CHECK (fault_code IN ('F01','F02','F03','F04')),
    severity text NOT NULL CHECK (severity IN ('CRITICAL','HIGH','WARNING','INFO')),
    message text NOT NULL,
    anomaly_score double precision,
    reasons jsonb NOT NULL DEFAULT '[]'::jsonb,
    source_time timestamptz,
    received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    details jsonb NOT NULL DEFAULT '{}'::jsonb,
    FOREIGN KEY (tenant_id,site_id,asset_id) REFERENCES lighting.assets(tenant_id,site_id,asset_id),
    UNIQUE (tenant_id,site_id,asset_id,source_message_id,fault_code)
);
CREATE INDEX IF NOT EXISTS ai_alerts_recent_idx
    ON lighting.ai_alerts (tenant_id,site_id,received_at DESC);
