"use client";

import { motion } from "motion/react";
import { createContext, type ReactNode, useCallback, useContext, useMemo, useRef, useState } from "react";

import { Icon, type IconName } from "../components/Icon";
import { Presence, SPRING } from "./motion";

type Tone = "ok" | "warn" | "bad" | "plain";
interface Toast {
  id: number;
  text: string;
  tone: Tone;
}

const ICONS: Record<Tone, IconName> = { ok: "check", warn: "warning", bad: "block", plain: "info" };
const SHOWN_MS = 3200;
const KEPT = 3;

/** Says something briefly at the corner of the page: "Request ID copied". Outside a
    provider (a screen drawn on its own, as in a test) it says nothing. */
const ToastContext = createContext<(text: string, tone?: Tone) => void>(() => undefined);

export function useToast(): (text: string, tone?: Tone) => void {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(0);

  const dismiss = useCallback((id: number) => {
    setToasts((now) => now.filter((toast) => toast.id !== id));
  }, []);
  const toast = useCallback(
    (text: string, tone: Tone = "plain") => {
      const id = ++next.current;
      setToasts((now) => [...now, { id, text, tone }].slice(-KEPT));
      window.setTimeout(() => dismiss(id), SHOWN_MS);
    },
    [dismiss],
  );
  const value = useMemo(() => toast, [toast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toasts" role="region" aria-label="Notifications" aria-live="polite">
        <Presence>
          {toasts.map((item) => (
            <motion.div
              key={item.id}
              layout
              className={`toast toast--${item.tone}`}
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, x: 24, scale: 0.96 }}
              transition={SPRING}
            >
              <Icon name={ICONS[item.tone]} size={16} />
              <span>{item.text}</span>
              <button type="button" className="toast__close" aria-label="Dismiss" onClick={() => dismiss(item.id)}>
                <Icon name="close" size={14} />
              </button>
            </motion.div>
          ))}
        </Presence>
      </div>
    </ToastContext.Provider>
  );
}
