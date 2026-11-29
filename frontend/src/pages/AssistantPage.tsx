import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { createPortal } from "react-dom";
import { Link, useOutletContext } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { SearchMode } from "../api/contracts";
import {
  citationLocation,
  productRole,
  toAssistantResponse,
  toMessages,
} from "../api/adapters";
import { useAuth } from "../context/AuthContext";
import { Icon } from "../components/Icon";
import { SourceDrawer } from "../components/SourceDrawer";
import { ConversationHistory } from "../components/ConversationHistory";
import type { Message, PreviewSelection } from "../types";

const suggestions = [
  {
    title: "Time off & benefits",
    question: "How many days of annual leave do employees receive?",
    icon: "clock" as const,
  },
  {
    title: "Working remotely",
    question: "What is our remote work policy?",
    icon: "folder" as const,
  },
  {
    title: "Getting started",
    question: "What should I complete during my first week?",
    icon: "check" as const,
  },
];

function mergeSavedMessages(current: Message[], saved: Message[]): Message[] {
  const remaining = new Map(saved.map((message) => [message.id, message]));
  const retained = current.flatMap((message) => {
    if (message.search_mode) return [message];
    const updated = remaining.get(message.id);
    remaining.delete(message.id);
    return updated ? [updated] : [];
  });
  return [...retained, ...remaining.values()];
}

