import axios from 'axios';

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');

// Uses VITE_API_BASE_URL when set, otherwise same-origin (Docker) or Vite dev proxy
export const api = axios.create({
  baseURL: API_BASE_URL || '/',
  timeout: 15000,
});

const ADMIN_KEY_STORAGE = 'incidentiq_admin_key';

export const getAdminKey = (): string => sessionStorage.getItem(ADMIN_KEY_STORAGE) || '';

export const setAdminKey = (key: string): void => {
  sessionStorage.setItem(ADMIN_KEY_STORAGE, key.trim());
};

export const clearAdminKey = (): void => {
  sessionStorage.removeItem(ADMIN_KEY_STORAGE);
};

api.interceptors.request.use((config) => {
  const key = getAdminKey();
  if (key) {
    config.headers = config.headers || {};
    config.headers['X-Admin-Key'] = key;
  }
  return config;
});

export const getAdminStatus = async (): Promise<{ passcode_required: boolean }> => {
  const res = await api.get<{ passcode_required: boolean }>('/runbooks/admin-status');
  return res.data;
};

export const verifyAdminKey = async (key: string): Promise<boolean> => {
  await api.post('/runbooks/verify-admin', {}, { headers: { 'X-Admin-Key': key.trim() } });
  return true;
};

export const ensureAdminAccess = async (): Promise<boolean> => {
  const { passcode_required } = await getAdminStatus();
  if (!passcode_required) return true;

  const existing = getAdminKey();
  if (existing) {
    try {
      await verifyAdminKey(existing);
      return true;
    } catch {
      clearAdminKey();
    }
  }

  const entered = window.prompt('Admin Passcode required for this action:');
  if (!entered || !entered.trim()) {
    return false;
  }
  try {
    await verifyAdminKey(entered);
    setAdminKey(entered);
    return true;
  } catch {
    clearAdminKey();
    throw new Error('Invalid admin passcode.');
  }
};

export interface IncidentCreate {
  title: string;
  service_name: string;
  severity: string;
  raw_alert_payload: string;
}

export interface EvidenceItemResponse {
  id: string;
  hypothesis_id: string;
  evidence_type: string;
  content: string;
  metadata_payload: Record<string, any>;
  supports_hypothesis: boolean;
  created_at?: string;
}

export interface HypothesisResponse {
  id: string;
  statement: string;
  confidence_score: number;
  status: string;
  reasoning?: string | null;
  created_at?: string;
  evidence_items?: EvidenceItemResponse[];
}

export interface ToolExecutionResponse {
  id: string;
  tool_name: string;
  input_arguments: Record<string, any>;
  output_result: Record<string, any>;
  duration_ms: number;
  status: string;
  executed_at: string;
}

export interface InvestigationRunResponse {
  id: string;
  incident_id: string;
  status: string;
  final_summary?: string | null;
  root_cause_conclusion?: string | null;
  started_at: string;
  completed_at?: string | null;
  hypotheses: HypothesisResponse[];
  tool_executions: ToolExecutionResponse[];
}

export interface IncidentResponse {
  id: string;
  title: string;
  service_name: string;
  severity: string;
  status: string;
  raw_alert_payload: string;
  created_at: string;
  resolved_at?: string | null;
  latest_run_id?: string | null;
  latest_run_status?: string | null;
  run_count?: number;
}

export interface IncidentDetailResponse extends IncidentResponse {
  runs: InvestigationRunResponse[];
}

export interface InvestigationRunInfo {
  run_id: string;
  status: string;
}

export const listIncidents = async (): Promise<IncidentResponse[]> => {
  const res = await api.get<IncidentResponse[]>('/incidents/');
  return res.data;
};

export const getIncident = async (incidentId: string): Promise<IncidentDetailResponse> => {
  const res = await api.get<IncidentDetailResponse>(`/incidents/${incidentId}`);
  return res.data;
};

export const createIncident = async (data: IncidentCreate): Promise<IncidentResponse> => {
  const res = await api.post<IncidentResponse>('/incidents/', data);
  return res.data;
};

export const startInvestigation = async (incidentId: string): Promise<InvestigationRunInfo> => {
  const res = await api.post<InvestigationRunInfo>(`/incidents/${incidentId}/investigate`);
  return res.data;
};

export const getInvestigationRun = async (runId: string): Promise<InvestigationRunResponse> => {
  const res = await api.get<InvestigationRunResponse>(`/incidents/runs/${runId}`);
  return res.data;
};

export const deleteIncident = async (incidentId: string): Promise<void> => {
  await api.delete(`/incidents/${incidentId}`);
};

export interface AssistantSource {
  title: string;
  category: string;
  service_name?: string | null;
  score: number;
}

export interface AssistantAskResponse {
  answer: string;
  provider: string;
  model: string;
  sources: AssistantSource[];
}

export interface AssistantStatus {
  mistral_configured: boolean;
  mistral_model: string;
  fallback_available: boolean;
  active_provider: string;
}

export interface AssistantHistoryItem {
  role: 'user' | 'assistant';
  content: string;
}

export const getAssistantStatus = async (): Promise<AssistantStatus> => {
  const res = await api.get<AssistantStatus>('/assistant/status');
  return res.data;
};

export const askAssistant = async (payload: {
  question: string;
  incident_id?: string;
  run_id?: string;
  service_name?: string;
  history?: AssistantHistoryItem[];
}): Promise<AssistantAskResponse> => {
  const res = await api.post<AssistantAskResponse>('/assistant/ask', payload, {
    timeout: 30000,
  });
  return res.data;
};

export interface RunbookResponse {
  id: string;
  title: string;
  category: string;
  service_name?: string | null;
  content: string;
  doc_metadata: {
    author?: string;
    tags?: string[];
  };
  created_at: string;
  updated_at: string;
}

export interface RunbookCreate {
  title: string;
  category: string;
  service_name?: string;
  content: string;
  tags: string[];
  author?: string;
}

export const listRunbooks = async (
  q?: string,
  category?: string
): Promise<RunbookResponse[]> => {
  const params: Record<string, string> = {};
  if (q && q.trim()) params.q = q.trim();
  if (category && category !== 'ALL') params.category = category;
  const res = await api.get<RunbookResponse[]>('/runbooks/', { params });
  return res.data;
};

export const createRunbook = async (data: RunbookCreate): Promise<RunbookResponse> => {
  const res = await api.post<RunbookResponse>('/runbooks/', data);
  return res.data;
};

export const deleteRunbook = async (runbookId: string): Promise<void> => {
  await api.delete(`/runbooks/${runbookId}`);
};
