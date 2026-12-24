"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Clock,
  Copy,
  ExternalLink,
  Loader2,
  Lock,
  Minus,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Unlock,
  Users,
  XCircle,
} from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import { formatDateTime, formatDietLabel, formatINR } from "@/lib/format";
import type { GroupOrder, GroupOrderPreview } from "@/lib/types";
import { StatusAlert } from "@/components/StatusAlert";

export default function GroupOrderDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const groupId = params.id;
  const { user, profile, loadingAuth, handleAuthError } = useApp();

  const [group, setGroup] = useState<GroupOrder | null>(null);
  const [inviteUrl, setInviteUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [busyItemId, setBusyItemId] = useState<string | null>(null);
  const [preview, setPreview] = useState<GroupOrderPreview | null>(null);
  const [highValueApproved, setHighValueApproved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const path = window.sessionStorage.getItem(`twiggy_group_invite_${groupId}`);
      if (path) {
        setInviteUrl(`${window.location.origin}${path}`);
      }
    } catch {
      // ignore storage errors
    }
  }, [groupId]);

  const loadGroup = useCallback(async () => {
    try {
      const data = await api.getGroupOrder(groupId);
      setGroup(data);
      setError(null);
      if (preview && preview.group_version !== data.version) {
        setPreview(null);
        setHighValueApproved(false);
      }
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not load group order.");
      }
    } finally {
      setLoading(false);
    }
  }, [groupId, handleAuthError, preview]);

  useEffect(() => {
    if (!user) {
      if (!loadingAuth) setLoading(false);
      return;
    }
    void loadGroup();
    const interval = setInterval(() => {
      if (!group || group.status === "OPEN" || group.status === "LOCKED") {
        void loadGroup();
      }
    }, 5000);
    return () => clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, loadingAuth, groupId]);

  const handleCopyInvite = async () => {
    if (!inviteUrl) return;
    try {
      await navigator.clipboard.writeText(inviteUrl);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setInfo(`Invitation link: ${inviteUrl}`);
    }
  };

  const handleItemQty = async (itemId: string, nextQty: number) => {
    if (!group) return;
    setBusyItemId(itemId);
    setError(null);
    setInfo(null);
    try {
      const updated = await api.updateGroupItem(group.id, itemId, {
        quantity: nextQty,
        expected_version: group.version,
      });
      setGroup(updated);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not update item.");
        void loadGroup();
      }
    } finally {
      setBusyItemId(null);
    }
  };

  const handleRemoveItem = async (itemId: string) => {
    if (!group) return;
    setBusyItemId(itemId);
    setError(null);
    try {
      const updated = await api.removeGroupItem(group.id, itemId);
      setGroup(updated);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not remove item.");
        void loadGroup();
      }
    } finally {
      setBusyItemId(null);
    }
  };

  const handleToggleReady = async () => {
    if (!group) return;
    const me = group.members.find((m) => m.user_id === group.my_user_id);
    if (!me) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.setGroupReady(group.id, me.status !== "READY");
      setGroup(updated);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not update ready status.");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleLock = async () => {
    if (!group) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const updated = await api.lockGroupOrder(group.id);
      setGroup(updated);
      setInfo("Group order closed for edits. Review and preview checkout below.");
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not close group order.");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleUnlock = async () => {
    if (!group) return;
    setBusy(true);
    setError(null);
    setPreview(null);
    setHighValueApproved(false);
    try {
      const updated = await api.unlockGroupOrder(group.id);
      setGroup(updated);
      setInfo("Group order re-opened. Friends can edit items again.");
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not re-open group order.");
      }
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    if (!group) return;
    setBusy(true);
    setError(null);
    setHighValueApproved(false);
    try {
      const p = await api.previewGroupOrder(
        group.id,
        profile?.delivery_address || group.delivery_address || undefined
      );
      setPreview(p);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not preview group order.");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleCheckout = async () => {
    if (!group || !preview) return;
    setBusy(true);
    setError(null);
    try {
      const order = await api.placeGroupOrder(group.id, {
        confirmation_token: preview.confirmation_token,
        user_confirmed: true,
        high_value_confirmed: preview.requires_high_value_confirm ? highValueApproved : false,
        delivery_address: preview.delivery_address,
        idempotency_key: `grp-${preview.confirmation_id}`,
      });
      setPreview(null);
      setHighValueApproved(false);
      router.push(`/orders/${order.id}`);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Group checkout failed.");
        if (err instanceof ApiError && err.code === "CART_CHANGED_AFTER_PREVIEW") {
          setPreview(null);
        }
      }
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = async () => {
    if (!group) return;
    setBusy(true);
    setError(null);
    setPreview(null);
    try {
      const updated = await api.cancelGroupOrder(group.id, "Cancelled by host");
      setGroup(updated);
      setInfo("Group order has been cancelled.");
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not cancel group order.");
      }
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-10">
        <div className="card h-96 animate-pulse bg-slate-100" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-lg px-4 py-16 text-center">
        <div className="card p-8">
          <h1 className="text-xl font-bold text-navy-900">Sign in to view this group order</h1>
          <Link href="/login" className="btn-primary mt-5">
            Log in
          </Link>
        </div>
      </div>
    );
  }

  if (!group) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-12">
        <StatusAlert variant="error" message={error || "Group order not found."} />
        <Link href="/groups" className="btn-secondary mt-4">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Group Orders
        </Link>
      </div>
    );
  }

  const isHost = group.my_role === "HOST";
  const myMember = group.members.find((m) => m.user_id === group.my_user_id);
  const canEditItems = group.status === "OPEN";
  const totalItems = group.members.reduce((sum, m) => sum + m.item_count, 0);

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6 lg:px-8">
      <Link
        href="/groups"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-navy-900"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        All group orders
      </Link>

      {/* Header */}
      <div className="card mt-4 p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-bold text-navy-900">{group.title}</h1>
              <span className="rounded-full bg-navy-900 px-2.5 py-0.5 text-[11px] font-bold text-white">
                {group.status.replace("_", " ")}
              </span>
              <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-600">
                {group.split_mode === "EQUAL" ? "Equal split" : "By item"}
              </span>
            </div>
            <p className="mt-1.5 text-sm text-slate-600">
              {group.restaurant_name} ({group.restaurant_cuisine}) · {group.city}
            </p>
            <p className="mt-1 flex flex-wrap items-center gap-3 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1">
                <Users className="h-3.5 w-3.5" aria-hidden="true" />
                {group.members.length}/{group.max_members} joined
              </span>
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                Expires {formatDateTime(group.expires_at)}
              </span>
              {group.eta_minutes > 0 && <span>Est. delivery ~{group.eta_minutes} mins</span>}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {canEditItems && (
              <Link
                href={`/restaurants/${group.restaurant_id}?groupId=${group.id}`}
                className="btn-brand py-2 text-xs"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Add Dishes
              </Link>
            )}
            <button
              type="button"
              onClick={() => void loadGroup()}
              className="btn-secondary py-2 text-xs"
              aria-label="Refresh group cart"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              Refresh
            </button>
          </div>
        </div>

        {/* Shareable invitation link box */}
        {inviteUrl && group.status === "OPEN" && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-brand-200 bg-brand-50/70 px-4 py-3">
            <div className="min-w-0 flex-1">
              <p className="text-xs font-bold text-navy-900">Shareable Invitation Link</p>
              <p className="truncate font-mono text-xs text-slate-700">{inviteUrl}</p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                Save or share this link now — for security, the raw token is hashed server-side and
                only shown to the creator in this browser session.
              </p>
            </div>
            <button type="button" onClick={() => void handleCopyInvite()} className="btn-primary py-2 text-xs">
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5" aria-hidden="true" />
                  Copied!
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                  Copy Invitation Link
                </>
              )}
            </button>
          </div>
        )}

        {group.status === "CHECKED_OUT" && group.order_id && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
            <span className="inline-flex items-center gap-2 font-semibold">
              <CheckCircle2 className="h-5 w-5 text-emerald-600" aria-hidden="true" />
              Group order placed successfully!
            </span>
            <Link
              href={`/orders/${group.order_id}`}
              className="inline-flex items-center gap-1 font-bold text-emerald-800 hover:underline"
            >
              Track Order <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          </div>
        )}

        {error && (
          <StatusAlert
            variant="error"
            message={error}
            onDismiss={() => setError(null)}
            className="mt-4"
          />
        )}
        {info && (
          <StatusAlert
            variant="success"
            message={info}
            onDismiss={() => setInfo(null)}
            className="mt-4"
          />
        )}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-12">
        {/* Participant-wise shared cart */}
        <section className="space-y-4 lg:col-span-8" aria-label="Participant items">
          {group.members.map((member) => {
            const isMe = member.user_id === group.my_user_id;
            const canModifyMember = canEditItems && (isMe || isHost);
            return (
              <div key={member.member_id} className="card p-5">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-bold text-navy-900">
                      {member.display_name}
                      {isMe && " (You)"}
                    </span>
                    <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-bold uppercase text-slate-600">
                      {member.role}
                    </span>
                    <span className="rounded-md bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                      {formatDietLabel(member.diet)}
                    </span>
                    {member.status === "READY" && (
                      <span className="inline-flex items-center gap-0.5 rounded-full bg-brand-50 px-2 py-0.5 text-[10px] font-bold text-brand-700">
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                        Ready
                      </span>
                    )}
                  </div>
                  <div className="text-right text-xs">
                    <span className="text-slate-500">Share: </span>
                    <strong className="text-navy-900">{formatINR(member.total_share)}</strong>
                  </div>
                </div>

                {member.items.length === 0 ? (
                  <p className="mt-3 text-xs text-slate-500">No dishes added yet.</p>
                ) : (
                  <ul className="mt-2 divide-y divide-slate-100">
                    {member.items.map((item) => {
                      const isBusy = busyItemId === item.id;
                      return (
                        <li key={item.id} className="flex items-center justify-between gap-3 py-2.5">
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-sm font-medium text-slate-900">
                              {item.dish_name}
                            </p>
                            <p className="text-xs text-slate-500">
                              {formatINR(item.unit_price)} × {item.quantity} ={" "}
                              <strong className="text-slate-700">
                                {formatINR(item.line_total)}
                              </strong>
                            </p>
                          </div>

                          {canModifyMember ? (
                            <div className="flex items-center gap-1">
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void handleItemQty(item.id, item.quantity - 1)}
                                aria-label={`Decrease quantity of ${item.dish_name}`}
                                className="flex h-7 w-7 items-center justify-center rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                              >
                                <Minus className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                              <span className="w-6 text-center text-xs font-semibold">
                                {isBusy ? (
                                  <Loader2 className="mx-auto h-3 w-3 animate-spin" />
                                ) : (
                                  item.quantity
                                )}
                              </span>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void handleItemQty(item.id, item.quantity + 1)}
                                aria-label={`Increase quantity of ${item.dish_name}`}
                                className="flex h-7 w-7 items-center justify-center rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                              >
                                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void handleRemoveItem(item.id)}
                                aria-label={`Remove ${item.dish_name}`}
                                className="ml-1 flex h-7 w-7 items-center justify-center rounded-lg text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-40"
                              >
                                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                            </div>
                          ) : (
                            <span className="text-xs font-semibold text-slate-600">
                              × {item.quantity}
                            </span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            );
          })}
        </section>

        {/* Bill Summary & Host Checkout Panel */}
        <aside className="lg:col-span-4">
          <div className="card sticky top-20 p-5">
            <h2 className="text-sm font-bold text-navy-900">
              Shared Bill Summary ({totalItems} items)
            </h2>

            <dl className="mt-4 space-y-1.5 text-xs">
              <div className="flex justify-between text-slate-600">
                <dt>Subtotal</dt>
                <dd className="font-medium text-slate-900">{formatINR(group.subtotal)}</dd>
              </div>
              <div className="flex justify-between text-slate-600">
                <dt>Delivery fee</dt>
                <dd className="font-medium text-slate-900">
                  {group.delivery_fee === 0 ? "FREE" : formatINR(group.delivery_fee)}
                </dd>
              </div>
              <div className="flex justify-between text-slate-600">
                <dt>Taxes (5% GST)</dt>
                <dd className="font-medium text-slate-900">{formatINR(group.tax)}</dd>
              </div>
              <div className="flex justify-between border-t border-slate-200 pt-2 text-base font-bold text-navy-900">
                <dt>Final Total</dt>
                <dd>{formatINR(group.total)}</dd>
              </div>
            </dl>

            {/* Participant Split Breakdown */}
            {group.total > 0 && (
              <div className="mt-4 border-t border-slate-100 pt-3">
                <p className="mb-2 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  Per-Person Split ({group.split_mode === "EQUAL" ? "Equal" : "By Item"})
                </p>
                <ul className="space-y-1 text-xs">
                  {group.members.map((m) => (
                    <li key={m.member_id} className="flex justify-between text-slate-600">
                      <span className="truncate pr-2">{m.display_name}</span>
                      <span className="font-semibold text-navy-900">
                        {formatINR(m.total_share)}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Safety & cross-allergen warnings */}
            {group.safety_warnings.length > 0 && (
              <div className="mt-4 space-y-1.5">
                {group.safety_warnings.map((w, idx) => (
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

            {/* Member Ready toggle */}
            {!isHost && group.status === "OPEN" && myMember && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleToggleReady()}
                className="btn-secondary mt-4 w-full"
              >
                {myMember.status === "READY" ? "Mark Not Ready" : "I'm Ready to Order"}
              </button>
            )}

            {/* Host Controls */}
            {isHost && (group.status === "OPEN" || group.status === "LOCKED") && (
              <div className="mt-4 space-y-2 border-t border-slate-100 pt-4">
                {group.status === "OPEN" ? (
                  <button
                    type="button"
                    disabled={busy || totalItems === 0}
                    onClick={() => void handleLock()}
                    className="btn-primary w-full"
                  >
                    <Lock className="h-4 w-4" aria-hidden="true" />
                    Close Group Order for Checkout
                  </button>
                ) : (
                  <>
                    {!preview ? (
                      <button
                        type="button"
                        disabled={busy || totalItems === 0}
                        onClick={() => void handlePreview()}
                        className="btn-primary w-full"
                      >
                        <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                        Preview Final Group Order
                      </button>
                    ) : (
                      <div className="space-y-2 rounded-xl border border-brand-200 bg-brand-50/70 p-3 text-xs">
                        <p className="font-bold text-navy-900">Checkout Preview Ready</p>
                        <p className="text-slate-600">
                          Deliver to <strong>{preview.delivery_address}</strong> ({preview.city})
                        </p>
                        <p className="text-slate-600">
                          Total: <strong>{formatINR(preview.total)}</strong> · ETA ~
                          {preview.eta_minutes} mins
                        </p>

                        {preview.requires_high_value_confirm && (
                          <label className="mt-2 flex cursor-pointer items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2 text-amber-950">
                            <input
                              type="checkbox"
                              checked={highValueApproved}
                              onChange={(e) => setHighValueApproved(e.target.checked)}
                              className="mt-0.5 h-4 w-4 rounded border-amber-400 text-brand-600"
                            />
                            <span className="font-medium">
                              I explicitly approve placing this high-value group order of{" "}
                              {formatINR(preview.total)} (exceeds ₹2,000).
                            </span>
                          </label>
                        )}

                        <button
                          type="button"
                          disabled={
                            busy ||
                            (preview.requires_high_value_confirm && !highValueApproved)
                          }
                          onClick={() => void handleCheckout()}
                          className="btn-brand w-full"
                        >
                          {busy ? (
                            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                          ) : (
                            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                          )}
                          Confirm &amp; Place Order ({formatINR(preview.total)})
                        </button>
                      </div>
                    )}

                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleUnlock()}
                      className="btn-secondary w-full py-2 text-xs"
                    >
                      <Unlock className="h-3.5 w-3.5" aria-hidden="true" />
                      Re-open Group Order
                    </button>
                  </>
                )}

                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleCancel()}
                  className="btn-danger w-full py-2 text-xs"
                >
                  <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                  Cancel Group Order
                </button>
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
