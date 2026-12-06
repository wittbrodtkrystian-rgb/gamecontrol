// Odwzorowanie kontraktu agenta (thermomind/shared/telemetry.schema.json, agent/thermomind_agent/models.py).
export type Mode = "live" | "demo";
export type Severity = "info" | "warning" | "critical";
export type Certainty = "confirmed" | "likely" | "possible";
export type Component = "cpu" | "gpu" | "memory" | "storage" | "motherboard" | "fan" | "battery" | "system" | "game" | "agent";
export type SensorKind =
  | "temperature" | "load" | "clock" | "voltage" | "power" | "fan" | "data" | "fps" | "frametime" | "time" | "level" | "flag";

export interface Reading {
  id: string;
  component: Component;
  kind: SensorKind;
  label: string;
  value: number | null;
  unit: string;
  source: string;
  hardware: string | null;
  quality: "measured" | "nominal" | "derived";
}

export interface AdapterStatus {
  id: string;
  name: string;
  available: boolean;
  detail: string;
  priority: number;
  read_ms: number | null;
  last_error: string | null;
}

export interface MetricStats {
  cur: number | null;
  min: number | null;
  max: number | null;
  avg: number | null;
  n: number;
}

export interface Snapshot {
  ts: number;
  mode: Mode;
  readings: Reading[];
  stats: Record<string, MetricStats>;
  adapters: AdapterStatus[];
}

export interface Evidence {
  label: string;
  value: string;
  metric: string | null;
  detail: string | null;
}

export interface Diagnosis {
  id: string;
  rule: string;
  component: Component;
  severity: Severity;
  certainty: Certainty;
  confidence: number;
  evidence_quality: string;
  title: string;
  description: string;
  probable_cause: string;
  evidence: Evidence[];
  recommendations: string[];
  alternatives: string[];
  detected_at: number;
}

export interface DoctorReport {
  generated_at: number;
  mode: Mode;
  window_s: number;
  samples: number;
  status: "ok" | "info" | "warning" | "critical" | "insufficient_data";
  engine: string;
  missing_metrics: string[];
  diagnoses: Diagnosis[];
  notes: string[];
}

export interface TmEvent {
  id?: number | null;
  ts: number;
  type: string;
  severity: Severity;
  component: string;
  title: string;
  metric?: string | null;
  value?: number | null;
  data?: Record<string, unknown>;
}

export interface FrameStats {
  frames: number;
  duration_s: number;
  avg_fps: number | null;
  p1_low_fps: number | null;
  p01_low_fps: number | null;
  median_frametime_ms: number | null;
  p99_frametime_ms: number | null;
  p999_frametime_ms: number | null;
  max_frametime_ms: number | null;
  stutter_count: number;
  stutter_pct: number;
}

export interface Inventory {
  cpu_name: string | null;
  gpu_names: string[];
  ram_total_gb: number | null;
  os: string | null;
  storage: Record<string, string>;
  storage_types: Record<string, string>;
}

export interface Feature {
  id: string;
  tier: "free" | "pro" | "business";
  status: "available" | "beta" | "planned";
  enabled: boolean;
}

export interface BlackBoxStatus {
  recording: boolean;
  session_id: number | null;
  started_at: number | null;
  ring_capacity: number;
  ring_fill: number;
  pending_samples: number;
  last_flush: number | null;
  last_flush_ms: number | null;
  flush_interval_s: number;
  max_data_loss_s: number;
  write_errors: number;
  recovered_incidents: number[];
  system_log: boolean;
  db: { size_bytes: number | null; raw_samples: number; raw_from: number | null; raw_to: number | null; aggregate_rows: number };
}

