import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, ApiError } from "../api/client";
import type { ConversationSummary, Page } from "../api/contracts";
import { Dialog } from "./Dialog";
import { Icon } from "./Icon";

export function ConversationHistory({
  token,
  activeId,
  revision,
  onSelect,
  onDeleted,
}: {
  token: string;
  activeId: string | null;
  revision: number;
  onSelect: (id: string) => void;
  onDeleted: (id: string) => void;
}) {
  const [data, setData] = useState<Page<ConversationSummary>>({
    items: [],
    page: 1,
    page_size: 20,
    total: 0,
  });
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [target, setTarget] = useState<ConversationSummary | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const inFlight = useRef(false);
  const close = useCallback(() => setTarget(null), []);
  useEffect(() => setPage(1), [revision]);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    void api
      .conversations(token, page)
      .then((response) => {
        if (!active) return;
        const lastPage = Math.max(
          1,
          Math.ceil(response.total / response.page_size),
        );
        if (page > lastPage) setPage(lastPage);
        else setData(response);
      })
      .catch((reason) => {
        if (!active) return;
        setData({ items: [], page, page_size: 20, total: 0 });
        setError(
          reason instanceof ApiError && [404, 405, 501].includes(reason.status)
            ? "Conversation history is not available on this backend yet."
            : reason instanceof Error
              ? reason.message
              : "Unable to load conversation history.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token, page, revision, refresh]);
  async function remove() {
    if (!target || inFlight.current) return;
    inFlight.current = true;
    setDeleting(true);
    setDeleteError("");
    try {
      await api.deleteConversation(target.conversation_id, token);
      onDeleted(target.conversation_id);
      setTarget(null);
      setRefresh((value) => value + 1);
    } catch (reason) {
      setDeleteError(
        reason instanceof Error
          ? reason.message
          : "Unable to delete conversation.",
      );
    } finally {
      inFlight.current = false;
      setDeleting(false);
    }
  }
  return (
    <div className="conversation-history">
      {error && (
        <>
          <p className="history-status" role="status">{error}</p>
          <button
            type="button"
            className="text-button"
            disabled={loading}
            onClick={() => setRefresh((value) => value + 1)}
          >
            Retry history
          </button>
        </>
      )}
      {loading && !data.items.length && (
        <p className="history-status" role="status">Loading history…</p>
      )}
      {!loading && !error && !data.items.length && (
        <p className="history-status">No saved conversations yet.</p>
      )}
      <ul className="history-list" aria-label="Conversation history">
        {data.items.map((conversation) => {
          const title = conversation.title || "Untitled conversation";
          return (
            <li key={conversation.conversation_id}>
              <button
                type="button"
                className="history-item"
                title={title}
                aria-current={
                  conversation.conversation_id === activeId ? "true" : undefined
                }
                onClick={() => onSelect(conversation.conversation_id)}
              >
                <span>{title}</span>
              </button>
              <button
                type="button"
                className="icon-button history-delete"
                aria-label={`Delete conversation ${title}`}
                title="Delete conversation"
                onClick={() => {
                  setTarget(conversation);
                  setDeleteError("");
                }}
              >
                <Icon name="trash" size={16} />
              </button>
            </li>
          );
        })}
      </ul>
      {data.total > data.page_size && (
        <div className="pagination">
          <button
            aria-label="Previous history page"
            disabled={loading || page === 1}
            onClick={() => setPage((value) => value - 1)}
          >
            <Icon name="chevron" size={16} />
          </button>
          <span>Page {page}</span>
          <button
            aria-label="Next history page"
            disabled={loading || page * data.page_size >= data.total}
            onClick={() => setPage((value) => value + 1)}
          >
            <Icon name="chevron" size={16} />
          </button>
        </div>
      )}
      {target && createPortal(
        <Dialog title="Delete conversation?" onClose={close} busy={deleting}>
          <p>{target.title || "Untitled conversation"}</p>
          <p>This removes the saved conversation and its messages.</p>
          {deleteError && (
            <p className="notice error" role="alert">
              {deleteError}
            </p>
          )}
          <div className="dialog-actions">
            <button
              className="button secondary"
              disabled={deleting}
              onClick={close}
            >
              Cancel
            </button>
            <button
              className="button primary"
              disabled={deleting}
              onClick={() => void remove()}
            >
              {deleting ? "Deleting…" : "Confirm"}
            </button>
          </div>
        </Dialog>,
        document.body,
      )}
    </div>
  );
}
