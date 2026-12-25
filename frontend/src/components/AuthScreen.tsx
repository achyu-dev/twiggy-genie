import { useState, type SubmitEvent } from 'react';

import { ApiError, api, explain } from '../lib/api';
import { readProfile } from '../lib/readProfile';
import type { Account } from '../lib/types';
import { ProfileFields } from './ProfileFields';
import { Logo, Sprig } from './Sprig';

/** Load the account with the new login cookie, which browsers refuse on plain http except on localhost. */
async function readAccount(): Promise<Account> {
  try {
    return await api.account();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      const message =
        'Your browser did not keep the login. Open this page over https, or at http://localhost.';
      throw new ApiError(401, 'COOKIE_REFUSED', message);
    }
    throw error;
  }
}

export function AuthScreen({ onLogIn }: { onLogIn: (account: Account) => void }) {
  const [joining, setJoining] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const details = {
      email: data.get('email') as string,
      password: data.get('password') as string,
    };
    setBusy(true);
    setProblem('');
    try {
      if (joining) {
        await api.signUp({ ...details, profile: readProfile(form) });
      } else {
        await api.logIn(details);
      }
      onLogIn(await readAccount());
    } catch (error) {
      setProblem(explain(error));
      setBusy(false);
    }
  }

  return (
    <div className="grid min-h-full lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <section className="relative overflow-hidden bg-[#174d2a] px-6 py-8 text-white lg:p-12">
        <p className="flex items-center gap-2 text-lg font-semibold">
          <Logo /> Twiggy Genie
        </p>
        <h1 className="relative z-10 mt-6 max-w-[15ch] text-4xl leading-[1.05] font-bold lg:mt-16 lg:text-6xl">
          Say what you feel like eating
        </h1>
        <p className="relative z-10 mt-3 max-w-[34ch] text-lg text-[#d6ead9] lg:mt-5">
          Genie finds it, checks it against your diet and allergies, and orders once you say yes.
        </p>
        <Sprig className="absolute -right-24 -bottom-72 h-[34rem] rotate-[24deg] opacity-0 sm:opacity-100 lg:-right-10 lg:-bottom-40 lg:h-[46rem]" />
      </section>

      <main className="flex items-center justify-center px-5 py-10">
        <form
          key={String(joining)}
          onSubmit={(event) => void submit(event)}
          className={`grid w-full gap-5 ${joining ? 'max-w-xl' : 'max-w-sm'}`}
        >
          <h2 className="text-2xl font-semibold">
            {joining ? 'Create your account' : 'Welcome back'}
          </h2>
          <div className={`grid gap-4 ${joining ? 'sm:grid-cols-2' : ''}`}>
            <label className="grid content-start gap-1.5 font-medium">
              Email
              <input
                type="email"
                name="email"
                required
                autoComplete="email"
                className="field font-normal"
              />
            </label>
            <label className="grid content-start gap-1.5 font-medium">
              Password
              <input
                type="password"
                name="password"
                required
                minLength={joining ? 8 : undefined}
                maxLength={128}
                autoComplete={joining ? 'new-password' : 'current-password'}
                className="field font-normal"
              />
              {joining && (
                <span className="text-sm font-normal text-muted">At least 8 characters</span>
              )}
            </label>
          </div>
          {joining && <ProfileFields />}
          {problem && (
            <p role="alert" className="text-chilli">
              {problem}
            </p>
          )}
          <button disabled={busy} className="button button-main">
            {joining ? 'Create account' : 'Log in'}
          </button>
          <p className="text-center text-muted">
            {joining ? 'Already have an account?' : 'New here?'}{' '}
            <button
              type="button"
              onClick={() => {
                setJoining(!joining);
                setProblem('');
              }}
              className="min-h-11 font-semibold text-leaf underline underline-offset-4"
            >
              {joining ? 'Log in' : 'Create an account'}
            </button>
          </p>
        </form>
      </main>
    </div>
  );
}
