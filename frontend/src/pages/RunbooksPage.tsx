import React, { useEffect, useState } from 'react';
import {
  clearAdminKey,
  createRunbook,
  deleteRunbook,
  ensureAdminAccess,
  listRunbooks,
  RunbookResponse,
} from '../api';
import VoiceAssistant from '../components/VoiceAssistant';

const RunbooksPage: React.FC = () => {
  const [runbooks, setRunbooks] = useState<RunbookResponse[]>([]);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('ALL');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [editMode, setEditMode] = useState(false);

  // Add / Upload modal state
  const [showModal, setShowModal] = useState(false);
  const [title, setTitle] = useState('');
  const [newCategory, setNewCategory] = useState('RUNBOOK');
  const [serviceName, setServiceName] = useState('');
  const [tagsInput, setTagsInput] = useState('');
  const [content, setContent] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const loadRunbooks = async (queryText = search, catFilter = category) => {
    setLoading(true);
    setError(null);
    try {
      const data = await listRunbooks(queryText, catFilter);
      setRunbooks(data);
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || 'Failed to load runbooks.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadRunbooks('', 'ALL');
  }, []);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    loadRunbooks(search, category);
  };

  const handleCategoryChange = (nextCategory: string) => {
    setCategory(nextCategory);
    loadRunbooks(search, nextCategory);
  };

  const handleFileUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const text = typeof reader.result === 'string' ? reader.result : '';
      setContent(text);
      if (!title.trim()) {
        const cleanName = file.name.replace(/\.(md|markdown|txt)$/i, '').replace(/[-_]+/g, ' ');
        setTitle(cleanName);
      }
    };
    reader.readAsText(file);
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (title.trim().length < 3) {
      setFormError('Title must be at least 3 characters.');
      return;
    }
    if (content.trim().length < 10) {
      setFormError('Content must be at least 10 characters.');
      return;
    }

    setSubmitting(true);
    setFormError(null);
    try {
      const tags = tagsInput
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean);
      await createRunbook({
        title: title.trim(),
        category: newCategory,
        service_name: serviceName.trim() || undefined,
        content: content.trim(),
        tags,
      });
      setShowModal(false);
      setTitle('');
      setNewCategory('RUNBOOK');
      setServiceName('');
      setTagsInput('');
      setContent('');
      await loadRunbooks(search, category);
    } catch (err: any) {
      if (err?.response?.status === 403) {
        clearAdminKey();
        setEditMode(false);
      }
      setFormError(err?.response?.data?.detail || err?.message || 'Failed to create runbook.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (rb: RunbookResponse) => {
    if (!window.confirm(`Delete runbook "${rb.title}"?`)) return;
    setDeletingId(rb.id);
    setError(null);
    try {
      const allowed = await ensureAdminAccess();
      if (!allowed) return;
      await deleteRunbook(rb.id);
      await loadRunbooks(search, category);
    } catch (err: any) {
      if (err?.response?.status === 403) {
        clearAdminKey();
        setEditMode(false);
      }
      setError(err?.response?.data?.detail || err?.message || 'Failed to delete runbook.');
    } finally {
      setDeletingId(null);
    }
  };

  const toggleEditMode = async () => {
    if (editMode) {
      setEditMode(false);
      setShowModal(false);
      return;
    }
    const confirmed = window.confirm(
      'Notice (Building Phase): Uploading, editing, or deleting runbooks directly changes the AI knowledge base. Please proceed only if you have technical knowledge of these systems. Enable edit mode?'
    );
    if (!confirmed) return;

    setError(null);
    try {
      const allowed = await ensureAdminAccess();
      if (allowed) {
        setEditMode(true);
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || 'Admin verification failed.');
    }
  };

  return (
    <div className="container">
      <div className="header-row">
        <div>
          <h1>Runbooks & Knowledge Base ({runbooks.length})</h1>
          <p className="muted-text" style={{ margin: 0 }}>
            Browse and search runbooks used by Hybrid RAG and the Voice Assistant.
          </p>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className={editMode ? 'btn-secondary' : 'btn-ghost'}
            onClick={toggleEditMode}
          >
            {editMode ? 'Lock (Read-Only)' : 'Enable Edit / Upload'}
          </button>
          {editMode && (
            <button
              className="btn-primary"
              onClick={() => {
                setFormError(null);
                setShowModal(true);
              }}
            >
              + Add / Upload Runbook
            </button>
          )}
        </div>
      </div>

      <div className="warning-banner">
        <strong>Notice — Project Under Building Phase:</strong> Runbooks are currently in{' '}
        <strong>Read-Only mode</strong> to protect the AI knowledge base. Please enable{' '}
        <em>Edit / Upload</em> and modify runbooks only if you have technical knowledge of the system.
      </div>

      {error && <div className="error-banner">{error}</div>}

      {showModal && (
        <div className="modal">
          <form onSubmit={handleCreate}>
            <h2>Add or Upload Runbook</h2>
            {formError && <div className="error-banner">{formError}</div>}
            <label>
              Upload Markdown / Text File (optional):
              <input type="file" accept=".md,.markdown,.txt" onChange={handleFileUpload} />
            </label>
            <label>
              Title:
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                minLength={3}
                maxLength={255}
                placeholder="e.g. Redis Cluster Failover Runbook"
                required
              />
            </label>
            <label>
              Category:
              <select value={newCategory} onChange={(e) => setNewCategory(e.target.value)}>
                <option value="RUNBOOK">RUNBOOK</option>
                <option value="ARCHITECTURE">ARCHITECTURE</option>
                <option value="POSTMORTEM">POSTMORTEM</option>
              </select>
            </label>
            <label>
              Service Name (optional):
              <input
                value={serviceName}
                onChange={(e) => setServiceName(e.target.value)}
                placeholder="e.g. payment-service (leave blank for general)"
              />
            </label>
            <label>
              Tags (comma-separated):
              <input
                value={tagsInput}
                onChange={(e) => setTagsInput(e.target.value)}
                placeholder="e.g. redis, timeout, cache"
              />
            </label>
            <label>
              Runbook Content (Markdown or Plain Text):
              <textarea
                value={content}
                onChange={(e) => setContent(e.target.value)}
                minLength={10}
                rows={6}
                placeholder="Symptoms, root causes, diagnostic checks, and remediation steps..."
                required
              />
            </label>
            <div className="actions">
              <button type="submit" className="btn-primary" disabled={submitting}>
                {submitting ? 'Saving...' : 'Save Runbook'}
              </button>
              <button
                type="button"
                onClick={() => setShowModal(false)}
                disabled={submitting}
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      <div className="workspace-layout">
        <div className="workspace-main">
          <form onSubmit={handleSearchSubmit} className="runbooks-toolbar">
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search runbooks (e.g. redis, 504, docker, ssl, jwt)..."
            />
            <select
              value={category}
              onChange={(e) => handleCategoryChange(e.target.value)}
            >
              <option value="ALL">All Categories</option>
              <option value="RUNBOOK">RUNBOOK</option>
              <option value="ARCHITECTURE">ARCHITECTURE</option>
              <option value="POSTMORTEM">POSTMORTEM</option>
            </select>
            <button type="submit" className="btn-primary">
              Search
            </button>
            {search && (
              <button
                type="button"
                className="btn-ghost"
                onClick={() => {
                  setSearch('');
                  loadRunbooks('', category);
                }}
              >
                Reset
              </button>
            )}
          </form>

          {loading ? (
            <p>Loading runbooks...</p>
          ) : runbooks.length === 0 ? (
            <p className="muted-text">No runbooks matched your search.</p>
          ) : (
            <div className="runbooks-list">
              {runbooks.map((rb) => {
                const isExpanded = expandedId === rb.id;
                const tags = rb.doc_metadata?.tags || [];
                return (
                  <div key={rb.id} className="runbook-card">
                    <div className="runbook-card-header">
                      <div>
                        <h3 className="runbook-title">{rb.title}</h3>
                        <div className="runbook-meta">
                          <span className="status-badge status-running">{rb.category}</span>
                          {rb.service_name && <code>{rb.service_name}</code>}
                          {tags.slice(0, 5).map((t) => (
                            <span key={t} className="source-chip">
                              #{t}
                            </span>
                          ))}
                        </div>
                      </div>
                      <div className="action-cell">
                        <button
                          className="btn-secondary"
                          onClick={() => setExpandedId(isExpanded ? null : rb.id)}
                        >
                          {isExpanded ? 'Collapse' : 'Read'}
                        </button>
                        {editMode && (
                          <button
                            className="btn-danger"
                            onClick={() => handleDelete(rb)}
                            disabled={deletingId === rb.id}
                          >
                            {deletingId === rb.id ? 'Deleting...' : 'Delete'}
                          </button>
                        )}
                      </div>
                    </div>
                    <p className="runbook-content">
                      {isExpanded
                        ? rb.content
                        : rb.content.length > 180
                        ? `${rb.content.slice(0, 180)}...`
                        : rb.content}
                    </p>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <aside className="workspace-sidebar">
          <VoiceAssistant title="Ask About Runbooks (Voice & Chat)" />
        </aside>
      </div>
    </div>
  );
};

export default RunbooksPage;
