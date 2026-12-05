import { useCallback, useState } from "react";

export function useConfirmDelete<TId = string>(opts: {
  onDelete: (id: TId) => Promise<void> | void;
}) {
  const [pendingId, setPendingId] = useState<TId | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const requestDelete = useCallback((id: TId) => {
    setPendingId(id);
  }, []);

  const cancel = useCallback(() => {
    if (!isDeleting) setPendingId(null);
  }, [isDeleting]);

  const confirm = useCallback(async () => {
    if (pendingId === null) return;
    setIsDeleting(true);
    try {
      await opts.onDelete(pendingId);
      setPendingId(null);
    } finally {
      setIsDeleting(false);
    }
  }, [opts, pendingId]);

  return {
    requestDelete,
    confirm,
    cancel,
    isOpen: pendingId !== null,
    isDeleting,
    pendingId,
  };
}
