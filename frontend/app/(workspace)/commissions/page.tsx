import type { Metadata } from "next";
import { ShopeeAttribution } from "@/features/shopee-attribution/ShopeeAttribution";

export const metadata: Metadata = { title: "Comissões" };

export default function CommissionsPage() {
  return <ShopeeAttribution />;
}
