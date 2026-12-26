-- Tablespaces representing logical tiers
CREATE TABLESPACE ts_nvme LOCATION '/var/lib/postgresql/ts_nvme';
CREATE TABLESPACE ts_ssd  LOCATION '/var/lib/postgresql/ts_ssd';
CREATE TABLESPACE ts_hdd  LOCATION '/var/lib/postgresql/ts_hdd';

-- Partitioned table for workload testing
CREATE TABLE events_log (
    id BIGSERIAL,
    partition_key INT NOT NULL,
    payload TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
) PARTITION BY RANGE (partition_key);

CREATE TABLE events_p0 PARTITION OF events_log FOR VALUES FROM (0) TO (25) TABLESPACE ts_hdd;
CREATE TABLE events_p1 PARTITION OF events_log FOR VALUES FROM (25) TO (50) TABLESPACE ts_hdd;
CREATE TABLE events_p2 PARTITION OF events_log FOR VALUES FROM (50) TO (75) TABLESPACE ts_hdd;
CREATE TABLE events_p3 PARTITION OF events_log FOR VALUES FROM (75) TO (100) TABLESPACE ts_hdd;

-- Least-privilege controller role (no superuser, no DROP)
CREATE ROLE ctrl_agent WITH LOGIN PASSWORD 'ctrl_agent_password';
GRANT CONNECT ON DATABASE storage_ctrl TO ctrl_agent;
GRANT USAGE ON SCHEMA public TO ctrl_agent;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO ctrl_agent;
GRANT CREATE ON TABLESPACE ts_nvme, ts_ssd, ts_hdd TO ctrl_agent;
ALTER TABLE events_p0 OWNER TO ctrl_agent;
ALTER TABLE events_p1 OWNER TO ctrl_agent;
ALTER TABLE events_p2 OWNER TO ctrl_agent;
ALTER TABLE events_p3 OWNER TO ctrl_agent;
