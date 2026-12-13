import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  clearAdminKey,
  listIncidents,
  getIncident,
  createIncident,
  deleteIncident,
  ensureAdminAccess,
  startInvestigation,
  IncidentResponse,
  IncidentCreate,
  InvestigationRunResponse,
} from '../api';
import IncidentForm from '../components/IncidentForm';
import VoiceAssistant from '../components/VoiceAssistant';

const IncidentList: React.FC = () => {
  const [incidents, setIncidents] = useState<IncidentResponse[]>([]);
  const [showForm, setShowForm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [investigatingId, setInvestigatingId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [runsByIncident, setRunsByIncident] = useState<Record<string, InvestigationRunResponse[]>>({});
  const [loadingHistoryId, setLoadingHistoryId] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [showGuide, setShowGuide] = useState(true);
  const navigate = useNavigate();

  const loadIncidents = async () => {
    setLoading(true);
    setPageError(null);
    try {
      const data = await listIncidents();
      setIncidents(data);
    } catch (err: any) {
      setPageError(err?.response?.data?.detail || err?.message || 'Failed to load incidents.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadIncidents();
  }, []);

  const handleCreate = async (payload: IncidentCreate) => {
    setSubmitting(true);
    setFormError(null);
    try {
      await createIncident(payload);
      setShowForm(false);
      await loadIncidents();
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setFormError(
        typeof detail === 'string'
          ? detail
          : Array.isArray(detail)
          ? detail.map((d: any) => d.msg).join(', ')
          : err?.message || 'Failed to create incident.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleInvestigate = async (id: string) => {
    setInvestigatingId(id);
    setPageError(null);
    try {
      const { run_id } = await startInvestigation(id);
      navigate(`/investigate/${run_id}`);
    } catch (err: any) {
      setPageError(err?.response?.data?.detail || err?.message || 'Failed to start investigation.');
    } finally {
      setInvestigatingId(null);
    }
  };

  const handleDelete = async (inc: IncidentResponse) => {
    if (!window.confirm(`Delete incident "${inc.title}" and all of its investigation runs?`)) {
      return;
    }
    setDeletingId(inc.id);
    setPageError(null);
    try {
      const allowed = await ensureAdminAccess();
      if (!allowed) return;
      await deleteIncident(inc.id);
      if (expandedId === inc.id) {
        setExpandedId(null);
      }
      await loadIncidents();
    } catch (err: any) {
      if (err?.response?.status === 403) {
        clearAdminKey();
      }
      setPageError(err?.response?.data?.detail || err?.message || 'Failed to delete incident.');
    } finally {
      setDeletingId(null);
    }
  };

  const toggleHistory = async (id: string) => {
    if (expandedId === id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(id);
    setLoadingHistoryId(id);
    try {
      const detail = await getIncident(id);
      setRunsByIncident((prev) => ({ ...prev, [id]: detail.runs || [] }));
    } catch (err: any) {
      setPageError(err?.response?.data?.detail || err?.message || 'Failed to load past runs.');
    } finally {
      setLoadingHistoryId(null);
    }
  };

  return (
    <div className="container">
      <div className="header-row">
        <h1>IncidentIQ — Incidents</h1>
        <div className="header-actions">
          <button className="btn-ghost" onClick={() => setShowGuide((prev) => !prev)}>
            {showGuide ? 'Hide Guide' : 'How to Test'}
          </button>
          <button
            className="btn-primary"
            onClick={() => {
              setFormError(null);
              setShowForm(true);
            }}
          >
            Create Incident
          </button>
        </div>
      </div>

      {showGuide && (
        <div className="guide-banner">
          <strong>Quick Test Guide (No coding knowledge needed):</strong>
          <ol className="guide-steps">
            <li>
              Click <strong>Investigate</strong> (or <strong>View Report</strong>) on any problem in the table below — or click{' '}
              <strong>Create Incident</strong> and choose one of the 12 one-click sample scenarios (including <em>Simple</em> everyday cases).
            </li>
            <li>
              Watch the AI detective check troubleshooting guides, error logs, graphs, and recent code changes live.
            </li>
            <li>
              Read the plain-English <strong>Root Cause</strong>, hypothesis confidence cards, and full report.
            </li>
          </ol>
        </div>
      )}

      {pageError && <div className="error-banner">{pageError}</div>}

      {showForm && (
        <IncidentForm
          onSubmit={handleCreate}
          onCancel={() => setShowForm(false)}
          submitting={submitting}
          error={formError}
        />
      )}

      <div className="workspace-layout">
        <div className="workspace-main">
          {loading ? (
            <p>Loading incidents...</p>
          ) : incidents.length === 0 ? (
            <p>No incidents yet. Click "Create Incident" to create one.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Service</th>
                  <th>Severity</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {incidents.map((inc) => {
                  const isExpanded = expandedId === inc.id;
                  const pastRuns = runsByIncident[inc.id] || [];
                  const runCount = inc.run_count ?? 0;

                  return (
                    <React.Fragment key={inc.id}>
                      <tr>
                        <td>{inc.title}</td>
                        <td>
                          <code>{inc.service_name}</code>
                        </td>
                        <td>
                          <span className={`sev-badge sev-${inc.severity.toLowerCase()}`}>
                            {inc.severity}
                          </span>
                        </td>
                        <td>
                          <span className={`status-badge status-${inc.status.toLowerCase()}`}>
                            {inc.status}
                          </span>
                        </td>
                        <td className="action-cell">
                          {inc.latest_run_id && (
                            <button
                              className="btn-secondary"
                              onClick={() => navigate(`/investigate/${inc.latest_run_id}`)}
                            >
                              View Report
                            </button>
                          )}
                          {runCount > 0 && (
                            <button
                              className="btn-ghost"
                              onClick={() => toggleHistory(inc.id)}
                            >
                              {isExpanded ? 'Hide History' : `History (${runCount})`}
                            </button>
                          )}
                          <button
                            className="btn-primary"
                            onClick={() => handleInvestigate(inc.id)}
                            disabled={investigatingId === inc.id || deletingId === inc.id}
                          >
                            {investigatingId === inc.id
                              ? 'Starting...'
                              : runCount > 0
                              ? 'Re-Investigate'
                              : 'Investigate'}
                          </button>
                          <button
                            className="btn-danger"
                            onClick={() => handleDelete(inc)}
                            disabled={deletingId === inc.id || investigatingId === inc.id}
                          >
                            {deletingId === inc.id ? 'Deleting...' : 'Delete'}
                          </button>
                        </td>
                      </tr>
                      {isExpanded && (
                        <tr className="history-row">
                          <td colSpan={5}>
                            {loadingHistoryId === inc.id ? (
                              <p className="muted-text">Loading investigation runs...</p>
                            ) : pastRuns.length === 0 ? (
                              <p className="muted-text">No past investigation runs found.</p>
                            ) : (
                              <div className="history-list">
                                <strong>Past Investigation Runs</strong>
                                {pastRuns.map((run) => (
                                  <div key={run.id} className="history-item">
                                    <div className="history-meta">
                                      <span className={`status-badge status-${run.status.toLowerCase()}`}>
                                        {run.status}
                                      </span>
                                      <span className="muted-text">
                                        {new Date(run.started_at).toLocaleString()}
                                      </span>
                                      <span className="history-summary">
                                        {run.root_cause_conclusion ||
                                          (run.status === 'COMPLETED'
                                            ? 'Completed'
                                            : 'No root cause recorded')}
                                      </span>
                                    </div>
                                    <button
                                      className="btn-secondary"
                                      onClick={() => navigate(`/investigate/${run.id}`)}
                                    >
                                      Open Run
                                    </button>
                                  </div>
                                ))}
                              </div>
                            )}
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>

        <aside className="workspace-sidebar">
          <VoiceAssistant title="Ask IncidentIQ (Voice & Chat)" />
        </aside>
      </div>
    </div>
  );
};

export default IncidentList;
