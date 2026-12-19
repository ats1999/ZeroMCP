import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { Card } from "@/components/ui/card";

export function StatCard({
  label,
  value,
  hint,
  icon: Icon,
  accent = "violet",
  className,
}: {
  label: string;
  value: string;
  hint?: string;
  icon: LucideIcon;
  accent?: "violet" | "cyan" | "emerald" | "amber";
  className?: string;
}) {
  const tones: Record<string, string> = {
    violet: "bg-violet-50 text-violet-600 border-violet-100",
    cyan: "bg-cyan-50 text-cyan-600 border-cyan-100",
    emerald: "bg-emerald-50 text-emerald-600 border-emerald-100",
    amber: "bg-amber-50 text-amber-600 border-amber-100",
  };
  return (
    <Card className={cn("group relative overflow-hidden p-5", className)}>
      <div className="flex items-start justify-between gap-4">
        <div className="space-y-2">
          <p className="text-xs font-medium text-muted-foreground">{label}</p>
          <p className="text-[26px] font-semibold tracking-tight text-foreground">{value}</p>
          {hint ? <p className="text-[11px] leading-relaxed text-muted-foreground">{hint}</p> : null}
        </div>
        <div className={cn("flex h-9 w-9 items-center justify-center rounded-lg border", tones[accent])}>
          <Icon className="h-4 w-4" />
        </div>
      </div>
      <div className="pointer-events-none absolute -bottom-8 -right-8 h-24 w-24 rounded-full bg-gradient-to-br from-primary/5 to-transparent opacity-0 transition-opacity group-hover:opacity-100" />
    </Card>
  );
}
