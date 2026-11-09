-- 01_schema.sql
-- Optical Network Simulator Database Schema
-- Database: qot_paper

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Drop existing tables if re-initializing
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
    type VARCHAR(20) NOT NULL CHECK (type IN ('och', 'oms')),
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
    type VARCHAR(20) NOT NULL CHECK (type IN ('och', 'oms')),
    length NUMERIC(10, 2) NOT NULL DEFAULT 0.00,
    bitmap NUMERIC(120, 0) NOT NULL DEFAULT (POWER(2::NUMERIC, 384) - 1),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_length_positive CHECK (length >= 0),
    CONSTRAINT chk_bitmap_positive CHECK (bitmap >= 0)
);

-- Indices for performance
CREATE INDEX idx_endpoints_device_id ON device_endpoints(device_id);
CREATE INDEX idx_endpoints_type ON device_endpoints(type);
CREATE INDEX idx_links_src_uuid ON links(src_uuid);
CREATE INDEX idx_links_dst_uuid ON links(dst_uuid);
CREATE INDEX idx_links_type ON links(type);
