import React, { useState } from 'react';
import { IncidentCreate } from '../api';

type Props = {
  onSubmit: (data: IncidentCreate) => Promise<void> | void;
  onCancel: () => void;
  submitting?: boolean;
  error?: string | null;
};

interface SamplePreset {
  label: string;
  data: IncidentCreate;
}

const SAMPLE_PRESETS: SamplePreset[] = [
  {
    label: 'Login Slowdown',
    data: {
      title: 'High login latency and Redis timeouts on auth-service',
      service_name: 'auth-service',
      severity: 'SEV2',
      raw_alert_payload:
        'ALERT: /oauth/token p99 latency exceeded 2000ms. Logs show ERR_REDIS_TIMEOUT and CACHE_MISS_STORM after recent session cache update.',
    },
  },
  {
    label: 'Site Down (503)',
    data: {
      title: 'api-gateway pods stuck in CrashLoopBackOff returning 503',
      service_name: 'api-gateway',
      severity: 'SEV1',
      raw_alert_payload:
        'P1 ALERT: api-gateway returning HTTP 503 Service Unavailable. Pods restarting with CONFIG_PARSE_ERROR and missing RATE_LIMIT_REDIS_URL.',
    },
  },
  {
    label: 'Delayed Emails',
    data: {
      title: 'Delayed order confirmation emails due to Kafka consumer lag',
      service_name: 'notification-service',
      severity: 'SEV2',
      raw_alert_payload:
        'ALERT: ERR_KAFKA_CONSUMER_LAG on topic order.notifications exceeded 18000 messages. Consumer group experiencing REBALANCE_STORM.',
    },
  },
  {
    label: 'Checkout Timeout',
    data: {
      title: 'Checkout failing with 504 timeout and DB pool exhaustion',
      service_name: 'payment-service',
      severity: 'SEV1',
      raw_alert_payload:
        'P1 ALERT: payment-service 5xx_error_rate > 35% with HTTP 504 on /api/v1/checkout and ERR_PG_POOL_EXHAUSTED.',
    },
  },
  {
    label: 'App Crash (OOM)',
    data: {
      title: 'order-processing crashing with Out of Memory (exit 137)',
      service_name: 'order-processing',
      severity: 'SEV1',
      raw_alert_payload:
        'P1 ALERT: order-processing restarted with OOM_HEAP_LIMIT_EXCEEDED (exit code 137) and CPU at 99% from GC thrashing.',
    },
  },
  {
    label: 'Stripe Errors (502)',
    data: {
      title: 'checkout-gateway returning Stripe 502 errors',
      service_name: 'checkout-gateway',
      severity: 'SEV2',
      raw_alert_payload:
        'ALERT: checkout-gateway returning STRIPE_API_UNAVAILABLE_502 on card authorization. Circuit breaker transitioned to OPEN.',
    },
  },
  {
    label: 'Simple: Disk Full',
    data: {
      title: 'Users cannot upload photos because server disk is full',
      service_name: 'media-worker',
      severity: 'SEV2',
      raw_alert_payload:
        'Simple Alert: Photo uploads are failing because the server ran out of disk space (ENOSPC / ERR_DISK_FULL at 99%).',
    },
  },
  {
    label: 'Simple: Expired SSL',
    data: {
      title: 'Website showing security warning because HTTPS cert expired',
      service_name: 'edge-proxy',
      severity: 'SEV1',
      raw_alert_payload:
        'Simple Alert: Users see a browser security warning. Logs report ERR_TLS_CERT_EXPIRED and x509: certificate has expired.',
    },
  },
  {
    label: 'Simple: Users Blocked (429)',
    data: {
      title: 'Everyone getting blocked with Too Many Requests error',
      service_name: 'rate-limiter',
      severity: 'SEV2',
      raw_alert_payload:
        'Simple Alert: Normal users are getting blocked with HTTP 429 ERR_RATE_LIMIT_EXCEEDED right after a recent update.',
    },
  },
  {
    label: 'Simple: Upload Blocked (403)',
    data: {
      title: 'File uploads failing with Access Denied permission error',
      service_name: 'storage-service',
      severity: 'SEV2',
      raw_alert_payload:
        'Simple Alert: Users cannot upload files because cloud storage returns AccessDenied (403) ERR_S3_FORBIDDEN.',
    },
  },
  {
    label: 'Simple: Slow Profile Page',
    data: {
      title: 'User profile page taking 7 seconds to load',
      service_name: 'user-profile-service',
      severity: 'SEV2',
      raw_alert_payload:
        'Simple Alert: Opening user profiles is very slow (latency > 7000ms) with slow SQL query and ERR_DB_LOCK_WAIT_TIMEOUT.',
    },
  },
  {
    label: 'Simple: Search Frozen',
    data: {
      title: 'Search bar timing out with 100% server CPU',
      service_name: 'search-service',
      severity: 'SEV1',
      raw_alert_payload:
        'Simple Alert: Search bar froze for customers. CPU hit 99.7% with ERR_RETRY_STORM and 5000ms timeouts.',
    },
  },
];

