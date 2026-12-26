
export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const TOKEN_STORAGE_KEY = "cv_rag_jwt_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
}

export function clearStoredToken(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}

export class UnauthorizedError extends Error {
  constructor(message = "Session expired. Please log in again.") {
    super(message);
    this.name = "UnauthorizedError";
  }
}

async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  requireAuth = true
): Promise<T> {
  const headers = new Headers(options.headers || {});

  if (requireAuth) {
    const token = getStoredToken();
    if (!token) {
      throw new UnauthorizedError("Not authenticated.");
    }
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (response.status === 401 && requireAuth) {
    clearStoredToken();
    throw new UnauthorizedError();
  }

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const detail =
      typeof data?.detail === "string"
        ? data.detail
        : `Request failed (${response.status})`;
    throw new Error(detail);
  }

  return data as T;
}

export interface IncidentRecord {
  id: number;
  tenant_id: number;
  worker_id: string | number;
  violation_type: string;
  started_at: string;
  last_seen_at: string;
  ended_at: string | null;
  duration_seconds: number | null;
  incident_state: string;
  screenshot_path: string;
  review_status: string;
  reviewer_notes: string | null;
  reviewed_at: string | null;
  reviewed_by: number | null;
}

export interface DetectionItem {
  object: string;
  confidence: number;
}

export interface WorkerStatus {
  worker_id: string | number;
  status: string;
  equipment_confidence: number;
  zone?: string;
}

export interface AnalyzeResponse {
  status: string;
  filename: string;
  detections: DetectionItem[];
  workers: WorkerStatus[];
  report: string;
  incident_ids: number[];
  annotated_image?: string | null;
}

export interface AlertSettings {
  tenant_id: number;
  webhook_url: string;
  alert_email: string;
  cooldown_seconds: number;
  enabled: boolean;
  updated_at: string | null;
}

export interface AlertLogItem {
  id: number;
  incident_id: number | null;
  worker_id: string;
  violation_type: string;
  channel: string;
  destination: string;
  status: string;
  error_message: string;
  created_at: string;
}

export interface ComplianceReport {
  id: number;
  tenant_id: number;
  period_hours: number;
  total_incidents: number;
  confirmed_violations: number;
  pending_reviews: number;
  dismissed_alarms: number;
  summary_markdown: string;
  created_at: string;
}

export interface CameraStream {
  id: number;
  tenant_id: number;
  name: string;
  source_url: string;
  conf_threshold: number;
  frame_skip: number;
  safe_zone_json: string;
  enabled: boolean;
  last_run_at: string | null;
  last_error: string;
  created_at: string;
}

export async function login(email: string, password: string): Promise<string> {
  const data = await apiRequest<{ access_token: string }>(
    "/api/auth/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    },
    false
  );

  setStoredToken(data.access_token);
  return data.access_token;
}

export async function getRecentLogs(): Promise<IncidentRecord[]> {
  const res = await apiRequest<{ data: IncidentRecord[] }>("/api/logs");
  return res.data || [];
}

export async function getPendingReviews(): Promise<IncidentRecord[]> {
  const res = await apiRequest<{ data: IncidentRecord[] }>(
    "/api/reviews/pending"
  );
  return res.data || [];
}

export async function submitReview(
  incidentId: number,
  status: "CONFIRMED_VIOLATION" | "DISMISSED_FALSE_ALARM",
  reviewerNotes: string
): Promise<void> {
  await apiRequest(`/api/reviews/${incidentId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status, reviewer_notes: reviewerNotes }),
  });
}

export async function analyzeImage(
  file: File,
  userQuery: string,
  safeZoneJson: string,
  blurFaces: boolean
): Promise<AnalyzeResponse> {
  const form = new FormData();
  form.append("file", file);
  form.append("user_query", userQuery);

  if (safeZoneJson.trim()) {
    form.append("safe_zone_json", safeZoneJson.trim());
  }

  form.append("blur_faces", String(blurFaces));

  return apiRequest<AnalyzeResponse>("/api/analyze", {
    method: "POST",
    body: form,
  });
}

export async function askAgent(
  userQuery: string,
  cvDetections: DetectionItem[] = []
): Promise<{ report: string; retrieved_context: string }> {
  return apiRequest("/api/ask-agent", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_query: userQuery,
      cv_detections: cvDetections,
    }),
  });
}

export async function uploadPolicy(
  file: File
): Promise<{ filename: string; tenant_id: number; indexed: boolean }> {
  const form = new FormData();
  form.append("file", file);
  return apiRequest("/api/policies/upload", {
    method: "POST",
    body: form,
  });
}

export async function getAlertSettings(): Promise<AlertSettings> {
  const res = await apiRequest<{ data: AlertSettings }>(
    "/api/automation/alerts/settings"
  );
  return res.data;
}

export async function updateAlertSettings(payload: {
  webhook_url: string;
  alert_email: string;
  cooldown_seconds: number;
  enabled: boolean;
}): Promise<AlertSettings> {
  const res = await apiRequest<{ data: AlertSettings }>(
    "/api/automation/alerts/settings",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  return res.data;
}

export async function getAlertLogs(): Promise<AlertLogItem[]> {
  const res = await apiRequest<{ data: AlertLogItem[] }>(
    "/api/automation/alerts/logs"
  );
  return res.data || [];
}

export async function getReports(): Promise<ComplianceReport[]> {
  const res = await apiRequest<{ data: ComplianceReport[] }>(
    "/api/automation/reports"
  );
  return res.data || [];
}

export async function generateReport(
  hours: number,
  notify: boolean
): Promise<ComplianceReport> {
  const res = await apiRequest<{ data: ComplianceReport }>(
    "/api/automation/reports/generate",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ hours, notify }),
    }
  );
  return res.data;
}

export async function getCameraStreams(): Promise<CameraStream[]> {
  const res = await apiRequest<{ data: CameraStream[] }>(
    "/api/automation/streams"
  );
  return res.data || [];
}

export async function createCameraStream(payload: {
  name: string;
  source_url: string;
  conf_threshold: number;
  frame_skip: number;
  safe_zone_json: string;
  enabled: boolean;
}): Promise<CameraStream> {
  const res = await apiRequest<{ data: CameraStream }>(
    "/api/automation/streams",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  return res.data;
}

export async function toggleCameraStream(
  streamId: number,
  enabled: boolean
): Promise<void> {
  await apiRequest(`/api/automation/streams/${streamId}/toggle`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  });
}

export async function deleteCameraStream(streamId: number): Promise<void> {
  await apiRequest(`/api/automation/streams/${streamId}`, {
    method: "DELETE",
  });
}

/**
 * Fetch the latest processed camera frame with JWT authentication.
 * Returns null when no frame is available yet.
 */
export async function getCameraStreamFrame(
  streamId: number
): Promise<Blob | null> {
  const token = getStoredToken();

  if (!token) {
    throw new UnauthorizedError("Not authenticated.");
  }

  const response = await fetch(
    `${API_BASE_URL}/api/automation/streams/${streamId}/frame`,
    {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
      },
      cache: "no-store",
    }
  );

  if (response.status === 401) {
    clearStoredToken();
    throw new UnauthorizedError();
  }

  if (response.status === 404) {
    return null;
  }

  if (!response.ok) {
    throw new Error(`Failed to load camera frame (${response.status})`);
  }

  return response.blob();
}
