import { useEffect, useState } from 'react';
import {
  API_BASE_URL,
  getInvestigationRun,
  HypothesisResponse,
  InvestigationRunResponse,
} from '../api';

export interface EventPayload {
  type: string;
  payload: any;
}

export interface ToolTraceItem {
  id?: string;
  tool_name: string;
  arguments?: Record<string, any>;
  summary: string;
  duration_ms: number;
  status?: string;
}

export interface FinalReportData {
  root_cause_conclusion?: string | null;
  final_postmortem?: string | null;
}

function mapRunTools(run: InvestigationRunResponse): ToolTraceItem[] {
  return (run.tool_executions || []).map((t) => ({
    id: t.id,
    tool_name: t.tool_name,
    arguments: t.input_arguments,
    summary: t.output_result?.anomaly_detail
      ? `${t.output_result.anomaly_detail}`
      : t.output_result?.count !== undefined
      ? `Returned ${t.output_result.count} record(s).`
      : t.status,
    duration_ms: t.duration_ms,
    status: t.status,
  }));
}

export const useInvestigationSSE = (runId: string) => {
  const [events, setEvents] = useState<EventPayload[]>([]);
  const [status, setStatus] = useState<'CONNECTING' | 'RUNNING' | 'COMPLETED' | 'FAILED'>('CONNECTING');
  const [completed, setCompleted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hypotheses, setHypotheses] = useState<HypothesisResponse[]>([]);
  const [toolExecutions, setToolExecutions] = useState<ToolTraceItem[]>([]);
  const [finalReport, setFinalReport] = useState<FinalReportData | null>(null);

  useEffect(() => {
    if (!runId) return;

    let cancelled = false;
    let source: EventSource | null = null;
    let closedByClient = false;

    setEvents([]);
    setStatus('CONNECTING');
    setCompleted(false);
    setError(null);
    setHypotheses([]);
    setToolExecutions([]);
    setFinalReport(null);

    const hydrateFromRun = (run: InvestigationRunResponse) => {
      if (cancelled) return;
      if (run.hypotheses && run.hypotheses.length > 0) {
        setHypotheses(run.hypotheses);
      }
      if (run.tool_executions && run.tool_executions.length > 0) {
        setToolExecutions((prev) => (prev.length >= run.tool_executions.length ? prev : mapRunTools(run)));
      }
      if (run.status === 'COMPLETED') {
        setFinalReport({
          root_cause_conclusion: run.root_cause_conclusion,
          final_postmortem: run.final_summary,
        });
        setCompleted(true);
        setStatus('COMPLETED');
      } else if (run.status === 'FAILED') {
        setError((prev) => prev || 'Investigation failed.');
        setStatus('FAILED');
      }
    };

    const start = async () => {
      // Check current DB state first so opening past runs renders immediately
      try {
        const existingRun = await getInvestigationRun(runId);
        if (cancelled) return;
        if (existingRun.status === 'COMPLETED' || existingRun.status === 'FAILED') {
          hydrateFromRun(existingRun);
          return;
        }
      } catch {
        // Proceed to SSE stream if initial REST fetch fails
      }

      if (cancelled) return;
      source = new EventSource(`${API_BASE_URL}/incidents/${runId}/stream`);

      source.onopen = () => {
        if (!cancelled) {
          setStatus((prev) => (prev === 'CONNECTING' ? 'RUNNING' : prev));
        }
      };

      source.onmessage = async (msg) => {
        if (cancelled) return;
        try {
          const data: EventPayload = JSON.parse(msg.data);
          setEvents((prev) => [...prev, data]);

          if (data.type === 'hypotheses_proposed') {
            setHypotheses(data.payload?.hypotheses || []);
            setStatus('RUNNING');
          } else if (data.type === 'tool_executed') {
            const t = data.payload || {};
            setToolExecutions((prev) => [
              ...prev,
              {
                tool_name: t.tool_name,
                arguments: t.arguments,
                summary: t.summary,
                duration_ms: t.duration_ms ?? 0,
                status: 'SUCCESS',
              },
            ]);
            setStatus('RUNNING');
          } else if (data.type === 'synthesizer_completed') {
            if (Array.isArray(data.payload?.hypotheses)) {
              setHypotheses(data.payload.hypotheses);
            }
            setStatus('RUNNING');
          } else if (data.type === 'completed') {
            const payload = data.payload || {};
            const nestedState = payload.state || {};
            setFinalReport({
              root_cause_conclusion:
                payload.root_cause_conclusion ?? nestedState.root_cause_conclusion ?? null,
              final_postmortem:
                payload.final_postmortem ?? nestedState.final_postmortem ?? null,
            });
            if (Array.isArray(payload.hypotheses) && payload.hypotheses.length > 0) {
              setHypotheses(payload.hypotheses);
            }
            if (Array.isArray(payload.tool_history) && payload.tool_history.length > 0) {
              setToolExecutions(payload.tool_history);
            }
            setCompleted(true);
            setStatus('COMPLETED');
            closedByClient = true;
            source?.close();

            // Hydrate persisted evidence_items linked to hypotheses
            try {
              const runDetail = await getInvestigationRun(runId);
              hydrateFromRun(runDetail);
            } catch {
              // Keep live SSE data if REST refresh fails
            }
          } else if (data.type === 'failed') {
            setError(data.payload?.error || 'Investigation failed.');
            setStatus('FAILED');
            closedByClient = true;
            source?.close();
          } else {
            setStatus('RUNNING');
          }
        } catch (e) {
          console.error('Failed to parse SSE event', e);
        }
      };

      source.onerror = async () => {
        if (closedByClient || cancelled) return;
        source?.close();
        try {
          const run = await getInvestigationRun(runId);
          if (run.status === 'COMPLETED' || run.status === 'FAILED') {
            hydrateFromRun(run);
          } else {
            setError('Lost connection to investigation stream.');
            setStatus('FAILED');
          }
        } catch {
          setError('Unable to reach investigation stream or fetch run status.');
          setStatus('FAILED');
        }
      };
    };

    start();

    return () => {
      cancelled = true;
      closedByClient = true;
      source?.close();
    };
  }, [runId]);

  return { events, status, completed, error, hypotheses, toolExecutions, finalReport };
};
