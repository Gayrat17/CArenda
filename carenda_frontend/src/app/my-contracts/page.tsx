"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Page } from "@/components/ui/Page";
import { Skeleton } from "@/components/ui/Skeleton";

/** An old address of the renter's page, kept for links already sent. */
export default function MyContractsRedirect() {
  const router = useRouter();

  useEffect(() => {
    router.replace("/client");
  }, [router]);

  return (
    <Page className="space-y-3">
      <Skeleton className="h-44" />
      <Skeleton className="h-64" />
    </Page>
  );
}
