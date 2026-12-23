"use client";

import React from "react";
import { AlertCircle, AlertTriangle, CheckCircle2, Info, X } from "lucide-react";

type Variant = "error" | "warning" | "success" | "info";

const STYLES: Record<Variant, string> = {
  error: "border-rose-200 bg-rose-50 text-rose-800",
  warning: "border-amber-200 bg-amber-50 text-amber-900",
  success: "border-emerald-200 bg-emerald-50 text-emerald-800",
  info: "border-brand-100 bg-brand-50 text-navy-900",
};

const ICONS: Record<Variant, React.ReactNode> = {
  error: <AlertCircle className="h-4 w-4 shrink-0 text-rose-600" aria-hidden="true" />,
  warning: <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />,
  success: <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />,
  info: <Info className="h-4 w-4 shrink-0 text-brand-600" aria-hidden="true" />,
};

export function StatusAlert({
  variant = "info",
  title,
  message,
  onDismiss,
  className = "",
}: {
  variant?: Variant;
  title?: string;
  message: string;
  onDismiss?: () => void;
  className?: string;
}) {
  return (
    <div
      role={variant === "error" ? "alert" : "status"}
      aria-live={variant === "error" ? "assertive" : "polite"}
      className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm ${STYLES[variant]} ${className}`}
    >
      <div className="mt-0.5">{ICONS[variant]}</div>
      <div className="min-w-0 flex-1">
        {title && <p className="font-semibold">{title}</p>}
        <p className="leading-snug">{message}</p>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss notification"
          className="rounded-lg p-1 opacity-70 transition hover:bg-black/5 hover:opacity-100"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
