"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Loader2, Save, ShieldAlert, User as UserIcon } from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import { ALLERGEN_OPTIONS, DIET_OPTIONS, SUPPORTED_CITIES } from "@/lib/format";
import type { DietPreference } from "@/lib/types";
import { StatusAlert } from "@/components/StatusAlert";

export default function ProfilePage() {
  const { user, profile, loadingAuth, refreshProfile, refreshCart, handleAuthError } = useApp();
  const [fullName, setFullName] = useState("");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState<DietPreference>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [budget, setBudget] = useState("500");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    if (!profile) return;
    setFullName(profile.full_name);
    setDeliveryAddress(profile.delivery_address);
    setCity(profile.city);
    setDiet(profile.diet);
    setAllergens(profile.allergens);
    setBudget(String(profile.default_budget));
  }, [profile]);

  if (loadingAuth) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-12">
        <div className="card h-72 animate-pulse bg-slate-100" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-lg px-4 py-16 text-center">
        <div className="card p-8">
          <UserIcon className="mx-auto h-10 w-10 text-slate-400" aria-hidden="true" />
          <h1 className="mt-4 text-xl font-bold text-navy-900">Sign in to manage your profile</h1>
          <p className="mt-2 text-sm text-slate-600">
            Update your delivery address, dietary preferences, allergen blocks, and default budget.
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

  const toggleAllergen = (value: string) => {
    setAllergens((prev) =>
      prev.includes(value) ? prev.filter((a) => a !== value) : [...prev, value]
    );
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    const parsedBudget = Number(budget);
    if (Number.isNaN(parsedBudget) || parsedBudget < 0) {
      setError("Budget must be a non-negative number.");
      return;
    }

    setSaving(true);
    try {
      await api.updateProfile({
        full_name: fullName.trim(),
        delivery_address: deliveryAddress.trim(),
        city,
        diet,
        allergens,
        default_budget: Math.round(parsedBudget),
      });
      await Promise.all([refreshProfile(), refreshCart()]);
      setSuccess("Profile saved. Your updated preferences apply immediately to web & Genie orders.");
    } catch (err) {
      if (!handleAuthError(err)) {
        setError(err instanceof ApiError ? err.message : "Could not save profile.");
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl px-4 py-10 sm:px-6">
      <div className="card p-7">
        <div className="flex items-center justify-between gap-4 border-b border-slate-100 pb-5">
          <div>
            <h1 className="text-2xl font-bold text-navy-900">Your Profile &amp; Safety Preferences</h1>
            <p className="mt-1 text-sm text-slate-500">{user.email}</p>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-brand-50 px-3 py-1 text-xs font-semibold text-brand-600">
            <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
            Server-Enforced
          </span>
        </div>

        {error && <StatusAlert variant="error" message={error} className="mt-5" onDismiss={() => setError(null)} />}
        {success && <StatusAlert variant="success" message={success} className="mt-5" onDismiss={() => setSuccess(null)} />}

        <form onSubmit={handleSave} className="mt-6 space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="profile-name" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Full name
              </label>
              <input
                id="profile-name"
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="input-field"
              />
            </div>
            <div>
              <label htmlFor="profile-city" className="mb-1.5 block text-xs font-semibold text-slate-700">
                City
              </label>
              <select
                id="profile-city"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="input-field"
              >
                {SUPPORTED_CITIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div className="sm:col-span-2">
              <label htmlFor="profile-address" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Delivery address
              </label>
              <input
                id="profile-address"
                type="text"
                value={deliveryAddress}
                onChange={(e) => setDeliveryAddress(e.target.value)}
                placeholder="Building, Street, Landmark"
                className="input-field"
              />
            </div>
            <div>
              <label htmlFor="profile-budget" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Default budget (₹)
              </label>
              <input
                id="profile-budget"
                type="number"
                min={0}
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                className="input-field"
              />
            </div>
          </div>

          <div>
            <span className="mb-2 block text-xs font-semibold text-slate-700">
              Dietary preference
            </span>
            <div className="grid gap-2 sm:grid-cols-2">
              {DIET_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  aria-pressed={diet === opt.value}
                  onClick={() => setDiet(opt.value)}
                  className={`rounded-xl border p-3 text-left transition ${
                    diet === opt.value
                      ? "border-brand-600 bg-brand-50 ring-1 ring-brand-600/20"
                      : "border-slate-200 bg-white hover:bg-slate-50"
                  }`}
                >
                  <p className={`text-sm font-semibold ${diet === opt.value ? "text-brand-600" : "text-navy-900"}`}>
                    {opt.label}
                  </p>
                  <p className="mt-0.5 text-xs text-slate-500">{opt.desc}</p>
                </button>
              ))}
            </div>
          </div>

          <div>
            <span className="mb-2 block text-xs font-semibold text-slate-700">
              Allergens (blocked in cart, REST API, MCP, and Genie)
            </span>
            <div className="flex flex-wrap gap-2">
              {ALLERGEN_OPTIONS.map((opt) => {
                const selected = allergens.includes(opt.value);
                return (
                  <button
                    key={opt.value}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => toggleAllergen(opt.value)}
                    className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                      selected
                        ? "border-rose-300 bg-rose-50 text-rose-700"
                        : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                    }`}
                  >
                    {selected ? `Blocked: ${opt.label}` : opt.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex justify-end pt-2">
            <button type="submit" disabled={saving} className="btn-primary px-6 py-2.5">
              {saving ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  Saving...
                </>
              ) : (
                <>
                  <Save className="h-4 w-4" aria-hidden="true" />
                  Save Preferences
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
