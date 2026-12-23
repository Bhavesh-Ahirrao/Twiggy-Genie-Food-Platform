import React from "react";
import Link from "next/link";
import { Clock, MapPin, Star } from "lucide-react";
import type { RestaurantItem } from "@/lib/types";
import { formatINR } from "@/lib/format";

export function RestaurantCard({ restaurant }: { restaurant: RestaurantItem }) {
  return (
    <Link
      href={`/restaurants/${restaurant.id}`}
      className="card group flex flex-col justify-between p-5 transition hover:-translate-y-0.5 hover:border-brand-100 hover:shadow-elevated"
    >
      <div>
        <div className="flex items-start justify-between gap-2">
          <span className="rounded-lg bg-slate-100 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide text-slate-600">
            {restaurant.cuisine}
          </span>
          <span
            className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
              restaurant.is_open
                ? "bg-emerald-50 text-emerald-700"
                : "bg-rose-50 text-rose-700"
            }`}
          >
            {restaurant.is_open ? "Open" : "Closed"}
          </span>
        </div>

        <h3 className="mt-3 text-lg font-bold tracking-tight text-navy-900 group-hover:text-brand-600">
          {restaurant.name}
        </h3>
        <p className="mt-1 flex items-center gap-1 text-xs text-slate-500">
          <MapPin className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {restaurant.city} · {restaurant.open_hours}
        </p>

        <div className="mt-3 flex flex-wrap gap-1.5">
          {restaurant.has_veg && (
            <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
              Veg
            </span>
          )}
          {restaurant.has_jain && (
            <span className="rounded-md bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700">
              Jain
            </span>
          )}
          {restaurant.has_nonveg && (
            <span className="rounded-md bg-rose-50 px-2 py-0.5 text-[11px] font-medium text-rose-700">
              Non-Veg
            </span>
          )}
        </div>
      </div>

      <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-xs font-medium text-slate-600">
        <span className="inline-flex items-center gap-1 rounded-lg bg-navy-900 px-2 py-1 text-white">
          <Star className="h-3 w-3 fill-amber-400 text-amber-400" aria-hidden="true" />
          {restaurant.rating.toFixed(1)}
        </span>
        <span className="inline-flex items-center gap-1">
          <Clock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
          {restaurant.eta_minutes} mins
        </span>
        <span>From {formatINR(restaurant.min_dish_price)}</span>
      </div>
    </Link>
  );
}
