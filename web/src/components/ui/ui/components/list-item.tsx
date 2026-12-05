import * as React from "react";
import { cn } from "@/lib/utils";

export interface ListItemProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  active?: boolean;
}

export const ListItem = React.forwardRef<HTMLButtonElement, ListItemProps>(
  ({ className, active, type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(
        "flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-xs transition-colors hover:bg-accent hover:text-accent-foreground cursor-pointer",
        active && "bg-accent text-accent-foreground",
        className,
      )}
      {...props}
    />
  ),
);
ListItem.displayName = "ListItem";
