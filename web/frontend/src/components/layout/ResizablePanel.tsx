import type { ReactNode } from "react";

export function ResizablePanel({ children, height }: { children: ReactNode; height: number }) {
  return (
    <section className="resizable-panel" style={{ height }}>
      {children}
    </section>
  );
}