export interface AgentStatus {
  version: string;
  mode: Mode;
  platform: string;
  adapters: AdapterStatus[];
  planned_sources: { id: string; name: string; note: string }[];
  inventory: Inventory;
  resources: { rss_mb: number; threads: number; cpu_pct_avg: number | null; cpu_pct_max: number | null; loop_ms: number | null; interval_s: number; clients: number; visible_clients: number };
  blackbox: BlackBoxStatus;
  features: { enforced: boolean; current_tier: string; features: Feature[] };
  stats_since: number | null;
}

export interface Incident {
  id: number;
  ts: number;
  kind: string;
  title: string;
  note: string | null;
  window_start: number;
  window_end: number;
  has_report?: boolean;
  report?: IncidentReport | null;
}

export interface IncidentReport {
  generated_at: number;
  kind: string;
  title: string;
  incident_ts: number;
  window_start: number;
  window_end: number;
  mode: Mode;
  note: string | null;
  samples: number;
  last_sample_ts: number | null;
  data_loss_note: string | null;
  summary: Record<string, { label: string; last: number; min: number; max: number; avg: number; n: number }>;
  events: TmEvent[];
  system_events: { ts: number; summary: string; provider: string; event_id: number }[];
  correlations: { metric: string; label: string; z: number; before: number; last: number }[];
  doctor: DoctorReport;
}

export type Series = Record<string, [number, number][]>;

export interface Suggestion {
  id: string;
  title: string;
  detail: string;
  heuristic: boolean;
}

export interface GamingLive {
  active: boolean;
  game: string | null;
  exe: string | null;
  source: string | null;
  started_at: number | null;
  stats: FrameStats | null;
  fps_history: [number, number][];
  telemetry: Record<string, { avg: number; max: number; p90: number }>;
  suggestions: Suggestion[];
  presentmon: { available: boolean; running: boolean; reason: string };
  detected: string | null;
}

export interface GameSession {
  id: number;
  game: string;
  exe: string | null;
  source: string;
  started_at: number;
  ended_at: number | null;
  stats: FrameStats | null;
  series?: { fps: [number, number][]; histogram: { bucket: string; count: number }[] } | null;
  telemetry?: Record<string, { avg: number; max: number; p90: number }> | null;
  suggestions?: Suggestion[] | null;
}

export interface Scenario {
  id: string;
  title: string;
  description: string;
  game: string | null;
  expected: string[];
}

export interface HealthReport {
  score: number | null;
  coverage: number;
  confidence: "high" | "medium" | "low";
  methodology_version: string;
  history_days: number;
  generated_at: number;
  notes: string[];
  categories: { id: string; label: string; weight: number; score: number | null; detail: string }[];
  trends: { metric: string; bucket: string; days: number; slope_per_week: number; r2: number; points: [number, number][] }[];
}

export interface SmartDevice {
  key: string;
  model: string;
  type: "nvme" | "ssd" | "hdd";
  passed: boolean | null;
  temperature: number | null;
  power_on_hours: number | null;
  percentage_used: number | null;
  available_spare: number | null;
  spare_threshold: number | null;
  media_errors: number | null;
  critical_warning: number | null;
  reallocated: number | null;
  pending: number | null;
  uncorrectable: number | null;
  crc_errors: number | null;
  unsafe_shutdowns: number | null;
  error_log_entries: number | null;
}

export interface GameProfile {
  exe: string;
  name: string;
  target_fps: number | null;
  notes: string;
}

export interface AgentSettings {
  sample_interval_s: number;
  background_interval_s: number;
  flush_interval_s: number;
  ring_minutes: number;
  raw_retention_hours: number;
  aggregate_retention_days: number;
  language: "pl" | "en";
  temperature_unit: "C" | "F";
  smart_enabled: boolean;
  smart_interval_s: number;
  lhm_http_url: string;
  presentmon_path: string | null;
  game_detection: boolean;
  profiles: GameProfile[];
  llm: { enabled: boolean; provider: "ollama" | "openai" | "anthropic" | "gemini"; model: string; base_url: string | null; cloud_consent: boolean };
  cloud_sync_consent: boolean;
}
