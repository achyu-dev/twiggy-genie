import { useCallback, useEffect, useState } from 'react';

import { AuthScreen } from './components/AuthScreen';
import { Home } from './components/Home';
import { Logo } from './components/Sprig';
import { ApiError, api } from './lib/api';
import type { Account } from './lib/types';

const RETRY_MS = 5000;

type State = 'loading' | 'unreachable' | 'logged out' | Account;

export function App() {
  const [state, setState] = useState<State>('loading');
  const logOut = useCallback(() => {
    setState('logged out');
  }, []);

  // Keeps trying, because a free server that was asleep takes about a minute to start
  useEffect(() => {
    let left = false;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      let next: State;
      try {
        next = await api.account();
      } catch (error) {
        const loggedOut = error instanceof ApiError && error.status === 401;
        next = loggedOut ? 'logged out' : 'unreachable';
      }
      if (left) {
        return;
      }
      setState(next);
      if (next === 'unreachable') {
        timer = setTimeout(() => void load(), RETRY_MS);
      }
    }
    void load();
    return () => {
      left = true;
      clearTimeout(timer);
    };
  }, []);

  if (state === 'loading' || state === 'unreachable') {
    return (
      <main className="grid min-h-full place-content-center justify-items-center gap-3 p-6 text-center">
        <Logo className="size-12 animate-breathe" />
        {state === 'loading' ? (
          <p className="animate-appear-late text-muted">Starting up. This can take a minute.</p>
        ) : (
          <p role="status">Twiggy cannot be reached. Trying again…</p>
        )}
      </main>
    );
  }
  if (state === 'logged out') {
    return <AuthScreen onLogIn={setState} />;
  }
  return <Home account={state} onAccount={setState} onLoggedOut={logOut} />;
}
