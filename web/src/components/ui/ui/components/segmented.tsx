import * as React from "react";
import { cn } from "@/lib/utils";

export interface SegmentOption<T extends string = string> {
  value: T;
  label: React.ReactNode;
  disabled?: boolean;
}

export interface SegmentedProps<T extends string = string> {
  value: T;
  onChange: (value: T) => void;
  options: readonly SegmentOption<T>[];
  size?: string;
  className?: string;
}

export function Segmented<T extends string = string>({
  value,
  onChange,
  options,
  className,
}: SegmentedProps<T>) {
  return (
    <div className={cn("inline-flex items-center rounded-md border border-border bg-secondary/40 p-0.5", className)}>
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            disabled={opt.disabled}
            aria-pressed={active}
            onClick={() => onChange(opt.value)}
            className={cn(
              "rounded px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer disabled:opacity-50",
              active ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

export interface FilterGroupProps {
  label?: React.ReactNode;
  className?: string;
  children?: React.ReactNode;
}

export function FilterGroup({ label, className, children }: FilterGroupProps) {
  return (
    <div className={cn("flex items-center gap-2", className)}>
      {label ? <span className="text-xs text-muted-foreground">{label}</span> : null}
      {children}
    </div>
  );
}
