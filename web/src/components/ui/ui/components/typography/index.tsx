import * as React from "react";
import { cn } from "@/lib/utils";

export interface TypographyProps extends React.HTMLAttributes<HTMLElement> {
  variant?: string;
  mondwest?: boolean;
  as?: React.ElementType;
}

export function Typography({ as: Comp = "span", variant, mondwest, className, ...props }: TypographyProps) {
  return (
    <Comp
      data-variant={variant}
      className={cn("text-foreground", mondwest && "font-mondwest", className)}
      {...props}
    />
  );
}
