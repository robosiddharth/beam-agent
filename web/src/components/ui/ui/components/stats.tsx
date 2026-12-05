import * as React from "react";
import { cn } from "@/lib/utils";

export interface StatItem {
  label: React.ReactNode;
  value: React.ReactNode;
  hint?: React.ReactNode;
}

export interface StatsProps {
  items: readonly StatItem[];
  className?: string;
}

export function Stats({ items, className }: StatsProps) {
  return (
    <div className={cn("grid gap-3 sm:grid-cols-2 lg:grid-cols-4", className)}>
      {items.map((item, idx) => (
        <div key={idx} className="rounded-lg border border-border bg-card p-3">
          <div className="text-[0.6875rem] text-muted-foreground">{item.label}</div>
          <div className="mt-1 text-lg font-semibold tracking-tight">{item.value}</div>
          {item.hint ? <div className="mt-0.5 text-[0.6875rem] text-muted-foreground">{item.hint}</div> : null}
        </div>
      ))}
    </div>
  );
}
