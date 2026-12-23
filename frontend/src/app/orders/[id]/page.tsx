"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  FastForward,
  Loader2,
  MapPin,
  RefreshCw,
  XCircle,
} from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import {
  ORDER_LIFECYCLE,
  formatDateTime,
  formatINR,
  formatStatusLabel,
  getStatusBadgeClasses,
} from "@/lib/format";
import type { Order } from "@/lib/types";
import { StatusAlert } from "@/components/StatusAlert";

export default function OrderTrackingPage() {
  const params = useParams<{ id: string }>();
  const orderId = params.id;
  const { user, loadingAuth, handleAuthError } = useApp();

  const [order, setOrder] = useState<Order | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const loadOrder = useCallback(async () => {
    try {
      const data = await api.getOrder(orderId);
      setOrder(data);
      setError(null);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not load order details.");
      }
    } finally {
      setLoading(false);
    }
  }, [orderId, handleAuthError]);

  useEffect(() => {
    if (!user) {
      if (!loadingAuth) setLoading(false);
      return;
    }
    void loadOrder();
    const interval = setInterval(() => {
      void loadOrder();
    }, 10000);
    return () => clearInterval(interval);
  }, [user, loadingAuth, loadOrder]);

  const handleCancel = async () => {
    if (!order) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const updated = await api.cancelOrder(order.id, "Cancelled from order tracking page");
      setOrder(updated);
      setInfo("Your order has been cancelled.");
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not cancel order.");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleAdvance = async () => {
    if (!order) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const updated = await api.simulateNextOrderStatus(order.id);
      setOrder(updated);
      setInfo(`Order status advanced to ${formatStatusLabel(updated.status)}.`);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not advance order status.");
      }
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-10">
        <div className="card h-80 animate-pulse bg-slate-100" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-lg px-4 py-16 text-center">
        <div className="card p-8">
          <h1 className="text-xl font-bold text-navy-900">Sign in to track your order</h1>
          <Link href="/login" className="btn-primary mt-5">
            Log in
          </Link>
        </div>
      </div>
    );
  }

  if (!order) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12">
        <StatusAlert variant="error" message={error || "Order not found."} />
        <Link href="/orders" className="btn-secondary mt-4">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Orders
        </Link>
      </div>
    );
  }

  const currentIdx = ORDER_LIFECYCLE.findIndex((s) => s.status === order.status);
  const canCancel = order.status === "PLACED" || order.status === "ACCEPTED";
  const canAdvance = order.status !== "DELIVERED" && order.status !== "CANCELLED";

  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
      <Link
        href="/orders"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-navy-900"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        All orders
      </Link>

      <div className="card mt-4 p-6">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-5">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-bold text-navy-900">{order.restaurant_name}</h1>
              <span
                className={`rounded-full border px-3 py-0.5 text-xs font-semibold ${getStatusBadgeClasses(
                  order.status
                )}`}
              >
                {formatStatusLabel(order.status)}
              </span>
            </div>
            <p className="mt-1 font-mono text-xs text-slate-500">Order ID: {order.id}</p>
            <p className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-600">
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                {order.delivery_address} ({order.city})
              </span>
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                Est. delivery: ~{order.eta_minutes} mins
              </span>
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadOrder()}
            className="btn-secondary py-2 text-xs"
            aria-label="Refresh order status"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </button>
        </div>

        {error && <StatusAlert variant="error" message={error} onDismiss={() => setError(null)} className="mt-4" />}
        {info && <StatusAlert variant="success" message={info} onDismiss={() => setInfo(null)} className="mt-4" />}

        {/* Order Lifecycle Timeline */}
        <div className="mt-6">
          <h2 className="text-sm font-bold uppercase tracking-wider text-slate-500">
            Order Lifecycle
          </h2>

          {order.status === "CANCELLED" ? (
            <div className="mt-4 flex items-center gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-rose-800">
              <XCircle className="h-6 w-6 shrink-0" aria-hidden="true" />
              <div>
                <p className="text-sm font-bold">Order Cancelled</p>
                <p className="text-xs">
                  {order.cancellation_reason || "Cancelled by user."} · Updated {formatDateTime(order.updated_at)}
                </p>
              </div>
            </div>
          ) : (
            <ol className="mt-4 space-y-4">
              {ORDER_LIFECYCLE.map((step, idx) => {
                const reached = idx <= currentIdx;
                const isCurrent = idx === currentIdx;
                return (
                  <li key={step.status} className="flex items-start gap-3">
                    <div
                      className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 ${
                        reached
                          ? "border-brand-600 bg-brand-600 text-white"
                          : "border-slate-200 bg-white text-slate-300"
                      }`}
                    >
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                    </div>
                    <div className="flex-1">
                      <p
                        className={`text-sm font-semibold ${
                          isCurrent
                            ? "text-brand-600"
                            : reached
                            ? "text-navy-900"
                            : "text-slate-400"
                        }`}
                      >
                        {step.label}
                        {isCurrent && (
                          <span className="ml-2 rounded-full bg-brand-50 px-2 py-0.5 text-[10px] font-bold uppercase text-brand-600">
                            Current
                          </span>
                        )}
                      </p>
                      <p className={`text-xs ${reached ? "text-slate-600" : "text-slate-400"}`}>
                        {step.desc}
                      </p>
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </div>

        {/* Items & Totals */}
        <div className="mt-6 border-t border-slate-100 pt-5">
          <h2 className="text-sm font-bold text-navy-900">Order Items</h2>
          <ul className="mt-3 divide-y divide-slate-100 text-sm">
            {order.items.map((item) => (
              <li key={item.id} className="flex justify-between py-2">
                <span className="text-slate-700">
                  {item.quantity}× {item.dish_name}
                </span>
                <span className="font-semibold text-navy-900">{formatINR(item.line_total)}</span>
              </li>
            ))}
          </ul>

          <dl className="mt-3 space-y-1 border-t border-slate-100 pt-3 text-xs">
            <div className="flex justify-between text-slate-600">
              <dt>Subtotal</dt>
              <dd>{formatINR(order.subtotal)}</dd>
            </div>
            <div className="flex justify-between text-slate-600">
              <dt>Delivery fee</dt>
              <dd>{order.delivery_fee === 0 ? "FREE" : formatINR(order.delivery_fee)}</dd>
            </div>
            <div className="flex justify-between text-slate-600">
              <dt>Taxes (5% GST)</dt>
              <dd>{formatINR(order.tax)}</dd>
            </div>
            <div className="flex justify-between pt-1.5 text-sm font-bold text-navy-900">
              <dt>Total Paid</dt>
              <dd>{formatINR(order.total)}</dd>
            </div>
          </dl>
        </div>

        {/* Actions */}
        {(canCancel || canAdvance) && (
          <div className="mt-6 flex flex-wrap gap-3 border-t border-slate-100 pt-5">
            {canAdvance && (
              <button
                type="button"
                disabled={busy}
                onClick={handleAdvance}
                className="btn-secondary"
              >
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <FastForward className="h-4 w-4" aria-hidden="true" />
                )}
                Advance Status (Simulator)
              </button>
            )}
            {canCancel && (
              <button
                type="button"
                disabled={busy}
                onClick={handleCancel}
                className="btn-danger"
              >
                <XCircle className="h-4 w-4" aria-hidden="true" />
                Cancel Order
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
