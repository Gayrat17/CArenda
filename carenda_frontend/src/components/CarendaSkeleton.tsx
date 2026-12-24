"use client";

import React from "react";

export function CarendaSkeleton() {
  return (
    <main className="w-full max-w-md mx-auto min-h-app bg-slate-50 text-slate-900 pb-24 px-4 pt-4 relative animate-pulse">
      {/* Header row */}
      <div className="bg-white px-4 py-3 rounded-3xl border border-slate-100 shadow-xs flex items-center justify-between gap-2">
        <div className="w-36 h-6 bg-slate-200 rounded-lg" />
        <div className="w-24 h-9 bg-slate-100 rounded-full" />
      </div>

      {/* Attention cards */}
      {[1, 2].map((i) => (
        <div
          key={i}
          className="mt-3 bg-white p-4 rounded-2xl border border-slate-100 shadow-xs space-y-3"
        >
          <div className="flex justify-between items-center">
            <div className="w-28 h-4 bg-slate-200 rounded" />
            <div className="w-16 h-4 bg-slate-100 rounded" />
          </div>
          <div className="w-32 h-3 bg-slate-100 rounded" />
          <div className="h-10 bg-slate-50 rounded-lg" />
        </div>
      ))}

      {/* This month */}
      <div className="mt-3 bg-white p-4 rounded-2xl border border-slate-100 shadow-xs space-y-3">
        <div className="w-16 h-4 bg-slate-200 rounded" />
        <div className="grid grid-cols-2 gap-3">
          <div className="h-9 bg-slate-50 rounded-xl" />
          <div className="h-9 bg-slate-50 rounded-xl" />
        </div>
      </div>

      {/* One-row card */}
      <div className="mt-3 h-12 bg-white rounded-2xl border border-slate-100 shadow-xs" />

      {/* Sticky Bottom Navigation Bar Skeleton */}
      <nav className="fixed bottom-0 left-0 right-0 z-40 bg-white/95 backdrop-blur-md border-t border-slate-200/80 px-4 pt-2 pb-[calc(0.5rem+var(--safe-bottom))]">
        <div className="max-w-md mx-auto flex items-center justify-around">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="flex flex-col items-center gap-1 py-1">
              <div className="w-5 h-5 bg-slate-200 rounded-md" />
              <div className="w-8 h-2 bg-slate-100 rounded" />
            </div>
          ))}
        </div>
      </nav>
    </main>
  );
}
