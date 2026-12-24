"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Clock,
  CloudRain,
  CloudSnow,
  Loader2,
  Plus,
  Sparkles,
  Star,
  Sun,
  Thermometer,
} from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import { formatDietLabel, formatINR } from "@/lib/format";
import type { RecommendationsResponse, RecommendedDish } from "@/lib/types";
import { StatusAlert } from "./StatusAlert";

function WeatherIcon({ condition }: { condition: string }) {
  switch (condition) {
    case "rainy":
      return <CloudRain className="h-4 w-4 text-sky-600" aria-hidden="true" />;
    case "hot":
      return <Sun className="h-4 w-4 text-amber-500" aria-hidden="true" />;
    case "cold":
      return <CloudSnow className="h-4 w-4 text-indigo-500" aria-hidden="true" />;
    default:
      return <Thermometer className="h-4 w-4 text-brand-600" aria-hidden="true" />;
  }
}

export function RecommendationsStrip({
  city,
  limit = 6,
  title = "Picked for Right Now",
}: {
  city?: string;
  limit?: number;
  title?: string;
}) {
  const router = useRouter();
  const { user, profile, setCartDirect, handleAuthError } = useApp();

  const [data, setData] = useState<RecommendationsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [addingId, setAddingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [replacePrompt, setReplacePrompt] = useState<RecommendedDish | null>(null);

  const effectiveCity = city || profile?.city || undefined;

  useEffect(() => {
    let active = true;
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await api.getRecommendations({ city: effectiveCity, limit });
        if (!active) return;
        setData(res);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError ? err.message : "Could not load smart recommendations."
        );
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [effectiveCity, limit, profile?.diet, profile?.default_budget, user]);

  const handleAdd = async (dish: RecommendedDish, replaceCart = false) => {
    setError(null);
    setSuccess(null);
    if (!user) {
      router.push("/login");
      return;
    }
    setAddingId(dish.dish_id);
    try {
      const updated = await api.addToCart({
        dish_id: dish.dish_id,
        quantity: 1,
        replace_cart: replaceCart,
      });
      setCartDirect(updated);
      setReplacePrompt(null);
      setSuccess(`Added "${dish.dish_name}" from ${dish.restaurant_name} to your cart.`);
    } catch (err) {
      if (err instanceof ApiError && err.code === "DIFFERENT_RESTAURANT_IN_CART") {
        setReplacePrompt(dish);
      } else if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not add dish to cart.");
      }
    } finally {
      setAddingId(null);
    }
  };

  if (loading) {
    return (
      <section aria-label="Smart food recommendations" className="space-y-4">
        <div className="h-7 w-56 animate-pulse rounded-lg bg-slate-200/80" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[...Array(3)].map((_, idx) => (
            <div key={idx} className="card h-40 animate-pulse bg-slate-100" />
          ))}
        </div>
      </section>
    );
  }

  if (!data || data.items.length === 0) {
    return null;
  }

  return (
    <section aria-label="Smart food recommendations">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-2xl font-bold tracking-tight text-navy-900">{title}</h2>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-brand-100 bg-brand-50 px-3 py-1 text-xs font-semibold text-brand-700">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              {data.time_context.label}
            </span>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-semibold text-slate-700">
              <WeatherIcon condition={data.weather.condition} />
              {data.weather.available && data.weather.temp_c !== null
                ? `${data.city} · ${data.weather.temp_c}°C`
                : `${data.city} · Time-based`}
            </span>
          </div>
          <p className="mt-1 text-sm text-slate-500">
            {data.weather.label}
            {data.diet_applied ? ` · Filtered for ${formatDietLabel(data.diet_applied)}` : ""}
            {data.budget_applied ? ` · Within ${formatINR(data.budget_applied)} total` : ""}
          </p>
        </div>
        <Link href="/genie" className="text-sm font-semibold text-brand-600 hover:underline">
          Ask Genie for more →
        </Link>
      </div>

      {error && (
        <StatusAlert
          variant="error"
          message={error}
          onDismiss={() => setError(null)}
          className="mt-4"
        />
      )}
      {success && (
        <StatusAlert
          variant="success"
          message={success}
          onDismiss={() => setSuccess(null)}
          className="mt-4"
        />
      )}

      {replacePrompt && (
        <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
          <p className="font-semibold">Switch restaurant in cart?</p>
          <p className="mt-1 text-xs">
            Your cart holds items from another restaurant. Adding{" "}
            <strong>{replacePrompt.dish_name}</strong> ({replacePrompt.restaurant_name}) will
            replace your current cart.
          </p>
          <div className="mt-3 flex gap-2">
            <button
              type="button"
              onClick={() => void handleAdd(replacePrompt, true)}
              className="btn-primary py-1.5 text-xs"
            >
              Replace Cart &amp; Add
            </button>
            <button
              type="button"
              onClick={() => setReplacePrompt(null)}
              className="btn-secondary py-1.5 text-xs"
            >
              Keep Current Cart
            </button>
          </div>
        </div>
      )}

      <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {data.items.map((dish) => {
          const isAdding = addingId === dish.dish_id;
          return (
            <article
              key={dish.dish_id}
              className="card flex flex-col justify-between p-4 transition hover:border-brand-100 hover:shadow-elevated"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <span className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2.5 py-0.5 text-[11px] font-semibold text-brand-700">
                    {dish.tag_label}
                  </span>
                  <span className="inline-flex items-center gap-0.5 text-xs font-semibold text-slate-600">
                    <Star className="h-3 w-3 fill-amber-400 text-amber-400" aria-hidden="true" />
                    {dish.dish_rating.toFixed(1)}
                  </span>
                </div>

                <Link
                  href={`/restaurants/${dish.restaurant_id}`}
                  className="mt-2.5 block text-base font-bold text-navy-900 hover:text-brand-600"
                >
                  {dish.dish_name}
                </Link>
                <p className="mt-0.5 text-xs text-slate-500">
                  {dish.restaurant_name} · {dish.cuisine}
                </p>
                <p className="mt-2 text-xs leading-relaxed text-slate-600">{dish.reason}</p>

                <div className="mt-2.5 flex flex-wrap items-center gap-2 text-[11px] font-medium text-slate-600">
                  <span
                    className={`rounded-md px-2 py-0.5 ${
                      dish.veg_type === "veg"
                        ? "bg-emerald-50 text-emerald-700"
                        : dish.veg_type === "egg"
                        ? "bg-amber-50 text-amber-700"
                        : "bg-rose-50 text-rose-700"
                    }`}
                  >
                    {dish.veg_type === "veg" && dish.jain_friendly
                      ? "Jain Veg"
                      : formatDietLabel(dish.veg_type)}
                  </span>
                  <span className="inline-flex items-center gap-0.5 rounded-md bg-slate-100 px-2 py-0.5">
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    {dish.eta_minutes}m
                  </span>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3">
                <div>
                  <p className="text-sm font-bold text-navy-900">{formatINR(dish.price)}</p>
                  <p className="text-[10px] text-slate-400">
                    Est. {formatINR(dish.estimated_total)} total
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isAdding}
                  onClick={() => void handleAdd(dish)}
                  className="btn-primary px-3 py-1.5 text-xs"
                >
                  {isAdding ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  ) : (
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  Add
                </button>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
