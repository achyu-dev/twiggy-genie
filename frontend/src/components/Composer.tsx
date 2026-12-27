import { useState, type KeyboardEvent } from 'react';

import { VOICE_LANGUAGES, type Voice, type VoiceLanguage } from '../lib/useVoice';

interface Props {
  busy: boolean;
  voice: Voice;
  onSend: (text: string) => void;
}

/** Where the user types or speaks. */
export function Composer({ busy, voice, onSend }: Props) {
  const [text, setText] = useState('');
  const ready = !busy && text.trim() !== '';

  function send() {
    if (ready) {
      onSend(text.trim());
      setText('');
    }
  }

  function sendOnEnter(event: KeyboardEvent) {
    // While composing, as in Hindi keyboards, Enter picks a suggestion
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  }

  return (
    <div className="mx-auto w-full max-w-2xl px-4 pt-1 pb-[max(1rem,env(safe-area-inset-bottom))] sm:px-6">
      {voice.problem && (
        <p role="alert" className="pb-2 text-chilli">
          {voice.problem}
        </p>
      )}
      {voice.listening ? (
        <Listening voice={voice} />
      ) : (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            send();
          }}
          className="flex items-end gap-2"
        >
          <textarea
            aria-label="Message to Genie"
            value={text}
            onChange={(event) => {
              setText(event.target.value);
            }}
            onKeyDown={sendOnEnter}
            rows={1}
            maxLength={1000}
            placeholder="Tell Genie what you want"
            className="field field-sizing-content max-h-40 min-w-0 resize-none"
          />
          {voice.speaking ? (
            <button type="button" onClick={voice.quiet} className="button button-quiet">
              Stop
            </button>
          ) : (
            voice.supported && (
              <button
                type="button"
                aria-label="Speak to Genie"
                disabled={busy}
                onClick={() => {
                  voice.listen();
                }}
                className="button button-quiet px-3"
              >
                <Microphone />
              </button>
            )
          )}
          <button disabled={!ready} className="button button-main">
            Send
          </button>
        </form>
      )}
    </div>
  );
}

function Listening({ voice }: { voice: Voice }) {
  return (
    <div className="grid gap-3 rounded-2xl border border-leaf bg-card p-3">
      <p className="flex min-h-11 items-center gap-3">
        <span className={voice.ready ? 'animate-breathe text-leaf' : 'text-muted'}>
          <Microphone />
        </span>
        <span
          aria-live="polite"
          className={`min-w-0 break-words ${voice.heard ? '' : 'text-muted'}`}
        >
          {voice.ready
            ? voice.heard || 'Listening…'
            : 'Getting ready… Your browser may ask to use the microphone or to download something.'}
        </span>
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Language you speak" className="mr-auto flex gap-1">
          {Object.entries(VOICE_LANGUAGES).map(([code, name]) => (
            <button
              key={code}
              aria-pressed={voice.language === code}
              onClick={() => {
                voice.listen(code as VoiceLanguage);
              }}
              className="button px-3 font-normal text-muted aria-pressed:bg-leaf-soft aria-pressed:font-semibold aria-pressed:text-ink"
            >
              {name}
            </button>
          ))}
        </div>
        <button onClick={voice.quiet} className="button button-quiet">
          Cancel
        </button>
        {voice.ready && (
          <button onClick={voice.finish} className="button button-main">
            Done
          </button>
        )}
      </div>
    </div>
  );
}

function Microphone() {
  return (
    <svg
      viewBox="0 0 24 24"
      aria-hidden="true"
      className="size-5 fill-none stroke-current"
      strokeWidth="2"
      strokeLinecap="round"
    >
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
    </svg>
  );
}
