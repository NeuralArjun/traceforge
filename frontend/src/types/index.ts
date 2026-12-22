export interface User { id: number; email: string }
export interface Project { id: number; name: string; description: string; created_at: string; endpoints?: number; captures?: number }
export interface Domain { id: number; hostname: string; port: number; attested: boolean }
export interface Capture { id: number; name: string; source: string; created_at: string; requests?: number; project?: string }

export interface TrafficRow {
  id: number; capture_id: number; method: string; url: string; host: string; path: string;
  resource_type: string; status: number; duration_ms: number; size: number; content_type: string;
  failure: string; initiator: string; started_at: string; duplicates: number;
}
export interface TrafficDetail extends TrafficRow {
  query: [string, string][]; request_headers: Record<string, string>; request_body: string | null;
  response_headers: Record<string, string>; response_body: string | null;
}

export type Schema = Record<string, unknown>;
export interface Param { name: string; in: string; required: boolean; schema: { type?: string }; example?: unknown }
export interface Endpoint {
  id: number; method: string; scheme: string; host: string; path_template: string; category: string;
  auth: string[]; params: Param[]; pagination: { style: string } | null; rate_limit: Record<string, string> | null;
  statuses: number[]; hits: number; sample_request_ids: number[];
  request_schema: Schema | null; response_schemas: Record<string, Schema>; explanation?: string;
}

export interface Provider { name: string; label: string; local: boolean; configured: boolean; default_model: string }
export interface Settings {
  ai_provider: string; ai_model: string; local_only: boolean; retention_days: number; providers: Provider[];
  server: { local_only_forced: boolean; local_targets: string[]; requests_per_minute: number; browser_headless: boolean; database: string };
}

export interface Sdk { id: number; language: string; version: string; operations: string[]; created_at: string }
export interface Finding { id: number; rule: string; severity: string; title: string; detail: string; evidence: string; status: string }
export interface Change { type: string; severity: string; method: string; host: string; path: string; detail: string; function: string }
export interface ChangeReport {
  id: number; base_capture_id: number; head_capture_id: number; changes: Change[];
  summary: Record<string, number | string[]>; approved: boolean; created_at: string;
}

export interface RequestDefinition {
  method: string; url: string; query: [string, string][]; headers: [string, string][]; body: string | null;
  auth: { type?: string; token?: string; name?: string };
  assertions: { type: string; target?: string; expected?: string }[];
}
export interface SendResult {
  status: number; headers: Record<string, string>; body: string; size: number; duration_ms: number;
  truncated: boolean; url: string; method: string; passed: boolean;
  assertions: { type: string; target: string; passed: boolean; message: string }[];
}

export interface FlowNode { id: string; type: string; config?: Record<string, unknown>; position?: { x: number; y: number } }
export interface Workflow { id: number; name: string; nodes: FlowNode[]; edges: { source: string; target: string }[]; interval_minutes: number }
export interface Run { id: number; status: string; created_at: string; log: { node: string; type: string; status: string; message: string; at: string }[] }

export interface AuditEvent { id: number; action: string; detail: string; created_at: string; project_id: number | null }
