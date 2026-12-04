import type { ConfigSummary, DestinationSummary } from "@/shared/contracts/user-config";

export type AvailableSource = { url: string; label: string };
export type NvidiaCatalog = { models: Record<string, string>; primary: string; secondary: string };
export type SettingsSection = "destinations" | "sources" | "affiliates";
export type SettingsData = {
  configs: ConfigSummary[];
  destinations: DestinationSummary[];
  sources: AvailableSource[];
};
export type { DestinationInput } from "@/shared/contracts/user-config";
export type ShopeeDebugDecision =
  | "eligible" | "invalid_product" | "invalid_price" | "price_range"
  | "invalid_discount" | "below_discount" | "duplicate" | "poll_limit";

export type ShopeeDebugRun = {
  observed_at: string;
  keyword: string;
  minimum_discount: number;
  matching_destinations: number;
  provider_error: boolean;
  items: {
    title: string | null;
    price_min: string | null;
    price_max: string | null;
    discount: string | null;
    url: string | null;
    decision: ShopeeDebugDecision;
  }[];
};
