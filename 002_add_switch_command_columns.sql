-- Add explicit command type and relay target to the durable outbox.
-- Existing rows remain DIM commands through the default value.
ALTER TABLE lighting.staging_commands
    ADD COLUMN IF NOT EXISTS action text NOT NULL DEFAULT 'DIM';

ALTER TABLE lighting.staging_commands
    ADD COLUMN IF NOT EXISTS switch_on boolean;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'staging_commands_action_check'
          AND conrelid = 'lighting.staging_commands'::regclass
    ) THEN
        ALTER TABLE lighting.staging_commands
            ADD CONSTRAINT staging_commands_action_check
            CHECK (action IN ('DIM', 'SWITCH'));
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'staging_commands_switch_payload_check'
          AND conrelid = 'lighting.staging_commands'::regclass
    ) THEN
        ALTER TABLE lighting.staging_commands
            ADD CONSTRAINT staging_commands_switch_payload_check
            CHECK (
                (action = 'DIM' AND switch_on IS NULL)
                OR
                (action = 'SWITCH' AND switch_on IS NOT NULL)
            );
    END IF;
END
$$;
