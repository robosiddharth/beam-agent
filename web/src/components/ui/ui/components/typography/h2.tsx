import * as React from "react";
import { cn } from "@/lib/utils";

export interface H2Props extends React.HTMLAttributes<HTMLHeadingElement> {
  variant?: string;
  mondwest?: boolean;
}

export function H2({ className, variant, mondwest, ...props }: H2Props) {
  return (
    <h2
      data-variant={variant}
      className={cn("text-base font-semibold tracking-tight", mondwest && "font-mondwest", className)}
      {...props}
    />
  );
}
