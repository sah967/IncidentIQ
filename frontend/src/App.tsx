import React from 'react';
import { Routes, Route, Navigate, NavLink } from 'react-router-dom';
import IncidentList from './pages/IncidentList';
import InvestigationView from './pages/InvestigationView';
import RunbooksPage from './pages/RunbooksPage';

const App: React.FC = () => {
  return (
    <>
      <nav className="top-nav">
        <div className="top-nav-inner">
          <span className="brand-name">IncidentIQ</span>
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
