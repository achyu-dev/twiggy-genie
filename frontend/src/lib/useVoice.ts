import { useEffect, useRef, useState } from 'react';

import type { Block } from './conversation';

// TypeScript does not describe speech recognition, because not every browser has it
interface Recognition {
  lang: string;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

declare global {
  interface Window {
    SpeechRecognition?: new () => Recognition;
    webkitSpeechRecognition?: new () => Recognition;
  }
}

/** Hindi also understands Hinglish, which mixes in English words. */
export const VOICE_LANGUAGES = { 'en-IN': 'English', 'hi-IN': 'हिंदी' } as const;
export type VoiceLanguage = keyof typeof VOICE_LANGUAGES;

const HINDI = /[\u0900-\u097f]/;
const SAVED_LANGUAGE = 'voice-language';

const PROBLEMS: Record<string, string> = {
  'not-allowed': 'Allow the microphone for this site in your browser, then try again.',
  'service-not-allowed': 'Allow the microphone for this site in your browser, then try again.',
  'audio-capture': 'No microphone was found.',
  'no-speech': 'Nothing was heard. Tap the microphone and try again.',
  network: 'Speech needs an internet connection. You can type instead.',
};

export interface Voice {
  supported: boolean;
  listening: boolean;
  speaking: boolean;
  /** What has been heard so far. */
  heard: string;
  problem: string;
  language: VoiceLanguage;
  listen: (language?: VoiceLanguage) => void;
  /** Stop listening, and use what was heard. */
  finish: () => void;
  /** Read text aloud. */
  speak: (text: string) => void;
  /** Stop listening and speaking, and forget what was heard. */
  quiet: () => void;
}

/** Listen and speak with what the browser has built in. `onHeard` gets the whole sentence. */
export function useVoice(onHeard: (text: string) => void): Voice {
  const Recogniser = window.SpeechRecognition ?? window.webkitSpeechRecognition;
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [heard, setHeard] = useState('');
  const [problem, setProblem] = useState('');
  const [language, setLanguage] = useState<VoiceLanguage>(() =>
    localStorage.getItem(SAVED_LANGUAGE) === 'hi-IN' ? 'hi-IN' : 'en-IN',
  );
  const current = useRef<Recognition | null>(null);

  function quiet() {
    const recognition = current.current;
    current.current = null; // so that its last events are ignored
    recognition?.abort();
    stopSpeaking();
    setListening(false);
    setSpeaking(false);
    setHeard('');
  }

  useEffect(
    () => () => {
      current.current?.abort();
      current.current = null;
      stopSpeaking();
    },
    [],
  );

  function listen(wanted: VoiceLanguage = language) {
    if (!Recogniser) {
      return;
    }
    quiet();
    setProblem('');
    setLanguage(wanted);
    localStorage.setItem(SAVED_LANGUAGE, wanted);
    allowSpeaking();

    const recognition = new Recogniser();
    let text = '';
    recognition.lang = wanted;
    recognition.interimResults = true;
    recognition.onresult = ({ results }) => {
      if (current.current === recognition) {
        text = Array.from(results, (result) => result[0]?.transcript ?? '').join('');
        setHeard(text);
      }
    };
    recognition.onerror = ({ error }) => {
      if (current.current === recognition) {
        setProblem(PROBLEMS[error] ?? 'Your voice could not be understood. Try again, or type.');
      }
    };
    recognition.onend = () => {
      if (current.current === recognition) {
        current.current = null;
        setListening(false);
        setHeard('');
        if (text.trim()) {
          onHeard(text.trim());
        }
      }
    };
    current.current = recognition;
    setListening(true);
    recognition.start();
  }

  function speak(text: string) {
    if (!('speechSynthesis' in window) || !text) {
      return;
    }
    stopSpeaking();
    const speech = new SpeechSynthesisUtterance(text);
    // A Hindi voice also reads Hinglish better
    speech.lang = HINDI.test(text) ? 'hi-IN' : language;
    speech.onend = speech.onerror = () => {
      setSpeaking(false);
    };
    setSpeaking(true);
    window.speechSynthesis.speak(speech);
  }

  return {
    supported: Recogniser !== undefined,
    listening,
    speaking,
    heard,
    problem,
    language,
    listen,
    finish: () => current.current?.stop(),
    speak,
    quiet,
  };
}

function stopSpeaking() {
  if ('speechSynthesis' in window) {
    window.speechSynthesis.cancel();
  }
}

/** Safari only speaks after a tap has started it once, and the answer comes much later than the tap. */
function allowSpeaking() {
  if ('speechSynthesis' in window) {
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(''));
  }
}

/** Put Genie's latest answer in words that sound right when read aloud. */
export function toSpeech(blocks: Block[]): string {
  const answer = blocks.slice(blocks.findLastIndex((block) => block.kind === 'user') + 1);
  const words = answer
    .map((block) => {
      switch (block.kind) {
        case 'choices':
          return block.choices
            .map((dish) => `${dish.name}, ₹${String(dish.price)}. ${dish.taste}.`)
            .join(' ');
        case 'genie':
          return block.text;
        case 'error':
          return block.message;
        default:
          return '';
      }
    })
    .filter(Boolean)
    .join(' ');
  const rupees = HINDI.test(words) ? 'रुपये' : 'rupees';
  return words.replace(
    /₹\s?([\d,]+)/g,
    (_, amount: string) => `${amount.replaceAll(',', '')} ${rupees}`,
  );
}
