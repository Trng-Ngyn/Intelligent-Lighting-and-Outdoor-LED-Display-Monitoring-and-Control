-- Week 07 Backend: Multi-tier LED Content Approval Workflow,
-- Emergency Broadcast Override (2FA + automatic TTL expiry),
-- Multi-user RBAC, Tamper-Evident Audit Trail, and Extended Dimming Controls.

BEGIN;

-- 1. Multi-user accounts and TOTP MFA secrets for RBAC & 2-layer Emergency Auth (SEC 02).
CREATE TABLE IF NOT EXISTS lighting.users (
    user_id uuid PRIMARY KEY,
    username text NOT NULL UNIQUE CHECK (btrim(username) <> ''),
    display_name text NOT NULL CHECK (btrim(display_name) <> ''),
    password_hash text NOT NULL CHECK (btrim(password_hash) <> ''),
    mfa_secret text,
    mfa_enabled boolean NOT NULL DEFAULT false,
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- 2. Extend lighting.staging_commands for full OpenAPI 3.0.3 Dimming metadata (LGT 02, CTL 01).
ALTER TABLE lighting.staging_commands
    ADD COLUMN IF NOT EXISTS priority text NOT NULL DEFAULT 'operator';
ALTER TABLE lighting.staging_commands
    ADD COLUMN IF NOT EXISTS approval_ref uuid;
ALTER TABLE lighting.staging_commands
    ADD COLUMN IF NOT EXISTS policy_version text NOT NULL DEFAULT 'v1.0';
ALTER TABLE lighting.staging_commands
    ADD COLUMN IF NOT EXISTS requested_reason text;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'staging_commands_priority_check'
          AND conrelid = 'lighting.staging_commands'::regclass
    ) THEN
        ALTER TABLE lighting.staging_commands
            ADD CONSTRAINT staging_commands_priority_check
            CHECK (priority IN ('schedule', 'operator', 'approved_override', 'emergency'));
    END IF;
END $$;

-- 3. LED Content & Playlist aggregate with multi-tier approval state machine (DSP 02-04, PUB 01-04).
CREATE TABLE IF NOT EXISTS lighting.led_contents (
    content_id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL,
    site_id uuid NOT NULL,
    title text NOT NULL CHECK (btrim(title) <> ''),
    description text NOT NULL DEFAULT '',
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    status text NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'review', 'approved', 'scheduled', 'active', 'expired', 'revoked', 'failed')),
    author_id uuid NOT NULL,
    media_uri text NOT NULL CHECK (btrim(media_uri) <> ''),
    media_type text NOT NULL CHECK (btrim(media_type) <> ''),
    file_size_bytes bigint NOT NULL DEFAULT 1048576 CHECK (file_size_bytes > 0),
    width_px integer NOT NULL DEFAULT 1920 CHECK (width_px > 0),
    height_px integer NOT NULL DEFAULT 1080 CHECK (height_px > 0),
    duration_sec integer NOT NULL DEFAULT 15 CHECK (duration_sec > 0),
    playlist_items jsonb NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(playlist_items) = 'array'),
    content_hash text NOT NULL CHECK (char_length(content_hash) = 64),
    manifest_digest text NOT NULL CHECK (char_length(manifest_digest) = 64),
    target_ids jsonb NOT NULL CHECK (jsonb_typeof(target_ids) = 'array' AND jsonb_array_length(target_ids) > 0),
    start_at timestamptz NOT NULL,
    end_at timestamptz NOT NULL,
    time_zone text NOT NULL DEFAULT 'Asia/Ho_Chi_Minh' CHECK (btrim(time_zone) <> ''),
    brightness_policy_id text NOT NULL DEFAULT 'default-outdoor-cap',
    fallback_policy_id text NOT NULL DEFAULT 'default-safe-fallback',
    content_rights_reference text,
    malware_scan_status text NOT NULL DEFAULT 'pending'
        CHECK (malware_scan_status IN ('pending', 'clean', 'infected', 'error')),
    validation_status text NOT NULL DEFAULT 'pending'
        CHECK (validation_status IN ('pending', 'passed', 'failed')),
    validation_result jsonb,
    validated_at timestamptz,
    approved_by uuid,
    approved_at timestamptz,
    active_approval_id uuid,
    approved_manifest_digest text,
    revocation_version integer NOT NULL DEFAULT 0 CHECK (revocation_version >= 0),
    last_rejection_reason text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (end_at > start_at),
    -- DSP 03 hard invariant: an author can NEVER self-approve their own content.
    CHECK (approved_by IS NULL OR approved_by <> author_id)
);

