"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  Clock,
  Flame,
  Loader2,
  MapPin,
  Plus,
  ShieldCheck,
  Star,
  Users,
} from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import { formatAllergenLabel, formatINR } from "@/lib/format";
import type { MenuDish, RestaurantMenuResponse } from "@/lib/types";
import { CartPanel } from "@/components/CartPanel";
import { StatusAlert } from "@/components/StatusAlert";

export default function RestaurantDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const restaurantId = params.id;
  const { user, setCartDirect, handleAuthError } = useApp();

  const [menu, setMenu] = useState<RestaurantMenuResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [addingDishId, setAddingDishId] = useState<string | null>(null);
  const [category, setCategory] = useState<string>("all");
  const [safeOnly, setSafeOnly] = useState<boolean>(false);
  const [replacePromptDish, setReplacePromptDish] = useState<MenuDish | null>(null);
  const [activeGroupId, setActiveGroupId] = useState<string | null>(null);
  const [creatingGroup, setCreatingGroup] = useState(false);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const gid = new URLSearchParams(window.location.search).get("groupId");
      setActiveGroupId(gid ? gid.trim() : null);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const loadMenu = async () => {
      setLoading(true);
      setError(null);
      try {
        const data = await api.getMenu(restaurantId);
        if (!active) return;
        setMenu(data);
      } catch (err) {
        if (!active) return;
        if (!handleAuthError(err)) {
          setError(err instanceof ApiError ? err.message : "Could not load restaurant menu.");
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadMenu();
    return () => {
      active = false;
    };
  }, [restaurantId, user, handleAuthError]);

  const filteredDishes = useMemo(() => {
    if (!menu) return [];
    return menu.dishes.filter((dish) => {
      if (category === "veg" && dish.veg_type !== "veg") return false;
      if (category === "jain" && !(dish.veg_type === "veg" && dish.jain_friendly)) return false;
      if (category === "egg" && dish.veg_type !== "egg") return false;
      if (category === "nonveg" && dish.veg_type !== "nonveg") return false;
      if (safeOnly && dish.is_safe_for_user === false) return false;
      return true;
    });
  }, [menu, category, safeOnly]);

  const addDish = async (dish: MenuDish, replaceCart = false) => {
    setActionError(null);
    setActionSuccess(null);
    if (!user) {
      router.push("/login");
      return;
    }
    setAddingDishId(dish.id);
    try {
      if (activeGroupId) {
        await api.addGroupItem(activeGroupId, { dish_id: dish.id, quantity: 1 });
        setActionSuccess(`Added "${dish.name}" to the shared group order.`);
      } else {
        const updated = await api.addToCart({
          dish_id: dish.id,
          quantity: 1,
          replace_cart: replaceCart,
        });
        setCartDirect(updated);
        setReplacePromptDish(null);
        setActionSuccess(`Added "${dish.name}" to your cart.`);
      }
    } catch (err) {
      if (!activeGroupId && err instanceof ApiError && err.code === "DIFFERENT_RESTAURANT_IN_CART") {
        setReplacePromptDish(dish);
      } else if (!handleAuthError(err)) {
        setActionError(err instanceof ApiError ? err.message : "Could not add dish to cart.");
      }
    } finally {
      setAddingDishId(null);
    }
  };

  const handleStartGroupOrder = async () => {
    if (!menu) return;
    if (!user) {
      router.push("/login");
      return;
    }
    setActionError(null);
    setCreatingGroup(true);
    try {
      const created = await api.createGroupOrder({
        restaurant_id: menu.restaurant.id,
        title: `${menu.restaurant.name} Group Order`,
        split_mode: "BY_ITEM",
      });
      try {
        window.sessionStorage.setItem(
          `twiggy_group_invite_${created.group.id}`,
          created.invite_path
        );
      } catch {
        // ignore storage restrictions
      }
      router.push(`/groups/${created.group.id}`);
    } catch (err) {
      if (!handleAuthError(err)) {
        setActionError(err instanceof ApiError ? err.message : "Could not create group order.");
      }
    } finally {
      setCreatingGroup(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
        <div className="card h-40 animate-pulse bg-slate-100" />
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          {[...Array(6)].map((_, i) => (
            <div key={i} className="card h-32 animate-pulse bg-slate-100" />
          ))}
        </div>
      </div>
    );
  }

  if (error || !menu) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12">
        <StatusAlert variant="error" message={error || "Restaurant not found."} />
        <Link href="/restaurants" className="btn-secondary mt-4">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Restaurants
        </Link>
      </div>
    );
  }

  const { restaurant } = menu;

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
      <Link
        href="/restaurants"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-navy-900"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        All restaurants
      </Link>

      {/* Restaurant Header */}
      <div className="card mt-4 p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700">
                {restaurant.cuisine}
              </span>
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                  restaurant.is_open
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-rose-50 text-rose-700"
                }`}
              >
                {restaurant.is_open ? "Open Now" : "Currently Closed"}
              </span>
            </div>
            <h1 className="mt-2.5 text-3xl font-bold text-navy-900">{restaurant.name}</h1>
            <p className="mt-1.5 flex flex-wrap items-center gap-3 text-sm text-slate-600">
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-4 w-4 text-slate-400" aria-hidden="true" />
                {restaurant.city} · {restaurant.open_hours}
              </span>
              <span className="inline-flex items-center gap-1">
                <Clock className="h-4 w-4 text-slate-400" aria-hidden="true" />
                Est. {restaurant.eta_minutes} mins ({restaurant.distance_km} km)
              </span>
            </p>
          </div>
          <div className="flex flex-col items-end gap-2">
            <div className="flex items-center gap-1.5 rounded-xl bg-navy-900 px-3.5 py-2 text-base font-bold text-white">
              <Star className="h-4 w-4 fill-amber-400 text-amber-400" aria-hidden="true" />
              {restaurant.rating.toFixed(1)}
            </div>
            {restaurant.is_open && !activeGroupId && (
              <button
                type="button"
                onClick={() => void handleStartGroupOrder()}
                disabled={creatingGroup}
                className="btn-secondary py-1.5 text-xs"
              >
                {creatingGroup ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <Users className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                Start Group Order
              </button>
            )}
          </div>
        </div>

        {activeGroupId && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-brand-200 bg-brand-50 px-4 py-2.5 text-xs text-navy-900">
            <span className="inline-flex items-center gap-1.5 font-semibold">
              <Users className="h-4 w-4 text-brand-600" aria-hidden="true" />
              Adding items directly to your shared Group Order
            </span>
            <Link
              href={`/groups/${activeGroupId}`}
              className="font-semibold text-brand-700 hover:underline"
            >
              Back to Group Cart →
            </Link>
          </div>
        )}

        {!restaurant.is_open && (
          <StatusAlert
            variant="warning"
            className="mt-4"
            title="Restaurant Closed"
            message="This restaurant is currently closed. Adding dishes and placing new orders are blocked by backend safety rules."
          />
        )}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-12">
        {/* Menu list */}
        <div className="lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Menu categories">
              {[
                { id: "all", label: `All (${menu.dishes.length})` },
                { id: "veg", label: "Vegetarian" },
                { id: "jain", label: "Jain Friendly" },
                { id: "egg", label: "Egg" },
                { id: "nonveg", label: "Non-Veg" },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={category === tab.id}
                  onClick={() => setCategory(tab.id)}
                  className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                    category === tab.id
                      ? "border-navy-900 bg-navy-900 text-white"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {user && (
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={safeOnly}
                  onChange={(e) => setSafeOnly(e.target.checked)}
                  className="h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-500"
                />
                Safe for my profile only
              </label>
            )}
          </div>

          {actionError && (
            <StatusAlert variant="error" message={actionError} onDismiss={() => setActionError(null)} className="mt-4" />
          )}
          {actionSuccess && (
            <StatusAlert variant="success" message={actionSuccess} onDismiss={() => setActionSuccess(null)} className="mt-4" />
          )}

          {replacePromptDish && (
            <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
              <p className="font-semibold">Switch restaurant in cart?</p>
              <p className="mt-1 text-xs">
                Your cart currently holds items from another restaurant. Adding{" "}
                <strong>{replacePromptDish.name}</strong> will clear the existing cart.
              </p>
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  onClick={() => addDish(replacePromptDish, true)}
                  className="btn-primary py-1.5 text-xs"
                >
                  Replace Cart &amp; Add
                </button>
                <button
                  type="button"
                  onClick={() => setReplacePromptDish(null)}
                  className="btn-secondary py-1.5 text-xs"
                >
                  Keep Current Cart
                </button>
              </div>
            </div>
          )}

          <div className="mt-4 grid gap-3.5 sm:grid-cols-2">
            {filteredDishes.map((dish) => {
              const blockedBySafety = dish.is_safe_for_user === false;
              const isAdding = addingDishId === dish.id;
              return (
                <article key={dish.id} className="card flex flex-col justify-between p-4">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <h2 className="text-base font-bold text-navy-900">{dish.name}</h2>
                      <span className="text-sm font-bold text-navy-900">
                        {formatINR(dish.price)}
                      </span>
                    </div>

                    <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px] font-medium">
                      <span
                        className={`rounded-md px-2 py-0.5 ${
                          dish.veg_type === "veg"
                            ? "bg-emerald-50 text-emerald-700"
                            : dish.veg_type === "egg"
                            ? "bg-amber-50 text-amber-700"
                            : "bg-rose-50 text-rose-700"
                        }`}
                      >
                        {dish.dietary_classification}
                      </span>
                      <span className="inline-flex items-center gap-0.5 rounded-md bg-slate-100 px-2 py-0.5 text-slate-600">
                        <Flame className="h-3 w-3 text-orange-500" aria-hidden="true" />
                        Spice {dish.spice_level}/5
                      </span>
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 text-slate-600">
                        {dish.prep_minutes}m prep
                      </span>
                    </div>

                    {dish.allergens.length > 0 && (
                      <p className="mt-2 text-xs text-slate-600">
                        <span className="font-semibold">Allergens:</span>{" "}
                        {dish.allergens.map(formatAllergenLabel).join(", ")}
                      </p>
                    )}

                    {dish.ingredients.length > 0 && (
                      <p className="mt-1 text-xs text-slate-500">
                        Ingredients: {dish.ingredients.join(", ")}
                      </p>
                    )}

                    {user && (
                      <div className="mt-2.5">
                        {blockedBySafety ? (
                          <p className="flex items-start gap-1 text-xs font-medium text-rose-700">
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                            <span>{dish.safety_reasons[0] || "Blocked by your profile preferences"}</span>
                          </p>
                        ) : (
                          <p className="flex items-center gap-1 text-xs font-medium text-emerald-700">
                            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                            Safe for your profile
                          </p>
                        )}
                      </div>
                    )}
                  </div>

                  <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3">
                    <span className="inline-flex items-center gap-1 text-xs text-slate-500">
                      <Star className="h-3 w-3 fill-amber-400 text-amber-400" aria-hidden="true" />
                      {dish.rating.toFixed(1)}
                    </span>
                    <button
                      type="button"
                      onClick={() => addDish(dish)}
                      disabled={isAdding || !dish.is_available || !restaurant.is_open}
                      className="btn-primary px-3 py-1.5 text-xs"
                    >
                      {isAdding ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                      ) : (
                        <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                      {!dish.is_available
                        ? "Unavailable"
                        : !restaurant.is_open
                        ? "Closed"
                        : activeGroupId
                        ? "Add to Group"
                        : "Add"}
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        </div>

        {/* Sticky Cart Panel */}
        <aside className="lg:col-span-4">
          <div className="sticky top-20 h-[calc(100vh-6rem)] max-h-[680px]">
            {user ? (
              <CartPanel />
            ) : (
              <div className="card p-6 text-center">
                <p className="text-sm font-bold text-navy-900">Sign in to order</p>
                <p className="mt-1 text-xs text-slate-500">
                  Your cart is synced with Genie AI and protected by backend safety checks.
                </p>
                <Link href="/login" className="btn-primary mt-4 w-full">
                  Log in
                </Link>
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
