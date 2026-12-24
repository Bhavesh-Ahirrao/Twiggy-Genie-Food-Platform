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

export type GroupOrderStatus = "OPEN" | "LOCKED" | "CHECKED_OUT" | "CANCELLED" | "EXPIRED";
export type GroupSplitMode = "BY_ITEM" | "EQUAL";

export interface GroupInvitePreview {
  title: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_cuisine: string;
  restaurant_is_open: boolean;
  city: string;
  status: GroupOrderStatus;
  member_count: number;
  max_members: number;
  expires_at: string;
  is_expired: boolean;
  is_joinable: boolean;
}

export interface GroupOrderItem {
  id: string;
  member_id: string;
  member_user_id: string;
  member_display_name: string;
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

export interface GroupMemberShare {
  member_id: string;
  user_id: string;
  display_name: string;
  role: "HOST" | "MEMBER";
  status: "JOINED" | "READY" | "LEFT";
  diet: string;
  items_subtotal: number;
  delivery_share: number;
  tax_share: number;
  total_share: number;
  item_count: number;
  items: GroupOrderItem[];
}

export interface GroupOrderSummary {
  id: string;
  title: string;
  restaurant_id: string;
  restaurant_name: string;
  city: string;
  status: GroupOrderStatus;
  my_role: "HOST" | "MEMBER";
  member_count: number;
  item_count: number;
  total: number;
  order_id: string | null;
  expires_at: string;
  updated_at: string;
}

export interface GroupOrder {
  id: string;
  title: string;
  host_user_id: string;
  my_user_id: string;
  my_role: "HOST" | "MEMBER";
  my_member_id: string;
  restaurant_id: string;
  restaurant_name: string;
  restaurant_cuisine: string;
  restaurant_is_open: boolean;
  city: string;
  delivery_address: string;
  status: GroupOrderStatus;
  split_mode: GroupSplitMode;
  max_members: number;
  version: number;
  order_id: string | null;
  subtotal: number;
  delivery_fee: number;
  tax: number;
  total: number;
  eta_minutes: number;
  default_budget: number;
  exceeds_budget: boolean;
  requires_high_value_confirm: boolean;
  safety_warnings: string[];
  members: GroupMemberShare[];
  expires_at: string;
  is_expired: boolean;
  created_at: string;
  updated_at: string;
}

export interface GroupOrderCreated {
  group: GroupOrder;
  invite_token: string;
  invite_path: string;
}

export interface GroupOrderPreview {
  confirmation_token: string;
  confirmation_id: string;
  group_order_id: string;
  group_version: number;
  restaurant_id: string;
  restaurant_name: string;
  delivery_address: string;
  city: string;
  split_mode: GroupSplitMode;
  member_shares: GroupMemberShare[];
  subtotal: number;
  delivery_fee: number;
  tax: number;
  total: number;
  eta_minutes: number;
  default_budget: number;
  exceeds_budget: boolean;
  requires_high_value_confirm: boolean;
  warnings: string[];
  expires_at: string;
}

export interface TimeContext {
  meal_slot: "morning" | "afternoon" | "evening" | "night";
  label: string;
  local_time_ist: string;
  hour_ist: number;
}

export interface WeatherContext {
  city: string;
  condition: "rainy" | "hot" | "cold" | "pleasant" | "unavailable";
  label: string;
  temp_c: number | null;
  weather_code: number | null;
  source: string;
  available: boolean;
}

export interface RecommendedDish {
  dish_id: string;
  dish_name: string;
  restaurant_id: string;
  restaurant_name: string;
  city: string;
  cuisine: string;
  price: number;
  estimated_total: number;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  prep_minutes: number;
  dish_rating: number;
  restaurant_rating: number;
  eta_minutes: number;
  tag_label: string;
  reason: string;
  score: number;
}

export interface RecommendationsResponse {
  city: string;
  time_context: TimeContext;
  weather: WeatherContext;
  budget_applied: number | null;
  diet_applied: string | null;
  allergens_applied: string[];
  items: RecommendedDish[];
}
