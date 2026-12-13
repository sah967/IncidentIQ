import React, { useState } from 'react';
import { clearAdminKey, setAdminKey, verifyAdminKey } from '../api';

interface Props {
  open: boolean;
  title?: string;
  description?: string;
  onSuccess: () => void;
  onCancel: () => void;
}

const AdminPasscodeModal: React.FC<Props> = ({
  open,
  title = 'Admin Authorization Required',
  description = 'Enter the admin passcode to authorize this action.',
  onSuccess,
  onCancel,
}) => {
  const [passcode, setPasscode] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = passcode.trim();
    if (!trimmed) {
      setError('Please enter the admin passcode.');
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      await verifyAdminKey(trimmed);
      setAdminKey(trimmed);
      setPasscode('');
      onSuccess();
    } catch {
      clearAdminKey();
      setError('Invalid admin passcode. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleClose = () => {
    setPasscode('');
    setError(null);
    onCancel();
  };

  return (
    <div className="modal">
      <form className="modal-card modal-card-sm" onSubmit={handleSubmit}>
        <h2>{title}</h2>
        <p className="muted-text" style={{ marginBottom: '0.9rem' }}>
          {description}
        </p>
        {error && <div className="error-banner">{error}</div>}
        <label>
          Admin Passcode:
          <input
            type="password"
            value={passcode}
            onChange={(e) => setPasscode(e.target.value)}
            placeholder="Enter admin passcode..."
            autoFocus
            required
          />
        </label>
        <div className="actions">
          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? 'Verifying...' : 'Verify & Continue'}
          </button>
          <button type="button" onClick={handleClose} disabled={submitting}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
};

export default AdminPasscodeModal;
