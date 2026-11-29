"use client";

import { Input as InputPrimitive } from "@base-ui/react/input";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function Input({ className, ...props }: Omit<InputPrimitive.Props, "className"> & { className?: string }) {
  return <InputPrimitive data-slot="input" className={cn("form-control h-11 px-3 text-base sm:text-sm", className)} {...props} />;
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return <textarea data-slot="textarea" className={cn("form-control min-h-24 px-3 py-2 text-base sm:text-sm", className)} {...props} />;
}
