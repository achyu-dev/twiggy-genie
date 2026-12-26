import type { Account, Cart, ChatEvent, Order, Profile, Suggestions } from './types';

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

/** Put any failure in words a person can act on. */
export function explain(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Something went wrong. Try again.';
}

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      ...(body !== undefined && {
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    });
  } catch {
    throw new ApiError(0, 'OFFLINE', 'Twiggy cannot be reached. Check your connection.');
  }
  if (response.ok) {
    return response;
  }
  // A proxy in front of the service answers with a web page, not with one of our errors
  const answer = (await response.json().catch(() => null)) as {
    error?: { code: string; message: string };
  } | null;
  throw new ApiError(
    response.status,
    answer?.error?.code ?? 'UNAVAILABLE',
    answer?.error?.message ?? 'Twiggy is not answering. Try again in a minute.',
  );
}

async function get<T>(path: string): Promise<T> {
  return (await (await send('GET', path)).json()) as T;
}

async function change<T>(method: string, path: string, body?: unknown): Promise<T> {
  return (await (await send(method, path, body)).json()) as T;
}

export interface LogIn {
  email: string;
  password: string;
}

export const api = {
  account: () => get<Account>('/api/me'),
  signUp: (details: LogIn & { profile: Profile }) =>
    change<Account>('POST', '/api/auth/signup', details),
  logIn: (details: LogIn) => change<Account>('POST', '/api/auth/login', details),
  logOut: () => send('POST', '/api/auth/logout'),
  saveProfile: (profile: Profile) => change<Account>('PUT', '/api/me/profile', profile),

  cart: () => get<Cart>('/api/cart'),
  setQuantity: (dishId: string, quantity: number) =>
    change<Cart>('PUT', `/api/cart/items/${dishId}`, { quantity }),

  orders: () => get<Order[]>('/api/orders'),
  cancelOrder: (id: string) => change<Order>('POST', `/api/orders/${id}/cancel`),

  reorder: (id: string) => change<Cart>('POST', `/api/orders/${id}/reorder`),
  suggestions: () => get<Suggestions>('/api/suggestions'),

  conversation: () => get<ChatEvent[]>('/api/chat'),
  startOver: () => send('DELETE', '/api/chat'),
};

/** Tell Genie something, and give each event as it arrives. */
export async function* talk(text: string): AsyncGenerator<ChatEvent> {
  const response = await send('POST', '/api/chat', { text });
  if (!response.body) {
    return;
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let unread = '';
  for (;;) {
    const { done, value } = await reader.read();
    unread += decoder.decode(value, { stream: !done });
    const messages = unread.split('\n\n');
    unread = messages.pop() ?? '';
    for (const message of messages) {
      if (message.startsWith('data:')) {
        yield JSON.parse(message.slice('data:'.length)) as ChatEvent;
      }
    }
    if (done) {
      return;
    }
  }
}
