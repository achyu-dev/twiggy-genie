import { useCallback, useEffect, useRef, useState } from 'react';

import { ApiError, api, explain } from '../lib/api';
import { pendingPreview, toBlocks } from '../lib/conversation';
import type { Account, Cart, Order } from '../lib/types';
import { useChat } from '../lib/useChat';
import { isActive, useOrders } from '../lib/useOrders';
import { CartPanel } from './CartPanel';
import { Chat } from './Chat';
import { ProfileDialog } from './ProfileDialog';
import { Logo } from './Sprig';

interface Props {
  account: Account;
  onAccount: (account: Account) => void;
  onLoggedOut: () => void;
}

export function Home({ account, onAccount, onLoggedOut }: Props) {
  const [cart, setCart] = useState<Cart | null>(null);
  const [problem, setProblem] = useState('');
  const [tab, setTab] = useState<'chat' | 'cart'>('chat');
  const [editing, setEditing] = useState(false);
  const reordering = useRef(false);
  const now = useNow();
  const { orders, refresh: refreshOrders } = useOrders();

  const fail = useCallback(
    (error: unknown) => {
      if (error instanceof ApiError && error.status === 401) {
        onLoggedOut();
      } else {
        setProblem(explain(error));
      }
    },
    [onLoggedOut],
  );

  const refreshCart = useCallback(() => {
    api.cart().then(setCart, fail);
  }, [fail]);

  const refresh = useCallback(() => {
    refreshCart();
    refreshOrders();
  }, [refreshCart, refreshOrders]);

  const chat = useChat(refresh, onLoggedOut);
  const pending = pendingPreview(toBlocks(chat.events), cart, now);
  const dishes = cart?.items.reduce((sum, line) => sum + line.quantity, 0) ?? 0;

  // Another assistant may have changed the cart while this page was in the background
  useEffect(() => {
    refreshCart();
    window.addEventListener('focus', refresh);
    return () => {
      window.removeEventListener('focus', refresh);
    };
  }, [refreshCart, refresh]);

  async function attempt(action: () => Promise<unknown>) {
    setProblem('');
    try {
      await action();
    } catch (error) {
      fail(error);
    }
  }

  function setQuantity(dishId: string, quantity: number) {
    void attempt(async () => {
      setCart(await api.setQuantity(dishId, quantity));
    });
  }

  function cancel(order: Order) {
    void attempt(async () => {
      await api.cancelOrder(order.id);
      refreshOrders();
    });
  }

  function orderCart() {
    setTab('chat');
    void chat.send('I want to order what is in my cart');
  }

  function reorder(orderId: string) {
    if (reordering.current) {
      return;
    }
    reordering.current = true;
    void attempt(async () => {
      try {
        setCart(await api.reorder(orderId));
      } catch (error) {
        setTab('cart'); // where the problem is shown
        throw error;
      } finally {
        reordering.current = false;
      }
      setTab('chat');
      void chat.send('I want to order this again. It is in my cart');
    });
  }

  function logOut() {
    void attempt(async () => {
      await api.logOut();
      onLoggedOut();
    });
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-2 border-b border-line px-4 py-2 sm:px-6">
        <Logo />
        <span className="mr-auto text-lg font-semibold">Twiggy Genie</span>
        {chat.events.length > 0 && (
          <button
            disabled={chat.busy}
            onClick={() => {
              setTab('chat');
              chat.startOver();
            }}
            className="button px-3 font-medium hover:bg-leaf-soft"
          >
            New chat
          </button>
        )}
        <button
          onClick={() => {
            setEditing(true);
          }}
          className="button px-3 font-medium hover:bg-leaf-soft"
        >
          Profile
        </button>
      </header>

      <nav aria-label="View" className="grid grid-cols-2 border-b border-line lg:hidden">
        {(['chat', 'cart'] as const).map((name) => (
          <button
            key={name}
            aria-current={tab === name}
            onClick={() => {
              setTab(name);
            }}
            className="min-h-11 border-b-2 border-transparent text-muted aria-[current=true]:border-leaf aria-[current=true]:font-semibold aria-[current=true]:text-ink"
          >
            {name === 'chat' ? 'Chat' : `Cart${dishes ? ` (${String(dishes)})` : ''}`}
            {name === 'cart' && orders.some(isActive) && ' and order'}
          </button>
        ))}
      </nav>

      <div className="flex min-h-0 flex-1">
        <main className={`min-w-0 flex-1 flex-col lg:flex ${tab === 'chat' ? 'flex' : 'hidden'}`}>
          <Chat
            chat={chat}
            orders={orders}
            pending={pending}
            cartIsEmpty={dishes === 0}
            onReorder={reorder}
          />
        </main>
        <aside
          aria-label="Cart and orders"
          className={`w-full overflow-y-auto border-line bg-panel lg:block lg:w-96 lg:border-l ${tab === 'cart' ? '' : 'hidden'}`}
        >
          <CartPanel
            cart={cart}
            orders={orders}
            problem={problem}
            busy={chat.busy}
            previewed={pending !== null}
            onQuantity={setQuantity}
            onOrder={orderCart}
            onCancel={cancel}
            onReorder={reorder}
          />
        </aside>
      </div>

      {editing && (
        <ProfileDialog
          account={account}
          onSave={(saved) => {
            onAccount(saved);
            setEditing(false);
            refresh();
          }}
          onClose={() => {
            setEditing(false);
          }}
          onLogOut={logOut}
        />
      )}
    </div>
  );
}

/** The current time, updated often enough to notice that a preview has expired. */
function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(Date.now());
    }, 10_000);
    return () => {
      clearInterval(timer);
    };
  }, []);
  return now;
}
