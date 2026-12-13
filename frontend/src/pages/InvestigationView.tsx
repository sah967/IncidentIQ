import React, { useId, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  useInvestigationSSE,
  EventPayload,
  MetricPoint,
  LogEntryItem,
  DeploymentEntryItem,
} from '../hooks/useInvestigationSSE';
import VoiceAssistant from '../components/VoiceAssistant';
import ReactMarkdown from 'react-markdown';

const MetricSparkline: React.FC<{
  points: MetricPoint[];
  metricName?: string;
  minVal?: number;
  maxVal?: number;
  latestVal?: number;
  anomaly?: boolean;
}> = ({ points, metricName, minVal, maxVal, latestVal, anomaly }) => {
  const gradId = useId();
  const ordered = [...points].reverse();
  const values = ordered.map((p) => p.value);
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = hi - lo || 1;
  const width = 320;
  const height = 54;
  const pad = 5;

  const coords = values.map((v, idx) => {
    const x = pad + (idx / Math.max(1, values.length - 1)) * (width - pad * 2);
    const y = height - pad - ((v - lo) / span) * (height - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const strokeColor = anomaly ? '#f87171' : '#38bdf8';
  const areaPoints =
    coords.length > 0
      ? `${pad},${height - pad} ${coords.join(' ')} ${width - pad},${height - pad}`
      : '';

  return (
    <div className="sparkline-box">
      <div className="sparkline-header">
        <span>
          <strong>{metricName || 'metric'}</strong> trend ({ordered.length} pts)
        </span>
        <span>
          Min: {minVal ?? lo} | Max: {maxVal ?? hi} | Latest: {latestVal ?? values[values.length - 1]}
        </span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="sparkline-svg" preserveAspectRatio="none">
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={strokeColor} stopOpacity="0.32" />
            <stop offset="100%" stopColor={strokeColor} stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {areaPoints && <polygon fill={`url(#${gradId})`} points={areaPoints} />}
        <polyline
          fill="none"
          stroke={strokeColor}
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={coords.join(' ')}
        />
        {coords.map((pt, i) => {
          const [cx, cy] = pt.split(',');
          return <circle key={i} cx={cx} cy={cy} r="2.4" fill={strokeColor} />;
        })}
      </svg>
    </div>
  );
};

const LogTerminal: React.FC<{ logs: LogEntryItem[] }> = ({ logs }) => (
  <div className="log-terminal">
    {logs.map((entry, idx) => (
      <div key={idx} className="log-line">
        <span className={`log-lvl log-lvl-${(entry.level || 'info').toLowerCase()}`}>
          {entry.level}
        </span>
        <span>{entry.message}</span>
      </div>
    ))}
  </div>
);

const DeploymentDiffList: React.FC<{ deployments: DeploymentEntryItem[] }> = ({ deployments }) => (
  <div className="deploy-list">
    {deployments.map((dep, idx) => (
      <div key={idx} className="deploy-card">
        <div className="deploy-meta">
          <span className="status-badge status-running">{dep.version}</span>
          <code>{dep.commit_sha}</code>
          <span className="muted-text">by {dep.author}</span>
        </div>
        <div style={{ fontSize: '0.84rem' }}>{dep.description}</div>
        {dep.diff_summary && (
          <pre className="diff-pre">
            {dep.diff_summary.split('\n').map((line, lIdx) => {
              const cls = line.startsWith('+')
                ? 'diff-add'
                : line.startsWith('-')
                ? 'diff-del'
                : 'diff-ctx';
              return (
                <span key={lIdx} className={cls}>
                  {line}
                </span>
              );
            })}
          </pre>
        )}
      </div>
    ))}
  </div>
);

const InvestigationView: React.FC = () => {
  const { runId } = useParams<{ runId: string }>();
  const {
    events,
    status,
    completed,
    error,
    hypotheses,
    toolExecutions,
    finalReport,
    startedAt,
    completedAt,
  } = useInvestigationSSE(runId || '');
  const [copied, setCopied] = useState(false);
  const [showRawTimeline, setShowRawTimeline] = useState(true);

  const hasTriage =
    completed ||
    hypotheses.length > 0 ||
    events.some((e) => e.type === 'triage_completed');
  const hasHypotheses = completed || hypotheses.length > 0;
  const hasToolsDone =
    completed || events.some((e) => e.type === 'synthesizer_completed');
  const isRunning = status === 'RUNNING' || status === 'CONNECTING';

  const durationSeconds =
    startedAt && completedAt
      ? Math.max(
          0.1,
          (new Date(completedAt).getTime() - new Date(startedAt).getTime()) / 1000
        ).toFixed(1)
      : null;

  const getStepClass = (done: boolean, active: boolean) => {
    if (done) return 'step-pill step-pill-done';
    if (active && isRunning) return 'step-pill step-pill-active';
    return 'step-pill';
  };

  const handleCopyMarkdown = async () => {
    if (!finalReport?.final_postmortem) return;
    const text = `# Root Cause\n${finalReport.root_cause_conclusion || ''}\n\n${finalReport.final_postmortem}`;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore clipboard restrictions
    }
  };

  const handleDownloadMarkdown = () => {
    if (!finalReport?.final_postmortem) return;
    const text = `# Root Cause\n${finalReport.root_cause_conclusion || ''}\n\n${finalReport.final_postmortem}`;
    const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `postmortem-${(runId || 'report').slice(0, 8)}.md`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const renderEvent = (e: EventPayload, idx: number) => {
    const { type, payload } = e;
    let summaryText = '';

    if (type === 'started') {
      summaryText = `Started investigation for ${payload?.service_name || 'service'}: ${payload?.title || ''}`;
    } else if (type === 'triage_completed') {
      const titles = (payload?.runbooks || []).map((r: any) => r.title).join(', ');
      summaryText = titles ? `Matched runbooks: ${titles}` : 'No matching runbooks found.';
    } else if (type === 'hypotheses_proposed') {
      const count = (payload?.hypotheses || []).length;
      summaryText = `Proposed ${count} testable hypotheses.`;
    } else if (type === 'tool_executed') {
      summaryText = `Ran ${payload?.tool_name} (${payload?.duration_ms ?? 0}ms): ${payload?.summary || ''}`;
    } else if (type === 'synthesizer_completed') {
      summaryText = 'Evaluated hypotheses and synthesized post-mortem.';
    } else if (type === 'completed') {
      summaryText = 'Investigation completed.';
    } else if (type === 'failed') {
      summaryText = `Failed: ${payload?.error || 'Unknown error'}`;
    } else {
      summaryText = JSON.stringify(payload);
    }

    return (
      <li key={idx} className="event-item">
        <strong>{type}</strong>: {summaryText}
      </li>
    );
  };

  return (
    <div className="container">
      <div className="header-row">
        <div>
          <Link to="/" className="back-link">
            ← Back to Incidents
          </Link>
          <h2>Investigation Run: {runId}</h2>
        </div>
        <span className={`status-badge status-${status.toLowerCase()}`}>{status}</span>
      </div>

      <div className="run-meta-strip">
        <span className="run-meta-chip">
          Hypotheses: <strong>{hypotheses.length}</strong>
        </span>
        <span className="run-meta-chip">
          Diagnostic Tools: <strong>{toolExecutions.length}</strong>
        </span>
        {durationSeconds && (
          <span className="run-meta-chip">
            Duration: <strong>{durationSeconds}s</strong>
          </span>
        )}
        {startedAt && (
          <span className="run-meta-chip">
            Started: <strong>{new Date(startedAt).toLocaleString()}</strong>
          </span>
        )}
      </div>

      <div className="stepper">
        <div className={getStepClass(hasTriage, !hasTriage)}>
          <span>{hasTriage ? '✓' : '1.'}</span>
          <span>Triage (RAG)</span>
        </div>
        <div className={getStepClass(hasHypotheses, hasTriage && !hasHypotheses)}>
          <span>{hasHypotheses ? '✓' : '2.'}</span>
          <span>Hypotheses</span>
        </div>
        <div className={getStepClass(hasToolsDone, hasHypotheses && !hasToolsDone)}>
          <span>{hasToolsDone ? '✓' : '3.'}</span>
          <span>Tools ({toolExecutions.length})</span>
        </div>
        <div className={getStepClass(completed, hasToolsDone && !completed)}>
          <span>{completed ? '✓' : '4.'}</span>
          <span>Post-Mortem</span>
        </div>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="workspace-layout">
        <div className="workspace-main">
          {hypotheses.length > 0 && (
            <section className="section-block">
              <h3>Hypotheses Evaluation</h3>
              <div className="hypotheses-grid">
                {hypotheses.map((h) => {
                  const pct = Math.round((h.confidence_score ?? 0) * 100);
                  const badgeClass = `status-badge hypo-${h.status.toLowerCase()}`;
                  return (
                    <div key={h.id} className="hypo-card">
                      <div className="hypo-header">
                        <span className={badgeClass}>{h.status}</span>
                        <span className="confidence-label">Confidence: {pct}%</span>
                      </div>
                      <div className="confidence-bar">
                        <div className="confidence-fill" style={{ width: `${pct}%` }} />
                      </div>
                      <p className="hypo-statement">{h.statement}</p>
                      {h.reasoning && <p className="hypo-reasoning">{h.reasoning}</p>}
                      {h.evidence_items && h.evidence_items.length > 0 && (
                        <ul className="evidence-list">
                          {h.evidence_items.map((ev) => (
                            <li key={ev.id} className="evidence-item">
                              <span
                                className={`evidence-tag ${
                                  ev.supports_hypothesis ? 'evidence-supports' : 'evidence-neutral'
                                }`}
                              >
                                {ev.evidence_type}
                              </span>
                              <span>{ev.content}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {toolExecutions.length > 0 && (
            <section className="section-block">
              <h3>Diagnostic Tools Executed</h3>
              <div className="tools-list">
                {toolExecutions.map((tool, idx) => (
                  <div key={tool.id || idx} className="tool-card">
                    <div className="tool-header">
                      <strong>{tool.tool_name}</strong>
                      <span className="muted-text">{tool.duration_ms}ms</span>
                    </div>
                    {tool.arguments && (
                      <div className="tool-args">
                        <code>{JSON.stringify(tool.arguments)}</code>
                      </div>
                    )}
                    <p className="tool-summary">{tool.summary}</p>
                    {tool.recentPoints && tool.recentPoints.length >= 2 && (
                      <MetricSparkline
                        points={tool.recentPoints}
                        metricName={tool.arguments?.metric_name}
                        minVal={tool.metricMin}
                        maxVal={tool.metricMax}
                        latestVal={tool.metricLatest}
                        anomaly={tool.anomalyDetected}
                      />
                    )}
                    {tool.logs && tool.logs.length > 0 && <LogTerminal logs={tool.logs} />}
                    {tool.deployments && tool.deployments.length > 0 && (
                      <DeploymentDiffList deployments={tool.deployments} />
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          {events.length > 0 && (
            <section className="section-block">
              <div className="report-header">
                <h3>Live Timeline ({events.length})</h3>
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => setShowRawTimeline((prev) => !prev)}
                >
                  {showRawTimeline ? 'Hide Timeline' : 'Show Timeline'}
                </button>
              </div>
              {showRawTimeline && <ul className="timeline-list">{events.map(renderEvent)}</ul>}
            </section>
          )}

          {!completed && !error && events.length === 0 && (
            <p className="muted-text">Waiting for investigation events...</p>
          )}

          {completed && finalReport && (
            <section className="report-section">
              <div className="report-header">
                <h3>Final Report</h3>
                {finalReport.final_postmortem && (
                  <div className="header-actions">
                    <button type="button" className="btn-secondary" onClick={handleCopyMarkdown}>
                      {copied ? 'Copied!' : 'Copy Markdown'}
                    </button>
                    <button type="button" className="btn-secondary" onClick={handleDownloadMarkdown}>
                      Download .md
                    </button>
                  </div>
                )}
              </div>
              <div className="root-cause-box">
                <strong>Root Cause:</strong>{' '}
                {finalReport.root_cause_conclusion || 'No root cause conclusion provided.'}
              </div>
              {finalReport.final_postmortem && (
                <div className="postmortem">
                  <ReactMarkdown>{finalReport.final_postmortem}</ReactMarkdown>
                </div>
              )}
            </section>
          )}
        </div>

        <aside className="workspace-sidebar">
          <VoiceAssistant runId={runId} title="Ask About This Investigation" />
        </aside>
      </div>
    </div>
  );
};

export default InvestigationView;
