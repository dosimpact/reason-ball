"use client";

import { createContext, useContext, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

const Slot = createContext<HTMLDivElement | null>(null);
const SetSlot = createContext<((node: HTMLDivElement | null) => void) | undefined>(undefined);

export function SidebarSlotProvider({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<HTMLDivElement | null>(null);
  return <SetSlot.Provider value={setTarget}><Slot.Provider value={target}>{children}</Slot.Provider></SetSlot.Provider>;
}

export function SidebarOutlet() {
  const setTarget = useContext(SetSlot);
  return <div ref={setTarget} className="shrink-0 empty:hidden group-data-[collapsible=icon]:hidden" />;
}

export function SidebarSlot({ children }: { children: ReactNode }) {
  const target = useContext(Slot);
  return target && createPortal(children, target);
}
