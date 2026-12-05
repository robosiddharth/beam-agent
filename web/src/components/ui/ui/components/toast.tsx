import { cn } from "@/lib/utils";
import type { ToastState, ToastType } from "../../hooks/use-toast";

export interface ToastProps {
  toast?: ToastState | null;
  message?: string;
  variant?: ToastType | "default" | "warning" | "info";
  onDismiss?: () => void;
  className?: string;
}

const TOAST_CLASSES: Record<string, string> = {
  default: "border-border bg-background text-foreground",
  info: "border-border bg-background text-foreground",
  success: "border-emerald-500/40 bg-emerald-950/90 text-emerald-100",
  warning: "border-amber-500/40 bg-amber-950/90 text-amber-100",
  error: "border-red-500/40 bg-red-950/90 text-red-100",
};

export function Toast({ toast, message, variant, onDismiss, className }: ToastProps) {
  const resolvedMessage = message ?? toast?.message;
  if (!resolvedMessage) return null;
  const resolvedVariant = variant ?? toast?.type ?? "default";
  return (
    <div
      role="status"
      className={cn(
        "fixed bottom-4 right-4 z-50 flex items-center gap-2 rounded-md border px-3.5 py-2 text-xs shadow-lg",
        TOAST_CLASSES[resolvedVariant] ?? TOAST_CLASSES.default,
        className,
      )}
    >
      <span>{resolvedMessage}</span>
      {onDismiss ? (
        <button type="button" onClick={onDismiss} className="ml-1 opacity-70 hover:opacity-100 cursor-pointer">
          ×
        </button>
      ) : null}
    </div>
  );
}
