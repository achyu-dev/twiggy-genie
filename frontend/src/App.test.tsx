import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, test, vi } from 'vitest';

import { App } from './App';
import type { Account, Cart, ChatEvent, Order, OrderStatus, Preview } from './lib/types';

const ACCOUNT: Account = {
  id: 'u1',
  email: 'asha@example.com',
  profile: {
    diet: 'veg',
    allergens: ['peanut'],
    city: 'Pune',
    budget: 500,
    address: null,
    lat: 18.5,
    lng: 73.8,
  },
};
const ITEMS = [{ dish_id: 'D1', name: 'Idli Sambar', price: 286, quantity: 1, line_total: 286 }];
const EMPTY: Cart = {
  restaurant_name: null,
  items: [],
  total: 0,
  eta_minutes: null,
  can_order: false,
  problems: [],
};
const FULL: Cart = {
  ...EMPTY,
  restaurant_name: 'Chaat Hub 1',
  items: ITEMS,
  total: 286,
  eta_minutes: 40,
  can_order: true,
};
const PREVIEW: Preview = {
  confirmation_id: 'c1',
  expires_at: '2999-01-01T00:00:00Z',
  restaurant_name: 'Chaat Hub 1',
  items: ITEMS,
  total: 286,
  address: 'Pune city centre',
  eta_minutes: 40,
  warnings: [],
};
const order = (status: OrderStatus): Order => ({
  ...PREVIEW,
  id: 'o1',
  status,
  placed_at: '2026-12-25T06:00:00Z',
  can_cancel: status === 'PLACED',
});

const PREVIEWED: ChatEvent[] = [
  { type: 'tool_call', id: 't1', name: 'preview_order', arguments: {} },
  { type: 'tool_result', id: 't1', ok: true, result: { ...PREVIEW } },
  { type: 'text', text: 'Shall I ' },
  { type: 'text', text: 'order it?' },
];

type Answer = Response | (() => Response | Promise<Response>);

const json =
  (body: unknown, status = 200) =>
  () =>
    Response.json(body, { status });
const refusal = (status: number, code: string, message: string) =>
  json({ error: { code, message } }, status);
const events = (...list: ChatEvent[]) =>
  [...list, { type: 'done' }].map((event) => `data: ${JSON.stringify(event)}\n\n`).join('');
const stream =
  (...list: ChatEvent[]) =>
  () =>
    new Response(events(...list));

/** What the pretend server answers, by method and path. */
let answers: Record<string, Answer>;
/** What it was sent. */
let sent: { to: string; body: unknown }[];

class FakeEventSource {
  static open: FakeEventSource[] = [];
  onmessage?: (message: { data: string }) => void;
  constructor(readonly url: string) {
    FakeEventSource.open.push(this);
  }
  close() {
    FakeEventSource.open = FakeEventSource.open.filter((each) => each !== this);
  }
}

beforeEach(() => {
  answers = {
    'GET /api/me': json(ACCOUNT),
    'GET /api/chat': json([]),
    'GET /api/cart': json(EMPTY),
    'GET /api/orders': json([]),
    'GET /api/suggestions': json({ meal: 'lunch', dishes: ['Veg Thali'], usual: null }),
  };
  sent = [];
  FakeEventSource.open = [];
  vi.stubGlobal('EventSource', FakeEventSource);
  vi.stubGlobal('fetch', async (path: string, init: RequestInit) => {
    const to = `${init.method ?? 'GET'} ${path}`;
    sent.push({ to, body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined });
    const answer = answers[to];
    if (!answer) throw new Error(`Unexpected request: ${to}`);
    return typeof answer === 'function' ? answer() : answer;
  });
});

const bodies = (to: string) => sent.filter((each) => each.to === to).map((each) => each.body);

async function openHome() {
  const user = userEvent.setup();
  render(<App />);
  const message = await screen.findByLabelText('Message to Genie');
  await waitFor(() => {
    expect(screen.queryByText('Loading…')).not.toBeInTheDocument();
  });
  return { user, message };
}