CREATE INDEX IF NOT EXISTS led_contents_scope_status_idx
    ON lighting.led_contents (tenant_id, site_id, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS led_contents_expiry_idx
    ON lighting.led_contents (end_at)
    WHERE status IN ('draft', 'review', 'approved', 'scheduled', 'active');

-- 4. Independent Approval Ledger bound to content version & manifest digest (DSP 03, PUB 01).
CREATE TABLE IF NOT EXISTS lighting.led_approvals (
    approval_id uuid PRIMARY KEY,
    content_id uuid NOT NULL REFERENCES lighting.led_contents (content_id),
    tenant_id uuid NOT NULL,
    site_id uuid NOT NULL,
    content_version integer NOT NULL CHECK (content_version >= 1),
    content_hash text NOT NULL CHECK (char_length(content_hash) = 64),
    manifest_digest text NOT NULL CHECK (char_length(manifest_digest) = 64),
    author_id uuid NOT NULL,
    approver_id uuid,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'invalidated')),
    note text,
    comment text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    decided_at timestamptz,
    CHECK (approver_id IS NULL OR approver_id <> author_id)
);

CREATE INDEX IF NOT EXISTS led_approvals_content_idx
    ON lighting.led_approvals (content_id, created_at DESC);
CREATE INDEX IF NOT EXISTS led_approvals_scope_status_idx
    ON lighting.led_approvals (tenant_id, site_id, status, created_at DESC);

-- 5. Signed Content Manifest Publications & Per-Target Delivery State (DSP 04, PUB 01-04).
CREATE TABLE IF NOT EXISTS lighting.led_publications (
    publication_id uuid PRIMARY KEY,
    content_id uuid NOT NULL REFERENCES lighting.led_contents (content_id),
    approval_id uuid NOT NULL REFERENCES lighting.led_approvals (approval_id),
    tenant_id uuid NOT NULL,
    site_id uuid NOT NULL,
    manifest_id uuid NOT NULL UNIQUE,
    content_version integer NOT NULL CHECK (content_version >= 1),
    content_hash text NOT NULL CHECK (char_length(content_hash) = 64),
    manifest_signature text NOT NULL CHECK (char_length(manifest_signature) = 64),
    manifest_json jsonb NOT NULL CHECK (jsonb_typeof(manifest_json) = 'object'),
    schedule_mode text NOT NULL CHECK (schedule_mode IN ('immediate', 'scheduled')),
    requested_start_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    status text NOT NULL DEFAULT 'requested'
        CHECK (status IN ('requested', 'distributing', 'ready', 'active', 'expired', 'revoked', 'failed')),
    publisher_id uuid NOT NULL,
    idempotency_key text,
    note text,
    revoke_reason text,
    revoked_by uuid,
    revoked_at timestamptz,
    requested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    completed_at timestamptz
);

CREATE INDEX IF NOT EXISTS led_publications_content_idx
    ON lighting.led_publications (content_id, requested_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS led_publications_idempotency_idx
    ON lighting.led_publications (tenant_id, site_id, publisher_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS lighting.led_publication_targets (
    publication_id uuid NOT NULL REFERENCES lighting.led_publications (publication_id),
    asset_id uuid NOT NULL,
    command_id uuid,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'transferring', 'ready', 'active', 'revoked', 'expired', 'failed', 'unknown')),
    message text,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (publication_id, asset_id)
);

-- 6. Emergency Broadcast 2-Layer Auth Challenges (SEC 02, DSP 08).
CREATE TABLE IF NOT EXISTS lighting.emergency_challenges (
    challenge_id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL,
    site_id uuid NOT NULL,
    requested_by uuid NOT NULL,
    payload_hash text NOT NULL CHECK (char_length(payload_hash) = 64),
    payload_json jsonb NOT NULL CHECK (jsonb_typeof(payload_json) = 'object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    used_at timestamptz,
    verified_by uuid,
    verification_method text,
    CHECK (expires_at > created_at)
);

CREATE INDEX IF NOT EXISTS emergency_challenges_scope_idx
    ON lighting.emergency_challenges (tenant_id, site_id, expires_at DESC);

-- 7. Emergency Broadcast Overrides with Automatic TTL Expiry & Normal Restore (DSP 07-08, B 08, CTL 03).
CREATE TABLE IF NOT EXISTS lighting.emergency_broadcasts (
    broadcast_id uuid PRIMARY KEY,
    challenge_id uuid REFERENCES lighting.emergency_challenges (challenge_id),
    tenant_id uuid NOT NULL,
    site_id uuid NOT NULL,
    title text NOT NULL CHECK (btrim(title) <> ''),
    message text NOT NULL CHECK (btrim(message) <> ''),
    severity text NOT NULL DEFAULT 'CRITICAL'
        CHECK (severity IN ('CRITICAL', 'HIGH', 'WARNING')),
    priority text NOT NULL DEFAULT 'emergency' CHECK (priority = 'emergency'),
    authority_name text NOT NULL CHECK (btrim(authority_name) <> ''),
    reason text NOT NULL CHECK (btrim(reason) <> ''),
    requested_by uuid NOT NULL,
    verified_by uuid NOT NULL,
    auth_method text NOT NULL
        CHECK (auth_method IN ('totp_mfa', 'dual_control', 'challenge_totp', 'challenge_dual_control')),
    ttl_seconds integer NOT NULL CHECK (ttl_seconds BETWEEN 5 AND 86400),
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'expired', 'cancelled', 'superseded')),
    activated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    ended_at timestamptz,
    ended_by uuid,
    end_reason text,
    idempotency_key text,
    CHECK (expires_at > activated_at)
);

