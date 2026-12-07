CREATE INDEX IF NOT EXISTS staging_commands_latest_sent
    ON lighting.staging_commands (tenant_id,site_id,asset_id,created_at DESC)
    WHERE sent_at IS NOT NULL;

CREATE OR REPLACE VIEW lighting.ai_command_context AS
    SELECT tenant_id,site_id,asset_id,command_id,brightness,state,ack_at,expires_at,created_at
    FROM lighting.staging_commands
    WHERE sent_at IS NOT NULL;
