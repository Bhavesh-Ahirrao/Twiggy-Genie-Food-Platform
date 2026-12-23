export type DietPreference = "veg" | "nonveg" | "jain" | "eggetarian";

export type OrderStatus =
  | "PLACED"
  | "ACCEPTED"
  | "PREPARING"
  | "OUT_FOR_DELIVERY"
  | "DELIVERED"
  | "CANCELLED";

export interface UserSummary {
  id: string;
  email: string;
  is_active: boolean;
  is_eval: boolean;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  user: UserSummary;
}

export interface UserProfile {
  user_id: string;
  email: string;
  full_name: string;
  delivery_address: string;
  city: string;
  lat: number | null;
  lng: number | null;
  diet: DietPreference;
  allergens: string[];
  default_budget: number;
  updated_at: string;
}

export interface ProfileUpdatePayload {
  full_name?: string;
  delivery_address?: string;
  city?: string;
  diet?: DietPreference;
  allergens?: string[];
  default_budget?: number;
}

export interface RestaurantItem {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  lat: number;
  lng: number;
  rating: number;
  open_hours: string;
  is_open: boolean;
  price_band: number;
  min_dish_price: number;
  avg_dish_price: number;
  avg_prep_minutes: number;
  eta_minutes: number;
  distance_km: number;
  distance_source: string;
  has_veg: boolean;
  has_nonveg: boolean;
  has_egg: boolean;
  has_jain: boolean;
}

export interface RestaurantSearchResponse {
  items: RestaurantItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface MenuDish {
  id: string;
  restaurant_id: string;
  name: string;
  description: string;
  price: number;
  cuisine: string;
  ingredients: string[];
  veg_type: "veg" | "egg" | "nonveg";
  dietary_classification: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  prep_minutes: number;
  rating: number;
  is_available: boolean;
  is_safe_for_user: boolean | null;
  safety_reasons: string[];
}

export interface RestaurantMenuResponse {
  restaurant: RestaurantItem;
  dishes: MenuDish[];
  total_dishes: number;
}

export interface CartItem {
  id: string;
  dish_id: string;
  dish_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  allergens: string[];
  prep_minutes: number;
  special_instructions: string;
}

export interface Cart {
  cart_id: string;
  user_id: string;
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartItem[];
  subtotal: number;
  delivery_fee: number;
  tax: number;
  total: number;
  eta_minutes: number;
  distance_km: number;
  distance_source: string;
  default_budget: number;
  exceeds_budget: boolean;
  requires_high_value_confirm: boolean;
  safety_warnings: string[];
}

export interface OrderPreviewItem {
  dish_id: string;
  dish_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
}

export interface OrderPreview {
  confirmation_token: string;
  confirmation_id: string;
  restaurant_id: string;
  restaurant_name: string;
  items: OrderPreviewItem[];
  subtotal: number;
  delivery_fee: number;
  tax: number;
  total: number;
  eta_minutes: number;
  delivery_address: string;
  city: string;
  default_budget: number;
  exceeds_budget: boolean;
  requires_high_value_confirm: boolean;
  warnings: string[];
  expires_at: string;
}

export interface OrderItem {
  id: string;
  dish_id: string;
  dish_name: string;
  unit_price: number;
  quantity: number;
  line_total: number;
  veg_type: string;
  allergens: string[];
}

export interface Order {
  id: string;
  user_id: string;
  restaurant_id: string;
  restaurant_name: string;
  status: OrderStatus;
  subtotal: number;
  delivery_fee: number;
  tax: number;
  total: number;
  eta_minutes: number;
  delivery_address: string;
  city: string;
  high_value_confirmed: boolean;
  cancellation_reason: string | null;
  items: OrderItem[];
  created_at: string;
  updated_at: string;
}

export interface ToolTraceEntry {
  tool: string;
  label: string;
  arguments: Record<string, unknown>;
  is_error: boolean;
  summary: string;
  latency_ms: number;
}

export interface PendingConfirmationMeta {
  restaurant_id: string | null;
  restaurant_name: string | null;
  total: number | null;
  requires_high_value_confirm: boolean;
  high_value_prompted: boolean;
  expires_at: string | null;
}

export interface GenieChatResponse {
  conversation_id: string;
  reply: string;
  tool_trace: ToolTraceEntry[];
  pending_confirmation: PendingConfirmationMeta | null;
  active_order_id: string | null;
  usage: {
    input_tokens: number;
    output_tokens: number;
    estimated_cost_usd: number;
    tool_calls: number;
  };
  latency_ms: number;
}

export interface ConversationSummary {
  id: string;
  title: string;
  updated_at: string;
  created_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  messages: {
    id: string;
    role: "user" | "assistant";
    content: string;
    tool_name: string | null;
    created_at: string;
  }[];
}

export interface PreferenceMemory {
  past_order_count: number;
  favorite_restaurant: {
    id: string;
    name: string;
    order_count: number;
  } | null;
  usual_dishes: {
    dish_id: string;
    name: string;
    restaurant_id: string;
    restaurant_name: string;
    count: number;
  }[];
}
