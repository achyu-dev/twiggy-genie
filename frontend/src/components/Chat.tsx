import { useEffect, useRef } from 'react';

import { rupees, toBlocks, type Block } from '../lib/conversation';
import type { Order, Preview, Suggestion } from '../lib/types';
import type { Chat as ChatState } from '../lib/useChat';
import { toSpeech, useVoice } from '../lib/useVoice';
import { Composer } from './Composer';
import { Lines } from './Lines';
import { OrderTracker } from './OrderTracker';
import { ToolSteps } from './ToolSteps';
import { Welcome } from './Welcome';

interface Props {
  chat: ChatState;
  orders: Order[];
  pending: Preview | null;
  cartIsEmpty: boolean;
  onReorder: (orderId: string) => void;
}

export function Chat({ chat, orders, pending, cartIsEmpty, onReorder }: Props) {
  const list = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const blocks = toBlocks(chat.events);

  // Someone who speaks also wants to hear the answer
  const spoken = useRef(false);
  const voice = useVoice((text) => {
    send(text);
    spoken.current = true;
  });
  useEffect(() => {
    if (!chat.busy && spoken.current) {
      spoken.current = false;
      voice.speak(toSpeech(blocks));
    }
  });

  // A new chat, or a message sent in another way, leaves nothing to listen to or read aloud
  const interrupted = chat.busy || chat.events.length === 0;
  const { quiet } = voice;
  useEffect(() => {
    if (interrupted) {
      quiet();
    }
  }, [interrupted, quiet]);

  // Follow the conversation, unless the reader has scrolled up
  useEffect(() => {
    if (list.current && atEnd.current) {
      list.current.scrollTop = list.current.scrollHeight;
    }
  }, [chat.events, chat.busy, pending]);

  function send(text: string) {
    atEnd.current = true;
    spoken.current = false;
    voice.quiet();
    // The button that was pressed may disappear, and the keyboard focus with it
    if (document.activeElement instanceof HTMLButtonElement) {
      list.current?.focus();
    }
    void chat.send(text);
  }

  // Dishes can be chosen until the next message
  const answered = blocks.findLastIndex((block) => block.kind === 'user');
  const last = blocks.at(-1);
  const waiting =
    chat.busy &&
    last?.kind !== 'genie' &&
    !(last?.kind === 'steps' && last.steps.some((step) => !step.result));

  return (
    <section aria-label="Chat with Genie" className="flex min-h-0 flex-1 flex-col">
      <div
        ref={list}
        tabIndex={-1}
        onScroll={({ currentTarget: { scrollHeight, scrollTop, clientHeight } }) => {
          atEnd.current = scrollHeight - scrollTop - clientHeight < 80;
        }}
        className="min-h-0 flex-1 overflow-y-auto outline-none"
      >
        <div
          role="log"
          aria-busy={chat.busy}
          className="mx-auto flex min-h-full max-w-2xl flex-col gap-4 px-4 py-6 sm:px-6"
        >
          {!chat.loading && blocks.length === 0 && (
            <Welcome cartIsEmpty={cartIsEmpty} onPick={send} onReorder={onReorder} />
          )}
          {blocks.map((block, index) => (
            <BlockView
              key={index}
              block={block}
              orders={orders}
              onChoose={chat.busy || index < answered ? undefined : send}
            />
          ))}
          {waiting && <p className="animate-breathe text-muted">Genie is thinking…</p>}
          {pending && !chat.busy && (
            <button
              onClick={() => {
                send(`Yes, place the order for ${rupees(pending.total)}`);
              }}
              className="button button-main self-start"
            >
              Yes, order for {rupees(pending.total)}
            </button>
          )}
        </div>
      </div>
      <Composer busy={chat.busy || chat.loading} voice={voice} onSend={send} />
    </section>
  );
}

interface BlockProps {
  block: Block;
  orders: Order[];
  /** Sends the chosen dish. Missing when it is too late to choose. */
  onChoose: ((text: string) => void) | undefined;
}

function BlockView({ block, orders, onChoose }: BlockProps) {
  switch (block.kind) {
    case 'user':
      return (
        <p className="max-w-[85%] self-end rounded-2xl rounded-br-md bg-leaf-soft px-4 py-2.5 break-words whitespace-pre-wrap">
          <span className="sr-only">You: </span>
          {block.text}
        </p>
      );
    case 'genie':
      return <p className="min-w-0 break-words whitespace-pre-wrap">{block.text}</p>;
    case 'steps':
      return <ToolSteps steps={block.steps} />;
    case 'choices':
      return <Choices choices={block.choices} onChoose={onChoose} />;
    case 'preview':
      return <PreviewCard preview={block.preview} />;
    case 'order': {
      const order = orders.find(({ id }) => id === block.order.id) ?? block.order;
      return (
        <article aria-label="Your order" className="rounded-2xl border border-line bg-card p-4">
          <p className="text-muted">
            {order.restaurant_name}, {rupees(order.total)}
          </p>
          <OrderTracker status={order.status} />
        </article>
      );
    }
    case 'error':
      return (
        <p role="alert" className="text-chilli">
          {block.message}
        </p>
      );
  }
}

function Choices({ choices, onChoose }: { choices: Suggestion[] } & Pick<BlockProps, 'onChoose'>) {
  return (
    <ul aria-label="Dishes to choose from" className="grid gap-2">
      {choices.map((dish) => (
        <li key={dish.dish_id}>
          <button
            disabled={!onChoose}
            onClick={() => {
              // Names repeat within a restaurant, so the price tells them apart
              onChoose?.(`The ${dish.name} for ${rupees(dish.price)} from ${dish.restaurant_name}`);
            }}
            className="grid w-full gap-0.5 rounded-2xl border border-line bg-card px-4 py-3 text-left enabled:hover:border-leaf enabled:hover:bg-leaf-soft disabled:text-muted"
          >
            <span className="flex justify-between gap-4 font-semibold">
              <span className="min-w-0 break-words">{dish.name}</span>
              <span>{rupees(dish.price)}</span>
            </span>
            <span>{dish.taste}</span>
            <span className="text-[15px] text-muted">
              Rated {dish.rating}, about {dish.eta_minutes} min, {dish.restaurant_name}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function PreviewCard({ preview }: { preview: Preview }) {
  return (
    <article
      aria-label="Order preview"
      className="grid gap-3 rounded-2xl border border-line bg-card p-4"
    >
      <h2 className="text-lg font-semibold">{preview.restaurant_name}</h2>
      <Lines items={preview.items} total={preview.total} />
      <p className="text-muted">
        To {preview.address}, in about {preview.eta_minutes} minutes
      </p>
      {preview.warnings.map((warning) => (
        <p key={warning.code} className="rounded-lg bg-turmeric-soft px-3 py-2">
          {warning.message}
        </p>
      ))}
    </article>
  );
}
