import { useEffect, useRef, useState, type SubmitEvent } from 'react';

import { api, explain } from '../lib/api';
import { readProfile } from '../lib/readProfile';
import type { Account } from '../lib/types';
import { ProfileFields } from './ProfileFields';

interface Props {
  account: Account;
  onSave: (account: Account) => void;
  onClose: () => void;
  onLogOut: () => void;
}

export function ProfileDialog({ account, onSave, onClose, onLogOut }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  async function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const profile = readProfile(event.currentTarget, account.profile);
    setBusy(true);
    setProblem('');
    try {
      onSave(await api.saveProfile(profile));
    } catch (error) {
      setProblem(explain(error));
      setBusy(false);
    }
  }

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      aria-labelledby="profile-title"
      className="m-auto w-[min(36rem,calc(100%-2rem))] rounded-2xl border border-line bg-page p-5 text-ink backdrop:bg-black/50 sm:p-7"
    >
      <form onSubmit={(event) => void save(event)} className="grid gap-5">
        <div>
          <h2 id="profile-title" className="text-2xl font-semibold">
            Your profile
          </h2>
          <p className="break-words text-muted">{account.email}</p>
        </div>
        <ProfileFields profile={account.profile} />
        {problem && (
          <p role="alert" className="text-chilli">
            {problem}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <button disabled={busy} className="button button-main">
            Save
          </button>
          <button type="button" onClick={onClose} className="button button-quiet">
            Cancel
          </button>
          <button type="button" onClick={onLogOut} className="button ml-auto text-chilli">
            Log out
          </button>
        </div>
      </form>
    </dialog>
  );
}
