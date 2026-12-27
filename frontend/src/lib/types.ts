// What the API sends and accepts. The definitions are in app/schemas.

export const CITIES = ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'] as const;

export const DIETS = {
  veg: 'Vegetarian',
  jain: 'Jain',
  eggetarian: 'Eggetarian',
  nonveg: 'Everything',
} as const;

export const ALLERGENS = {
  dairy: 'Dairy',
  egg: 'Egg',
  gluten: 'Gluten',
  peanut: 'Peanut',
  shellfish: 'Shellfish',
  soy: 'Soy',
  tree_nut: 'Tree nuts',
} as const;

export interface Profile {
  diet: keyof typeof DIETS;
  allergens: (keyof typeof ALLERGENS)[];
  city: (typeof CITIES)[number];
  budget: number | null;
  address: string | null;
  lat: number | null;
  lng: number | null;
}

export interface Account {
  id: string;
  email: string | null;
  profile: Profile;
}

export interface Problem {
  code: string;
  message: string;
}

export interface Line {
  dish_id: string;
  name: string;
  price: number;
  quantity: number;
  line_total: number;
}

export interface Cart {
  restaurant_name: string | null;
  items: Line[];
  total: number;
  eta_minutes: number | null;
  can_order: boolean;
  problems: Problem[];
}

export interface Preview {
  confirmation_id: string;
  expires_at: string;
  restaurant_name: string;
  items: Line[];
  total: number;
  address: string;
  eta_minutes: number;
  warnings: Problem[];
}

/** A dish that Genie offers, with facts from the search and Genie's own words on the taste. */
export interface Suggestion {
  dish_id: string;
  name: string;
  restaurant_name: string;
  price: number;
  rating: number;
  eta_minutes: number;
  taste: string;
}

export type OrderStatus =
  'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED';

export const STATUS_TEXT: Record<OrderStatus, string> = {
  PLACED: 'Waiting for the restaurant',
  ACCEPTED: 'Accepted by the restaurant',
  PREPARING: 'In the kitchen',
  OUT_FOR_DELIVERY: 'On its way',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
};

export interface Order {
  id: string;
  status: OrderStatus;
  restaurant_name: string;
  items: Line[];
  total: number;
  address: string;
  eta_minutes: number;
  placed_at: string;
  can_cancel: boolean;
}

/** An earlier order at today's prices. */
export interface PastOrder {
  order_id: string;
  restaurant_name: string;
  items: Line[];
  total: number;
}

export interface Suggestions {
  /** Follows "for", as in "an evening snack". */
  meal: string;
  dishes: string[];
  usual: PastOrder | null;
}

export type Json = Record<string, unknown>;

export interface ToolCall {
  type: 'tool_call';
  id: string;
  name: string;
  arguments: Json;
}

export interface ToolResult {
  type: 'tool_result';
  id: string;
  ok: boolean;
  result: Json;
}

export interface ChatError {
  type: 'error';
  code: string;
  message: string;
}

export type ChatEvent =
  | { type: 'user'; text: string }
  | { type: 'text'; text: string }
  | ToolCall
  | ToolResult
  | ChatError
  | { type: 'done' };
