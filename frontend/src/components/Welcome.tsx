import { useEffect, useState } from 'react';

import { api } from '../lib/api';
import { rupees } from '../lib/conversation';
import type { Suggestions } from '../lib/types';
import { ReorderButton } from './ReorderButton';

const ANY_TIME = ['Something spicy under ₹300', 'Something light within 30 minutes'];

interface Props {
  cartIsEmpty: boolean;
  onPick: (text: string) => void;
  onReorder: (orderId: string) => void;
}

/** What to show before the conversation starts: the user's usual, and ideas for this time of day. */
export function Welcome({ cartIsEmpty, onPick, onReorder }: Props) {
  const [found, setFound] = useState<Suggestions | null>(null);

  useEffect(() => {
    let left = false;
    api.suggestions().then(
      (suggestions) => {
        if (!left) setFound(suggestions);
      },
      () => {
        // There are still the ideas that suit any time
        if (!left) setFound({ meal: '', dishes: [], usual: null });
      },
    );
    return () => {
      left = true;
    };
  }, []);

  // Everything appears together, so that nothing moves just as it is tapped
  const usual = found?.usual;
  const ideas = found
    ? [...found.dishes.map((dish) => `${dish} for ${found.meal}`), ...ANY_TIME]
    : [];
  return (
    <div className="my-auto grid gap-5">
      <div>
        <h1 className="text-3xl leading-tight font-semibold sm:text-4xl">
          What are you hungry for?
        </h1>
        <p className="mt-2 max-w-prose text-lg text-muted">
          Tell Genie in your own words, in English, Hindi or Hinglish. Nothing is ordered until you
          say yes.
        </p>
      </div>
      {usual && (
        <section
          aria-label="Your usual"
          className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-2xl border border-line bg-card p-4"
        >
          <div className="min-w-0 flex-1 basis-56">
            <h2 className="font-semibold">Your usual from {usual.restaurant_name}</h2>
            <p className="text-muted">
              {usual.items.map((line) => `${String(line.quantity)} × ${line.name}`).join(', ')},{' '}
              {rupees(usual.total)}
            </p>
          </div>
          <ReorderButton
            cartIsEmpty={cartIsEmpty}
            main
            onReorder={() => {
              onReorder(usual.order_id);
            }}
          />
        </section>
      )}
      <ul className="flex flex-wrap gap-2">
        {ideas.map((idea) => (
          <li key={idea}>
            <button
              onClick={() => {
                onPick(idea);
              }}
              className="button button-quiet font-normal"
            >
              {idea}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
