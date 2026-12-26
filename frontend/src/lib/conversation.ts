import type {
  Cart,
  ChatEvent,
  Json,
  Order,
  Preview,
  Suggestion,
  ToolCall,
  ToolResult,
} from './types';

export interface Step {
  call: ToolCall;
  result?: ToolResult;
}

/** One thing on the screen. The events are grouped into these. */
export type Block =
  | { kind: 'user'; text: string }
  | { kind: 'genie'; text: string }
  | { kind: 'steps'; steps: Step[] }
  | { kind: 'choices'; choices: Suggestion[] }
  | { kind: 'preview'; preview: Preview }
  | { kind: 'order'; order: Order }
  | { kind: 'error'; message: string };

export function rupees(amount: number): string {
  return `₹${amount.toLocaleString('en-IN')}`;
}

/** Add an event, joining pieces of text that belong together. */
export function addEvent(events: ChatEvent[], event: ChatEvent): ChatEvent[] {
  const last = events.at(-1);
  if (event.type === 'text' && last?.type === 'text') {
    return [...events.slice(0, -1), { type: 'text', text: last.text + event.text }];
  }
  return event.type === 'done' ? events : [...events, event];
}

export function toBlocks(events: ChatEvent[]): Block[] {
  const blocks: Block[] = [];
  const steps = new Map<string, Step>();
  let tool = '';
  for (const event of events) {
    if (event.type === 'tool_call') {
      const step = { call: event };
      steps.set(event.id, step);
      const last = blocks.at(-1);
      if (last?.kind === 'steps') {
        last.steps.push(step);
      } else {
        blocks.push({ kind: 'steps', steps: [step] });
      }
    } else if (event.type === 'tool_result') {
      const step = steps.get(event.id);
      if (step) {
        step.result = event;
        tool = step.call.name;
      }
      if (event.ok && tool === 'preview_order') {
        blocks.push({ kind: 'preview', preview: event.result as unknown as Preview });
      } else if (event.ok && tool === 'place_order') {
        blocks.push({ kind: 'order', order: event.result as unknown as Order });
      } else if (event.ok && tool === 'offer_dishes') {
        blocks.push({ kind: 'choices', choices: event.result.suggestions as Suggestion[] });
      }
    } else if (event.type === 'user') {
      blocks.push({ kind: 'user', text: event.text });
    } else if (event.type === 'text') {
      blocks.push({ kind: 'genie', text: event.text.trim() });
    } else if (event.type === 'error') {
      blocks.push({ kind: 'error', message: event.message });
    }
  }
  // Only the latest preview can still be ordered, so earlier ones would only confuse
  const latest = blocks.findLast((block) => block.kind === 'preview');
  return blocks.filter((block) => block.kind !== 'preview' || block === latest);
}

/** The preview waiting for a yes, if the cart is still exactly what it shows. */
export function pendingPreview(blocks: Block[], cart: Cart | null, now: number): Preview | null {
  const block = blocks.findLast((each) => each.kind === 'preview');
  if (!block || !cart || Date.parse(block.preview.expires_at) <= now) {
    return null;
  }
  const contents = (items: Cart['items']) =>
    items
      .map((line) => `${line.dish_id} ${String(line.quantity)} ${String(line.price)}`)
      .sort()
      .join();
  return contents(cart.items) === contents(block.preview.items) ? block.preview : null;
}

function describeSearch(filters: Json): string {
  const { query, cuisine, max_price, max_eta_minutes, min_rating, min_spice, max_spice } =
    filters as Record<string, string | number | null | undefined>;
  const parts = [
    query ?? cuisine ?? 'food',
    Number(min_spice ?? 0) >= 4 && 'spicy',
    max_spice != null && Number(max_spice) <= 1 && 'mild',
    filters.veg_only === true && 'vegetarian',
    max_price != null && `under ${rupees(Number(max_price))}`,
    max_eta_minutes != null && `within ${String(max_eta_minutes)} min`,
    min_rating != null && `rated ${String(min_rating)} or more`,
  ];
  return `Search for ${parts.filter(Boolean).join(', ')}`;
}

/** Say what a tool call does, without the reader needing to know the tools. */
export function describeCall({ call, result }: Step): string {
  switch (call.name) {
    case 'search_restaurants':
      return describeSearch(call.arguments);
    case 'get_menu':
      return 'Read a menu';
    case 'add_to_cart': {
      const quantity = Number(call.arguments.quantity ?? 1);
      if (quantity === 0) {
        return 'Take a dish out of the cart';
      }
      const items = result?.ok ? (result.result as unknown as Cart).items : [];
      const dish = items.find((line) => line.dish_id === call.arguments.dish_id);
      return `Put ${String(quantity)} ${dish ? `× ${dish.name} ` : ''}in the cart`;
    }
    case 'view_cart':
      return 'Look at the cart';
    case 'preview_order':
      return 'Preview the order';
    case 'place_order':
      return 'Place the order';
    case 'offer_dishes':
      return 'Pick a few to choose from';
    case 'track_order':
      return 'Check the order';
    case 'cancel_order':
      return 'Cancel the order';
    default:
      return call.name;
  }
}

/** Sum up what came back, in a word or two. */
export function describeResult({ call, result }: Step): string {
  if (!result) {
    return '';
  }
  if (!result.ok) {
    return 'Refused';
  }
  const answer = result.result;
  switch (call.name) {
    case 'search_restaurants': {
      const count = Number(answer.total_restaurants);
      return count === 0 ? 'Nothing found' : `${String(count)} ${count === 1 ? 'place' : 'places'}`;
    }
    case 'get_menu':
      return (answer as { restaurant: { name: string } }).restaurant.name;
    case 'offer_dishes':
      return `${String((answer.suggestions as Suggestion[]).length)} dishes`;
    default:
      return typeof answer.total === 'number' && answer.total > 0 ? rupees(answer.total) : 'Done';
  }
}