test('signs up with a full profile', async () => {
  answers['GET /api/me'] = refusal(401, 'NOT_AUTHENTICATED', 'Log in first.');
  answers['POST /api/auth/signup'] = () => {
    answers['GET /api/me'] = json(ACCOUNT);
    return Response.json(ACCOUNT, { status: 201 });
  };
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole('button', { name: 'Create an account' }));
  await user.type(screen.getByLabelText('Email'), 'asha@example.com');
  await user.type(screen.getByLabelText(/Password/), 'a good password');
  await user.click(screen.getByLabelText('Jain'));
  await user.click(screen.getByLabelText('Peanut'));
  await user.click(screen.getByLabelText('Tree nuts'));
  await user.selectOptions(screen.getByLabelText('City'), 'Pune');
  await user.type(screen.getByLabelText(/budget/), '500');
  await user.click(screen.getByRole('button', { name: 'Create account' }));

  expect(await screen.findByText('What are you hungry for?')).toBeInTheDocument();
  expect(bodies('POST /api/auth/signup')).toEqual([
    {
      email: 'asha@example.com',
      password: 'a good password',
      profile: {
        diet: 'jain',
        allergens: ['peanut', 'tree_nut'],
        city: 'Pune',
        budget: 500,
        address: null,
        lat: null,
        lng: null,
      },
    },
  ]);
});

