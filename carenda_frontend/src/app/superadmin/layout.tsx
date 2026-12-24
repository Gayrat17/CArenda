import React from "react";
import { SuperadminFrame } from "@/components/SuperadminFrame";

export default function SuperadminLayout({ children }: { children: React.ReactNode }) {
  return <SuperadminFrame>{children}</SuperadminFrame>;
}
