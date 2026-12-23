import type { Metadata } from "next";
import "./globals.css";
import { AppProvider } from "@/context/AppContext";
import { Navbar } from "@/components/Navbar";

export const metadata: Metadata = {
  title: "Twiggy Genie — AI-Powered Food Ordering (MCP)",
  description:
    "Order food effortlessly via web discovery, Genie AI assistant, or any MCP client backed by real dietary, allergen, and confirmation guardrails.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-slate-50 font-sans text-slate-900">
        <AppProvider>
          <Navbar />
          <main className="min-h-[calc(100vh-4rem)]">{children}</main>
        </AppProvider>
      </body>
    </html>
  );
}
