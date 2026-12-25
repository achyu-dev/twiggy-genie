import { useCallback, useEffect, useState } from 'react';

import { api } from './api';
import type { Order } from './types';

export function isActive(order: Order): boolean {
  return order.status !== 'DELIVERED' && order.status !== 'CANCELLED';
}

/** Keep the latest orders. While one is on its way, the server pushes every change. */
export function useOrders() {
  const [orders, setOrders] = useState<Order[]>([]);
  const following = orders.some(isActive);

  const refresh = useCallback(() => {
    // A failure only means the list is a little old; the next change brings it up to date
    api.orders().then(setOrders, () => undefined);
  }, []);

  useEffect(refresh, [refresh]);

  useEffect(() => {
    if (!following) {
      return;
    }
    const live = new EventSource('/api/orders/live');
    live.onmessage = (message: MessageEvent<string>) => {
      setOrders(JSON.parse(message.data) as Order[]);
    };
    return () => {
      live.close();
    };
  }, [following]);

  return { orders, refresh };
}
