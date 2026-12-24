"use client";

import React from "react";
import { useRouter } from "next/navigation";
import { Zap } from "lucide-react";

interface LimitModalProps {
  title: string;
  reason: string;
  onClose: () => void;
  closeLabel: string;
  actionLabel?: string;
}

export function LimitModal({
  title,
  reason,
  onClose,
  closeLabel,
  actionLabel = "Tarifni oshirish",
}: LimitModalProps) {
  const router = useRouter();

  return (
    <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 animate-in fade-in duration-200">
      <div className="bg-white rounded-3xl p-5 max-w-sm w-full space-y-4 shadow-2xl text-center animate-in zoom-in-95 duration-200">
        <div className="w-14 h-14 mx-auto rounded-2xl bg-amber-50 text-amber-600 flex items-center justify-center border border-amber-200/70 shadow-xs">
          <Zap className="w-7 h-7" />
        </div>
        <div className="space-y-1.5">
          <h3 className="font-bold text-base text-slate-900">{title}</h3>
          <p className="text-xs text-slate-600 leading-relaxed">{reason}</p>
        </div>

        <div className="space-y-2 pt-2">
          <button
            type="button"
            onClick={() => router.push("/subscription")}
            className="w-full py-3 px-4 bg-blue-600 hover:bg-blue-700 active:scale-[0.99] text-white font-bold text-xs rounded-xl shadow-xs transition flex items-center justify-center gap-2 cursor-pointer"
          >
            <Zap className="w-4 h-4 text-amber-300" />
            <span>{actionLabel}</span>
          </button>
          <button
            data-dialog-close
            type="button"
            onClick={onClose}
            className="w-full py-2.5 px-4 bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-xs rounded-xl transition cursor-pointer"
          >
            {closeLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