const IncidentForm: React.FC<Props> = ({ onSubmit, onCancel, submitting = false, error = null }) => {
  const [title, setTitle] = useState('');
  const [service_name, setService] = useState('');
  const [severity, setSeverity] = useState('SEV2');
  const [raw_alert_payload, setPayload] = useState('');
  const [validationError, setValidationError] = useState<string | null>(null);

  const applyPreset = (preset: SamplePreset) => {
    setTitle(preset.data.title);
    setService(preset.data.service_name);
    setSeverity(preset.data.severity);
    setPayload(preset.data.raw_alert_payload);
    setValidationError(null);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedTitle = title.trim();
    const trimmedService = service_name.trim();
    const trimmedPayload = raw_alert_payload.trim();

    if (trimmedTitle.length < 5) {
      setValidationError('Title must be at least 5 characters.');
      return;
    }
    if (trimmedService.length < 2) {
      setValidationError('Service name must be at least 2 characters.');
      return;
    }
    if (trimmedPayload.length < 10) {
      setValidationError('Raw alert payload must be at least 10 characters.');
      return;
    }

    setValidationError(null);
    onSubmit({
      title: trimmedTitle,
      service_name: trimmedService,
      severity,
      raw_alert_payload: trimmedPayload,
    });
  };

  const displayError = validationError || error;

  return (
    <div className="modal">
      <form onSubmit={handleSubmit}>
        <h2>Create Incident</h2>

        <div className="preset-box">
          <span className="preset-title">Not sure what to enter? Pick a ready-made scenario:</span>
          <div className="preset-grid">
            {SAMPLE_PRESETS.map((preset) => (
              <button
                key={preset.label}
                type="button"
                className="preset-btn"
                onClick={() => applyPreset(preset)}
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>

        {displayError && <div className="error-banner">{displayError}</div>}

        <label>
          Title:
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            minLength={5}
            maxLength={255}
            placeholder="e.g. payment-service 504 Gateway Timeout"
            required
          />
        </label>
        <label>
          Service Name:
          <input
            value={service_name}
            onChange={(e) => setService(e.target.value)}
            minLength={2}
            maxLength={100}
            placeholder="e.g. payment-service, auth-service, api-gateway"
            required
          />
        </label>
        <label>
          Severity:
          <select value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="SEV1">SEV1 (Critical)</option>
            <option value="SEV2">SEV2 (Major)</option>
            <option value="SEV3">SEV3 (Minor)</option>
          </select>
        </label>
        <label>
          Raw Alert Payload:
          <textarea
            value={raw_alert_payload}
            onChange={(e) => setPayload(e.target.value)}
            minLength={10}
            rows={4}
            placeholder="Describe the error message or paste an alert..."
            required
          />
        </label>
        <div className="actions">
          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? 'Creating...' : 'Create'}
          </button>
          <button type="button" onClick={onCancel} disabled={submitting}>
            Cancel
          </button>
        </div>
      </form>
    </div>
  );
};

export default IncidentForm;
