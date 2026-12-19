import { Badge } from "@/components/ui/badge";
import { stateMeta } from "@/lib/utils";
import { cn } from "@/lib/utils";

export function StateBadge({ state, className }: { state: string; className?: string }) {
  const meta = stateMeta(state);
  return (
    <Badge variant="outline" className={cn("gap-1.5 border font-medium", meta.tone, className)}>
      <span className={cn("h-1.5 w-1.5 rounded-full", meta.dot)} />
      {meta.label}
    </Badge>
  );
}
