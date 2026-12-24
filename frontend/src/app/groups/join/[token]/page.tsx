"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Clock, Loader2, Store, Users } from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import type { GroupInvitePreview } from "@/lib/types";
import { StatusAlert } from "@/components/StatusAlert";

export default function JoinGroupOrderPage() {
  const params = useParams<{ token: string }>();
  const router = useRouter();
  const token = params.token;
  const { user, profile, loadingAuth, handleAuthError } = useApp();

  const [invite, setInvite] = useState<GroupInvitePreview | null>(null);
  const [displayName, setDisplayName] = useState("");
  const [loading, setLoading] = useState(true);
  const [joining, setJoining] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (profile?.full_name && !displayName) {
      setDisplayName(profile.full_name);
    }
  }, [profile?.full_name, displayName]);

  useEffect(() => {
    let active = true;
    const loadInvite = async () => {
      try {
        const meta = await api.previewGroupInvite(token);
        if (!active) return;
        setInvite(meta);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError
            ? err.message
            : "This group order invitation link is invalid or expired."
        );
      } finally {
        if (active) setLoading(false);
      }
    };
    void loadInvite();
    return () => {
      active = false;
    };
  }, [token]);

  const handleJoin = async () => {
    if (!user) {
      router.push("/login");
      return;
    }
    setJoining(true);
    setError(null);
    try {
      const joined = await api.joinGroupOrder({
        invite_token: token,
        display_name: displayName.trim() || undefined,
      });
      router.push(`/groups/${joined.id}`);
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not join group order.");
      }
    } finally {
      setJoining(false);
    }
  };

  if (loading || loadingAuth) {
    return (
      <div className="mx-auto max-w-lg px-4 py-16">
        <div className="card h-64 animate-pulse bg-slate-100" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-lg px-4 py-14">
      <div className="card p-7">
        <span className="inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-brand-50 text-brand-600">
          <Users className="h-5 w-5" aria-hidden="true" />
        </span>

        {invite ? (
          <>
            <h1 className="mt-4 text-2xl font-bold text-navy-900">{invite.title}</h1>
            <p className="mt-1 flex items-center gap-1.5 text-sm text-slate-600">
              <Store className="h-4 w-4 text-slate-400" aria-hidden="true" />
              {invite.restaurant_name} · {invite.restaurant_cuisine} ({invite.city})
            </p>
            <div className="mt-4 flex flex-wrap gap-3 text-xs text-slate-600">
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 font-semibold">
                <Users className="h-3.5 w-3.5" aria-hidden="true" />
                {invite.member_count}/{invite.max_members} joined
              </span>
              <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 font-semibold">
                <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                Expires {formatDateTime(invite.expires_at)}
              </span>
            </div>

            {error && <StatusAlert variant="error" message={error} className="mt-5" />}

            {!invite.is_joinable ? (
              <StatusAlert
                variant="warning"
                className="mt-5"
                message={
                  invite.is_expired
                    ? "This invitation link has expired."
                    : !invite.restaurant_is_open
                    ? "This restaurant is currently closed."
                    : invite.member_count >= invite.max_members
                    ? "This group order is already full."
                    : `This group order is no longer open (${invite.status}).`
                }
              />
            ) : !user ? (
              <div className="mt-6 space-y-3">
                <p className="text-xs text-slate-600">
                  Sign in or create an account so Twiggy Genie can automatically enforce your
                  dietary and allergen restrictions in this group order.
                </p>
                <div className="flex gap-2">
                  <Link href="/login" className="btn-primary flex-1">
                    Log in to Join
                  </Link>
                  <Link href="/signup" className="btn-secondary flex-1">
                    Sign up
                  </Link>
                </div>
              </div>
            ) : (
              <div className="mt-6 space-y-4">
                <div>
                  <label
                    htmlFor="join-name"
                    className="mb-1.5 block text-xs font-semibold text-slate-700"
                  >
                    Your display name in this group
                  </label>
                  <input
                    id="join-name"
                    type="text"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Your name"
                    className="input-field"
                  />
                </div>
                <button
                  type="button"
                  disabled={joining}
                  onClick={() => void handleJoin()}
                  className="btn-brand w-full py-3"
                >
                  {joining ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                      Joining group...
                    </>
                  ) : (
                    "Join Group Order"
                  )}
                </button>
              </div>
            )}
          </>
        ) : (
          <>
            <h1 className="mt-4 text-xl font-bold text-navy-900">Invitation Unavailable</h1>
            <StatusAlert
              variant="error"
              className="mt-4"
              message={error || "This group order invitation link is invalid or expired."}
            />
            <Link href="/groups" className="btn-secondary mt-5 w-full">
              Go to Group Orders
            </Link>
          </>
        )}
      </div>
    </div>
  );
}
