import React, { useEffect, useState } from 'react';

export type ToastType = 'success' | 'error' | 'warning' | 'info';

export interface ToastItem {
  id: string;
  type: ToastType;
  message: string;
  duration?: number;
}

interface ToastProps {
  toast: ToastItem;
  onRemove: (id: string) => void;
}

const typeStyles: Record<ToastType, string> = {
  success: 'bg-green-50 text-green-800 border-green-200',
  error: 'bg-red-50 text-red-800 border-red-200',
  warning: 'bg-yellow-50 text-yellow-800 border-yellow-200',
  info: 'bg-blue-50 text-blue-800 border-blue-200',
};

const typeIcons: Record<ToastType, string> = {
  success: '✓',
  error: '✕',
  warning: '⚠',
  info: 'ℹ',
};

const ToastItemComponent: React.FC<ToastProps> = ({ toast, onRemove }) => {
  const [progress, setProgress] = useState(100);
  const duration = toast.duration ?? 5000;

  useEffect(() => {
    const start = Date.now();
    const timer = setInterval(() => {
      const elapsed = Date.now() - start;
      const remaining = Math.max(0, 100 - (elapsed / duration) * 100);
      setProgress(remaining);
      if (remaining <= 0) {
        clearInterval(timer);
        onRemove(toast.id);
      }
    }, 50);
    return () => clearInterval(timer);
  }, [toast.id, duration, onRemove]);

  return (
    <div
      className={`relative flex items-center gap-3 px-4 py-3 rounded-lg border shadow-lg min-w-[280px] max-w-md overflow-hidden ${typeStyles[toast.type]}`}
      role="alert"
    >
      <span className="flex-shrink-0 w-5 h-5 flex items-center justify-center font-bold text-sm">
        {typeIcons[toast.type]}
      </span>
      <span className="text-sm font-medium">{toast.message}</span>
      <button
        onClick={() => onRemove(toast.id)}
        className="ml-auto flex-shrink-0 text-current opacity-60 hover:opacity-100"
        aria-label="Close"
      >
        ✕
      </button>
      <div
        className="absolute bottom-0 left-0 h-0.5 bg-current opacity-30 transition-none"
        style={{ width: `${progress}%` }}
      />
    </div>
  );
};

interface ToastContainerProps {
  toasts: ToastItem[];
  onRemove: (id: string) => void;
}

export const ToastContainer: React.FC<ToastContainerProps> = ({
  toasts,
  onRemove,
}) => {
  if (toasts.length === 0) return null;

  return (
    <div className="fixed top-4 right-4 z-[100] flex flex-col gap-2">
      {toasts.map((toast) => (
        <ToastItemComponent key={toast.id} toast={toast} onRemove={onRemove} />
      ))}
    </div>
  );
};

// Global toast state manager (simple singleton for use outside React tree)
let toastListeners: ((toasts: ToastItem[]) => void)[] = [];
let globalToasts: ToastItem[] = [];

function notifyListeners() {
  toastListeners.forEach((cb) => cb([...globalToasts]));
}

export function addToast(
  message: string,
  type: ToastType = 'info',
  duration?: number,
): string {
  const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
  globalToasts.push({ id, type, message, duration });
  notifyListeners();
  return id;
}

export function removeToast(id: string): void {
  globalToasts = globalToasts.filter((t) => t.id !== id);
  notifyListeners();
}

export function subscribeToasts(cb: (toasts: ToastItem[]) => void): () => void {
  toastListeners.push(cb);
  cb([...globalToasts]);
  return () => {
    toastListeners = toastListeners.filter((l) => l !== cb);
  };
}

// Convenience helpers
export const toast = {
  success: (message: string, duration?: number) =>
    addToast(message, 'success', duration),
  error: (message: string, duration?: number) =>
    addToast(message, 'error', duration),
  warning: (message: string, duration?: number) =>
    addToast(message, 'warning', duration),
  info: (message: string, duration?: number) =>
    addToast(message, 'info', duration),
};

export default ToastContainer;
