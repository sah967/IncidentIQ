import React, { useEffect, useState } from 'react';
import { Routes, Route, Navigate, NavLink } from 'react-router-dom';
import IncidentList from './pages/IncidentList';
import InvestigationView from './pages/InvestigationView';
import RunbooksPage from './pages/RunbooksPage';

const App: React.FC = () => {
  // Always open in light (white) mode on initial load / refresh; user can still toggle per session.
  const [theme, setTheme] = useState<'light' | 'dark'>('light');

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  return (
    <>
      <nav className="top-nav">
        <div className="top-nav-inner">
          <div className="nav-left">
            <NavLink to="/" className="brand-name">
              <span className="brand-dot" aria-hidden="true" />
              <span>IncidentIQ</span>
              <span className="brand-pill">AI SRE</span>
            </NavLink>
            <div className="nav-links">
              <NavLink
                to="/"
                end
                className={({ isActive }) => `nav-link ${isActive ? 'nav-link-active' : ''}`}
              >
                Incidents
              </NavLink>
              <NavLink
                to="/runbooks"
                className={({ isActive }) => `nav-link ${isActive ? 'nav-link-active' : ''}`}
              >
                Runbooks (Knowledge Base)
              </NavLink>
            </div>
          </div>
          <button
            type="button"
            className="theme-toggle"
            onClick={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
            aria-label={theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
          >
            <span aria-hidden="true">{theme === 'dark' ? '☀️' : '🌙'}</span>
            <span>{theme === 'dark' ? 'Light Mode' : 'Dark Mode'}</span>
          </button>
        </div>
      </nav>
      <Routes>
        <Route path="/" element={<IncidentList />} />
        <Route path="/runbooks" element={<RunbooksPage />} />
        <Route path="/investigate/:runId" element={<InvestigationView />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </>
  );
};

export default App;
