export interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  created_at: string;
}

export interface Workspace {
  id: string;
  name: string;
  slug: string;
  owner_id: string;
  role: string;
  auto_extract_commitments?: boolean;
  created_at: string;
}

export interface AudioAsset {
  id: string;
  workspace_id: string;
  conversation_id: string;
  file_name: string;
  file_size_bytes: number;
  mime_type: string;
  duration_seconds?: number;
  status: string;
  created_at: string;
}

export interface Commitment {
  id: string;
  workspace_id: string;
  conversation_id: string;
  title: string;
  description?: string;
  status: string;
  confidence_score?: number | null;
  signal_category?: string;
  certainty?: string;
  extracted_deadline_text?: string | null;
  source_quote: string;
  speaker?: string;
  timestamp_start?: number;
  timestamp_end?: number;
  assignee_id?: string | null;
  project_id?: string | null;
  due_date?: string | null;
  evidence_hash?: string | null;
  reviewed_by_id?: string | null;
  reviewed_at?: string | null;
  created_at: string;
}

export interface CommitmentHealthSummary {
  overdue_count: number;
  stale_count: number;
  pending_review_count: number;
  blocker_count: number;
  total_open_count: number;
}

export interface BriefingCommitmentItem {
  id: string;
  conversation_id: string;
  conversation_title: string;
  title: string;
  status: string;
  signal_category: string;
  extracted_deadline_text?: string | null;
  due_date?: string | null;
  speaker?: string | null;
  source_quote: string;
}

export interface RecurringCommitmentThread {
  topic_key: string;
  conversation_count: number;
  items: BriefingCommitmentItem[];
}

export interface BriefingResponse {
  workspace_id: string;
  generated_at: string;
  health: CommitmentHealthSummary;
  pending_review: BriefingCommitmentItem[];
  overdue: BriefingCommitmentItem[];
  blockers: BriefingCommitmentItem[];
  recurring_threads: RecurringCommitmentThread[];
  briefing_text: string;
}

export interface TranscriptSegmentItem {
  start_time: number;
  end_time: number;
  speaker?: string | null;
  text: string;
  confidence?: number | null;
  language_detected?: string | null;
}

export interface Transcript {
  id: string;
  workspace_id: string;
  conversation_id: string;
  audio_asset_id?: string;
  provider: string;
  model?: string;
  language_code?: string;
  raw_transcript: string;
  status: string;
  confidence?: number;
  metadata_payload?: {
    total_duration?: number;
    segments?: TranscriptSegmentItem[];
  } | null;
  created_at: string;
}

export interface Conversation {
  id: string;
  workspace_id: string;
  title: string;
  conversation_type: string;
  status: string;
  recorded_at: string;
  created_at: string;
  audio_assets: AudioAsset[];
  commitments_count: number;
}

export interface ConversationDetail extends Conversation {
  transcripts: Transcript[];
  commitments: Commitment[];
}

export interface TranscriptionJob {
  id: string;
  workspace_id: string;
  conversation_id: string;
  audio_asset_id: string;
  transcript_id?: string | null;
  provider: string;
  model: string;
  job_type: string;
  external_job_id?: string | null;
  status: string;
  language_code: string;
  attempt_count: number;
  progress_percent: number;
  error_code?: string | null;
  error_message?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface CommitmentCreateInput {
  title: string;
  description?: string;
  source_quote: string;
  status?: string;
  confidence_score?: number;
  speaker?: string;
  timestamp_start?: number;
  timestamp_end?: number;
  assignee_id?: string;
  project_id?: string | null;
  due_date?: string;
}

export interface CommitmentUpdateInput {
  title?: string;
  description?: string;
  status?: string;
  signal_category?: string;
  due_date?: string | null;
  assignee_id?: string | null;
  project_id?: string | null;
}

export interface BulkCommitmentReviewInput {
  commitment_ids: string[];
  status: "confirmed" | "rejected" | "inferred";
  project_id?: string | null;
  assignee_id?: string | null;
}

export interface WorkspaceMember {
  id: string;
  workspace_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: string;
  created_at: string;
}

export interface Project {
  id: string;
  workspace_id: string;
  name: string;
  description?: string | null;
  status: string;
  target_date?: string | null;
  created_at: string;
  updated_at: string;
  total_commitments: number;
  completed_commitments: number;
  in_progress_commitments: number;
  confirmed_commitments: number;
  inferred_commitments: number;
  overdue_commitments: number;
}

export interface ProjectCreateInput {
  name: string;
  description?: string;
  status?: string;
  target_date?: string;
}

export interface ProjectUpdateInput {
  name?: string;
  description?: string;
  status?: string;
  target_date?: string;
}

export interface ProjectDeliverySummary {
  total_projects: number;
  active_projects: number;
  completed_projects: number;
  total_commitments: number;
  completed_commitments: number;
  in_progress_commitments: number;
  overdue_commitments: number;
  delivery_completion_rate: number;
}

export interface EvidenceGraphNode {
  id: string;
  label: string;
  type: string;
  metadata: Record<string, unknown>;
}

export interface EvidenceGraphEdge {
  id: string;
  source: string;
  target: string;
  label: string;
  type: string;
}

export interface EvidenceGraph {
  workspace_id: string;
  nodes: EvidenceGraphNode[];
  edges: EvidenceGraphEdge[];
  total_conversations: number;
  total_audio_assets: number;
  total_transcripts: number;
  total_commitments: number;
  total_projects: number;
}

export interface HealthStatus {
  status: string;
  service: string;
  version: string;
  environment?: string;
  database_connected: boolean;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}


const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/api\/v1\/?$/, "") ||
  "http://localhost:8000";

