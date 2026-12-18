-- SCRUM-59. Parameters are passed via psql, quoted as literals.
-- All output is JSON Lines. No DDL, manual refresh, or data changes here.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL TIME ZONE 'UTC';
SET LOCAL statement_timeout = '120s';
SET LOCAL lock_timeout = '3s';
SET LOCAL search_path = pg_catalog, public;
SET LOCAL jit = off;
SELECT :'lo'::timestamptz AS lo, :'hi'::timestamptz AS hi,
       coalesce(nullif(:'clock','')::timestamptz,transaction_timestamp()) AS asof
\gset

SELECT json_build_object('section','database','data',json_build_object(
  'postgres',current_setting('server_version'),
  'timescaledb',(SELECT extversion FROM pg_extension WHERE extname='timescaledb'),
  'read_only',current_setting('transaction_read_only'),
  'in_recovery',pg_is_in_recovery(), 'as_of',:'asof'::timestamptz,
  'db_bytes',pg_database_size(current_database()),
  'ai_unique',EXISTS (SELECT FROM pg_constraint WHERE conrelid='lighting.ai_alerts'::regclass
      AND contype='u' AND pg_get_constraintdef(oid) =
      'UNIQUE (tenant_id, site_id, asset_id, source_message_id, fault_code)'),
  'dlq_all_sites',(SELECT count(*) FROM lighting.ingestion_dlq
      WHERE received_time > :'lo' AND received_time <= :'hi'),
  'conflicting_id_all_sites',(SELECT count(*) FROM lighting.ingestion_dlq
      WHERE received_time > :'lo' AND received_time <= :'hi'
        AND reason LIKE 'message_id reused%'),
  'uncommissioned',(SELECT count(*) FROM lighting.assets
      WHERE kind IN ('lighting','led') AND commissioned_at IS NULL)
));

WITH catalog AS (
 SELECT h.hypertable_name AS target,h.num_chunks,h.compression_enabled,
        h.hypertable_schema AS s,h.hypertable_name AS n
 FROM timescaledb_information.hypertables h
 WHERE h.hypertable_schema='lighting' AND h.hypertable_name IN ('telemetry_lighting','telemetry_led')
 UNION ALL
 SELECT view_name,NULL,NULL,materialization_hypertable_schema,materialization_hypertable_name
 FROM timescaledb_information.continuous_aggregates
 WHERE view_schema='lighting' AND view_name ~ '^energy_(lighting|led)_(hourly|daily|monthly)$'
), policies AS (
 SELECT c.target,c.num_chunks,c.compression_enabled,j.proc_name AS job,j.scheduled,
        j.schedule_interval::text AS every_interval,s.last_run_status,s.last_successful_finish,
        s.total_failures,j.config->>'drop_after' AS drop_after,
        j.config->>'start_offset' AS refresh_lookback
 FROM catalog c LEFT JOIN timescaledb_information.jobs j
 ON (c.s,c.n)=(j.hypertable_schema,j.hypertable_name)
 OR (j.hypertable_schema='lighting' AND c.target=j.hypertable_name)
 LEFT JOIN timescaledb_information.job_stats s ON s.job_id=j.job_id
)
SELECT json_build_object('section','policies','data',row_to_json(p))
FROM policies p ORDER BY target,job;

