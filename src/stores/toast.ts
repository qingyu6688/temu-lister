import { create } from "zustand";

import { messageOf } from "@/utils/errors";

const INFO_DURATION_MS = 3000;
const ERROR_DURATION_MS = 7000;

interface Toast {
  id: number;
  tone: "info" | "error";
  text: string;
}

interface ToastState {
  toasts: Toast[];
  dismiss: (id: number) => void;
}

export const useToastStore = create<ToastState>((set) => ({
  toasts: [],
  dismiss: (id) => set((state) => ({ toasts: state.toasts.filter((t) => t.id !== id) })),
}));

let nextId = 1;

function show(tone: Toast["tone"], text: string) {
  const id = nextId++;
  useToastStore.setState((state) => ({ toasts: [...state.toasts, { id, tone, text }] }));
  setTimeout(
    () => useToastStore.getState().dismiss(id),
    tone === "error" ? ERROR_DURATION_MS : INFO_DURATION_MS,
  );
}

export const showInfo = (text: string) => show("info", text);
export const showError = (error: unknown) => show("error", messageOf(error));
