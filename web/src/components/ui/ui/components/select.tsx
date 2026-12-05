import * as React from "react";
import { cn } from "@/lib/utils";

export interface SelectProps extends Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "onChange"> {
  value?: string;
  onValueChange?: (value: string) => void;
  onChange?: React.ChangeEventHandler<HTMLSelectElement>;
  placeholder?: string;
}

export function Select({
  className,
  value,
  onValueChange,
  onChange,
  children,
  ...props
}: SelectProps) {
  return (
    <select
      value={value}
      onChange={(e) => {
        onChange?.(e);
        onValueChange?.(e.target.value);
      }}
      className={cn(
        "flex h-9 w-full rounded-md border border-input bg-background px-2.5 py-1 text-xs text-foreground shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export type SelectOptionProps = React.OptionHTMLAttributes<HTMLOptionElement>;

export function SelectOption(props: SelectOptionProps) {
  return <option {...props} />;
}
