import type { DietPreference, OrderStatus } from "./types";

export const SUPPORTED_CITIES = [
  "Bengaluru",
  "Mumbai",
  "Delhi",
  "Hyderabad",
  "Chennai",
  "Pune",
] as const;

export const SUPPORTED_CUISINES = [
  "South Indian",
  "North Indian",
  "Biryani",
  "Chinese",
  "Street Food",
  "Healthy",
  "Seafood",
  "Desserts",
] as const;

export const ALLERGEN_OPTIONS = [
  { value: "dairy", label: "Dairy" },
  { value: "egg", label: "Egg" },
  { value: "gluten", label: "Gluten" },
  { value: "peanut", label: "Peanut" },
  { value: "shellfish", label: "Shellfish" },
  { value: "soy", label: "Soy" },
  { value: "tree_nut", label: "Tree Nut" },
] as const;

export const DIET_OPTIONS: { value: DietPreference; label: string; desc: string }[] = [
  { value: "veg", label: "Vegetarian", desc: "Plant-based & dairy dishes only" },
  { value: "jain", label: "Jain", desc: "Strictly Jain-friendly veg dishes only" },
  { value: "eggetarian", label: "Eggetarian", desc: "Vegetarian plus egg dishes" },
  { value: "nonveg", label: "Non-Vegetarian", desc: "All permitted cuisines & dishes" },
];

export const ORDER_LIFECYCLE: { status: OrderStatus; label: string; desc: string }[] = [
  { status: "PLACED", label: "Order Placed", desc: "Received by Twiggy Genie" },
  { status: "ACCEPTED", label: "Accepted", desc: "Restaurant confirmed your order" },
  { status: "PREPARING", label: "Preparing", desc: "Kitchen is freshly cooking your food" },
  { status: "OUT_FOR_DELIVERY", label: "Out for Delivery", desc: "Rider is on the way to your address" },
  { status: "DELIVERED", label: "Delivered", desc: "Enjoy your meal!" },
];

export function formatINR(amount: number): string {
  return `₹${Math.round(amount).toLocaleString("en-IN")}`;
}

export function formatDietLabel(diet: string): string {
  const map: Record<string, string> = {
    veg: "Vegetarian",
    nonveg: "Non-Veg",
    jain: "Jain",
    eggetarian: "Eggetarian",
    egg: "Egg",
  };
  return map[diet] || diet;
}

export function formatAllergenLabel(allergen: string): string {
  return allergen
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function formatStatusLabel(status: OrderStatus): string {
  const map: Record<OrderStatus, string> = {
    PLACED: "Placed",
    ACCEPTED: "Accepted",
    PREPARING: "Preparing",
    OUT_FOR_DELIVERY: "Out for Delivery",
    DELIVERED: "Delivered",
    CANCELLED: "Cancelled",
  };
  return map[status] || status;
}

export function getStatusBadgeClasses(status: OrderStatus): string {
  switch (status) {
    case "DELIVERED":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "CANCELLED":
      return "bg-rose-50 text-rose-700 border-rose-200";
    case "OUT_FOR_DELIVERY":
      return "bg-brand-50 text-brand-600 border-brand-100";
    case "PREPARING":
      return "bg-amber-50 text-amber-700 border-amber-200";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

export function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString("en-IN", {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}
