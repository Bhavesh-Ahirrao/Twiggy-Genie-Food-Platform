import type {
  AuthTokenResponse,
  Cart,
  ConversationDetail,
  ConversationSummary,
  DietPreference,
  GenieChatResponse,
  GroupInvitePreview,
  GroupOrder,
  GroupOrderCreated,
  GroupOrderPreview,
  GroupOrderSummary,
  GroupSplitMode,
  Order,
  OrderPreview,
  PreferenceMemory,
  ProfileUpdatePayload,
  RecommendationsResponse,
  RestaurantMenuResponse,
  RestaurantSearchResponse,
  ToolTraceEntry,
  UserProfile,
  UserSummary,
} from "./types";

export const TOKEN_STORAGE_KEY = "twiggy_genie_token";

export function getApiBaseUrl(): string {
  const raw =
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    process.env.NEXT_PUBLIC_API_URL ||
    "http://localhost:8000";
  return raw.replace(/\/api\/v1\/?$/, "").replace(/\/+$/, "");
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    code = "API_ERROR",
    details: Record<string, unknown> = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

const FRIENDLY_ERROR_BY_CODE: Record<string, string> = {
  RESTAURANT_CLOSED: "This restaurant is currently closed and cannot accept orders.",
  DISH_UNAVAILABLE: "This dish is currently unavailable.",
  DIET_VIOLATION: "This dish does not match your dietary preference.",
  ALLERGEN_VIOLATION: "Blocked for safety: this dish conflicts with your allergen settings.",
  ALLERGEN_DATA_MISSING: "Blocked for safety: allergen information for this dish is missing.",
  HIGH_VALUE_CONFIRMATION_REQUIRED:
    "Orders above ₹2,000 require explicit high-value approval before placing.",
  USER_CONFIRMATION_REQUIRED: "Please explicitly confirm your order before placing it.",
  INVALID_CONFIRMATION_TOKEN: "Your order preview token is invalid. Please preview your order again.",
  CONFIRMATION_EXPIRED: "Your order preview has expired. Please create a fresh preview.",
  CONFIRMATION_ALREADY_USED: "This confirmation was already used. Please preview again for a new order.",
  CART_CHANGED_AFTER_PREVIEW: "Your cart changed after previewing. Please refresh the preview before ordering.",
  DIFFERENT_RESTAURANT_IN_CART:
    "Your cart already contains items from another restaurant. Clear your cart or choose to replace it.",
  ORDER_NOT_CANCELLABLE: "This order can no longer be cancelled because preparation has already started.",
  ORDER_ALREADY_CANCELLED: "This order has already been cancelled.",
  GROUP_INVITE_EXPIRED: "This group order invitation link has expired.",
  GROUP_ORDER_FULL: "This group order has reached its maximum number of participants.",
  GROUP_ORDER_NOT_OPEN: "This group order is no longer accepting new participants.",
  GROUP_ORDER_LOCKED: "This group order is closed for edits while the host reviews checkout.",
  GROUP_VERSION_CONFLICT: "Someone just updated the group cart. We refreshed it—please try again.",
  GROUP_CONCURRENT_MODIFICATION: "Another change happened at the same time. Please refresh and try again.",
  GROUP_MUST_BE_LOCKED: "Close (lock) the group order before previewing or checking out.",
  GROUP_ALREADY_CHECKED_OUT: "This group order has already been checked out.",
  HOST_ONLY_ACTION: "Only the group order creator can perform this action.",
  ITEM_OWNER_REQUIRED: "You can only update or remove your own items.",
};

function formatApiMessage(status: number, code: string, fallback: string): string {
  if (status === 401) {
    if (fallback.toLowerCase().includes("expired")) {
      return "Your session has expired. Please log in again.";
    }
    if (fallback.toLowerCase().includes("revoked")) {
      return "Your session is no longer active. Please log in again.";
    }
    return fallback || "Authentication required. Please log in.";
  }
  return FRIENDLY_ERROR_BY_CODE[code] || fallback || `Request failed (${status}).`;
}

async function request<T>(
  path: string,
  options: RequestInit & { auth?: boolean } = {}
): Promise<T> {
  const { auth = true, headers: extraHeaders, ...rest } = options;
  const headers = new Headers(extraHeaders);

  if (!headers.has("Content-Type") && rest.body && typeof rest.body === "string") {
    headers.set("Content-Type", "application/json");
  }

  if (auth) {
    const token = getStoredToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}${path}`, {
      ...rest,
      headers,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      "Unable to reach the Twiggy Genie server. Please check that the backend is running on " +
        getApiBaseUrl(),
      0,
      "NETWORK_ERROR"
    );
  }

  if (!response.ok) {
    let payload: Record<string, unknown> = {};
    try {
      payload = (await response.json()) as Record<string, unknown>;
    } catch {
      payload = {};
    }

    const code = typeof payload.code === "string" ? payload.code : `HTTP_${response.status}`;
    let detailText = "";
    if (typeof payload.detail === "string") {
      detailText = payload.detail;
    } else if (typeof payload.error === "string") {
      detailText = payload.error;
    } else if (Array.isArray(payload.detail) && payload.detail.length > 0) {
      const first = payload.detail[0] as { msg?: string };
      detailText = first?.msg || "Validation error";
    }

    throw new ApiError(
      formatApiMessage(response.status, code, detailText),
      response.status,
      code,
      (payload.details as Record<string, unknown>) || {}
    );
  }

  return (await response.json()) as T;
}

export const api = {
  // Auth
  signup: (payload: {
    email: string;
    password: string;
    full_name: string;
    delivery_address?: string;
    city?: string;
    diet?: DietPreference;
    allergens?: string[];
    default_budget?: number;
  }) =>
    request<AuthTokenResponse>("/api/auth/signup", {
      method: "POST",
      auth: false,
      body: JSON.stringify(payload),
    }),

  login: (payload: { email: string; password: string }) =>
    request<AuthTokenResponse>("/api/auth/login", {
      method: "POST",
      auth: false,
      body: JSON.stringify(payload),
    }),

  logout: () => request<{ message: string }>("/api/auth/logout", { method: "POST" }),

  getMe: () => request<UserSummary>("/api/auth/me"),

  // Profile
  getProfile: () => request<UserProfile>("/api/profile"),
  updateProfile: (payload: ProfileUpdatePayload) =>
    request<UserProfile>("/api/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  // Restaurants & Menus
  searchRestaurants: (params: Record<string, string | number | boolean | undefined>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) {
        qs.set(k, String(v));
      }
    });
    const query = qs.toString();
    return request<RestaurantSearchResponse>(`/api/restaurants${query ? `?${query}` : ""}`);
  },

  getMenu: (
    restaurantId: string,
    params: Record<string, string | number | boolean | undefined> = {}
  ) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) {
        qs.set(k, String(v));
      }
    });
    const query = qs.toString();
    return request<RestaurantMenuResponse>(
      `/api/restaurants/${encodeURIComponent(restaurantId)}/menu${query ? `?${query}` : ""}`
    );
  },

  getRecommendations: (params: { city?: string; limit?: number; max_budget?: number } = {}) => {
    const qs = new URLSearchParams();
    if (params.city) qs.set("city", params.city);
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    if (params.max_budget !== undefined) qs.set("max_budget", String(params.max_budget));
    const query = qs.toString();
    return request<RecommendationsResponse>(`/api/recommendations${query ? `?${query}` : ""}`);
  },

  // Cart
  getCart: () => request<Cart>("/api/cart"),
  addToCart: (payload: {
    dish_id: string;
    quantity?: number;
    special_instructions?: string;
    replace_cart?: boolean;
  }) =>
    request<Cart>("/api/cart/items", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateCartItem: (itemId: string, payload: { quantity: number; special_instructions?: string }) =>
    request<Cart>(`/api/cart/items/${encodeURIComponent(itemId)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  removeCartItem: (itemId: string) =>
    request<Cart>(`/api/cart/items/${encodeURIComponent(itemId)}`, {
      method: "DELETE",
    }),
  clearCart: () => request<Cart>("/api/cart", { method: "DELETE" }),

  // Orders
  previewOrder: (deliveryAddress?: string) =>
    request<OrderPreview>("/api/orders/preview", {
      method: "POST",
      body: JSON.stringify(deliveryAddress ? { delivery_address: deliveryAddress } : {}),
    }),
  placeOrder: (payload: {
    confirmation_token: string;
    user_confirmed: boolean;
    high_value_confirmed: boolean;
    delivery_address?: string;
    idempotency_key?: string;
  }) =>
    request<Order>("/api/orders", {
      method: "POST",
      headers: payload.idempotency_key ? { "X-Idempotency-Key": payload.idempotency_key } : undefined,
      body: JSON.stringify(payload),
    }),
  listOrders: () => request<Order[]>("/api/orders"),
  getOrder: (orderId: string) => request<Order>(`/api/orders/${encodeURIComponent(orderId)}`),
  cancelOrder: (orderId: string, reason?: string) =>
    request<Order>(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  simulateNextOrderStatus: (orderId: string) =>
    request<Order>(`/api/orders/${encodeURIComponent(orderId)}/simulate-next`, {
      method: "POST",
    }),

  // Genie AI
  listConversations: () => request<ConversationSummary[]>("/api/genie/conversations"),
  getConversation: (id: string) =>
    request<ConversationDetail>(`/api/genie/conversations/${encodeURIComponent(id)}`),
  getPreferences: () => request<PreferenceMemory>("/api/genie/preferences"),
  chatWithGenie: (payload: { message: string; conversation_id?: string | null }) =>
    request<GenieChatResponse>("/api/genie/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Group Orders
  createGroupOrder: (payload: {
    restaurant_id: string;
    title: string;
    split_mode?: GroupSplitMode;
    delivery_address?: string;
    max_members?: number;
    expires_in_minutes?: number;
  }) =>
    request<GroupOrderCreated>("/api/group-orders", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listGroupOrders: () => request<GroupOrderSummary[]>("/api/group-orders"),
  previewGroupInvite: (token: string) =>
    request<GroupInvitePreview>(`/api/group-orders/invite/${encodeURIComponent(token)}`, {
      auth: false,
    }),
  joinGroupOrder: (payload: { invite_token: string; display_name?: string }) =>
    request<GroupOrder>("/api/group-orders/join", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getGroupOrder: (groupId: string) =>
    request<GroupOrder>(`/api/group-orders/${encodeURIComponent(groupId)}`),
  addGroupItem: (
    groupId: string,
    payload: {
      dish_id: string;
      quantity?: number;
      special_instructions?: string;
      expected_version?: number;
    }
  ) =>
    request<GroupOrder>(`/api/group-orders/${encodeURIComponent(groupId)}/items`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateGroupItem: (
    groupId: string,
    itemId: string,
    payload: { quantity: number; special_instructions?: string; expected_version?: number }
  ) =>
    request<GroupOrder>(
      `/api/group-orders/${encodeURIComponent(groupId)}/items/${encodeURIComponent(itemId)}`,
      {
        method: "PUT",
        body: JSON.stringify(payload),
      }
    ),
  removeGroupItem: (groupId: string, itemId: string) =>
    request<GroupOrder>(
      `/api/group-orders/${encodeURIComponent(groupId)}/items/${encodeURIComponent(itemId)}`,
      {
        method: "DELETE",
      }
    ),
  setGroupReady: (groupId: string, ready: boolean) =>
    request<GroupOrder>(`/api/group-orders/${encodeURIComponent(groupId)}/ready`, {
      method: "POST",
      body: JSON.stringify({ ready }),
    }),
  lockGroupOrder: (groupId: string) =>
    request<GroupOrder>(`/api/group-orders/${encodeURIComponent(groupId)}/lock`, {
      method: "POST",
    }),
  unlockGroupOrder: (groupId: string) =>
    request<GroupOrder>(`/api/group-orders/${encodeURIComponent(groupId)}/unlock`, {
      method: "POST",
    }),
  previewGroupOrder: (groupId: string, deliveryAddress?: string) =>
    request<GroupOrderPreview>(`/api/group-orders/${encodeURIComponent(groupId)}/preview`, {
      method: "POST",
      body: JSON.stringify(deliveryAddress ? { delivery_address: deliveryAddress } : {}),
    }),
  placeGroupOrder: (
    groupId: string,
    payload: {
      confirmation_token: string;
      user_confirmed: boolean;
      high_value_confirmed: boolean;
      delivery_address?: string;
      idempotency_key?: string;
    }
  ) =>
    request<Order>(`/api/group-orders/${encodeURIComponent(groupId)}/place-order`, {
      method: "POST",
      headers: payload.idempotency_key ? { "X-Idempotency-Key": payload.idempotency_key } : undefined,
      body: JSON.stringify(payload),
    }),
  cancelGroupOrder: (groupId: string, reason?: string) =>
    request<GroupOrder>(`/api/group-orders/${encodeURIComponent(groupId)}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
};

export interface GenieStreamCallbacks {
  onTrace?: (trace: ToolTraceEntry) => void;
  onDelta?: (chunk: string) => void;
  onDone?: (response: GenieChatResponse) => void;
  onError?: (message: string, status?: number) => void;
}

export async function streamGenieChat(
  payload: { message: string; conversation_id?: string | null },
  callbacks: GenieStreamCallbacks
): Promise<void> {
  const token = getStoredToken();
  if (!token) {
    callbacks.onError?.("Your session has expired. Please log in again.", 401);
    return;
  }

  let response: Response;
  try {
    response = await fetch(`${getApiBaseUrl()}/api/genie/chat/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        Accept: "text/event-stream",
      },
      body: JSON.stringify(payload),
    });
  } catch {
    callbacks.onError?.("Unable to connect to Genie streaming service. Please verify the backend is running.");
    return;
  }

  if (!response.ok || !response.body) {
    let errText = `Genie request failed (${response.status}).`;
    try {
      const data = (await response.json()) as { detail?: string; error?: string };
      errText = data.detail || data.error || errText;
    } catch {
      // ignore
    }
    callbacks.onError?.(errText, response.status);
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";

    for (const block of blocks) {
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (!dataLines.length) continue;
      const rawData = dataLines.join("\n");
      try {
        const parsed = JSON.parse(rawData);
        if (eventName === "trace") {
          callbacks.onTrace?.(parsed as ToolTraceEntry);
        } else if (eventName === "delta") {
          callbacks.onDelta?.(String(parsed.text ?? ""));
        } else if (eventName === "done") {
          callbacks.onDone?.(parsed as GenieChatResponse);
        } else if (eventName === "error") {
          callbacks.onError?.(String(parsed.error ?? "Genie stream error"));
        }
      } catch {
        // ignore malformed SSE chunk
      }
    }
  }
}

export interface OrderStreamCallbacks {
  onStatus?: (order: Order) => void;
  onDone?: (orderId: string, status: string) => void;
  onError?: (message: string) => void;
}

/**
 * Subscribe to real-time order lifecycle transitions over authenticated SSE.
 * Uses fetch + Authorization header (keeps JWT out of URL query strings).
 */
export async function streamOrderTracking(
  orderId: string,
  callbacks: OrderStreamCallbacks,
  signal?: AbortSignal
): Promise<void> {
  const token = getStoredToken();
  if (!token) return;

  let response: Response;
  try {
    response = await fetch(
      `${getApiBaseUrl()}/api/orders/${encodeURIComponent(orderId)}/stream`,
      {
        method: "GET",
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: "text/event-stream",
        },
        signal,
        cache: "no-store",
      }
    );
  } catch {
    if (!signal?.aborted) {
      callbacks.onError?.("Live order tracking connection interrupted.");
    }
    return;
  }

  if (!response.ok || !response.body) {
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";

      for (const block of blocks) {
        let eventName = "message";
        const dataLines: string[] = [];
        for (const line of block.split("\n")) {
          if (line.startsWith(":") || !line.trim()) continue;
          if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trim());
          }
        }
        if (!dataLines.length) continue;
        try {
          const parsed = JSON.parse(dataLines.join("\n"));
          if (eventName === "status") {
            callbacks.onStatus?.(parsed as Order);
          } else if (eventName === "done") {
            callbacks.onDone?.(String(parsed.order_id ?? orderId), String(parsed.status ?? ""));
            return;
          }
        } catch {
          // ignore malformed SSE chunk
        }
      }
    }
  } catch {
    if (!signal?.aborted) {
      callbacks.onError?.("Live order tracking stream ended.");
    }
  } finally {
    try {
      reader.releaseLock();
    } catch {
      // ignore
    }
  }
}
