import * as React from "react";
import { cn } from "@/lib/utils";

export interface ButtonProps extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "prefix"> {
  variant?: "default" | "primary" | "secondary" | "outline" | "ghost" | "destructive" | "link";
  size?: "default" | "xs" | "sm" | "md" | "lg" | "icon";
  ghost?: boolean;
  outlined?: boolean;
  destructive?: boolean;
  prefix?: React.ReactNode;
  suffix?: React.ReactNode;
  asChild?: boolean;
}

const VARIANT_CLASSES: Record<NonNullable<ButtonProps["variant"]>, string> = {
  default: "bg-primary text-primary-foreground hover:opacity-90",
  primary: "bg-primary text-primary-foreground hover:opacity-90",
  secondary: "bg-secondary text-secondary-foreground hover:bg-secondary/80",
  outline: "border border-border bg-transparent hover:bg-accent hover:text-accent-foreground",
  ghost: "bg-transparent hover:bg-accent hover:text-accent-foreground",
  destructive: "bg-destructive text-destructive-foreground hover:opacity-90",
  link: "bg-transparent underline-offset-4 hover:underline text-primary",
};

const SIZE_CLASSES: Record<NonNullable<ButtonProps["size"]>, string> = {
  default: "h-9 px-3.5 py-2 text-xs",
  xs: "h-6 px-2 text-[0.6875rem]",
  sm: "h-7 px-2.5 text-xs",
  md: "h-9 px-3.5 text-xs",
  lg: "h-10 px-5 text-sm",
  icon: "h-8 w-8 p-0",
};

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size = "default", ghost, outlined, destructive, prefix, suffix, children, type = "button", ...props }, ref) => {
    const resolvedVariant = variant ?? (destructive ? "destructive" : outlined ? "outline" : ghost ? "ghost" : "default");
    return (
      <button
        ref={ref}
        type={type}
        className={cn(
          "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50 cursor-pointer",
          VARIANT_CLASSES[resolvedVariant],
          SIZE_CLASSES[size],
          className,
        )}
        {...props}
      >
        {prefix}
        {children}
        {suffix}
      </button>
    );
  },
);
Button.displayName = "Button";
