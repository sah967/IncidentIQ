import React from 'react';
import { Link, useParams } from 'react-router-dom';
import { useInvestigationSSE, EventPayload } from '../hooks/useInvestigationSSE';
import VoiceAssistant from '../components/VoiceAssistant';
import ReactMarkdown from 'react-markdown';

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
  } = useInvestigationSSE(runId || '');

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
                  </div>
                ))}
              </div>
            </section>
          )}

          {events.length > 0 && (
            <section className="section-block">
              <h3>Live Timeline</h3>
              <ul className="timeline-list">{events.map(renderEvent)}</ul>
            </section>
          )}

          {!completed && !error && events.length === 0 && (
            <p className="muted-text">Waiting for investigation events...</p>
          )}

          {completed && finalReport && (
            <section className="report-section">
              <h3>Final Report</h3>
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
