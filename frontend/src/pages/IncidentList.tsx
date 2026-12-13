import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  clearAdminKey,
  listIncidents,
  getIncident,
  createIncident,
  deleteIncident,
  hasValidAdminSession,
  startInvestigation,
  IncidentResponse,
  IncidentCreate,
  InvestigationRunResponse,
} from '../api';
import IncidentForm from '../components/IncidentForm';
import VoiceAssistant from '../components/VoiceAssistant';
import AdminPasscodeModal from '../components/AdminPasscodeModal';
import ConfirmModal from '../components/ConfirmModal';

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

  // Filters
  const [searchQuery, setSearchQuery] = useState('');
  const [severityFilter, setSeverityFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');

  // Masked admin passcode modal state
  const [pendingDeleteInc, setPendingDeleteInc] = useState<IncidentResponse | null>(null);
  const [showPasscodeModal, setShowPasscodeModal] = useState(false);

  // Confirm delete, alert preview & toast state
  const [confirmDeleteInc, setConfirmDeleteInc] = useState<IncidentResponse | null>(null);
  const [previewAlertId, setPreviewAlertId] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const showToast = (msg: string) => {
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
    }
    setToast(msg);
    toastTimerRef.current = window.setTimeout(() => setToast(null), 3000);
  };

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

  const kpis = useMemo(() => {
    const total = incidents.length;
    const sev1 = incidents.filter((i) => i.severity === 'SEV1').length;
    const active = incidents.filter((i) => i.status === 'OPEN' || i.status === 'INVESTIGATING').length;
    const resolved = incidents.filter((i) => i.status === 'RESOLVED').length;
    return { total, sev1, active, resolved };
  }, [incidents]);

  const filteredIncidents = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return incidents.filter((inc) => {
      if (severityFilter !== 'ALL' && inc.severity !== severityFilter) return false;
      if (statusFilter !== 'ALL' && inc.status !== statusFilter) return false;
      if (q) {
        const hay = `${inc.title} ${inc.service_name} ${inc.raw_alert_payload}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [incidents, searchQuery, severityFilter, statusFilter]);

  const handleCreate = async (payload: IncidentCreate) => {
    setSubmitting(true);
    setFormError(null);
    try {
      await createIncident(payload);
      setShowForm(false);
      await loadIncidents();
      showToast('Incident created.');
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

  const performDelete = async (inc: IncidentResponse) => {
    setDeletingId(inc.id);
    setPageError(null);
    try {
      await deleteIncident(inc.id);
      if (expandedId === inc.id) {
        setExpandedId(null);
      }
      if (previewAlertId === inc.id) {
        setPreviewAlertId(null);
      }
      await loadIncidents();
      showToast('Incident deleted.');
    } catch (err: any) {
      if (err?.response?.status === 403) {
        clearAdminKey();
      }
      setPageError(err?.response?.data?.detail || err?.message || 'Failed to delete incident.');
    } finally {
      setDeletingId(null);
    }
  };

  const handleDelete = (inc: IncidentResponse) => {
    setConfirmDeleteInc(inc);
  };

  const confirmDeleteAction = async (inc: IncidentResponse) => {
    setConfirmDeleteInc(null);
    setPageError(null);
    try {
      const ok = await hasValidAdminSession();
      if (!ok) {
        setPendingDeleteInc(inc);
        setShowPasscodeModal(true);
        return;
      }
      await performDelete(inc);
    } catch (err: any) {
      setPageError(err?.response?.data?.detail || err?.message || 'Unable to verify admin access.');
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
        <div>
          <h1>Incidents Console</h1>
          <p className="muted-text" style={{ margin: 0 }}>
            Monitor active alerts, launch autonomous AI investigations, and review historical root-cause reports.
          </p>
        </div>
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
            + Create Incident
          </button>
        </div>
      </div>

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Total Incidents</div>
          <div className="kpi-value">{kpis.total}</div>
        </div>
        <div className="kpi-card kpi-card-critical">
          <div className="kpi-label">SEV1 Critical</div>
          <div className="kpi-value kpi-critical">{kpis.sev1}</div>
        </div>
        <div className="kpi-card kpi-card-active">
          <div className="kpi-label">Open / Active</div>
          <div className="kpi-value kpi-active">{kpis.active}</div>
        </div>
        <div className="kpi-card kpi-card-resolved">
          <div className="kpi-label">Resolved</div>
          <div className="kpi-value kpi-resolved">{kpis.resolved}</div>
        </div>
      </div>

      {showGuide && (
        <div className="guide-banner">
          <strong>Quick Test Guide (No coding knowledge needed):</strong>
          <ol className="guide-steps">
            <li>
              Click <strong>Investigate</strong> (or <strong>View Report</strong>) on any problem in the table below — or click{' '}
              <strong>+ Create Incident</strong> and choose one of the 12 one-click sample scenarios (including <em>Simple</em> everyday cases).
            </li>
            <li>
              Watch the AI detective check troubleshooting guides, error logs, metric graphs, and recent code changes live.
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

      <AdminPasscodeModal
        open={showPasscodeModal}
        title="Admin Passcode Required"
        description={
          pendingDeleteInc
            ? `Enter the admin passcode to delete "${pendingDeleteInc.title}".`
            : 'Enter the admin passcode to continue.'
        }
        onSuccess={async () => {
          const target = pendingDeleteInc;
          setShowPasscodeModal(false);
          setPendingDeleteInc(null);
          if (target) {
            await performDelete(target);
          }
        }}
        onCancel={() => {
          setShowPasscodeModal(false);
          setPendingDeleteInc(null);
        }}
      />

      <div className="workspace-layout">
        <div className="workspace-main">
          <div className="filter-toolbar">
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter incidents by title, service, or alert..."
            />
            <select value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)}>
              <option value="ALL">All Severities</option>
              <option value="SEV1">SEV1</option>
              <option value="SEV2">SEV2</option>
              <option value="SEV3">SEV3</option>
            </select>
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="ALL">All Statuses</option>
              <option value="OPEN">OPEN</option>
              <option value="INVESTIGATING">INVESTIGATING</option>
              <option value="RESOLVED">RESOLVED</option>
            </select>
            {(searchQuery || severityFilter !== 'ALL' || statusFilter !== 'ALL') && (
              <button
                type="button"
                className="btn-ghost"
                onClick={() => {
                  setSearchQuery('');
                  setSeverityFilter('ALL');
                  setStatusFilter('ALL');
                }}
              >
                Clear
              </button>
            )}
          </div>

          {loading ? (
            <p className="muted-text">Loading incidents...</p>
          ) : filteredIncidents.length === 0 ? (
            <p className="muted-text">
              {incidents.length === 0
                ? 'No incidents yet. Click "+ Create Incident" to create one.'
                : 'No incidents match your current filter.'}
            </p>
          ) : (
            <div className="table-wrap">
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
                {filteredIncidents.map((inc) => {
                  const isExpanded = expandedId === inc.id;
                  const pastRuns = runsByIncident[inc.id] || [];
                  const runCount = inc.run_count ?? 0;

                  return (
                    <React.Fragment key={inc.id}>
                      <tr>
                        <td>
                          <button
                            type="button"
                            className="incident-title-btn"
                            onClick={() =>
                              setPreviewAlertId(previewAlertId === inc.id ? null : inc.id)
                            }
                            title="Click to toggle alert payload preview"
                          >
                            {inc.title}
                          </button>
                          <div className="incident-submeta">
                            Created {new Date(inc.created_at).toLocaleString()}
                            {inc.resolved_at
                              ? ` • Resolved ${new Date(inc.resolved_at).toLocaleString()}`
                              : ''}
                          </div>
                          {previewAlertId === inc.id && (
                            <pre className="alert-preview-box">{inc.raw_alert_payload}</pre>
                          )}
                        </td>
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
            </div>
          )}
        </div>

        <aside className="workspace-sidebar">
          <VoiceAssistant title="Ask IncidentIQ (Voice & Chat)" />
        </aside>
      </div>

      <ConfirmModal
        open={Boolean(confirmDeleteInc)}
        title="Delete Incident"
        message={
          confirmDeleteInc
            ? `Delete incident "${confirmDeleteInc.title}" and all of its investigation runs?`
            : ''
        }
        confirmLabel="Delete Incident"
        danger
        onConfirm={() => confirmDeleteInc && confirmDeleteAction(confirmDeleteInc)}
        onCancel={() => setConfirmDeleteInc(null)}
      />

      {toast && <div className="toast-banner">{toast}</div>}
    </div>
  );
};

export default IncidentList;
