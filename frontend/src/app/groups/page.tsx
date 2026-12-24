"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Clock, Loader2, Plus, Users } from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import { formatDateTime, formatINR } from "@/lib/format";
import type { GroupOrderStatus, GroupOrderSummary, GroupSplitMode, RestaurantItem } from "@/lib/types";
import { StatusAlert } from "@/components/StatusAlert";

function groupStatusBadge(status: GroupOrderStatus): string {
  switch (status) {
    case "OPEN":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "LOCKED":
      return "bg-amber-50 text-amber-700 border-amber-200";
    case "CHECKED_OUT":
      return "bg-brand-50 text-brand-700 border-brand-200";
    default:
      return "bg-rose-50 text-rose-700 border-rose-200";
  }
}

export default function GroupsPage() {
  const router = useRouter();
  const { user, profile, loadingAuth, handleAuthError } = useApp();

  const [groups, setGroups] = useState<GroupOrderSummary[]>([]);
  const [restaurants, setRestaurants] = useState<RestaurantItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [restaurantId, setRestaurantId] = useState("");
  const [title, setTitle] = useState("Team Lunch Order");
  const [splitMode, setSplitMode] = useState<GroupSplitMode>("BY_ITEM");
  const [maxMembers, setMaxMembers] = useState("10");
  const [expiresMins, setExpiresMins] = useState("120");
  const [creating, setCreating] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [myGroups, restRes] = await Promise.all([
        api.listGroupOrders(),
        api.searchRestaurants({
          city: profile?.city || undefined,
          is_open: true,
          sort_by: "rating",
          sort_order: "desc",
          page: 1,
          page_size: 30,
        }),
      ]);
      setGroups(myGroups);
      setRestaurants(restRes.items);
      if (!restaurantId && restRes.items.length > 0) {
        setRestaurantId(restRes.items[0].id);
      }
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not load group orders.");
      }
    } finally {
      setLoading(false);
    }
  }, [profile?.city, restaurantId, handleAuthError]);

  useEffect(() => {
    if (!user) {
      if (!loadingAuth) setLoading(false);
      return;
    }
    void loadData();
  }, [user, loadingAuth, loadData]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!restaurantId) {
      setError("Please select an open restaurant.");
      return;
    }
    setCreating(true);
    setError(null);
    try {
      const created = await api.createGroupOrder({
        restaurant_id: restaurantId,
        title: title.trim() || "Group Order",
        split_mode: splitMode,
        delivery_address: profile?.delivery_address || undefined,
        max_members: Math.max(2, Math.min(50, Number(maxMembers) || 10)),
        expires_in_minutes: Math.max(15, Math.min(1440, Number(expiresMins) || 120)),
      });
      try {
        window.sessionStorage.setItem(
          `twiggy_group_invite_${created.group.id}`,
          created.invite_path
        );
      } catch {
        // ignore storage errors
      }
      router.push(`/groups/${created.group.id}`);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not create group order.");
      }
    } finally {
      setCreating(false);
    }
  };

  if (loadingAuth) {
    return (
      <div className="mx-auto max-w-5xl px-4 py-10">
        <div className="card h-64 animate-pulse bg-slate-100" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-lg px-4 py-16 text-center">
        <div className="card p-8">
          <Users className="mx-auto h-10 w-10 text-brand-600" aria-hidden="true" />
          <h1 className="mt-4 text-2xl font-bold text-navy-900">Order together with friends</h1>
          <p className="mt-2 text-sm text-slate-600">
            Sign in to create a shared group order link, enforce everyone&apos;s dietary &amp;
            allergen preferences, and split delivery charges automatically.
          </p>
          <div className="mt-6 flex justify-center gap-3">
            <Link href="/login" className="btn-primary">
              Log in
            </Link>
            <Link href="/signup" className="btn-secondary">
              Sign up
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6 lg:px-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-navy-900">Group Orders</h1>
          <p className="mt-1 text-sm text-slate-600">
            Share an expiring invitation link, collect everyone&apos;s dishes safely, and check out
            once with automatic bill splits.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate((s) => !s)}
          className="btn-brand"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          Create Group Order
        </button>
      </div>

      {error && (
        <StatusAlert
          variant="error"
          message={error}
          onDismiss={() => setError(null)}
          className="mt-5"
        />
      )}

      {showCreate && (
        <form onSubmit={handleCreate} className="card mt-6 p-6">
          <h2 className="text-lg font-bold text-navy-900">Start a New Group Order</h2>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="grp-title" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Group order title
              </label>
              <input
                id="grp-title"
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Friday Team Lunch"
                className="input-field"
              />
            </div>

            <div>
              <label htmlFor="grp-restaurant" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Restaurant (open now)
              </label>
              <select
                id="grp-restaurant"
                required
                value={restaurantId}
                onChange={(e) => setRestaurantId(e.target.value)}
                className="input-field"
              >
                {restaurants.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name} — {r.cuisine} ({r.city}, {r.rating.toFixed(1)}★)
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="grp-split" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Split mode
              </label>
              <select
                id="grp-split"
                value={splitMode}
                onChange={(e) => setSplitMode(e.target.value as GroupSplitMode)}
                className="input-field"
              >
                <option value="BY_ITEM">By item (each person pays for their dishes + proportional fee/GST)</option>
                <option value="EQUAL">Split equally across participants</option>
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="grp-max" className="mb-1.5 block text-xs font-semibold text-slate-700">
                  Max members
                </label>
                <input
                  id="grp-max"
                  type="number"
                  min={2}
                  max={50}
                  value={maxMembers}
                  onChange={(e) => setMaxMembers(e.target.value)}
                  className="input-field"
                />
              </div>
              <div>
                <label htmlFor="grp-ttl" className="mb-1.5 block text-xs font-semibold text-slate-700">
                  Expires in (mins)
                </label>
                <input
                  id="grp-ttl"
                  type="number"
                  min={15}
                  max={1440}
                  value={expiresMins}
                  onChange={(e) => setExpiresMins(e.target.value)}
                  className="input-field"
                />
              </div>
            </div>
          </div>

          <div className="mt-5 flex flex-wrap gap-2">
            <button type="submit" disabled={creating || !restaurantId} className="btn-primary">
              {creating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  Creating...
                </>
              ) : (
                "Create & Get Invite Link"
              )}
            </button>
            <button
              type="button"
              onClick={() => setShowCreate(false)}
              className="btn-secondary"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <div className="mt-6 grid gap-4 sm:grid-cols-2">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="card h-36 animate-pulse bg-slate-100" />
          ))}
        </div>
      ) : groups.length === 0 ? (
        <div className="card mt-6 p-12 text-center">
          <Users className="mx-auto h-10 w-10 text-slate-300" aria-hidden="true" />
          <p className="mt-3 text-base font-bold text-navy-900">No group orders yet</p>
          <p className="mt-1 text-sm text-slate-500">
            Create one above or start a group order from any open restaurant page.
          </p>
        </div>
      ) : (
        <div className="mt-6 grid gap-4 sm:grid-cols-2">
          {groups.map((g) => (
            <Link
              key={g.id}
              href={`/groups/${g.id}`}
              className="card flex flex-col justify-between p-5 transition hover:border-brand-200 hover:shadow-elevated"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="text-base font-bold text-navy-900">{g.title}</h2>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {g.restaurant_name} · {g.city}
                    </p>
                  </div>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${groupStatusBadge(
                      g.status
                    )}`}
                  >
                    {g.status.replace("_", " ")}
                  </span>
                </div>

                <div className="mt-3 flex flex-wrap gap-3 text-xs text-slate-600">
                  <span className="inline-flex items-center gap-1">
                    <Users className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                    {g.member_count} participant{g.member_count === 1 ? "" : "s"} ({g.my_role})
                  </span>
                  <span>
                    {g.item_count} item{g.item_count === 1 ? "" : "s"}
                  </span>
                  <span className="font-semibold text-navy-900">{formatINR(g.total)}</span>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3 text-xs text-slate-500">
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3 w-3" aria-hidden="true" />
                  Expires {formatDateTime(g.expires_at)}
                </span>
                <span className="inline-flex items-center gap-1 font-semibold text-brand-600">
                  Open <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
