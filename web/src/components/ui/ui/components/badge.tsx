import * as React from "react";
import { cn } from "@/lib/utils";

export type BadgeTone = "default" | "secondary" | "outline" | "destructive" | "success" | "warning" | "info" | "muted";

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: BadgeTone;
  tone?: string;
}

const BADGE_VARIANTS: Record<string, string> = {
  default: "border-transparent bg-primary/15 text-primary",
  secondary: "border-transparent bg-secondary text-secondary-foreground",
  outline: "border-border text-foreground",
  destructive: "border-transparent bg-destructive/20 text-red-300",
  success: "border-transparent bg-emerald-500/20 text-emerald-300",
  warning: "border-transparent bg-amber-500/20 text-amber-300",
  info: "border-transparent bg-sky-500/20 text-sky-300",
  muted: "border-transparent bg-muted text-muted-foreground",
};

export function Badge({ className, variant, tone, ...props }: BadgeProps) {
  const key = variant ?? tone ?? "default";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 text-[0.6875rem] font-medium leading-none",
        BADGE_VARIANTS[key] ?? BADGE_VARIANTS.default,
        className,
      )}
      {...props}
    />
  );
}
