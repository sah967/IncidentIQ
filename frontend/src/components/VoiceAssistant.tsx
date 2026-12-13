import React, { useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import {
  askAssistant,
  AssistantSource,
  AssistantStatus,
  getAssistantStatus,
} from '../api';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  sources?: AssistantSource[];
  provider?: string;
}

interface Props {
  incidentId?: string;
  runId?: string;
  serviceName?: string;
  title?: string;
}

const HOME_PROMPTS = [
  'How does IncidentIQ work?',
  'What causes DB pool exhaustion and 504 errors?',
  'How do we fix Kubernetes CrashLoopBackOff?',
  'Why would an SSL certificate cause website errors?',
];

const RUN_PROMPTS = [
  'Explain the root cause in simple words',
  'Which code update or deployment caused this?',
  'What should we do immediately to fix it?',
];

const VoiceAssistant: React.FC<Props> = ({
  incidentId,
  runId,
  serviceName,
  title = 'RAG Voice Assistant',
}) => {
  const [minimized, setMinimized] = useState(false);
  const [maximized, setMaximized] = useState(false);
  const [floating, setFloating] = useState(false);
  const [position, setPosition] = useState<{ x: number; y: number } | null>(null);
  const [dragging, setDragging] = useState(false);

  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusInfo, setStatusInfo] = useState<AssistantStatus | null>(null);

  const panelRef = useRef<HTMLElement | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const recognitionRef = useRef<any>(null);
  const dragOffsetRef = useRef<{ dx: number; dy: number }>({ dx: 0, dy: 0 });

  useEffect(() => {
    getAssistantStatus()
      .then(setStatusInfo)
      .catch(() => setStatusInfo(null));

    return () => {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
      if ('speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  useEffect(() => {
    if (!dragging) return;

    const handlePointerMove = (e: PointerEvent) => {
      const panelWidth = panelRef.current?.offsetWidth || 400;
      const panelHeight = panelRef.current?.offsetHeight || 120;
      const maxX = Math.max(8, window.innerWidth - panelWidth - 8);
      const maxY = Math.max(8, window.innerHeight - Math.min(panelHeight, 80) - 8);

      const nextX = Math.min(Math.max(8, e.clientX - dragOffsetRef.current.dx), maxX);
      const nextY = Math.min(Math.max(8, e.clientY - dragOffsetRef.current.dy), maxY);
      setPosition({ x: nextX, y: nextY });
    };

    const handlePointerUp = () => {
      setDragging(false);
    };

    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
    };
  }, [dragging]);

  const startDragging = (e: React.PointerEvent<HTMLDivElement>) => {
    if (maximized) return;
    const target = e.target as HTMLElement;
    if (target.closest('button, input, label, select, textarea')) return;

    const rect = panelRef.current?.getBoundingClientRect();
    if (!rect) return;

    e.preventDefault();
    dragOffsetRef.current = {
      dx: e.clientX - rect.left,
      dy: e.clientY - rect.top,
    };
    setPosition({ x: rect.left, y: rect.top });
    setFloating(true);
    setDragging(true);
  };

  const toggleMaximize = () => {
    setMinimized(false);
    setMaximized((prev) => !prev);
  };

  const toggleMinimize = () => {
    setMaximized(false);
    setMinimized((prev) => !prev);
  };

  const dockBack = () => {
    setFloating(false);
    setMaximized(false);
    setPosition(null);
  };

  const speakText = (text: string) => {
    if (!autoSpeak || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.rate = 1.0;
    utterance.onstart = () => setSpeaking(true);
    utterance.onend = () => setSpeaking(false);
    utterance.onerror = () => setSpeaking(false);
    window.speechSynthesis.speak(utterance);
  };

  const stopSpeaking = () => {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
    setSpeaking(false);
  };

  const sendQuestion = async (questionText: string) => {
    const trimmed = questionText.trim();
    if (!trimmed || loading) return;

    setError(null);
    const historyPayload = messages.slice(-6).map((m) => ({
      role: m.role,
      content: m.content,
    }));

    setMessages((prev) => [...prev, { role: 'user', content: trimmed }]);
    setInput('');
    setLoading(true);

    try {
      const res = await askAssistant({
        question: trimmed,
        incident_id: incidentId,
        run_id: runId,
        service_name: serviceName,
        history: historyPayload,
      });

      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: res.answer,
          sources: res.sources,
          provider: res.provider,
        },
      ]);
      speakText(res.answer);
    } catch (err: any) {
      setError(
        err?.response?.data?.detail ||
          err?.message ||
          'Failed to get an answer from the assistant.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    sendQuestion(input);
  };

  const toggleVoiceInput = () => {
    const SpeechRecognition =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;

    if (!SpeechRecognition) {
      setError('Voice input requires Chrome or Edge (Web Speech API not supported in this browser).');
      return;
    }

    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }

    setError(null);
    const recognition = new SpeechRecognition();
    recognition.lang = 'en-US';
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => setListening(true);
    recognition.onend = () => setListening(false);
    recognition.onerror = (event: any) => {
      setListening(false);
      if (event?.error !== 'aborted') {
        setError(`Microphone error: ${event?.error || 'unable to listen'}`);
      }
    };
    recognition.onresult = (event: any) => {
      const transcript = event?.results?.[0]?.[0]?.transcript || '';
      if (transcript.trim()) {
        setInput(transcript);
        sendQuestion(transcript);
      }
    };

    recognitionRef.current = recognition;
    recognition.start();
  };

  const starterPrompts = runId || incidentId ? RUN_PROMPTS : HOME_PROMPTS;

  const panelClasses = [
    'assistant-panel',
    floating && !maximized ? 'assistant-floating' : '',
    maximized ? 'assistant-maximized' : '',
    dragging ? 'assistant-dragging' : '',
  ]
    .filter(Boolean)
    .join(' ');

  const floatingStyle: React.CSSProperties | undefined =
    floating && !maximized && position
      ? { left: `${position.x}px`, top: `${position.y}px` }
      : undefined;

  return (
    <>
      {maximized && <div className="assistant-backdrop" onClick={() => setMaximized(false)} />}
      {floating && !maximized && (
        <div className="assistant-docked-placeholder">
          <span>Assistant is floating</span>
          <button type="button" className="btn-secondary" onClick={dockBack}>
            Dock Back Here
          </button>
        </div>
      )}
      <section ref={panelRef} className={panelClasses} style={floatingStyle}>
        <div
          className={`assistant-header ${!maximized ? 'assistant-drag-handle' : ''}`}
          onPointerDown={startDragging}
          title={!maximized ? 'Drag header to move chatbot anywhere' : undefined}
        >
          <div className="assistant-title-row">
            {!maximized && <span className="drag-grip" aria-hidden="true">⋮⋮</span>}
            <h3>{title}</h3>
            {statusInfo && (
              <span
                className={`status-badge ${
                  statusInfo.mistral_configured ? 'status-completed' : 'status-open'
                }`}
              >
                {statusInfo.mistral_configured
                  ? `Mistral (${statusInfo.mistral_model})`
                  : 'Mistral key not set (using fallback)'}
              </span>
            )}
            <span
              className="guardrail-tag"
              title="Prompt-injection filtering and PII/secret redaction enabled"
            >
              Injection &amp; PII Guard
            </span>
          </div>
          <div className="assistant-controls">
            <label className="speak-toggle">
              <input
                type="checkbox"
                checked={autoSpeak}
                onChange={(e) => setAutoSpeak(e.target.checked)}
              />
              Speak
            </label>
            {speaking && (
              <button type="button" className="btn-ghost" onClick={stopSpeaking}>
                Stop Audio
              </button>
            )}
            {floating && !maximized && (
              <button type="button" className="btn-ghost" onClick={dockBack} title="Dock back to sidebar">
                Dock
              </button>
            )}
            <button
              type="button"
              className="btn-ghost"
              onClick={toggleMaximize}
              title={maximized ? 'Restore size' : 'Maximize chatbot'}
            >
              {maximized ? 'Restore' : 'Maximize'}
            </button>
            <button
              type="button"
              className="btn-ghost"
              onClick={toggleMinimize}
              title={minimized ? 'Expand chatbot' : 'Minimize chatbot'}
            >
              {minimized ? 'Expand' : 'Minimize'}
            </button>
          </div>
        </div>

        {!minimized && (
          <div className="assistant-body">
            <div className="starter-chips">
              {starterPrompts.map((q) => (
                <button
                  key={q}
                  type="button"
                  className="preset-btn"
                  onClick={() => sendQuestion(q)}
                  disabled={loading}
                >
                  {q}
                </button>
              ))}
              {messages.length > 0 && (
                <button
                  type="button"
                  className="preset-btn"
                  onClick={() => setMessages([])}
                  disabled={loading}
                >
                  Clear Chat
                </button>
              )}
            </div>

            {error && <div className="error-banner">{error}</div>}

            <div className={`chat-log ${maximized ? 'chat-log-maximized' : ''}`}>
              {messages.length === 0 ? (
                <p className="muted-text">
                  Ask any technology, incident, or runbook question by typing or clicking{' '}
                  <strong>Speak</strong> — uses your 42-doc RAG knowledge base plus general tech Q&amp;A. Drag the{' '}
                  <code>⋮⋮</code> header to move this box anywhere!
                </p>
              ) : (
                messages.map((m, idx) => (
                  <div key={idx} className={`chat-bubble chat-${m.role}`}>
                    <div className="chat-role">
                      {m.role === 'user' ? 'You' : `Assistant${m.provider ? ` (${m.provider})` : ''}`}
                    </div>
                    <div className="chat-text">
                      {m.role === 'assistant' ? (
                        <ReactMarkdown>{m.content}</ReactMarkdown>
                      ) : (
                        m.content
                      )}
                    </div>
                    {m.sources && m.sources.length > 0 && (
                      <div className="chat-sources">
                        {m.sources.map((s, sIdx) => (
                          <span key={sIdx} className="source-chip">
                            {s.title}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
              {loading && <p className="muted-text">Searching runbooks &amp; thinking...</p>}
              <div ref={chatEndRef} />
            </div>

            <form onSubmit={handleSubmit} className="assistant-form">
              <button
                type="button"
                className={`btn-mic ${listening ? 'mic-active' : ''}`}
                onClick={toggleVoiceInput}
                disabled={loading}
              >
                {listening && <span className="pulse-dot" aria-hidden="true" />}
                {listening ? 'Listening...' : 'Speak'}
              </button>
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask about any incident, error code, or runbook..."
                disabled={loading}
              />
              <button type="submit" className="btn-primary" disabled={loading || !input.trim()}>
                {loading ? 'Asking...' : 'Ask'}
              </button>
            </form>
          </div>
        )}
      </section>
    </>
  );
};

export default VoiceAssistant;
