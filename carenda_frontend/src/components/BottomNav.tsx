"use client";

import React from "react";
import { FileText, LayoutDashboard, Plus, Settings } from "lucide-react";
import { TabBar } from "@/components/ui/TabBar";

// "report" has no button of its own: it is opened from the home screen.
export type NavTab = "dashboard" | "cars" | "contract" | "settings" | "report";

interface BottomNavProps {
  activeTab: NavTab;
  onTabChange: (tab: NavTab) => void;
  overdueCount?: number;
}

/** The arendator's menu. */
export function BottomNav({ activeTab, onTabChange, overdueCount = 0 }: BottomNavProps) {
  return (
    <TabBar<NavTab>
      value={activeTab}
      onChange={onTabChange}
      items={[
        { id: "dashboard", label: "Asosiy", icon: LayoutDashboard, count: overdueCount },
        { id: "cars", label: "Shartnomalar", icon: FileText },
        { id: "contract", label: "Qo'shish", icon: Plus, main: true },
        { id: "settings", label: "Sozlamalar", icon: Settings },
      ]}
    />
  );
}
