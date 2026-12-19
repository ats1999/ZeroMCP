import { Toaster as Sonner } from "sonner";

export function Toaster() {
  return (
    <Sonner
      theme="light"
      position="bottom-right"
      toastOptions={{
        className: "!rounded-xl !border-border !bg-card !text-foreground !shadow-xl",
      }}
    />
  );
}