CREATE INDEX IF NOT EXISTS emergency_broadcasts_active_expiry_idx
    ON lighting.emergency_broadcasts (expires_at)
    WHERE status = 'active';
CREATE INDEX IF NOT EXISTS emergency_broadcasts_scope_idx
    ON lighting.emergency_broadcasts (tenant_id, site_id, activated_at DESC);

CREATE TABLE IF NOT EXISTS lighting.emergency_broadcast_targets (
    broadcast_id uuid NOT NULL REFERENCES lighting.emergency_broadcasts (broadcast_id),
    asset_id uuid NOT NULL,
    previous_content_id uuid,
    previous_publication_id uuid,
    previous_manifest_id uuid,
    override_command_id uuid,
    restore_command_id uuid,
    state text NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued', 'sent', 'acknowledged', 'active', 'restored', 'failed', 'expired')),
    sent_at timestamptz,
    ack_at timestamptz,
    restored_at timestamptz,
    reason text,
    PRIMARY KEY (broadcast_id, asset_id)
);

CREATE INDEX IF NOT EXISTS emergency_broadcast_targets_asset_idx
    ON lighting.emergency_broadcast_targets (asset_id, broadcast_id);

-- 8. Durable MQTT 5 Outbox for LED Content, Revocation, Expiry & Emergency Commands.
CREATE TABLE IF NOT EXISTS lighting.led_commands (
    command_id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL,
    site_id uuid NOT NULL,
    asset_id uuid NOT NULL,
    user_id uuid NOT NULL,
    command_type text NOT NULL
        CHECK (command_type IN (
            'activate_manifest',
            'revoke_manifest',
            'expire_manifest',
            'emergency_override',
            'emergency_clear'
        )),
    priority text NOT NULL DEFAULT 'operator'
        CHECK (priority IN ('schedule', 'operator', 'approved_override', 'emergency')),
    reference_id uuid,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    state text NOT NULL DEFAULT 'queued'
        CHECK (state IN ('queued', 'sent', 'acknowledged', 'executed', 'verified', 'rejected', 'expired', 'failed')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    sent_at timestamptz,
    ack_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    attempts integer NOT NULL DEFAULT 0,
    reason text,
    result jsonb,
    FOREIGN KEY (tenant_id, site_id, asset_id) REFERENCES lighting.assets (tenant_id, site_id, asset_id)
);

CREATE INDEX IF NOT EXISTS led_commands_pending_idx
    ON lighting.led_commands (state, expires_at)
    WHERE state IN ('queued', 'sent', 'acknowledged');

-- 9. Append-only, Hash-Chained Tamper-Evident Audit Log (SEC 04, Annex C, TC-12).
CREATE TABLE IF NOT EXISTS lighting.audit_events (
    seq bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    event_id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL,
    site_id uuid,
    category text NOT NULL
        CHECK (category IN ('control', 'publication', 'approval', 'security', 'emergency', 'admin')),
    action text NOT NULL CHECK (btrim(action) <> ''),
    actor_id uuid NOT NULL,
    requested_by uuid,
    approved_by uuid,
    executed_by uuid,
    target text NOT NULL CHECK (btrim(target) <> ''),
    policy_outcome text NOT NULL CHECK (policy_outcome IN ('allowed', 'denied')),
    final_state text,
    reason text,
    correlation_id uuid NOT NULL,
    details jsonb NOT NULL DEFAULT '{}'::jsonb,
    prev_hash text NOT NULL CHECK (char_length(prev_hash) = 64),
    event_hash text NOT NULL CHECK (char_length(event_hash) = 64),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX IF NOT EXISTS audit_events_scope_time_idx
    ON lighting.audit_events (tenant_id, created_at DESC);

CREATE OR REPLACE FUNCTION lighting.prevent_audit_tampering()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Audit log is append-only; UPDATE or DELETE is prohibited (SEC 04)';
END;
$$;

DROP TRIGGER IF EXISTS trg_audit_events_immutable ON lighting.audit_events;
CREATE TRIGGER trg_audit_events_immutable
    BEFORE UPDATE OR DELETE ON lighting.audit_events
    FOR EACH ROW EXECUTE FUNCTION lighting.prevent_audit_tampering();

COMMIT;
