import { useCallback, useEffect, useRef, useState } from 'react';

import type { Block } from './conversation';

// TypeScript does not describe speech recognition, because not every browser has it
interface Recognition {
  lang: string;
  interimResults: boolean;
  onstart: (() => void) | null;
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

/** How long to wait for the first word, and after the last one. Browsers do not reliably stop by themselves. */
const FIRST_WORD_MS = 8000;
const SILENCE_MS = 2000;

const NOTHING_HEARD = 'Nothing was heard. Tap the microphone and try again.';
const PROBLEMS: Record<string, string> = {
  'not-allowed': 'Allow the microphone for this site in your browser, then try again.',
  'service-not-allowed':
    'Your browser does not allow speech recognition here. Check its settings, or type instead.',
  'audio-capture': 'No microphone was found.',
  'no-speech': NOTHING_HEARD,
  // Also when Firefox could not download its speech model
  network: 'Your browser could not start speech recognition. Try again, or type instead.',
};

export interface Voice {
  supported: boolean;
  /** From the tap on the microphone until the message is sent. */
  listening: boolean;
  /** Whether the browser hears the user yet. It may first ask for permission or download something. */
  ready: boolean;
  /** Whether an answer is being read aloud. */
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
  const [ready, setReady] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [heard, setHeard] = useState('');
  const [problem, setProblem] = useState('');
  const [language, setLanguage] = useState<VoiceLanguage>(() =>
    localStorage.getItem(SAVED_LANGUAGE) === 'hi-IN' ? 'hi-IN' : 'en-IN',
  );
  const current = useRef<Recognition | null>(null);
  const speech = useRef<SpeechSynthesisUtterance | null>(null);

  const quiet = useCallback(() => {
    const recognition = current.current;
    current.current = null; // so that its last events are ignored
    recognition?.abort();
    speech.current = null;
    stopSpeaking();
    setListening(false);
    setReady(false);
    setSpeaking(false);
    setHeard('');
  }, []);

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
    let failed = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const stopAfter = (pause: number) => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (current.current === recognition) {
          recognition.stop();
        }
      }, pause);
    };
    recognition.lang = wanted;
    recognition.interimResults = true;
    recognition.onstart = () => {
      if (current.current === recognition) {
        setReady(true);
        stopAfter(FIRST_WORD_MS);
      }
    };
    recognition.onresult = ({ results }) => {
      if (current.current === recognition) {
        const before = text;
        text = Array.from(results, (result) => result[0]?.transcript ?? '').join('');
        setReady(true);
        setHeard(text);
        if (text !== before) {
          stopAfter(SILENCE_MS);
        }
      }
    };
    recognition.onerror = ({ error }) => {
      if (current.current === recognition) {
        failed = true;
        setProblem(PROBLEMS[error] ?? 'Your voice could not be understood. Try again, or type.');
      }
    };
    recognition.onend = () => {
      clearTimeout(timer);
      if (current.current === recognition) {
        current.current = null;
        setListening(false);
        setReady(false);
        setHeard('');
        if (text.trim()) {
          onHeard(text.trim());
        } else if (!failed) {
          setProblem(NOTHING_HEARD);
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
    const utterance = new SpeechSynthesisUtterance(text);
    // A Hindi voice also reads Hinglish better
    utterance.lang = HINDI.test(text) ? 'hi-IN' : language;
    // Not before it starts: a computer without voices never starts, and never ends either
    utterance.onstart = () => {
      setSpeaking(speech.current === utterance);
    };
    utterance.onend = utterance.onerror = () => {
      if (speech.current === utterance) {
        speech.current = null;
        setSpeaking(false);
      }
    };
    speech.current = utterance;
    window.speechSynthesis.speak(utterance);
  }

  return {
    supported: Recogniser !== undefined,
    listening,
    ready,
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
