"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Clock, Package } from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import {
  formatDateTime,
  formatINR,
  formatStatusLabel,
  getStatusBadgeClasses,
} from "@/lib/format";
import type { Order } from "@/lib/types";
import { StatusAlert } from "@/components/StatusAlert";

export default function OrdersPage() {
  const { user, loadingAuth, handleAuthError } = useApp();
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) {
      setLoading(false);
      return;
    }
    let active = true;
    const load = async () => {
      setLoading(true);
      try {
        const list = await api.listOrders();
        if (active) setOrders(list);
      } catch (err) {
        if (!active) return;
        if (!handleAuthError(err)) {
          setError(err instanceof ApiError ? err.message : "Could not load orders.");
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [user, handleAuthError]);

  if (loadingAuth) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-10">
        <div className="card h-48 animate-pulse bg-slate-100" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-lg px-4 py-16 text-center">
        <div className="card p-8">
          <Package className="mx-auto h-10 w-10 text-slate-400" aria-hidden="true" />
          <h1 className="mt-4 text-xl font-bold text-navy-900">Sign in to view your orders</h1>
          <p className="mt-2 text-sm text-slate-600">
            Track live order status from placement to delivery.
          </p>
          <Link href="/login" className="btn-primary mt-6">
            Log in
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-4xl px-4 py-8 sm:px-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-navy-900">Your Orders</h1>
          <p className="mt-1 text-sm text-slate-500">Live status synced from the backend.</p>
        </div>
        <Link href="/genie" className="btn-primary py-2 text-xs">
          Order with Genie
        </Link>
      </div>

      {error && <StatusAlert variant="error" message={error} className="mt-5" />}

      {loading ? (
        <div className="mt-6 space-y-3">
          {[...Array(3)].map((_, i) => (
            <div key={i} className="card h-28 animate-pulse bg-slate-100" />
          ))}
        </div>
      ) : orders.length === 0 ? (
        <div className="card mt-6 p-12 text-center">
          <Package className="mx-auto h-10 w-10 text-slate-400" aria-hidden="true" />
          <p className="mt-3 text-base font-bold text-navy-900">No orders yet</p>
          <p className="mt-1 text-sm text-slate-500">
            Start a conversation with Genie or pick a restaurant to place your first order.
          </p>
          <Link href="/restaurants" className="btn-secondary mt-5">
            Browse Restaurants
          </Link>
        </div>
      ) : (
        <div className="mt-6 space-y-4">
          {orders.map((order) => (
            <Link
              key={order.id}
              href={`/orders/${order.id}`}
              className="card block p-5 transition hover:border-brand-100 hover:shadow-elevated"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-base font-bold text-navy-900">{order.restaurant_name}</h2>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${getStatusBadgeClasses(
                        order.status
                      )}`}
                    >
                      {formatStatusLabel(order.status)}
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-xs text-slate-500">ID: {order.id}</p>
                  <p className="mt-1 text-xs text-slate-600">
                    {order.items.map((i) => `${i.quantity}× ${i.dish_name}`).join(", ")}
                  </p>
                </div>

                <div className="text-right">
                  <p className="text-base font-bold text-navy-900">{formatINR(order.total)}</p>
                  <p className="mt-0.5 flex items-center justify-end gap-1 text-xs text-slate-500">
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    ETA ~{order.eta_minutes} mins
                  </p>
                  <p className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-brand-600">
                    Track order <ArrowRight className="h-3 w-3" aria-hidden="true" />
                  </p>
                </div>
              </div>
              <p className="mt-3 border-t border-slate-100 pt-2 text-[11px] text-slate-400">
                Placed {formatDateTime(order.created_at)}
              </p>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