-- Source timestamps are interval ends. G1's 1 us offset includes exactly HH:00
-- in the preceding hour. A null/uncertain reading is never treated as 0 Wh.
WITH raw AS (
 SELECT tenant_id,site_id,asset_id,kind,source_time,energy_interval_start,
        energy_interval_wh,clock_quality,metric_quality
 FROM lighting.telemetry_lighting WHERE source_time > :'lo' AND source_time <= :'hi'
 UNION ALL
 SELECT tenant_id,site_id,asset_id,kind,source_time,energy_interval_start,
        energy_interval_wh,clock_quality,metric_quality
 FROM lighting.telemetry_led WHERE source_time > :'lo' AND source_time <= :'hi'
), v AS (
 SELECT *,time_bucket('1 hour'::interval,source_time,'1 microsecond'::interval) AS bucket,
        metric_quality->>'energy_interval_wh' AS q,
        CASE WHEN clock_quality='synced'
              AND metric_quality->>'energy_interval_wh' IN ('measured','estimated')
             THEN energy_interval_wh END AS wh
 FROM raw
), intervals AS (
 SELECT *,max(source_time) FILTER (WHERE wh IS NOT NULL) OVER (
   PARTITION BY tenant_id,site_id,kind,asset_id,bucket ORDER BY energy_interval_start,source_time
   ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prev_end
 FROM v
), hr AS (
 SELECT tenant_id,site_id,asset_id,kind,bucket,count(*) AS samples,
        count(wh) AS valid_samples,count(*)-count(wh) AS excluded,
        count(*) FILTER (WHERE wh IS NOT NULL AND energy_interval_start < bucket - interval '1 microsecond') AS crosses_hour,
        sum(extract(epoch FROM source_time-energy_interval_start))
            FILTER (WHERE wh IS NOT NULL) AS interval_s,
        count(*) FILTER (WHERE wh IS NOT NULL AND energy_interval_start<prev_end) AS overlap_count,
        sum(wh) FILTER (WHERE q='measured') AS measured_wh,
        sum(wh) FILTER (WHERE q='estimated') AS estimated_wh,sum(wh) AS raw_wh
 FROM intervals GROUP BY 1,2,3,4,5
), agg AS (
 SELECT tenant_id,site_id,asset_id,'lighting' AS kind,bucket,energy_wh
 FROM lighting.energy_lighting_hourly WHERE bucket > :'lo' AND bucket <= :'hi'
 UNION ALL
 SELECT tenant_id,site_id,asset_id,'led',bucket,energy_wh
 FROM lighting.energy_led_hourly WHERE bucket > :'lo' AND bucket <= :'hi'
), combined AS (
 SELECT tenant_id,site_id,asset_id,kind,bucket-interval '1 microsecond' AS hour_utc,
        samples,valid_samples,excluded,crosses_hour,interval_s,overlap_count,measured_wh,estimated_wh,raw_wh,
        round(raw_wh/1000,9) AS kwh,energy_wh AS aggregate_wh,
        CASE WHEN raw_wh IS NULL AND energy_wh IS NULL THEN 'NO_VALID_ENERGY'
             WHEN raw_wh=energy_wh THEN 'MATCH' ELSE 'MISMATCH' END AS result
 FROM hr FULL JOIN agg USING(tenant_id,site_id,asset_id,kind,bucket)
)
SELECT json_build_object('section','energy','data',row_to_json(c))
FROM combined c ORDER BY tenant_id,site_id,kind,asset_id,hour_utc;

-- Count occupied heartbeat slots, not just row count. Bursts cannot fill a gap.
-- The denominator includes commissioned assets with zero telemetry.
WITH a AS (
 SELECT x.tenant_id,x.site_id,x.asset_id,x.kind,x.heartbeat_s,x.commissioned_at,x.retired_at,
        x.energy_mode,b.is_demo,b.device_code IS NOT NULL AS bound,
        greatest(x.commissioned_at,:'lo'::timestamptz) AS t0,
        least(coalesce(x.retired_at,:'hi'::timestamptz),:'hi'::timestamptz) AS t1
 FROM lighting.assets x LEFT JOIN lighting.ingestion_bindings b
 USING(tenant_id,site_id,asset_id,device_id,kind)
 WHERE x.kind IN ('lighting','led') AND x.commissioned_at < :'hi'
   AND (x.retired_at IS NULL OR x.retired_at > :'lo')
), data AS (
 SELECT tenant_id,site_id,asset_id,kind,message_id,source_time,received_time,
        clock_quality,metric_quality,details->>'energy_derivation' AS derivation
 FROM lighting.telemetry_lighting WHERE source_time > :'lo' AND source_time <= :'hi'
 UNION ALL
 SELECT tenant_id,site_id,asset_id,kind,message_id,source_time,received_time,
        clock_quality,metric_quality,details->>'energy_derivation'
 FROM lighting.telemetry_led WHERE source_time > :'lo' AND source_time <= :'hi'
), checked AS (
 SELECT d.*,a.t0,a.t1,a.heartbeat_s,
        (r.message_id IS NULL OR r.source_time<>d.source_time) AS bad_receipt,
        max(d.source_time) OVER (PARTITION BY d.tenant_id,d.site_id,d.asset_id
             ORDER BY d.received_time GROUPS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS prior_source
 FROM data d LEFT JOIN a USING(tenant_id,site_id,asset_id,kind)
 LEFT JOIN lighting.ingestion_receipts r USING(tenant_id,site_id,asset_id,message_id)
), counts AS (
 SELECT tenant_id,site_id,asset_id,kind,count(*) AS stored,
        count(DISTINCT message_id) AS unique_ids,
        count(*)-count(DISTINCT message_id) AS duplicate_rows,
        count(*) FILTER (WHERE bad_receipt) AS bad_receipts,
        count(*) FILTER (WHERE t0 IS NULL OR source_time<=t0 OR source_time>t1) AS outside_active,
        count(*) FILTER (WHERE clock_quality<>'synced') AS uncertain_clock,
        count(*) FILTER (WHERE received_time-source_time > interval '180 seconds') AS delay_gt180,
        count(*) FILTER (WHERE source_time-received_time > interval '60 seconds') AS future_gt60,
        count(*) FILTER (WHERE source_time<prior_source) AS out_of_order,
        count(*) FILTER (WHERE EXISTS (SELECT 1 FROM jsonb_each_text(metric_quality) m
                         WHERE m.value IN ('invalid','stuck','unavailable'))) AS flagged_rows,
        count(*) FILTER (WHERE derivation='baseline_or_reset_gap') AS counter_gaps,
        count(DISTINCT ceil(extract(epoch FROM source_time-t0)/heartbeat_s))
            FILTER (WHERE source_time>t0 AND source_time<=t1 AND clock_quality='synced'
                    AND source_time<=received_time+interval '60 seconds'
                    AND source_time<=t0+floor(extract(epoch FROM t1-t0)/heartbeat_s)
                                         * heartbeat_s * interval '1 second') AS covered
 FROM checked GROUP BY 1,2,3,4
), rc AS (
 SELECT r.tenant_id,r.site_id,r.asset_id,x.kind,count(*) AS receipts,
        count(*) FILTER (WHERE d.message_id IS NULL) AS receipts_without_data
 FROM lighting.ingestion_receipts r
 LEFT JOIN lighting.assets x USING(tenant_id,site_id,asset_id)
 LEFT JOIN (SELECT DISTINCT tenant_id,site_id,asset_id,message_id,source_time FROM data) d
 USING(tenant_id,site_id,asset_id,message_id,source_time)
 WHERE r.source_time > :'lo' AND r.source_time <= :'hi' GROUP BY 1,2,3,4
), contacts AS (
 SELECT tenant_id,site_id,asset_id,kind,received_time FROM lighting.telemetry_lighting
 WHERE received_time > :'lo' AND received_time <= :'hi'
 UNION ALL
 SELECT tenant_id,site_id,asset_id,kind,received_time FROM lighting.telemetry_led
 WHERE received_time > :'lo' AND received_time <= :'hi'
), carry AS (
 -- A 200 s gap split 100/100 at midnight must still be visible. Keep this
 -- indicator separate from gaps clipped at the daily boundaries.
 SELECT a.tenant_id,a.site_id,a.asset_id,a.kind,
        extract(epoch FROM t0 - coalesce(prev.rx,commissioned_at)) AS carry_in_s
 FROM a LEFT JOIN LATERAL (
    SELECT max(rx) AS rx FROM (
      SELECT max(received_time) AS rx FROM lighting.telemetry_lighting t
      WHERE a.kind='lighting' AND (t.tenant_id,t.site_id,t.asset_id)=(a.tenant_id,a.site_id,a.asset_id)
        AND t.received_time>=a.commissioned_at AND t.received_time<=a.t0
      UNION ALL
      SELECT max(received_time) FROM lighting.telemetry_led t
      WHERE a.kind='led' AND (t.tenant_id,t.site_id,t.asset_id)=(a.tenant_id,a.site_id,a.asset_id)
        AND t.received_time>=a.commissioned_at AND t.received_time<=a.t0
    ) q
 ) prev ON true
), points AS (
 SELECT tenant_id,site_id,asset_id,kind,t0,t1 AS contact FROM a
 UNION ALL
 SELECT tenant_id,site_id,asset_id,kind,t0,received_time
 FROM contacts JOIN a USING(tenant_id,site_id,asset_id,kind)
 WHERE received_time > t0 AND received_time <= t1
), spans AS (
 SELECT tenant_id,site_id,asset_id,kind,contact,t0,extract(epoch FROM contact-lag(contact,1,t0)
        OVER (PARTITION BY tenant_id,site_id,asset_id,kind ORDER BY contact)) AS gap_s
 FROM points
), gaps AS (
 SELECT tenant_id,site_id,asset_id,kind,max(gap_s) AS max_gap_in_window_s,
        count(*) FILTER (WHERE gap_s>180) AS gaps_gt180,
        extract(epoch FROM min(contact)-min(t0)) AS first_gap_s
 FROM spans GROUP BY 1,2,3,4
), result AS (
 SELECT tenant_id,site_id,asset_id,kind,is_demo,bound,energy_mode,heartbeat_s,
        t0 AS active_start,t1 AS active_end,
        floor(extract(epoch FROM t1-t0)/heartbeat_s)::bigint AS expected,
        mod(extract(epoch FROM t1-t0),heartbeat_s) AS partial_s,
        coalesce(covered,0) AS covered,coalesce(stored,0) AS stored,
        coalesce(unique_ids,0) AS unique_ids,coalesce(duplicate_rows,0) AS duplicate_rows,
        coalesce(receipts,0) AS receipts,coalesce(bad_receipts,0) AS bad_receipts,
        coalesce(receipts_without_data,0) AS receipts_without_data,
        coalesce(outside_active,0) AS outside_active,coalesce(uncertain_clock,0) AS uncertain_clock,
        coalesce(delay_gt180,0) AS delay_gt180,coalesce(future_gt60,0) AS future_gt60,
        coalesce(out_of_order,0) AS out_of_order,coalesce(flagged_rows,0) AS flagged_rows,
        coalesce(counter_gaps,0) AS counter_gaps, max_gap_in_window_s, gaps_gt180,
        carry_in_s, (carry_in_s>0 AND carry_in_s+first_gap_s>180) AS cross_boundary_stale
 FROM a FULL JOIN counts USING(tenant_id,site_id,asset_id,kind)
 FULL JOIN rc USING(tenant_id,site_id,asset_id,kind)
 LEFT JOIN gaps USING(tenant_id,site_id,asset_id,kind)
 LEFT JOIN carry USING(tenant_id,site_id,asset_id,kind)
)
SELECT json_build_object('section','quality','data',row_to_json(r))
FROM result r ORDER BY tenant_id,site_id,kind,asset_id;

-- Snapshot freshness is independent of historical energy boundaries. Keep
-- silent devices and distinguish missing first contact from old messages.
WITH last_seen AS (
 SELECT a.tenant_id,a.site_id,a.asset_id,a.kind,a.heartbeat_s,b.is_demo,
        a.commissioned_at,t.received_time AS last_received,t.source_time AS last_source,
        extract(epoch FROM :'asof'::timestamptz-coalesce(t.received_time,a.commissioned_at)) AS silence_s,
        extract(epoch FROM :'asof'::timestamptz-t.source_time) AS source_age_s
 FROM lighting.assets a LEFT JOIN lighting.ingestion_bindings b USING(tenant_id,site_id,asset_id)
 LEFT JOIN LATERAL (
    SELECT * FROM (
     SELECT received_time,source_time FROM lighting.telemetry_lighting t
     WHERE a.kind='lighting' AND (t.tenant_id,t.site_id,t.asset_id)=(a.tenant_id,a.site_id,a.asset_id)
       AND received_time>=a.commissioned_at AND received_time<=:'asof'
     UNION ALL
     SELECT received_time,source_time FROM lighting.telemetry_led t
     WHERE a.kind='led' AND (t.tenant_id,t.site_id,t.asset_id)=(a.tenant_id,a.site_id,a.asset_id)
       AND received_time>=a.commissioned_at AND received_time<=:'asof'
    ) x ORDER BY received_time DESC,source_time DESC LIMIT 1
 ) t ON true
 WHERE a.kind IN ('lighting','led') AND a.commissioned_at<=:'asof'
 AND (a.retired_at IS NULL OR a.retired_at>:'asof')
), fresh AS (
 SELECT *,silence_s>180 AS stale_180,
        CASE WHEN last_received IS NULL THEN 'NEVER_SEEN'
             WHEN silence_s>180 THEN 'STALE'
             WHEN source_age_s>180 THEN 'OLD_SOURCE'
             WHEN source_age_s < -60 THEN 'FUTURE_SOURCE'
             ELSE 'FRESH' END AS status
 FROM last_seen
)
SELECT json_build_object('section','freshness','data',row_to_json(f))
FROM fresh f ORDER BY tenant_id,site_id,kind,asset_id;

-- A source can legitimately trigger multiple codes. F04 may refer to a
-- previous day's last contact. Without a match here, investigate the prior window.
WITH ids AS (
 SELECT tenant_id,site_id,asset_id,message_id,details->>'source_message_id' AS original
 FROM lighting.telemetry_lighting WHERE source_time > :'lo' AND source_time <= :'hi'
 UNION ALL
 SELECT tenant_id,site_id,asset_id,message_id,details->>'source_message_id'
 FROM lighting.telemetry_led WHERE source_time > :'lo' AND source_time <= :'hi'
), lookup AS (
 SELECT tenant_id,site_id,asset_id,message_id::text AS source_message_id FROM ids
 UNION SELECT tenant_id,site_id,asset_id,original FROM ids WHERE original IS NOT NULL
), alerts AS (
 SELECT e.tenant_id,e.site_id,e.asset_id,e.fault_code,count(*) AS n,
        count(*)-count(DISTINCT e.source_message_id) AS duplicate_pairs,
        count(l.source_message_id) AS linked,
        count(*)-count(l.source_message_id) AS unresolved_in_window,
        min(e.received_at) AS first_received,max(e.received_at) AS last_received
 FROM lighting.ai_alerts e LEFT JOIN lookup l USING(tenant_id,site_id,asset_id,source_message_id)
 WHERE e.received_at > :'lo' AND e.received_at <= :'hi' GROUP BY 1,2,3,4
)
SELECT json_build_object('section','alerts','data',row_to_json(z))
FROM alerts z ORDER BY tenant_id,site_id,asset_id,fault_code;
COMMIT;
