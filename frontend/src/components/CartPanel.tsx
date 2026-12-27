import { rupees } from '../lib/conversation';
import { STATUS_TEXT, type Cart, type Line, type Order } from '../lib/types';
import { isActive } from '../lib/useOrders';
import { Lines } from './Lines';
import { OrderTracker } from './OrderTracker';
import { ReorderButton } from './ReorderButton';

interface Props {
  cart: Cart | null;
  orders: Order[];
  problem: string;
  busy: boolean;
  /** Whether a preview of this cart is already waiting in the chat. */
  previewed: boolean;
  onQuantity: (dishId: string, quantity: number) => void;
  onOrder: () => void;
  onCancel: (order: Order) => void;
  onReorder: (orderId: string) => void;
}

export function CartPanel(props: Props) {
  const { cart, orders, problem, busy, previewed, onQuantity, onOrder, onCancel, onReorder } =
    props;
  const active = orders.filter(isActive);
  const past = orders.filter((order) => !isActive(order));
  return (
    <div className="grid content-start gap-8 p-5">
      {problem && (
        <p role="alert" className="text-chilli">
          {problem}
        </p>
      )}

      {active.map((order) => (
        <section key={order.id} aria-label={`Order from ${order.restaurant_name}`}>
          <h2 className="text-lg font-semibold">{order.restaurant_name}</h2>
          <OrderTracker status={order.status} />
          <div className="mt-2">
            <Lines items={order.items} total={order.total} />
          </div>
          <p className="mt-2 text-muted">To {order.address}</p>
          {order.can_cancel && (
            <button
              onClick={() => {
                onCancel(order);
              }}
              className="button button-quiet mt-3"
            >
              Cancel order
            </button>
          )}
        </section>
      ))}

      <section aria-label="Cart">
        <h2 className="text-lg font-semibold">Your cart</h2>
        {!cart || cart.items.length === 0 ? (
          <p className="mt-1 text-muted">
            {cart ? 'Empty for now. Dishes appear here as Genie adds them.' : 'Loading…'}
          </p>
        ) : (
          <>
            <p className="text-muted">
              {cart.restaurant_name}
              {cart.eta_minutes !== null && `, about ${String(cart.eta_minutes)} minutes`}
            </p>
            <ul className="mt-3 grid gap-3">
              {cart.items.map((line) => (
                <CartLine key={line.dish_id} line={line} busy={busy} onQuantity={onQuantity} />
              ))}
            </ul>
            <p className="mt-3 flex justify-between border-t border-line pt-3 text-lg font-semibold">
              Total <span className="tabular-nums">{rupees(cart.total)}</span>
            </p>
            {cart.problems.map((each, index) => (
              <p key={index} className="mt-2 rounded-lg bg-turmeric-soft px-3 py-2">
                {each.message}
              </p>
            ))}
            {!previewed && (
              <button
                disabled={busy || !cart.can_order}
                onClick={onOrder}
                className="button button-main mt-3 w-full"
              >
                Order this
              </button>
            )}
          </>
        )}
      </section>

      {past.length > 0 && (
        <details>
          <summary className="min-h-11 py-2 font-semibold">Past orders</summary>
          <ul className="grid gap-3">
            {past.map((order) => (
              <li key={order.id} className="flex items-center gap-4">
                <span className="min-w-0 flex-1">
                  {order.restaurant_name}
                  <span className="block text-sm">
                    {order.items
                      .map((line) => `${String(line.quantity)} × ${line.name}`)
                      .join(', ')}
                    , {rupees(order.total)}
                  </span>
                  <span className="block text-sm text-muted">
                    {new Date(order.placed_at).toLocaleDateString('en-IN', {
                      day: 'numeric',
                      month: 'short',
                    })}
                    , {STATUS_TEXT[order.status].toLowerCase()}
                  </span>
                </span>
                <ReorderButton
                  cartIsEmpty={!cart?.items.length}
                  disabled={busy}
                  onReorder={() => {
                    onReorder(order.id);
                  }}
                />
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

interface CartLineProps {
  line: Line;
  busy: boolean;
  onQuantity: (dishId: string, quantity: number) => void;
}

function CartLine({ line, busy, onQuantity }: CartLineProps) {
  const step = (label: string, symbol: string, quantity: number) => (
    <button
      aria-label={`${label} ${line.name}`}
      disabled={busy || quantity > 50}
      onClick={() => {
        onQuantity(line.dish_id, quantity);
      }}
      className="size-11 rounded-lg text-xl hover:bg-leaf-soft disabled:opacity-55"
    >
      {symbol}
    </button>
  );
  return (
    <li className="flex items-center gap-3">
      <span className="min-w-0 flex-1">
        {line.name}
        <span className="block text-sm text-muted">{rupees(line.price)}</span>
      </span>
      <span className="flex items-center rounded-xl border border-line bg-card">
        {step(line.quantity === 1 ? 'Remove' : 'One less', '−', line.quantity - 1)}
        <span className="min-w-6 text-center font-semibold tabular-nums">{line.quantity}</span>
        {step('One more', '+', line.quantity + 1)}
      </span>
    </li>
  );
}
