"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Trash2,
} from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import { formatINR } from "@/lib/format";
import type { OrderPreview } from "@/lib/types";
import { StatusAlert } from "./StatusAlert";

export function CartPanel({
  onOrderPlaced,
  compact = false,
}: {
  onOrderPlaced?: (orderId: string) => void;
  compact?: boolean;
}) {
  const router = useRouter();
  const { cart, profile, setCartDirect, refreshCart, handleAuthError } = useApp();
  const [busyItemId, setBusyItemId] = useState<string | null>(null);
  const [clearing, setClearing] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [highValueApproved, setHighValueApproved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const items = cart?.items ?? [];

  const handleQty = async (itemId: string, nextQty: number) => {
    setError(null);
    setSuccessMsg(null);
    setPreview(null);
    setHighValueApproved(false);
    setBusyItemId(itemId);
    try {
      const updated = await api.updateCartItem(itemId, { quantity: nextQty });
      setCartDirect(updated);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not update cart item.");
      }
    } finally {
      setBusyItemId(null);
    }
  };

  const handleRemove = async (itemId: string) => {
    setError(null);
    setPreview(null);
    setHighValueApproved(false);
    setBusyItemId(itemId);
    try {
      const updated = await api.removeCartItem(itemId);
      setCartDirect(updated);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not remove item.");
      }
    } finally {
      setBusyItemId(null);
    }
  };

  const handleClear = async () => {
    setError(null);
    setPreview(null);
    setHighValueApproved(false);
    setClearing(true);
    try {
      const updated = await api.clearCart();
      setCartDirect(updated);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not clear cart.");
      }
    } finally {
      setClearing(false);
    }
  };

  const handlePreview = async () => {
    setError(null);
    setSuccessMsg(null);
    setHighValueApproved(false);
    setPreviewLoading(true);
    try {
      const p = await api.previewOrder(profile?.delivery_address || undefined);
      setPreview(p);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Unable to preview order.");
      }
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleConfirmOrder = async () => {
    if (!preview) return;
    setError(null);
    setPlacing(true);
    try {
      const idempotencyKey = `web-${preview.confirmation_id}`;
      const order = await api.placeOrder({
        confirmation_token: preview.confirmation_token,
        user_confirmed: true,
        high_value_confirmed: preview.requires_high_value_confirm ? highValueApproved : false,
        delivery_address: preview.delivery_address,
        idempotency_key: idempotencyKey,
      });
      setPreview(null);
      setHighValueApproved(false);
      await refreshCart();
      setSuccessMsg(`Order placed! ID: ${order.id.slice(0, 8)}...`);
      if (onOrderPlaced) {
        onOrderPlaced(order.id);
      } else {
        router.push(`/orders/${order.id}`);
      }
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Order placement failed.");
        if (err instanceof ApiError && err.code === "CART_CHANGED_AFTER_PREVIEW") {
          setPreview(null);
        }
      }
    } finally {
      setPlacing(false);
    }
  };

  return (
    <div className={`flex h-full flex-col ${compact ? "" : "card"}`}>
      <div className="flex items-center justify-between border-b border-slate-200/80 px-4 py-3.5">
        <div className="flex items-center gap-2">
          <ShoppingBag className="h-4 w-4 text-navy-900" aria-hidden="true" />
          <h2 className="text-sm font-bold text-navy-900">Your Cart</h2>
          {items.length > 0 && (
            <span className="rounded-full bg-brand-50 px-2 py-0.5 text-xs font-semibold text-brand-600">
              {items.reduce((sum, i) => sum + i.quantity, 0)}
            </span>
          )}
        </div>
        {items.length > 0 && (
          <button
            type="button"
            onClick={handleClear}
            disabled={clearing}
            className="text-xs font-medium text-slate-500 transition hover:text-rose-600 disabled:opacity-50"
          >
            {clearing ? "Clearing..." : "Clear"}
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-3.5">
        {error && (
          <StatusAlert
            variant="error"
            message={error}
            onDismiss={() => setError(null)}
            className="mb-3"
          />
        )}
        {successMsg && (
          <StatusAlert
            variant="success"
            message={successMsg}
            onDismiss={() => setSuccessMsg(null)}
            className="mb-3"
          />
        )}

        {items.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-10 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-400">
              <ShoppingBag className="h-6 w-6" aria-hidden="true" />
            </div>
            <p className="text-sm font-semibold text-slate-700">Your cart is empty</p>
            <p className="mt-1 max-w-[220px] text-xs text-slate-500">
              Ask Genie to pick dishes for you or browse restaurants to add items.
            </p>
            <Link href="/restaurants" className="btn-secondary mt-4 py-2 text-xs">
              Browse Restaurants
            </Link>
          </div>
        ) : (
          <div className="space-y-3">
            {cart?.restaurant_name && (
              <div className="rounded-xl bg-slate-50 px-3 py-2">
                <p className="text-xs font-semibold text-navy-900">{cart.restaurant_name}</p>
                {cart.eta_minutes > 0 && (
                  <p className="mt-0.5 flex items-center gap-1 text-[11px] text-slate-500">
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    Est. delivery: {cart.eta_minutes} mins ({cart.distance_km} km)
                  </p>
                )}
              </div>
            )}

            <ul className="divide-y divide-slate-100" aria-label="Cart items">
              {items.map((item) => {
                const isBusy = busyItemId === item.id;
                return (
                  <li key={item.id} className="flex items-start justify-between gap-2 py-2.5">
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-900">
                        {item.dish_name}
                      </p>
                      <p className="text-xs text-slate-500">
                        {formatINR(item.unit_price)} × {item.quantity} ={" "}
                        <span className="font-semibold text-slate-700">
                          {formatINR(item.line_total)}
                        </span>
                      </p>
                    </div>
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleQty(item.id, item.quantity - 1)}
                        aria-label={`Decrease quantity of ${item.dish_name}`}
                        className="flex h-7 w-7 items-center justify-center rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                      >
                        <Minus className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                      <span className="w-6 text-center text-xs font-semibold text-slate-900">
                        {isBusy ? <Loader2 className="mx-auto h-3 w-3 animate-spin" /> : item.quantity}
                      </span>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleQty(item.id, item.quantity + 1)}
                        aria-label={`Increase quantity of ${item.dish_name}`}
                        className="flex h-7 w-7 items-center justify-center rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                      >
                        <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleRemove(item.id)}
                        aria-label={`Remove ${item.dish_name}`}
                        className="ml-1 flex h-7 w-7 items-center justify-center rounded-lg text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-40"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>

            {cart?.safety_warnings && cart.safety_warnings.length > 0 && (
              <div className="space-y-1.5">
                {cart.safety_warnings.map((w, idx) => (
                  <div
                    key={idx}
                    className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
                  >
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" aria-hidden="true" />
                    <span>{w}</span>
                  </div>
                ))}
              </div>
            )}

            {preview && (
              <div className="rounded-xl border border-brand-100 bg-brand-50/70 p-3 text-xs">
                <div className="flex items-center gap-1.5 font-semibold text-navy-900">
                  <ShieldCheck className="h-4 w-4 text-brand-600" aria-hidden="true" />
                  Order Preview Ready
                </div>
                <p className="mt-1 text-slate-600">
                  Delivering to <span className="font-medium text-slate-900">{preview.delivery_address}</span> ({preview.city})
                </p>
                <p className="mt-0.5 text-slate-500">
                  ETA: ~{preview.eta_minutes} mins · Total: <strong className="text-navy-900">{formatINR(preview.total)}</strong>
                </p>

                {preview.requires_high_value_confirm && (
                  <label className="mt-2.5 flex cursor-pointer items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2 text-amber-950">
                    <input
                      type="checkbox"
                      checked={highValueApproved}
                      onChange={(e) => setHighValueApproved(e.target.checked)}
                      className="mt-0.5 h-4 w-4 rounded border-amber-400 text-brand-600 focus:ring-brand-500"
                    />
                    <span className="font-medium">
                      I explicitly approve placing this high-value order of{" "}
                      {formatINR(preview.total)} (exceeds ₹2,000).
                    </span>
                  </label>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {items.length > 0 && cart && (
        <div className="border-t border-slate-200/80 bg-slate-50/70 px-4 py-3.5">
          <dl className="space-y-1.5 text-xs">
            <div className="flex justify-between text-slate-600">
              <dt>Subtotal</dt>
              <dd className="font-medium text-slate-900">{formatINR(cart.subtotal)}</dd>
            </div>
            <div className="flex justify-between text-slate-600">
              <dt>Delivery fee</dt>
              <dd className="font-medium text-slate-900">
                {cart.delivery_fee === 0 ? "FREE" : formatINR(cart.delivery_fee)}
              </dd>
            </div>
            <div className="flex justify-between text-slate-600">
              <dt>Taxes (5% GST)</dt>
              <dd className="font-medium text-slate-900">{formatINR(cart.tax)}</dd>
            </div>
            <div className="flex justify-between border-t border-slate-200 pt-2 text-sm font-bold text-navy-900">
              <dt>Total</dt>
              <dd>{formatINR(cart.total)}</dd>
            </div>
          </dl>

          <div className="mt-3 space-y-2">
            {!preview ? (
              <button
                type="button"
                onClick={handlePreview}
                disabled={previewLoading}
                className="btn-primary w-full"
              >
                {previewLoading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                    Preparing preview...
                  </>
                ) : (
                  "Preview Order"
                )}
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={handleConfirmOrder}
                  disabled={
                    placing ||
                    (preview.requires_high_value_confirm && !highValueApproved)
                  }
                  className="btn-brand w-full"
                >
                  {placing ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                      Placing order...
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                      Confirm &amp; Place Order ({formatINR(preview.total)})
                    </>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setPreview(null);
                    setHighValueApproved(false);
                  }}
                  disabled={placing}
                  className="btn-secondary w-full py-2 text-xs"
                >
                  Cancel Preview
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
