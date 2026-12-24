"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Search, SlidersHorizontal } from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import { SUPPORTED_CITIES, SUPPORTED_CUISINES } from "@/lib/format";
import type { RestaurantItem } from "@/lib/types";
import { RecommendationsStrip } from "@/components/RecommendationsStrip";
import { RestaurantCard } from "@/components/RestaurantCard";
import { StatusAlert } from "@/components/StatusAlert";

export default function RestaurantsPage() {
  const { profile, handleAuthError } = useApp();
  const [city, setCity] = useState<string>("");
  const [cuisine, setCuisine] = useState<string>("");
  const [query, setQuery] = useState<string>("");
  const [minRating, setMinRating] = useState<string>("");
  const [maxPrice, setMaxPrice] = useState<string>("");
  const [maxEta, setMaxEta] = useState<string>("");
  const [openOnly, setOpenOnly] = useState<boolean>(true);
  const [vegOnly, setVegOnly] = useState<boolean>(false);
  const [jainOnly, setJainOnly] = useState<boolean>(false);
  const [sortBy, setSortBy] = useState<string>("rating");
  const [page, setPage] = useState<number>(1);

  const [items, setItems] = useState<RestaurantItem[]>([]);
  const [total, setTotal] = useState<number>(0);
  const [totalPages, setTotalPages] = useState<number>(1);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (profile?.city && city === "") {
      setCity(profile.city);
    }
  }, [profile?.city, city]);

  const fetchList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.searchRestaurants({
        city: city || undefined,
        cuisine: cuisine || undefined,
        q: query.trim() || undefined,
        min_rating: minRating || undefined,
        max_price: maxPrice || undefined,
        max_eta: maxEta || undefined,
        is_open: openOnly ? true : undefined,
        veg: vegOnly ? true : undefined,
        jain: jainOnly ? true : undefined,
        sort_by: sortBy,
        sort_order: sortBy === "eta" || sortBy === "price" || sortBy === "name" ? "asc" : "desc",
        page,
        page_size: 12,
      });
      setItems(data.items);
      setTotal(data.total);
      setTotalPages(Math.max(1, data.total_pages));
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not load restaurants.");
      }
    } finally {
      setLoading(false);
    }
  }, [city, cuisine, query, minRating, maxPrice, maxEta, openOnly, vegOnly, jainOnly, sortBy, page, handleAuthError]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void fetchList();
    }, 150);
    return () => clearTimeout(timer);
  }, [fetchList]);

  const resetFilters = () => {
    setCuisine("");
    setQuery("");
    setMinRating("");
    setMaxPrice("");
    setMaxEta("");
    setOpenOnly(true);
    setVegOnly(false);
    setJainOnly(false);
    setSortBy("rating");
    setPage(1);
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-navy-900">Discover Restaurants</h1>
          <p className="mt-1 text-sm text-slate-600">
            Real catalog search with deterministic Haversine delivery ETAs and menu filters.
          </p>
        </div>
        <p className="text-sm font-medium text-slate-500">
          {loading ? "Searching..." : `${total} restaurant${total === 1 ? "" : "s"} found`}
        </p>
      </div>

      <div className="mt-6">
        <RecommendationsStrip city={city || undefined} limit={3} title="Smart Picks for Now" />
      </div>

      {/* Filters bar */}
      <div className="card mt-6 p-4">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className="relative lg:col-span-2">
            <label htmlFor="search-q" className="sr-only">
              Search restaurants
            </label>
            <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-400" aria-hidden="true" />
            <input
              id="search-q"
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
              placeholder="Search name, cuisine..."
              className="input-field pl-9"
            />
          </div>

          <div>
            <label htmlFor="filter-city" className="sr-only">
              City
            </label>
            <select
              id="filter-city"
              value={city}
              onChange={(e) => {
                setCity(e.target.value);
                setPage(1);
              }}
              className="input-field"
            >
              <option value="">All cities</option>
              {SUPPORTED_CITIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-cuisine" className="sr-only">
              Cuisine
            </label>
            <select
              id="filter-cuisine"
              value={cuisine}
              onChange={(e) => {
                setCuisine(e.target.value);
                setPage(1);
              }}
              className="input-field"
            >
              <option value="">All cuisines</option>
              {SUPPORTED_CUISINES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="filter-rating" className="sr-only">
              Minimum rating
            </label>
            <select
              id="filter-rating"
              value={minRating}
              onChange={(e) => {
                setMinRating(e.target.value);
                setPage(1);
              }}
              className="input-field"
            >
              <option value="">Any rating</option>
              <option value="3.5">3.5+ stars</option>
              <option value="4.0">4.0+ stars</option>
              <option value="4.5">4.5+ stars</option>
            </select>
          </div>

          <div>
            <label htmlFor="filter-sort" className="sr-only">
              Sort by
            </label>
            <select
              id="filter-sort"
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(1);
              }}
              className="input-field"
            >
              <option value="rating">Sort: Highest Rating</option>
              <option value="eta">Sort: Fastest ETA</option>
              <option value="price">Sort: Lowest Price</option>
              <option value="name">Sort: Name (A–Z)</option>
            </select>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 text-xs font-semibold text-slate-500">
              <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
              Filters:
            </span>
            <button
              type="button"
              aria-pressed={openOnly}
              onClick={() => {
                setOpenOnly((v) => !v);
                setPage(1);
              }}
              className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                openOnly ? "border-emerald-300 bg-emerald-50 text-emerald-700" : "border-slate-200 text-slate-600"
              }`}
            >
              Open only
            </button>
            <button
              type="button"
              aria-pressed={vegOnly}
              onClick={() => {
                setVegOnly((v) => !v);
                setPage(1);
              }}
              className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                vegOnly ? "border-emerald-300 bg-emerald-50 text-emerald-700" : "border-slate-200 text-slate-600"
              }`}
            >
              Veg options
            </button>
            <button
              type="button"
              aria-pressed={jainOnly}
              onClick={() => {
                setJainOnly((v) => !v);
                setPage(1);
              }}
              className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                jainOnly ? "border-blue-300 bg-blue-50 text-blue-700" : "border-slate-200 text-slate-600"
              }`}
            >
              Jain friendly
            </button>

            <input
              type="number"
              min={50}
              aria-label="Maximum dish price in INR"
              value={maxPrice}
              onChange={(e) => {
                setMaxPrice(e.target.value);
                setPage(1);
              }}
              placeholder="Max ₹"
              className="w-24 rounded-full border border-slate-200 px-3 py-1 text-xs text-slate-800 focus:border-brand-500 focus:outline-none"
            />
            <input
              type="number"
              min={10}
              aria-label="Maximum ETA in minutes"
              value={maxEta}
              onChange={(e) => {
                setMaxEta(e.target.value);
                setPage(1);
              }}
              placeholder="Max mins"
              className="w-24 rounded-full border border-slate-200 px-3 py-1 text-xs text-slate-800 focus:border-brand-500 focus:outline-none"
            />
          </div>

          <button
            type="button"
            onClick={resetFilters}
            className="text-xs font-semibold text-brand-600 hover:underline"
          >
            Reset filters
          </button>
        </div>
      </div>

      {error && <StatusAlert variant="error" message={error} className="mt-5" />}

      {loading ? (
        <div className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {[...Array(6)].map((_, idx) => (
            <div key={idx} className="card h-44 animate-pulse bg-slate-100" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <div className="card mt-6 p-12 text-center">
          <p className="text-base font-bold text-navy-900">No matching restaurants found</p>
          <p className="mt-1 text-sm text-slate-500">
            Try relaxing your rating, price, ETA, or open-only filters.
          </p>
          <button type="button" onClick={resetFilters} className="btn-secondary mt-4">
            Clear Filters
          </button>
        </div>
      ) : (
        <>
          <div className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {items.map((rest) => (
              <RestaurantCard key={rest.id} restaurant={rest} />
            ))}
          </div>

          {totalPages > 1 && (
            <div className="mt-8 flex items-center justify-center gap-3">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="btn-secondary py-2"
              >
                <ChevronLeft className="h-4 w-4" aria-hidden="true" />
                Previous
              </button>
              <span className="text-sm font-medium text-slate-600">
                Page {page} of {totalPages}
              </span>
              <button
                type="button"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="btn-secondary py-2"
              >
                Next
                <ChevronRight className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