const TOKEN_KEY = "foundersignal_token";
const ACTIVE_WORKSPACE_KEY = "foundersignal_active_workspace";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearStoredToken(): void {
  if (typeof window === "undefined") return;
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(ACTIVE_WORKSPACE_KEY);
}

export function getStoredWorkspaceId(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(ACTIVE_WORKSPACE_KEY);
}

export function setStoredWorkspaceId(id: string): void {
  if (typeof window === "undefined") return;
  localStorage.setItem(ACTIVE_WORKSPACE_KEY, id);
}

async function request<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getStoredToken();
  const headers: HeadersInit = {
    ...(options.headers || {}),
  };

  if (token) {
    (headers as Record<string, string>)["Authorization"] = `Bearer ${token}`;
  }

  // If not FormData, default to application/json
  if (!(options.body instanceof FormData)) {
    (headers as Record<string, string>)["Content-Type"] = "application/json";
  }

  const response = await fetch(`${API_BASE_URL}/api/v1${endpoint}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let errorMessage = `Request failed with status ${response.status}`;
    try {
      const errJson = await response.json();
      if (
        errJson.error?.details?.validation_errors &&
        Array.isArray(errJson.error.details.validation_errors) &&
        errJson.error.details.validation_errors.length > 0
      ) {
        const msgs = errJson.error.details.validation_errors.map(
          (v: { field?: string; message?: string }) => {
            const fieldName = v.field ? v.field.replace(/^body\./, "") : "";
            return fieldName ? `${fieldName}: ${v.message}` : v.message || "Invalid input";
          }
        );
        errorMessage = msgs.join("; ");
      } else if (errJson.error?.message) {
        errorMessage = errJson.error.message;
      } else if (errJson.detail) {
        errorMessage =
          typeof errJson.detail === "string"
            ? errJson.detail
            : JSON.stringify(errJson.detail);
      }
    } catch {
      // Non-JSON response, fallback to status text
      errorMessage = response.statusText || errorMessage;
    }
    throw new Error(errorMessage);
  }

  return response.json() as Promise<T>;
}

export const api = {
  // Authentication
  async register(data: {
    email: string;
    password: string;
    full_name: string;
  }): Promise<AuthResponse> {
    const res = await request<AuthResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    });
    setStoredToken(res.access_token);
    return res;
  },

  async login(data: { email: string; password: string }): Promise<AuthResponse> {
    const res = await request<AuthResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify(data),
    });
    setStoredToken(res.access_token);
    return res;
  },

  async logout(): Promise<void> {
    try {
      await request<{ message: string }>("/auth/logout", {
        method: "POST",
      });
    } finally {
      clearStoredToken();
    }
  },

  async getMe(): Promise<User> {
    return request<User>("/auth/me");
  },

  // Workspaces
  async listWorkspaces(): Promise<Workspace[]> {
    return request<Workspace[]>("/workspaces");
  },

  async createWorkspace(data: { name: string; slug?: string }): Promise<Workspace> {
    return request<Workspace>("/workspaces", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  async getWorkspace(workspaceId: string): Promise<Workspace> {
    return request<Workspace>(`/workspaces/${workspaceId}`);
  },

  // Conversations
  async listConversations(workspaceId: string): Promise<Conversation[]> {
    return request<Conversation[]>(`/workspaces/${workspaceId}/conversations`);
  },

  async createConversation(
    workspaceId: string,
    data: { title: string; conversation_type?: string }
  ): Promise<Conversation> {
    return request<Conversation>(`/workspaces/${workspaceId}/conversations`, {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  async getConversation(
    workspaceId: string,
    conversationId: string
  ): Promise<ConversationDetail> {
    return request<ConversationDetail>(
      `/workspaces/${workspaceId}/conversations/${conversationId}`
    );
  },

  async uploadAudio(
    workspaceId: string,
    conversationId: string,
    file: File
  ): Promise<AudioAsset> {
    const formData = new FormData();
    formData.append("file", file);

    return request<AudioAsset>(
      `/workspaces/${workspaceId}/conversations/${conversationId}/audio`,
      {
        method: "POST",
        body: formData,
      }
    );
  },

  async deleteConversation(
    workspaceId: string,
    conversationId: string
  ): Promise<void> {
    return request<void>(
      `/workspaces/${workspaceId}/conversations/${conversationId}`,
      {
        method: "DELETE",
      }
    );
  },

  async getAudioBlob(
    workspaceId: string,
    conversationId: string,
    audioAssetId: string
  ): Promise<Blob> {
    const token = getStoredToken();
    const headers: HeadersInit = {};
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    const response = await fetch(
      `${API_BASE_URL}/api/v1/workspaces/${workspaceId}/conversations/${conversationId}/audio/${audioAssetId}`,
      { headers }
    );
    if (!response.ok) {
      throw new Error(`Failed to load audio: HTTP ${response.status}`);
    }
    return response.blob();
  },

  // Transcription Jobs
  async createTranscriptionJob(
    workspaceId: string,
    conversationId: string,
    audioAssetId: string,
    languageCode = "indic-auto"
  ): Promise<TranscriptionJob> {
    return request<TranscriptionJob>(
      `/workspaces/${workspaceId}/conversations/${conversationId}/transcribe`,
      {
        method: "POST",
        body: JSON.stringify({
          audio_asset_id: audioAssetId,
          language_code: languageCode,
        }),
      }
    );
  },

  async listConversationTranscriptionJobs(
    workspaceId: string,
    conversationId: string
  ): Promise<TranscriptionJob[]> {
    return request<TranscriptionJob[]>(
      `/workspaces/${workspaceId}/conversations/${conversationId}/transcription-jobs`
    );
  },

  async getTranscriptionJob(
    workspaceId: string,
    jobId: string
  ): Promise<TranscriptionJob> {
    return request<TranscriptionJob>(
      `/workspaces/${workspaceId}/transcription-jobs/${jobId}`
    );
  },

  async listWorkspaceMembers(workspaceId: string): Promise<WorkspaceMember[]> {
    return request<WorkspaceMember[]>(`/workspaces/${workspaceId}/members`);
  },

  async updateWorkspace(
    workspaceId: string,
    data: { name?: string; slug?: string; auto_extract_commitments?: boolean }
  ): Promise<Workspace> {
    return request<Workspace>(`/workspaces/${workspaceId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  },

  // Health
  async getHealth(): Promise<HealthStatus> {
    return request<HealthStatus>("/health/ready");
  },

  // Projects & Delivery
  async listProjects(workspaceId: string, status?: string): Promise<Project[]> {
    const query = status ? `?status=${encodeURIComponent(status)}` : "";
    return request<Project[]>(`/workspaces/${workspaceId}/projects${query}`);
  },

  async createProject(
    workspaceId: string,
    data: ProjectCreateInput
  ): Promise<Project> {
    return request<Project>(`/workspaces/${workspaceId}/projects`, {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  async getProject(workspaceId: string, projectId: string): Promise<Project> {
    return request<Project>(`/workspaces/${workspaceId}/projects/${projectId}`);
  },

  async updateProject(
    workspaceId: string,
    projectId: string,
    data: ProjectUpdateInput
  ): Promise<Project> {
    return request<Project>(`/workspaces/${workspaceId}/projects/${projectId}`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
  },

  async deleteProject(
    workspaceId: string,
    projectId: string
  ): Promise<void> {
    return request<void>(`/workspaces/${workspaceId}/projects/${projectId}`, {
      method: "DELETE",
    });
  },

  async getDeliverySummary(
    workspaceId: string
  ): Promise<ProjectDeliverySummary> {
    return request<ProjectDeliverySummary>(
      `/workspaces/${workspaceId}/projects/delivery/summary`
    );
  },

  // Evidence Graph
  async getEvidenceGraph(workspaceId: string): Promise<EvidenceGraph> {
    return request<EvidenceGraph>(`/workspaces/${workspaceId}/evidence/graph`);
  },

  // Commitments
  async listWorkspaceCommitments(
    workspaceId: string,
    status?: string,
    projectId?: string,
    limit?: number,
    offset?: number,
    category?: string,
    overdueOnly?: boolean
  ): Promise<Commitment[]> {
    const params = new URLSearchParams();
    if (status) params.append("status", status);
    if (projectId) params.append("project_id", projectId);
    if (limit !== undefined) params.append("limit", String(limit));
    if (offset !== undefined) params.append("offset", String(offset));
    if (category) params.append("category", category);
    if (overdueOnly) params.append("overdue_only", "true");
    const query = params.toString() ? `?${params.toString()}` : "";
    return request<Commitment[]>(
      `/workspaces/${workspaceId}/commitments${query}`
    );
  },

  async getCommitmentHealth(
    workspaceId: string
  ): Promise<CommitmentHealthSummary> {
    return request<CommitmentHealthSummary>(
      `/workspaces/${workspaceId}/commitments/health`
    );
  },

  async bulkReviewCommitments(
    workspaceId: string,
    data: BulkCommitmentReviewInput
  ): Promise<Commitment[]> {
    return request<Commitment[]>(
      `/workspaces/${workspaceId}/commitments/bulk-review`,
      {
        method: "POST",
        body: JSON.stringify(data),
      }
    );
  },

  // Founder Briefing
  async getBriefing(workspaceId: string): Promise<BriefingResponse> {
    return request<BriefingResponse>(`/workspaces/${workspaceId}/briefing`);
  },

  async getBriefingAudioBlob(
    workspaceId: string,
    voiceId = "default"
  ): Promise<Blob> {
    const token = getStoredToken();
    const headers: HeadersInit = {};
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    const response = await fetch(
      `${API_BASE_URL}/api/v1/workspaces/${workspaceId}/briefing/audio?voice_id=${encodeURIComponent(voiceId)}`,
      {
        method: "POST",
        headers,
      }
    );
    if (!response.ok) {
      throw new Error(`Failed to synthesize briefing audio: HTTP ${response.status}`);
    }
    return response.blob();
  },

  async listCommitments(
    workspaceId: string,
    conversationId: string
  ): Promise<Commitment[]> {
    return request<Commitment[]>(
      `/workspaces/${workspaceId}/conversations/${conversationId}/commitments`
    );
  },

  async createCommitment(
    workspaceId: string,
    conversationId: string,
    data: CommitmentCreateInput
  ): Promise<Commitment> {
    return request<Commitment>(
      `/workspaces/${workspaceId}/conversations/${conversationId}/commitments`,
      {
        method: "POST",
        body: JSON.stringify(data),
      }
    );
  },

  async extractCommitments(
    workspaceId: string,
    conversationId: string
  ): Promise<Commitment[]> {
    return request<Commitment[]>(
      `/workspaces/${workspaceId}/conversations/${conversationId}/commitments/extract`,
      {
        method: "POST",
      }
    );
  },

  async updateCommitment(
    workspaceId: string,
    commitmentId: string,
    data: CommitmentUpdateInput
  ): Promise<Commitment> {
    return request<Commitment>(
      `/workspaces/${workspaceId}/commitments/${commitmentId}`,
      {
        method: "PATCH",
        body: JSON.stringify(data),
      }
    );
  },

  async deleteCommitment(
    workspaceId: string,
    commitmentId: string
  ): Promise<void> {
    return request<void>(
      `/workspaces/${workspaceId}/commitments/${commitmentId}`,
      {
        method: "DELETE",
      }
    );
  },
};
