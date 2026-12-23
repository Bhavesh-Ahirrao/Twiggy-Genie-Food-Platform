"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Loader2, UserPlus } from "lucide-react";
import { useApp } from "@/context/AppContext";
import { ApiError, api } from "@/lib/api";
import { ALLERGEN_OPTIONS, DIET_OPTIONS, SUPPORTED_CITIES } from "@/lib/format";
import type { DietPreference } from "@/lib/types";
import { StatusAlert } from "@/components/StatusAlert";

export default function SignupPage() {
  const router = useRouter();
  const { setSessionFromToken } = useApp();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState<string>("Bengaluru");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [diet, setDiet] = useState<DietPreference>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [budget, setBudget] = useState("500");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const toggleAllergen = (value: string) => {
    setAllergens((prev) =>
      prev.includes(value) ? prev.filter((a) => a !== value) : [...prev, value]
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!fullName.trim()) {
      setError("Please enter your full name.");
      return;
    }
    if (!email.trim()) {
      setError("Please enter a valid email address.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    const parsedBudget = Number(budget);
    if (Number.isNaN(parsedBudget) || parsedBudget < 0) {
      setError("Default budget must be a non-negative number.");
      return;
    }

    setSubmitting(true);
    try {
      const resp = await api.signup({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        city,
        delivery_address: deliveryAddress.trim(),
        diet,
        allergens,
        default_budget: Math.round(parsedBudget),
      });
      await setSessionFromToken(resp.access_token, resp.user);
      router.push("/genie");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Signup failed. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-xl px-4 py-10 sm:px-6">
      <div className="card p-7">
        <h1 className="text-2xl font-bold text-navy-900">Create your Twiggy Genie account</h1>
        <p className="mt-1 text-sm text-slate-500">
          Your dietary, allergen, and budget preferences are enforced automatically across web &amp; AI ordering.
        </p>

        {error && <StatusAlert variant="error" message={error} className="mt-5" />}

        <form onSubmit={handleSubmit} className="mt-6 space-y-4" noValidate>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="signup-name" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Full name
              </label>
              <input
                id="signup-name"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Aarav Sharma"
                className="input-field"
              />
            </div>
            <div>
              <label htmlFor="signup-email" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Email address
              </label>
              <input
                id="signup-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="input-field"
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="signup-password" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Password (min 8 chars)
              </label>
              <input
                id="signup-password"
                type="password"
                autoComplete="new-password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="input-field"
              />
            </div>
            <div>
              <label htmlFor="signup-city" className="mb-1.5 block text-xs font-semibold text-slate-700">
                City
              </label>
              <select
                id="signup-city"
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
              <label htmlFor="signup-address" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Delivery address
              </label>
              <input
                id="signup-address"
                type="text"
                value={deliveryAddress}
                onChange={(e) => setDeliveryAddress(e.target.value)}
                placeholder="Flat / Street / Area"
                className="input-field"
              />
            </div>
            <div>
              <label htmlFor="signup-budget" className="mb-1.5 block text-xs font-semibold text-slate-700">
                Default budget (₹)
              </label>
              <input
                id="signup-budget"
                type="number"
                min={0}
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                className="input-field"
              />
            </div>
          </div>

          <div>
            <span className="mb-1.5 block text-xs font-semibold text-slate-700">
              Dietary preference
            </span>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {DIET_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  aria-pressed={diet === opt.value}
                  onClick={() => setDiet(opt.value)}
                  className={`rounded-xl border px-3 py-2 text-xs font-semibold transition ${
                    diet === opt.value
                      ? "border-brand-600 bg-brand-50 text-brand-600"
                      : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <span className="mb-1.5 block text-xs font-semibold text-slate-700">
              Allergens to strictly block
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
                    className={`rounded-full border px-3 py-1.5 text-xs font-medium transition ${
                      selected
                        ? "border-rose-300 bg-rose-50 text-rose-700"
                        : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                    }`}
                  >
                    {selected ? `✕ ${opt.label}` : opt.label}
                  </button>
                );
              })}
            </div>
          </div>

          <button type="submit" disabled={submitting} className="btn-primary w-full py-3">
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                Creating account...
              </>
            ) : (
              <>
                <UserPlus className="h-4 w-4" aria-hidden="true" />
                Create Account
              </>
            )}
          </button>
        </form>

        <p className="mt-5 text-center text-xs text-slate-600">
          Already have an account?{" "}
          <Link href="/login" className="font-semibold text-brand-600 hover:underline">
            Log in
          </Link>
        </p>
      </div>
    </div>
  );
}
