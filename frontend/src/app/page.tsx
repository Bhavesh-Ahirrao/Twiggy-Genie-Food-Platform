"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  MessageSquareText,
  ShieldCheck,
  Sparkles,
  Star,
  Store,
  Truck,
} from "lucide-react";
import { useApp } from "@/context/AppContext";
import { api } from "@/lib/api";
import { formatINR } from "@/lib/format";
import type { MenuDish, RestaurantItem } from "@/lib/types";
import { RecommendationsStrip } from "@/components/RecommendationsStrip";
import { RestaurantCard } from "@/components/RestaurantCard";
import { StatusAlert } from "@/components/StatusAlert";

export default function LandingPage() {
  const { user } = useApp();
  const [featured, setFeatured] = useState<RestaurantItem[]>([]);
  const [popularDishes, setPopularDishes] = useState<MenuDish[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const loadShowcase = async () => {
      try {
        const res = await api.searchRestaurants({
          is_open: true,
          sort_by: "rating",
          sort_order: "desc",
          page: 1,
          page_size: 6,
        });
        if (!active) return;
        setFeatured(res.items);

        if (res.items.length > 0) {
          const menu = await api.getMenu(res.items[0].id, { only_available: true });
          if (!active) return;
          const top = [...menu.dishes].sort((a, b) => b.rating - a.rating).slice(0, 6);
          setPopularDishes(top);
        }
      } catch (err) {
        if (!active) return;
        setLoadError(
          err instanceof Error
            ? err.message
            : "Could not load featured restaurants from backend."
        );
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadShowcase();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div>
      {/* Hero */}
      <section className="border-b border-slate-200/80 bg-white">
        <div className="mx-auto grid max-w-7xl gap-10 px-4 py-16 sm:px-6 lg:grid-cols-12 lg:items-center lg:px-8 lg:py-20">
          <div className="lg:col-span-7">
            <div className="inline-flex items-center gap-2 rounded-full border border-brand-100 bg-brand-50 px-3.5 py-1.5 text-xs font-semibold text-brand-600">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              Powered by Model Context Protocol (MCP)
            </div>
            <h1 className="mt-5 text-4xl font-extrabold tracking-tight text-navy-900 sm:text-5xl">
              Order food smarter with{" "}
              <span className="text-brand-600">Twiggy Genie</span>
            </h1>
            <p className="mt-4 max-w-2xl text-base leading-relaxed text-slate-600 sm:text-lg">
              Browse restaurants across 6 Indian cities or simply tell Genie what you crave in
              English or Hinglish. Every order passes real dietary, allergen, budget, and explicit
              confirmation checks enforced in the backend.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="/genie" className="btn-brand px-6 py-3 text-sm">
                <MessageSquareText className="h-4 w-4" aria-hidden="true" />
                Chat with Genie
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
              <Link href="/restaurants" className="btn-secondary px-6 py-3 text-sm">
                <Store className="h-4 w-4" aria-hidden="true" />
                Explore Restaurants
              </Link>
              {!user && (
                <Link href="/signup" className="btn-primary px-6 py-3 text-sm">
                  Create Free Account
                </Link>
              )}
            </div>

            <div className="mt-8 grid grid-cols-3 gap-4 border-t border-slate-100 pt-6 sm:max-w-lg">
              <div>
                <p className="text-2xl font-bold text-navy-900">120</p>
                <p className="text-xs text-slate-500">Restaurants</p>
              </div>
              <div>
                <p className="text-2xl font-bold text-navy-900">3,000</p>
                <p className="text-xs text-slate-500">Menu Dishes</p>
              </div>
              <div>
                <p className="text-2xl font-bold text-navy-900">8</p>
                <p className="text-xs text-slate-500">Live MCP Tools</p>
              </div>
            </div>
          </div>

          <div className="lg:col-span-5">
            <div className="card overflow-hidden border-navy-900/10 bg-navy-900 p-6 text-white shadow-elevated">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-blue-200">
                <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                Safety-First Ordering
              </div>
              <div className="mt-4 space-y-3 text-sm">
                {[
                  "Strict diet enforcement: veg, Jain, eggetarian & non-veg",
                  "Blocks dishes containing any of your profile allergens",
                  "Deterministic ETA from prep time + real Haversine distance",
                  "Mandatory order preview & explicit approval before placing",
                  "Extra approval required for orders exceeding ₹2,000",
                ].map((item) => (
                  <div key={item} className="flex items-start gap-2.5">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-blue-300" aria-hidden="true" />
                    <span className="text-slate-100">{item}</span>
                  </div>
                ))}
              </div>
              {!user && (
                <div className="mt-6 flex gap-2 border-t border-white/10 pt-5">
                  <Link
                    href="/login"
                    className="inline-flex flex-1 items-center justify-center rounded-xl bg-white/10 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-white/20"
                  >
                    Log in
                  </Link>
                  <Link
                    href="/signup"
                    className="inline-flex flex-1 items-center justify-center rounded-xl bg-brand-500 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-brand-400"
                  >
                    Sign up
                  </Link>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* How it works */}
      <section className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8">
        <h2 className="text-2xl font-bold tracking-tight text-navy-900">How Twiggy Genie Works</h2>
        <div className="mt-6 grid gap-5 md:grid-cols-3">
          {[
            {
              icon: MessageSquareText,
              title: "1. Ask or Browse",
              desc: "Describe what you want to Genie in natural language (or Hinglish), or filter restaurants directly.",
            },
            {
              icon: ShieldCheck,
              title: "2. Verify & Preview",
              desc: "Real MCP tools check diet, allergens, budget, and open status, then build a locked order preview.",
            },
            {
              icon: Truck,
              title: "3. Confirm & Track",
              desc: "Approve explicitly to place your order and track every lifecycle step from PLACED to DELIVERED.",
            },
          ].map(({ icon: Icon, title, desc }) => (
            <div key={title} className="card p-6">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-600">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </div>
              <h3 className="mt-4 text-base font-bold text-navy-900">{title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Smart Time & Weather Recommendations */}
      <section className="mx-auto max-w-7xl px-4 pb-12 sm:px-6 lg:px-8">
        <RecommendationsStrip limit={6} title="Recommended for Right Now" />
      </section>

      {/* Featured Restaurants (Real backend data) */}
      <section className="mx-auto max-w-7xl px-4 pb-12 sm:px-6 lg:px-8">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-2xl font-bold tracking-tight text-navy-900">
              Top Rated Open Restaurants
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Live data loaded directly from the Twiggy Genie catalog API.
            </p>
          </div>
          <Link href="/restaurants" className="text-sm font-semibold text-brand-600 hover:underline">
            View all →
          </Link>
        </div>

        {loadError && <StatusAlert variant="error" message={loadError} className="mt-5" />}

        {loading ? (
          <div className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {[...Array(6)].map((_, i) => (
              <div key={i} className="card h-44 animate-pulse bg-slate-100" />
            ))}
          </div>
        ) : (
          <div className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {featured.map((rest) => (
              <RestaurantCard key={rest.id} restaurant={rest} />
            ))}
          </div>
        )}
      </section>

      {/* Popular Dishes (Real backend data) */}
      {popularDishes.length > 0 && (
        <section className="mx-auto max-w-7xl px-4 pb-16 sm:px-6 lg:px-8">
          <h2 className="text-2xl font-bold tracking-tight text-navy-900">
            Popular Dishes from {featured[0]?.name}
          </h2>
          <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {popularDishes.map((dish) => (
              <Link
                key={dish.id}
                href={`/restaurants/${dish.restaurant_id}`}
                className="card flex items-center justify-between gap-3 p-4 transition hover:border-brand-100 hover:shadow-elevated"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-bold text-navy-900">{dish.name}</p>
                  <p className="mt-0.5 text-xs text-slate-500">
                    {dish.dietary_classification} · Prep {dish.prep_minutes}m
                  </p>
                </div>
                <div className="text-right">
                  <p className="text-sm font-bold text-navy-900">{formatINR(dish.price)}</p>
                  <p className="flex items-center justify-end gap-0.5 text-xs text-slate-500">
                    <Star className="h-3 w-3 fill-amber-400 text-amber-400" aria-hidden="true" />
                    {dish.rating.toFixed(1)}
                  </p>
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
