-- 01_schema.sql
-- Optical Network Simulator Database Schema
-- Database: qot_paper

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Drop existing tables if re-initializing
DROP TABLE IF EXISTS media_channel_counters CASCADE;
DROP TABLE IF EXISTS channel_paths CASCADE;
DROP TABLE IF EXISTS media_channels CASCADE;
DROP TABLE IF EXISTS links CASCADE;
DROP TABLE IF EXISTS device_endpoints CASCADE;
DROP TABLE IF EXISTS devices CASCADE;

-- 1. Device Table
CREATE TABLE devices (
    uuid UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(100) NOT NULL,
    type VARCHAR(50) NOT NULL,
    model VARCHAR(50) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 2. Device Endpoints Table
CREATE TABLE device_endpoints (
    uuid UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    device_id UUID NOT NULL REFERENCES devices(uuid) ON DELETE CASCADE,
    name VARCHAR(50) NOT NULL,
    type VARCHAR(20) NOT NULL CHECK (type IN ('och', 'oms', 'add-drop', 'client', 'line', 'multiplex', 'ingress', 'egress')),
    enabled BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_device_endpoint UNIQUE (device_id, name)
);

-- 3. Links Table
-- Bitmap is a positive integer representing 384 FSUs in C-band.
-- Default value is 2^384 - 1 (39402006196394479212279040100143613805079739270465446667948293404245721771497210611414266254884915640806627990306815)
CREATE TABLE links (
    uuid UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(100) NOT NULL,
    src_uuid UUID NOT NULL REFERENCES device_endpoints(uuid) ON DELETE RESTRICT,
    dst_uuid UUID NOT NULL REFERENCES device_endpoints(uuid) ON DELETE RESTRICT,
    type VARCHAR(20) NOT NULL CHECK (type IN ('och', 'oms', 'add-drop', 'client', 'line', 'multiplex', 'optical-line')),
    length NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    bitmap NUMERIC(120, 0) NOT NULL DEFAULT (POWER(2::NUMERIC, 384) - 1),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_length_positive CHECK (length >= 0),
    CONSTRAINT chk_bitmap_positive CHECK (bitmap >= 0)
);

-- 4. Media Channels Table
CREATE TABLE media_channels (
    uuid UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(100) NOT NULL,
    source VARCHAR(150) NOT NULL,
    destination VARCHAR(150) NOT NULL,
    bitrate NUMERIC(16, 2) NOT NULL CHECK (bitrate > 0),
    slots INTEGER NOT NULL CHECK (slots >= 0),
    bandwidth NUMERIC(16, 2) NOT NULL CHECK (bandwidth >= 0),
    channel_aggregated INTEGER NOT NULL DEFAULT 1 CHECK (channel_aggregated >= 1),
    status VARCHAR(20) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'failed')),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- 5. Channel Paths Table
CREATE TABLE channel_paths (
    uuid UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    channel_id UUID NOT NULL REFERENCES media_channels(uuid) ON DELETE CASCADE,
    source VARCHAR(150) NOT NULL,
    destination VARCHAR(150) NOT NULL,
    path TEXT[] NOT NULL,
    slots INTEGER NOT NULL CHECK (slots > 0),
    starting_index INTEGER NOT NULL CHECK (starting_index >= 0),
    required_gsnr NUMERIC(6, 2) NOT NULL,
    calculated_gsnr NUMERIC(6, 2) NOT NULL,
    central_frequency NUMERIC(20, 4) NOT NULL CHECK (central_frequency > 0),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- Indices for performance
CREATE INDEX idx_endpoints_device_id ON device_endpoints(device_id);
CREATE INDEX idx_endpoints_type ON device_endpoints(type);
CREATE INDEX idx_links_src_uuid ON links(src_uuid);
CREATE INDEX idx_links_dst_uuid ON links(dst_uuid);
CREATE INDEX idx_links_type ON links(type);
CREATE INDEX idx_media_channels_status ON media_channels(status);
CREATE INDEX idx_channel_paths_channel_id ON channel_paths(channel_id);

-- 6. Live Telemetry Counter Table (1-row fast lookup)
CREATE TABLE media_channel_counters (
    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    active_count BIGINT NOT NULL DEFAULT 0,
    inactive_count BIGINT NOT NULL DEFAULT 0,
    failed_count BIGINT NOT NULL DEFAULT 0,
    active_bitrate_gbps NUMERIC(20, 2) NOT NULL DEFAULT 0.00
);
INSERT INTO media_channel_counters (id) VALUES (1);

-- Telemetry LISTEN/NOTIFY triggers
CREATE OR REPLACE FUNCTION notify_telemetry_update()
RETURNS trigger AS $$
BEGIN
    PERFORM pg_notify('telemetry_update', TG_TABLE_NAME);
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_links_telemetry
AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON links
FOR EACH STATEMENT EXECUTE FUNCTION notify_telemetry_update();

CREATE TRIGGER trg_media_channels_telemetry
AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON media_channels
FOR EACH STATEMENT EXECUTE FUNCTION notify_telemetry_update();
