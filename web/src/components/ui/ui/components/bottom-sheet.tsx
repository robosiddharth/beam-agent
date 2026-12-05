import * as React from "react";
import { cn } from "@/lib/utils";

export interface BottomSheetProps {
  open: boolean;
  onClose: () => void;
  title?: React.ReactNode;
  backdropDismissLabel?: string;
  children?: React.ReactNode;
  className?: string;
}

export function BottomSheet({
  open,
  onClose,
  title,
  backdropDismissLabel = "Close",
  children,
  className,
}: BottomSheetProps) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/60">
      <button
        type="button"
        aria-label={backdropDismissLabel}
        className="fixed inset-0 cursor-default bg-transparent"
        onClick={onClose}
      />
      <div
        role="dialog"
        aria-modal="true"
        className={cn(
          "relative z-10 w-full max-w-lg rounded-t-xl border border-border bg-background p-4 shadow-xl",
          className,
        )}
      >
        {title ? <div className="mb-3 text-sm font-semibold">{title}</div> : null}
        {children}
      </div>
    </div>
  );
}
