import type { ReactNode } from 'react';

import { rupees } from '../lib/conversation';
import type { Line } from '../lib/types';

/** Dishes with their quantity and price, as in a bill. */
export function Lines({ items, total }: { items: Line[]; total: number }) {
  return (
    <dl className="grid gap-1.5">
      {items.map((line) => (
        <Row key={line.dish_id} label={`${String(line.quantity)} × ${line.name}`}>
          {rupees(line.line_total)}
        </Row>
      ))}
      <div className="mt-1 border-t border-line pt-2 text-lg font-semibold">
        <Row label="Total">{rupees(total)}</Row>
      </div>
    </dl>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="min-w-0">{label}</dt>
      <dd className="tabular-nums">{children}</dd>
    </div>
  );
}
