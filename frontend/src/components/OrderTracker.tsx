import { STATUS_TEXT, type OrderStatus } from '../lib/types';

const STAGES: OrderStatus[] = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'];

/** An order as a growing sprig: each stage fills in one more leaf. */
export function OrderTracker({ status }: { status: OrderStatus }) {
  const reached = STAGES.indexOf(status);
  const finished = status === 'DELIVERED';
  return (
    <div>
      <p aria-live="polite" className="font-semibold">
        {STATUS_TEXT[status]}
      </p>
      {reached >= 0 && (
        <svg
          viewBox="0 0 300 52"
          role="img"
          aria-label={`Step ${String(reached + 1)} of ${String(STAGES.length)}`}
          className="mt-1 w-full max-w-sm"
        >
          <path d="M4 26H296" strokeWidth="3" strokeLinecap="round" className="stroke-line" />
          <path
            d={`M4 26H${String(finished ? 296 : 32 + reached * 58)}`}
            strokeWidth="3"
            strokeLinecap="round"
            className="stroke-leaf"
          />
          {STAGES.map((stage, index) => {
            const now = index === reached && !finished;
            const colour = now
              ? 'fill-turmeric animate-breathe'
              : index <= reached
                ? 'fill-leaf'
                : 'fill-card stroke-muted/50';
            return (
              <path
                key={stage}
                d="M0 0C6 -13 20 -19 34 -17C33 -5 18 3 0 0Z"
                strokeWidth="2"
                transform={`translate(${String(14 + index * 58)} 26) scale(1 ${index % 2 ? '-1' : '1'})`}
                className={colour}
              />
            );
          })}
        </svg>
      )}
    </div>
  );
}
