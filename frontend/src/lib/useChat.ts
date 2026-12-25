import { useEffect, useState } from 'react';

import { ApiError, api, explain, talk } from './api';
import { addEvent } from './conversation';
import type { ChatEvent } from './types';

export interface Chat {
  events: ChatEvent[];
  loading: boolean;
  busy: boolean;
  send: (text: string) => Promise<void>;
  startOver: () => Promise<void>;
}

/** Keep the conversation. `onToolUsed` runs after each tool, which may have changed the cart or orders. */
export function useChat(onToolUsed: () => void, onLoggedOut: () => void): Chat {
  const [events, setEvents] = useState<ChatEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  function fail(error: unknown) {
    if (error instanceof ApiError && error.status === 401) {
      onLoggedOut();
      return;
    }
    // Genie carries on when the connection breaks, so the answer will be there after a reload
    const message =
      error instanceof ApiError
        ? error.message
        : 'The connection was lost. Reload the page to see the rest of the answer.';
    setEvents((before) => addEvent(before, { type: 'error', code: 'FAILED', message }));
  }

  useEffect(() => {
    let left = false;
    api
      .conversation()
      .then((history) => {
        if (!left) setEvents(history);
      })
      .catch((error: unknown) => {
        if (!left) setEvents([{ type: 'error', code: 'FAILED', message: explain(error) }]);
      })
      .finally(() => {
        if (!left) setLoading(false);
      });
    return () => {
      left = true;
    };
  }, []);

  async function send(text: string) {
    setBusy(true);
    setEvents((before) => [...before, { type: 'user', text }]);
    try {
      for await (const event of talk(text)) {
        setEvents((before) => addEvent(before, event));
        if (event.type === 'tool_result') {
          onToolUsed();
        }
      }
    } catch (error) {
      fail(error);
    } finally {
      setBusy(false);
    }
  }

  async function startOver() {
    try {
      await api.startOver();
      setEvents([]);
    } catch (error) {
      fail(error);
    }
  }

  return { events, loading, busy, send, startOver };
}
