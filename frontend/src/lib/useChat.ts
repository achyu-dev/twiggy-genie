import { useEffect, useRef, useState } from 'react';

import { ApiError, api, explain, talk } from './api';
import { addEvent } from './conversation';
import type { ChatEvent } from './types';

const TRIES = 6;
const PAUSE_MS = 5000;

export interface Chat {
  events: ChatEvent[];
  loading: boolean;
  busy: boolean;
  send: (text: string) => Promise<void>;
  startOver: () => void;
}

/** Keep the conversation. `onToolUsed` runs after each tool, which may have changed the cart or orders. */
export function useChat(onToolUsed: () => void, onLoggedOut: () => void): Chat {
  const [events, setEvents] = useState<ChatEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  /** Whether the old conversation is gone. A new message waits for this, or it would be deleted too. */
  const cleared = useRef(Promise.resolve(true));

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
      if (!(await cleared.current)) {
        return;
      }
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

  /** Show an empty chat at once, and bring the old one back if the server cannot forget it. */
  function startOver() {
    const old = events;
    setEvents([]);
    cleared.current = forget().then(
      () => true,
      (error: unknown) => {
        setEvents((since) => [...old, ...since]);
        fail(error);
        return false;
      },
    );
  }

  return { events, loading, busy, send, startOver };
}

/** Delete the conversation. A server that was asleep needs up to a minute before it answers. */
async function forget(): Promise<void> {
  for (let left = TRIES - 1; ; left--) {
    try {
      await api.startOver();
      return;
    } catch (error) {
      if (!left || !(error instanceof ApiError) || error.code !== 'UNAVAILABLE') {
        throw error;
      }
      await new Promise((resolve) => setTimeout(resolve, PAUSE_MS));
    }
  }
}
