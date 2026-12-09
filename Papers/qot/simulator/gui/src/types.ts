export interface HealthStatus {
  healthy: boolean;
  database: string;
  version?: string;
  error?: string;
}

export interface DashboardStats {
  devices_count: number;
  transponders_count: number;
  roadms_count: number;
  endpoints_count: number;
  och_endpoints_count: number;
  oms_endpoints_count: number;
  links_count: number;
  och_links_count: number;
  oms_links_count: number;
}

export interface Device {
  uuid: string;
  name: string;
  type: string;
  model: string;
  och_count: number;
  oms_count: number;
  total_endpoints: number;
}

export interface Link {
  uuid: string;
  name: string;
  link_type: string;
  length: number;
  src_device: string;
  src_endpoint: string;
  dst_device: string;
  dst_endpoint: string;
  available_fsus: number;
  total_fsus: number;
  occupancy_pct: number;
}

export interface DevicesLinksResponse {
  devices: Device[];
  links: Link[];
  error?: string;
}

export interface LightpathStats {
  active: number;
  inactive: number;
  failed: number;
  error?: string;
}

export interface LightpathSummary {
  uuid: string;
  name: string;
  source: string;
  destination: string;
  bitrate: number;
  slots: number;
  bandwidth: number;
  channel_aggregated: number;
  status: "active" | "inactive" | "failed" | string;
}

export interface ChannelPath {
  uuid: string;
  channel_id: string;
  source: string;
  destination: string;
  path: string[];
  slots: number;
  starting_index: number;
  required_gsnr: number;
  calculated_gsnr: number;
  central_frequency: number;
  created_at: string | null;
}

export interface LightpathDetail {
  lightpath: LightpathSummary & { created_at: string | null };
  paths: ChannelPath[];
}

export interface TopologyNode {
  id: string;
  uuid: string;
  name: string;
  type: string;
  model: string;
  category: "terminal" | "multiplexer";
  och_count: number;
  oms_count: number;
  total_endpoints: number;
}

export interface TopologyEdge {
  id: string;
  source: string;
  target: string;
  count: number;
  label: string;
  distance_km: number;
  category: "terminal-multiplexer" | "multiplexer-multiplexer" | "other";
  link_type: string;
  available_fsus: number;
  total_fsus: number;
}

export interface TopologyResponse {
  nodes: TopologyNode[];
  edges: TopologyEdge[];
  error?: string;
}

export interface PathLoadItem {
  rank?: number;
  source: string;
  destination: string;
  node_path: string[];
  hops_count: number;
  total_slots: number;
  free_slots: number;
  consumed_slots: number;
  load_pct: number;
}

export interface TelemetryData {
  total_line_links: number;
  total_slots: number;
  total_topological_capacity_hz: number;
  total_topological_capacity_thz: number;
  blocked_slots: number;
  available_slots: number;
  consumed_capacity_hz: number;
  consumed_capacity_thz: number;
  consumed_capacity_pct: number;
  total_transceivers: number;
  used_transceivers: number;
  available_transceivers: number;
  active_lightpaths: number;
  inactive_lightpaths: number;
  blocked_lightpaths: number;
  active_bitrate_gbps: number;
  active_bitrate_tbps: number;
  terminal_nodes?: string[];
  total_cached_paths: number;
  top_loaded_paths: PathLoadItem[];
}