export function AssistantPage() {
  const { session } = useAuth();
  const assistantSidebar = useOutletContext<HTMLDivElement | null>();
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [searchMode, setSearchMode] = useState<SearchMode>("hybrid");
  const [busy, setBusy] = useState(false);
  const [selection, setSelection] = useState<PreviewSelection | null>(null);
  const [copied, setCopied] = useState("");
  const [copyError, setCopyError] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [historyRevision, setHistoryRevision] = useState(0);
  const [searchOnly, setSearchOnly] = useState(false);
  const [serviceNotice, setServiceNotice] = useState("");
  const [loadingConversation, setLoadingConversation] = useState(false);
  const [loadError, setLoadError] = useState("");
  const sending = useRef(false);
  const requestNumber = useRef(0);
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const copyTimer = useRef<ReturnType<typeof setTimeout>>();
  const closePreview = useCallback(() => setSelection(null), []);
  useEffect(
    () => () => {
      requestNumber.current += 1;
      clearTimeout(copyTimer.current);
    },
    [],
  );
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, busy]);
  async function ask(
    value: string,
    retrievalMode: SearchMode | null = searchOnly ? searchMode : null,
  ) {
    const query = value.trim();
    if (
      !query ||
      sending.current ||
      loadingConversation ||
      loadError ||
      query.length > 500
    )
      return;
    sending.current = true;
    const request = ++requestNumber.current;
    const questionId = crypto.randomUUID();
    setMessages((previous) => [
      ...previous,
      {
        id: questionId,
        kind: "user",
        content: query,
        search_mode: retrievalMode ?? undefined,
      },
    ]);
    setQuestion("");
    setBusy(true);
    let savedId = retrievalMode === null ? conversationId : null;
    try {
      if (retrievalMode === null && !savedId) {
        try {
          const created = await api.createConversation(
            session!.access_token,
            query.slice(0, 80),
          );
          setHistoryRevision((value) => value + 1);
          if (request !== requestNumber.current) return;
          savedId = created.conversation_id;
          setConversationId(savedId);
        } catch (reason) {
          if (
            !(reason instanceof ApiError) ||
            ![404, 405, 501].includes(reason.status)
          )
            throw reason;
          if (request !== requestNumber.current) return;
          retrievalMode = searchMode;
          setMessages((previous) =>
            previous.map((message) =>
              message.id === questionId
                ? { ...message, search_mode: searchMode }
                : message,
            ),
          );
          setSearchOnly(true);
          setServiceNotice(
            "Conversation saving is not available on this backend yet. This conversation is search-only and will not be saved.",
          );
        }
      }
      if (savedId) {
        await api.sendMessage(savedId, query, session!.access_token);
        setHistoryRevision((value) => value + 1);
        if (request !== requestNumber.current) return;
        const conversation = await api.conversation(
          savedId,
          session!.access_token,
        );
        if (request === requestNumber.current) {
          const saved = toMessages(conversation.messages);
          setMessages((previous) => mergeSavedMessages(previous, saved));
        }
      } else if (retrievalMode !== null) {
        const mode = retrievalMode;
        const response = toAssistantResponse(
          await api.search(query, session!.access_token, { search_mode: mode }),
        );
        if (request === requestNumber.current)
          setMessages((previous) => [
            ...previous,
            {
              id: response.request_id,
              kind: "assistant",
              content: response.answer,
              citations: response.citations,
              search_mode: mode,
            },
          ]);
      }
    } catch (reason) {
      if (request === requestNumber.current && savedId) {
        setLoadError(
          `${reason instanceof Error ? reason.message : "Unable to confirm message delivery."} Reload this conversation before sending again to avoid duplicate messages.`,
        );
        setHistoryRevision((value) => value + 1);
      } else if (request === requestNumber.current)
        setMessages((previous) => [
          ...previous,
          {
            id: crypto.randomUUID(),
            kind: "assistant",
            failed: true,
            search_mode: retrievalMode ?? undefined,
            content:
              reason instanceof Error
                ? reason.message
                : "Unable to get an answer. Please try again.",
          },
        ]);
    } finally {
      if (request === requestNumber.current) {
        sending.current = false;
        setBusy(false);
        input.current?.focus();
      }
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(question);
  }
  function keydown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      void ask(question);
    }
  }
  function newConversation() {
    requestNumber.current += 1;
    setMessages([]);
    setQuestion("");
    setBusy(false);
    setSelection(null);
    setCopyError("");
    setCopied("");
    clearTimeout(copyTimer.current);
    setConversationId(null);
    setSearchOnly(false);
    setServiceNotice("");
    setLoadingConversation(false);
    setLoadError("");
    sending.current = false;
    input.current?.focus();
  }
  async function loadConversation(id: string) {
    const request = ++requestNumber.current;
    sending.current = false;
    setBusy(false);
    setLoadingConversation(true);
    setLoadError("");
    setConversationId(id);
    setSearchOnly(false);
    setServiceNotice("");
    setMessages([]);
    setSelection(null);
    setQuestion("");
    setCopyError("");
    setCopied("");
    try {
      const conversation = await api.conversation(id, session!.access_token);
      if (request === requestNumber.current)
        setMessages(toMessages(conversation.messages));
    } catch (reason) {
      if (request === requestNumber.current)
        setLoadError(
          reason instanceof ApiError && [403, 404].includes(reason.status)
            ? "This conversation is unavailable or belongs to another account."
            : reason instanceof Error
              ? reason.message
              : "Unable to restore conversation.",
        );
    } finally {
      if (request === requestNumber.current) setLoadingConversation(false);
    }
  }
  async function copy(message: Message) {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(message.id);
      setCopyError("");
      clearTimeout(copyTimer.current);
      copyTimer.current = setTimeout(() => setCopied(""), 2000);
    } catch {
      setCopyError(
        "Clipboard access is unavailable. Select the text to copy it.",
      );
    }
  }
  return (
    <div className="assistant-page">
      {assistantSidebar && createPortal(
        <>
          <div className="assistant-sidebar-actions">
            <button
              type="button"
              className={`nav-link ${searchOnly ? "active" : ""}`}
              aria-label="Search mode"
              aria-pressed={searchOnly}
              title="Search mode"
              onClick={() => {
                setSearchOnly((active) => !active);
                setServiceNotice("");
                input.current?.focus({ preventScroll: true });
              }}
            >
              <Icon name="search" />
              <span className="sidebar-text">Search mode</span>
            </button>
            <button
              type="button"
              className="nav-link"
              aria-label="New conversation"
              title="New conversation"
              onClick={newConversation}
            >
              <Icon name="plus" />
              <span className="sidebar-text">New conversation</span>
            </button>
          </div>
          <ConversationHistory
            token={session!.access_token}
            activeId={conversationId}
            revision={historyRevision}
            onSelect={(id) => void loadConversation(id)}
            onDeleted={(id) => {
              if (id === conversationId) newConversation();
            }}
          />
        </>,
        assistantSidebar,
      )}
      <header className="page-heading">
        <div>
          <h1>Knowledge assistant</h1>
          <p>
            {searchOnly
              ? "Find matching document excerpts. Searches aren’t saved."
              : "Get answers backed by your documents. Conversations are saved to your history."}
          </p>
        </div>
      </header>
      {serviceNotice && (
        <p className="notice" role="status">
          {serviceNotice}
        </p>
      )}
      {loadingConversation && (
        <p className="loading-state" role="status">
          Restoring conversation…
        </p>
      )}
      {loadError && (
        <p className="notice error" role="alert">
          {loadError}{" "}
          {conversationId && (
            <button
              className="text-button"
              onClick={() => void loadConversation(conversationId)}
            >
              Reload conversation
            </button>
          )}
        </p>
      )}
      <div className="assistant-scope">
        <span>
          <Icon name="shield" size={15} />
          {productRole(session!.user.role) === "admin"
            ? "Levels 1–3 available"
            : "Level 1 knowledge"}
        </span>
        <Link to="/documents">
          Browse documents
          <Icon name="chevron" size={14} />
        </Link>
      </div>
      <div
        className={`conversation ${messages.length === 0 ? "is-empty" : ""}`}
        role="log"
        aria-label="Conversation"
        aria-live="polite"
      >
        {messages.length === 0 && !loadingConversation && !loadError ? (
          <section className="assistant-welcome">
            <div className="welcome-symbol">
              <Icon name="sparkles" size={34} />
            </div>
            <h2>
              {searchOnly
                ? "What would you like to find?"
                : "What would you like to know?"}
            </h2>
            <p>
              {searchOnly
                ? "Search policies and other documents using the retrieval method below."
                : "Explore policies, find guidance, and get answers with sources you can verify."}
            </p>
            <div className="suggestion-grid">
              {suggestions.map((item) => (
                <button
                  className="suggestion"
                  key={item.title}
                  disabled={busy || loadingConversation || !!loadError}
                  onClick={() => void ask(item.question)}
                >
                  <span className="suggestion-icon">
                    <Icon name={item.icon} size={20} />
                  </span>
                  <strong>{item.title}</strong>
                  <span>{item.question}</span>
                  <Icon name="chevron" className="suggestion-arrow" size={16} />
                </button>
              ))}
            </div>
          </section>
        ) : (
          <div className="message-list">
            {messages.map((message) => (
              <article
                key={message.id}
                className={`message ${message.kind} ${message.failed ? "message-error" : ""}`}
              >
                <div className="message-avatar">
                  {message.kind === "assistant" ? (
                    <Icon name="sparkles" size={21} />
                  ) : (
                    session!.user.name
                      .split(" ")
                      .map((part) => part[0])
                      .join("")
                  )}
                </div>
                <div className="message-body">
                  <div className="message-label">
                    {message.kind === "assistant"
                      ? message.search_mode
                        ? "Search results"
                        : "Knowledge assistant"
                      : "You"}
                    {message.created_at && (
                      <time
                        className="message-time"
                        dateTime={message.created_at}
                      >
                        {new Date(message.created_at).toLocaleString()}
                      </time>
                    )}
                  </div>
                  <div className="answer-text">
                    {message.content.split("\n\n").map((paragraph, index) => (
                      <p key={index}>{paragraph}</p>
                    ))}
                  </div>
                  {!!message.citations?.length && (
                    <div className="citations">
                      <div className="citations-label">
                        SOURCES · {message.citations.length}
                      </div>
                      {message.citations.map((citation, index) => (
                        <button
                          className="citation-card"
                          disabled={citation.unavailable}
                          key={`${citation.document_id}:${citation.id}`}
                          onClick={() =>
                            setSelection({
                              documentId: citation.document_id,
                              citation,
                            })
                          }
                        >
                          <span className="citation-number">{index + 1}</span>
                          <div>
                            <strong>{citation.title}</strong>
                            <span>{citationLocation(citation)}</span>
                            {citation.permission_level !== undefined &&
                              !citation.unavailable && (
                                <span>Level {citation.permission_level}</span>
                              )}
                            {citation.score !== undefined && (
                              <span>Score {citation.score.toFixed(3)}</span>
                            )}
                            {citation.unavailable && (
                              <span>Source unavailable or access changed</span>
                            )}
                          </div>
                          <Icon name="chevron" size={16} />
                        </button>
                      ))}
                    </div>
                  )}
                  {message.kind === "assistant" && !message.failed && (
                    <div className="answer-actions">
                      <button onClick={() => void copy(message)}>
                        <Icon
                          name={copied === message.id ? "check" : "copy"}
                          size={15}
                        />
                        {copied === message.id
                          ? "Copied"
                          : message.search_mode
                            ? "Copy results"
                            : "Copy answer"}
                      </button>
                      {!!message.citations?.length && (
                        <span>
                          <Icon name="check" size={14} />
                          Retrieved excerpts
                        </span>
                      )}
                    </div>
                  )}
                  {message.failed && (
                    <button
                      className="text-button"
                      onClick={() => {
                        const position = messages.findIndex(
                          (item) => item.id === message.id,
                        );
                        const previous = messages[position - 1];
                        if (previous)
                          void ask(previous.content, message.search_mode ?? null);
                      }}
                      disabled={busy}
                    >
                      Try again
                    </button>
                  )}
                </div>
              </article>
            ))}
            {busy && (
              <div className="message assistant">
                <div className="message-avatar">
                  <Icon name="sparkles" size={21} />
                </div>
                <div className="thinking" role="status">
                  <span />
                  <span />
                  <span />
                  Finding supporting sources…
                </div>
              </div>
            )}
            <div ref={bottom} />
          </div>
        )}
      </div>
      <div className="composer-area">
        {searchOnly && (
          <div className="search-controls">
            <label htmlFor="retrieval-method">Retrieval method</label>
            <select
              id="retrieval-method"
              value={searchMode}
              onChange={(event) =>
                setSearchMode(event.target.value as SearchMode)
              }
              disabled={busy}
            >
              <option value="hybrid">Hybrid</option>
              <option value="semantic">Semantic</option>
              <option value="keyword">Keyword</option>
            </select>
          </div>
        )}
        {copyError && (
          <p className="notice error" role="alert">
            {copyError}
          </p>
        )}
        <form className="composer" onSubmit={submit}>
          <label className="sr-only" htmlFor="question">
            Ask a question about your documents
          </label>
          <textarea
            id="question"
            ref={input}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={keydown}
            placeholder={searchOnly ? "Search your documents…" : "Ask a question about your documents…"}
            rows={2}
            maxLength={500}
            disabled={busy || loadingConversation || !!loadError}
          />
          <div className="composer-toolbar">
            <span>Enter to send · Shift + Enter for a new line</span>
            <div>
              <span className="character-count">{question.length}/500</span>
              <button
                className="send-button"
                type="submit"
                disabled={
                  !question.trim() || busy || loadingConversation || !!loadError
                }
                aria-label="Send question"
              >
                {busy ? (
                  <span className="spinner" />
                ) : (
                  <Icon name="arrow" size={20} />
                )}
              </button>
            </div>
          </div>
        </form>
        <p className="composer-note">
          Review the sources to verify important details.
        </p>
      </div>
      {selection && (
        <SourceDrawer selection={selection} onClose={closePreview} />
      )}
    </div>
  );
}