test('explains a failed login', async () => {
  answers['GET /api/me'] = refusal(401, 'NOT_AUTHENTICATED', 'Log in first.');
  answers['POST /api/auth/login'] = refusal(
    401,
    'INVALID_LOGIN',
    'The email or password is wrong.',
  );
  const user = userEvent.setup();
  render(<App />);
  await user.type(await screen.findByLabelText('Email'), 'asha@example.com');
  await user.type(screen.getByLabelText('Password'), 'wrong');
  await user.click(screen.getByRole('button', { name: 'Log in' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('The email or password is wrong.');
});

test('explains a login that the browser does not keep', async () => {
  answers['GET /api/me'] = refusal(401, 'NOT_AUTHENTICATED', 'Log in first.');
  answers['POST /api/auth/login'] = json(ACCOUNT);
  const user = userEvent.setup();
  render(<App />);
  await user.type(await screen.findByLabelText('Email'), 'asha@example.com');
  await user.type(screen.getByLabelText('Password'), 'a good password');
  await user.click(screen.getByRole('button', { name: 'Log in' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Your browser did not keep the login');
});

test('keeps trying while the server is starting', async () => {
  vi.useFakeTimers();
  try {
    answers['GET /api/me'] = () => new Response('<html>Bad gateway</html>', { status: 502 });
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByRole('status')).toHaveTextContent('Trying again');
    answers['GET /api/me'] = json(ACCOUNT);
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(screen.getByText('What are you hungry for?')).toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});

test('previews, orders with one button and follows the order', async () => {
  const { user, message } = await openHome();
  answers['POST /api/chat'] = stream(...PREVIEWED);
  answers['GET /api/cart'] = json(FULL);
  await user.type(message, 'an idli{Enter}');

  const preview = await screen.findByRole('article', { name: 'Order preview' });
  expect(preview).toHaveTextContent('1 × Idli Sambar₹286');
  expect(screen.getByText('Shall I order it?')).toBeInTheDocument(); // the pieces are joined
  expect(message).toHaveValue('');

  answers['POST /api/chat'] = stream(
    { type: 'tool_call', id: 't2', name: 'place_order', arguments: { confirmation_id: 'c1' } },
    { type: 'tool_result', id: 't2', ok: true, result: { ...order('PLACED') } },
    { type: 'text', text: 'Placed.' },
  );
  answers['GET /api/cart'] = json(EMPTY);
  answers['GET /api/orders'] = json([order('PLACED')]);
  await user.click(await screen.findByRole('button', { name: 'Yes, order for ₹286' }));
  expect(bodies('POST /api/chat')).toEqual([
    { text: 'an idli' },
    { text: 'Yes, place the order for ₹286' },
  ]);

  const placed = await screen.findByRole('article', { name: 'Your order' });
  expect(placed).toHaveTextContent('Waiting for the restaurant');
  await waitFor(() => {
    expect(FakeEventSource.open.map((live) => live.url)).toEqual(['/api/orders/live']);
  });
  expect(screen.queryByRole('button', { name: /Yes, order/ })).not.toBeInTheDocument();

  const push = (status: OrderStatus) => {
    act(() => {
      FakeEventSource.open[0]?.onmessage?.({ data: JSON.stringify([order(status)]) });
    });
  };
  push('OUT_FOR_DELIVERY');
  expect(within(placed).getByRole('img', { name: 'Step 4 of 5' })).toBeInTheDocument();
  push('DELIVERED');
  expect(placed).toHaveTextContent('Delivered');
  expect(FakeEventSource.open).toEqual([]); // nothing left to follow
});

test('a preview cannot be ordered once the cart is different', async () => {
  answers['GET /api/chat'] = json([{ type: 'user', text: 'an idli' }, ...PREVIEWED]);
  answers['GET /api/cart'] = json(FULL);
  answers['PUT /api/cart/items/D1'] = json({
    ...FULL,
    items: [{ ...ITEMS[0], quantity: 2 }],
    total: 572,
  });
  answers['POST /api/chat'] = stream({ type: 'text', text: 'Sure.' });
  const { user } = await openHome();
  expect(await screen.findByRole('button', { name: 'Yes, order for ₹286' })).toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'One more Idli Sambar' }));

  expect(bodies('PUT /api/cart/items/D1')).toEqual([{ quantity: 2 }]);
  await user.click(await screen.findByRole('button', { name: 'Order this' }));
  expect(screen.queryByRole('button', { name: /Yes, order/ })).not.toBeInTheDocument();
  expect(bodies('POST /api/chat')).toEqual([{ text: 'I want to order what is in my cart' }]);
});

test('shows what each tool did, with the details one click away', async () => {
  const filters = { query: 'biryani', max_price: 300, max_eta_minutes: 30, min_spice: 4 };
  answers['GET /api/chat'] = json([
    { type: 'user', text: 'chicken biryani' },
    { type: 'tool_call', id: 'a', name: 'search_restaurants', arguments: filters },
    { type: 'tool_result', id: 'a', ok: true, result: { restaurants: [], total_restaurants: 0 } },
    { type: 'tool_call', id: 'b', name: 'add_to_cart', arguments: { dish_id: 'D2' } },
    { type: 'tool_result', id: 'b', ok: false, result: { error: 'DIET_CONFLICT: Not veg.' } },
  ] satisfies ChatEvent[]);
  await openHome();
  const [search, add] = await screen.findAllByRole('listitem');
  expect(search).toHaveTextContent('Search for biryani, spicy, under ₹300, within 30 min');
  expect(search).toHaveTextContent('Nothing found');
  expect(add).toHaveTextContent('Put 1 in the cart');
  expect(add).toHaveTextContent('Refused');
  expect(add).toHaveTextContent('DIET_CONFLICT: Not veg.');
});

test('reports a failure and keeps the conversation', async () => {
  answers['POST /api/chat'] = refusal(429, 'TOO_MANY_REQUESTS', 'Try again in 20 seconds.');
  const { user } = await openHome();
  await user.click(await screen.findByRole('button', { name: 'Veg Thali for lunch' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Try again in 20 seconds.');
  expect(within(screen.getByRole('log')).getByText('Veg Thali for lunch')).toBeInTheDocument();

  answers['DELETE /api/chat'] = () => new Response(null, { status: 204 });
  await user.click(screen.getByRole('button', { name: 'New chat' }));
  expect(await screen.findByText('What are you hungry for?')).toBeInTheDocument();
});

test('offers dishes that can be chosen once', async () => {
  const suggestions = [
    { dish_id: 'D1', name: 'Idli Sambar', price: 286, rating: 4.7, taste: 'Soft and mild' },
    { dish_id: 'D2', name: 'Masala Dosa', price: 272, rating: 4.8, taste: 'Crisp and filling' },
  ].map((dish) => ({ ...dish, restaurant_name: 'Chaat Hub 1', eta_minutes: 20 }));
  answers['GET /api/chat'] = json([
    { type: 'user', text: 'something light' },
    { type: 'tool_call', id: 'a', name: 'offer_dishes', arguments: {} },
    { type: 'tool_result', id: 'a', ok: true, result: { suggestions } },
    { type: 'text', text: 'Which one would you like?' },
  ] satisfies ChatEvent[]);
  answers['POST /api/chat'] = stream({ type: 'text', text: 'Good choice.' });
  const { user } = await openHome();
  const dosa = await screen.findByRole('button', { name: /Masala Dosa/ });
  expect(dosa).toHaveTextContent(
    'Masala Dosa₹272Crisp and fillingRated 4.8, about 20 min, Chaat Hub 1',
  );
  await user.click(dosa);
  expect(await screen.findByText('Good choice.')).toBeInTheDocument();
  expect(bodies('POST /api/chat')).toEqual([{ text: 'The Masala Dosa for ₹272 from Chaat Hub 1' }]);
  expect(screen.getByRole('button', { name: /Idli Sambar/ })).toBeDisabled();
});

test('a new chat opens at once and waits for a sleeping server', async () => {
  answers['GET /api/chat'] = json([{ type: 'text', text: 'The old chat.' }]);
  answers['DELETE /api/chat'] = () => new Response('<html>Bad gateway</html>', { status: 502 });
  answers['POST /api/chat'] = stream({ type: 'text', text: 'Hello again.' });
  const { user, message } = await openHome();
  const newChat = await screen.findByRole('button', { name: 'New chat' });
  await user.click(screen.getByRole('button', { name: 'Cart' }));
  vi.useFakeTimers();
  try {
    fireEvent.click(newChat);
    expect(screen.getByRole('button', { name: 'Chat' })).toHaveAttribute('aria-current', 'true');
    expect(screen.queryByText('The old chat.')).not.toBeInTheDocument();
    fireEvent.change(message, { target: { value: 'hello' } });
    fireEvent.keyDown(message, { key: 'Enter' });
    await act(() => vi.advanceTimersByTimeAsync(4000));
    expect(bodies('POST /api/chat')).toEqual([]); // or it would be deleted with the old chat
    answers['DELETE /api/chat'] = () => new Response(null, { status: 204 });
    await act(() => vi.advanceTimersByTimeAsync(2000));
    expect(screen.getByText('Hello again.')).toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});

test('the old chat comes back if it cannot be deleted', async () => {
  answers['GET /api/chat'] = json([{ type: 'text', text: 'The old chat.' }]);
  answers['DELETE /api/chat'] = refusal(409, 'GENIE_BUSY', 'Genie is still answering.');
  const { user } = await openHome();
  await user.click(await screen.findByRole('button', { name: 'New chat' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Genie is still answering.');
  expect(screen.getByText('The old chat.')).toBeInTheDocument();
});

test('goes back to the login page when the session has ended', async () => {
  answers['POST /api/chat'] = refusal(401, 'NOT_AUTHENTICATED', 'Log in first.');
  const { user, message } = await openHome();
  await user.type(message, 'hello{Enter}');
  expect(await screen.findByText('Welcome back')).toBeInTheDocument();
});

test('goes back to the login page when the cart needs a login', async () => {
  answers['GET /api/cart'] = refusal(401, 'NOT_AUTHENTICATED', 'Log in first.');
  render(<App />);
  expect(await screen.findByText('Welcome back')).toBeInTheDocument();
});

test('cancels an order', async () => {
  answers['GET /api/orders'] = json([order('PLACED')]);
  answers['POST /api/orders/o1/cancel'] = json(order('CANCELLED'));
  const { user } = await openHome();
  const cancel = await screen.findByRole('button', { name: 'Cancel order' });
  answers['GET /api/orders'] = json([order('CANCELLED')]);
  await user.click(cancel);
  expect(await screen.findByText(/cancelled/)).toBeInTheDocument();
  expect(cancel).not.toBeInTheDocument();
});

test('saves the profile and forgets the location of another city', async () => {
  answers['PUT /api/me/profile'] = json(ACCOUNT);
  const { user } = await openHome();
  await user.click(screen.getByRole('button', { name: 'Profile' }));
  await user.click(screen.getByRole('button', { name: 'Save' }));
  await waitFor(() => {
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
  await user.click(screen.getByRole('button', { name: 'Profile' }));
  await user.selectOptions(screen.getByLabelText('City'), 'Delhi');
  await user.click(screen.getByRole('button', { name: 'Save' }));
  const [same, moved] = bodies('PUT /api/me/profile');
  expect(same).toEqual(ACCOUNT.profile);
  expect(moved).toEqual({ ...ACCOUNT.profile, city: 'Delhi', lat: null, lng: null });
});

test('logs out', async () => {
  answers['POST /api/auth/logout'] = () => new Response(null, { status: 204 });
  const { user } = await openHome();
  await user.click(screen.getByRole('button', { name: 'Profile' }));
  await user.click(screen.getByRole('button', { name: 'Log out' }));
  expect(await screen.findByText('Welcome back')).toBeInTheDocument();
});

const USUAL = { order_id: 'o1', restaurant_name: 'Chaat Hub 1', items: ITEMS, total: 286 };
const AGAIN = 'I want to order this again. It is in my cart';

test('orders the usual again, starting with a preview', async () => {
  answers['GET /api/suggestions'] = json({ meal: 'dinner', dishes: [], usual: USUAL });
  answers['POST /api/orders/o1/reorder'] = json(FULL);
  answers['POST /api/chat'] = () => {
    answers['GET /api/cart'] = json(FULL);
    return new Response(events(...PREVIEWED));
  };
  const { user } = await openHome();
  const usual = await screen.findByRole('region', { name: 'Your usual' });
  expect(usual).toHaveTextContent('Your usual from Chaat Hub 11 × Idli Sambar, ₹286');
  await user.dblClick(within(usual).getByRole('button', { name: 'Order again' }));
  expect(await screen.findByRole('button', { name: 'Yes, order for ₹286' })).toBeInTheDocument();
  expect(bodies('POST /api/orders/o1/reorder')).toHaveLength(1);
  expect(bodies('POST /api/chat')).toEqual([{ text: AGAIN }]);
});

test('asks before a past order replaces the cart, and says why it cannot be ordered', async () => {
  answers['GET /api/cart'] = json(FULL);
  answers['GET /api/orders'] = json([order('DELIVERED')]);
  answers['POST /api/orders/o1/reorder'] = refusal(409, 'RESTAURANT_CLOSED', 'It is closed.');
  const { user } = await openHome();
  await user.click(await screen.findByText('Past orders'));
  await user.click(screen.getByRole('button', { name: 'Order again' }));
  expect(bodies('POST /api/orders/o1/reorder')).toEqual([]);
  await user.click(screen.getByRole('button', { name: 'Replace your cart?' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('It is closed.');
  expect(screen.getByRole('button', { name: /^Cart/ })).toHaveAttribute('aria-current', 'true');
  expect(bodies('POST /api/chat')).toEqual([]);
});

test('still has ideas when suggestions cannot be loaded', async () => {
  answers['GET /api/suggestions'] = refusal(500, 'FAILED', 'Something went wrong.');
  await openHome();
  expect(await screen.findByRole('button', { name: /spicy/ })).toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

class FakeRecognition {
  static latest: FakeRecognition;
  lang = '';
  interimResults = false;
  onstart?: () => void;
  onresult?: (event: { results: { transcript: string }[][] }) => void;
  onerror?: (event: { error: string }) => void;
  onend?: () => void;
  start = vi.fn();
  abort = vi.fn(() => this.onend?.());
  stop = vi.fn(() => this.onend?.());
  constructor() {
    FakeRecognition.latest = this;
  }
  begin() {
    act(() => this.onstart?.());
  }
  hear(...parts: string[]) {
    act(() => this.onresult?.({ results: parts.map((transcript) => [{ transcript }]) }));
  }
}

class FakeUtterance {
  lang = '';
  onstart?: () => void;
  onend?: () => void;
  constructor(readonly text: string) {}
}

function withVoice() {
  localStorage.clear();
  const speak = vi.fn<(speech: FakeUtterance) => void>();
  vi.stubGlobal('SpeechRecognition', FakeRecognition);
  vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance);
  vi.stubGlobal('speechSynthesis', { speak, cancel: vi.fn() });
  return () => speak.mock.calls.map(([speech]) => speech).filter(({ text }) => text !== '');
}

test('listens in Hinglish and reads the answer aloud', async () => {
  const said = withVoice();
  answers['POST /api/chat'] = stream({ type: 'text', text: 'Yeh dosa ₹1,286 ka hai.' });
  const { user } = await openHome();
  await user.click(screen.getByRole('button', { name: 'Speak to Genie' }));
  expect(FakeRecognition.latest.lang).toBe('en-IN');
  await user.click(screen.getByRole('button', { name: 'हिंदी' }));
  expect(FakeRecognition.latest.lang).toBe('hi-IN');
  FakeRecognition.latest.hear('kuch teekha', ' khilao');
  expect(screen.getByText('kuch teekha khilao')).toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Done' }));

  await waitFor(() => {
    expect(said().map(({ text }) => text)).toEqual(['Yeh dosa 1286 rupees ka hai.']);
  });
  expect(said()[0]?.lang).toBe('hi-IN');
  expect(bodies('POST /api/chat')).toEqual([{ text: 'kuch teekha khilao' }]);
  // A computer without voices never starts to speak, so there is nothing to stop
  expect(screen.queryByRole('button', { name: 'Stop' })).not.toBeInTheDocument();
  act(() => said()[0]?.onstart?.());
  expect(screen.getByRole('button', { name: 'Stop' })).toBeInTheDocument();
  act(() => said()[0]?.onend?.());
  expect(screen.getByRole('button', { name: 'Speak to Genie' })).toBeInTheDocument();
});

test('stays silent when the user types', async () => {
  const said = withVoice();
  answers['POST /api/chat'] = stream({ type: 'text', text: 'Hello.' });
  const { user, message } = await openHome();
  await user.type(message, 'hi{Enter}');
  expect(await screen.findByText('Hello.')).toBeInTheDocument();
  expect(said()).toEqual([]);
});

test('sends nothing when speaking is cancelled or the microphone is blocked', async () => {
  withVoice();
  const { user } = await openHome();
  await user.click(screen.getByRole('button', { name: 'Speak to Genie' }));
  FakeRecognition.latest.hear('order everything');
  await user.click(screen.getByRole('button', { name: 'Cancel' }));
  await user.click(screen.getByRole('button', { name: 'Speak to Genie' }));
  act(() => {
    FakeRecognition.latest.onerror?.({ error: 'not-allowed' });
    FakeRecognition.latest.onend?.();
  });
  expect(screen.getByRole('alert')).toHaveTextContent('Allow the microphone');
  expect(bodies('POST /api/chat')).toEqual([]);
});

test('hides the microphone when the browser cannot listen', async () => {
  await openHome();
  expect(screen.queryByRole('button', { name: 'Speak to Genie' })).not.toBeInTheDocument();
});

test('says it is listening only once the browser is', async () => {
  withVoice();
  const { user } = await openHome();
  await user.click(screen.getByRole('button', { name: 'Speak to Genie' }));
  expect(screen.getByText(/Getting ready/)).toBeInTheDocument(); // such as during a download
  expect(screen.queryByRole('button', { name: 'Done' })).not.toBeInTheDocument();
  FakeRecognition.latest.begin();
  expect(screen.getByText('Listening…')).toBeInTheDocument();

  act(() => {
    FakeRecognition.latest.onerror?.({ error: 'network' });
    FakeRecognition.latest.onend?.();
  });
  expect(screen.getByRole('alert')).toHaveTextContent('could not start speech recognition');
});

test('sends the message when the user stops speaking', async () => {
  withVoice();
  answers['POST /api/chat'] = stream({ type: 'text', text: 'Which one?' });
  await openHome();
  vi.useFakeTimers();
  try {
    fireEvent.click(screen.getByRole('button', { name: 'Speak to Genie' }));
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(FakeRecognition.latest.stop).not.toHaveBeenCalled(); // a download can take a while
    FakeRecognition.latest.begin();
    FakeRecognition.latest.hear('two');
    await act(() => vi.advanceTimersByTimeAsync(1500));
    FakeRecognition.latest.hear('two dosas');
    await act(() => vi.advanceTimersByTimeAsync(1500));
    FakeRecognition.latest.hear('two dosas'); // nothing new, so the pause goes on
    expect(bodies('POST /api/chat')).toEqual([]);
    await act(() => vi.advanceTimersByTimeAsync(500));
    expect(bodies('POST /api/chat')).toEqual([{ text: 'two dosas' }]);
  } finally {
    vi.useRealTimers();
  }
});

test('stops listening when nothing is said', async () => {
  withVoice();
  await openHome();
  vi.useFakeTimers();
  try {
    fireEvent.click(screen.getByRole('button', { name: 'Speak to Genie' }));
    FakeRecognition.latest.begin();
    await act(() => vi.advanceTimersByTimeAsync(8000));
    expect(screen.getByRole('alert')).toHaveTextContent('Nothing was heard');
    expect(bodies('POST /api/chat')).toEqual([]);
  } finally {
    vi.useRealTimers();
  }
});

test('a new chat switches off the microphone', async () => {
  withVoice();
  answers['GET /api/chat'] = json([{ type: 'text', text: 'The old chat.' }]);
  answers['DELETE /api/chat'] = () => new Response(null, { status: 204 });
  const { user } = await openHome();
  await screen.findByText('The old chat.');
  await user.click(screen.getByRole('button', { name: 'Speak to Genie' }));
  FakeRecognition.latest.hear('half a sent');
  await user.click(screen.getByRole('button', { name: 'New chat' }));
  expect(FakeRecognition.latest.abort).toHaveBeenCalled();
  expect(screen.getByLabelText('Message to Genie')).toBeInTheDocument();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(bodies('POST /api/chat')).toEqual([]);
});
