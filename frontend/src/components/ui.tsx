// Small shadcn-style primitives: Radix behaviour, cva variants, Tailwind styling.
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { clsx, type ClassValue } from "clsx";
import { Loader2, X } from "lucide-react";
import type { ButtonHTMLAttributes, HTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { twMerge } from "tailwind-merge";

export const cn = (...inputs: ClassValue[]) => twMerge(clsx(inputs));

const button = cva(
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-colors disabled:opacity-50 disabled:pointer-events-none",
  {
    variants: {
      variant: {
        primary: "bg-accent text-accent-ink hover:brightness-110",
        secondary: "border bg-raised text-text hover:border-accent",
        ghost: "text-muted hover:bg-raised hover:text-text",
        danger: "border border-bad text-bad hover:bg-bad/10",
      },
      size: { sm: "h-7 px-2.5 text-xs", md: "h-9 px-3.5", icon: "h-8 w-8" },
    },
    defaultVariants: { variant: "secondary", size: "md" },
  },
);

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof button> & { asChild?: boolean; busy?: boolean };

export function Button({ className, variant, size, asChild, busy, children, disabled, type = "button", ...props }: ButtonProps) {
  const Component = asChild ? Slot : "button";
  return (
    <Component className={cn(button({ variant, size }), className)} disabled={disabled || busy} type={asChild ? undefined : type} {...props}>
      {asChild ? children : (<>{busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}{children}</>)}
    </Component>
  );
}

const field = "w-full rounded-md border bg-bg px-2.5 text-text placeholder:text-muted/70";
export const Input = ({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) => <input className={cn(field, "h-9", className)} {...props} />;
export const Textarea = ({ className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) => (
  <textarea className={cn(field, "py-2 font-mono text-xs", className)} {...props} />
);
export const Select = ({ className, ...props }: SelectHTMLAttributes<HTMLSelectElement>) => <select className={cn(field, "h-9", className)} {...props} />;

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="flex min-w-0 flex-col gap-1">
      <span className="text-xs font-medium text-muted">{label}</span>
      {children}
      {hint && <span className="text-xs text-muted">{hint}</span>}
    </label>
  );
}

export function Card({ title, actions, className, children, ...props }: Omit<HTMLAttributes<HTMLElement>, "title"> & { title?: ReactNode; actions?: ReactNode }) {
  return (
    <section className={cn("min-w-0 rounded-xl border bg-panel p-4", className)} {...props}>
      {(title || actions) && (
        <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">{title}</h2>
          <div className="flex flex-wrap items-center gap-2">{actions}</div>
        </header>
      )}
      {children}
    </section>
  );
}

const tones = {
  neutral: "border-line text-muted",
  ok: "border-ok/40 text-ok",
  warn: "border-warn/40 text-warn",
  bad: "border-bad/40 text-bad",
  info: "border-info/40 text-info",
};
export type Tone = keyof typeof tones;
export const Badge = ({ tone = "neutral", className, children }: { tone?: Tone; className?: string; children: ReactNode }) => (
  <span className={cn("inline-flex items-center rounded border px-1.5 py-px text-[11px] font-medium", tones[tone], className)}>{children}</span>
);

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: readonly T[]; value: T; onChange: (tab: T) => void }) {
  return (
    <div role="tablist" className="mb-3 flex gap-1 overflow-x-auto border-b">
      {tabs.map((tab) => (
        <button key={tab} role="tab" type="button" aria-selected={tab === value} onClick={() => onChange(tab)}
          className={cn("-mb-px border-b-2 px-3 py-1.5 text-sm", tab === value ? "border-accent text-text" : "border-transparent text-muted hover:text-text")}>
          {tab}
        </button>
      ))}
    </div>
  );
}

export function Modal({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-black/60" />
        <DialogPrimitive.Content aria-describedby={undefined}
          className="fixed left-1/2 top-1/2 z-50 max-h-[85vh] w-[min(92vw,34rem)] -translate-x-1/2 -translate-y-1/2 overflow-auto rounded-xl border bg-panel p-5 text-text shadow-2xl">
          <div className="mb-3 flex items-start justify-between gap-3">
            <DialogPrimitive.Title className="text-base font-semibold">{title}</DialogPrimitive.Title>
            <DialogPrimitive.Close aria-label="Close" className="text-muted hover:text-text"><X className="h-4 w-4" /></DialogPrimitive.Close>
          </div>
          {children}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export const Spinner = () => (
  <div className="flex justify-center p-8 text-muted"><Loader2 className="h-6 w-6 animate-spin" aria-label="Loading" /></div>
);
