import { useEffect, useState } from "react";
import { Braces, Loader2, Play, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { prettyJson, schemaExample } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { CodeBlock } from "@/components/CodeBlock";

export function InvokeDialog({
  title,
  description,
  inputSchema,
  trigger,
  run,
  defaultInput,
}: {
  title: string;
  description: string;
  inputSchema?: unknown;
  trigger: React.ReactNode;
  run: (input: unknown, agentId?: string) => Promise<unknown>;
  defaultInput?: unknown;
}) {
  const [open, setOpen] = useState(false);
  const [agentId, setAgentId] = useState("my-agent");
  const [input, setInput] = useState(() => prettyJson(defaultInput ?? schemaExample(inputSchema)));
  const [result, setResult] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [runTime, setRunTime] = useState<number | null>(null);

  useEffect(() => {
    if (open) {
      setInput(prettyJson(defaultInput ?? schemaExample(inputSchema)));
      setResult(null);
      setRunTime(null);
    }
  }, [open, inputSchema, defaultInput]);

  const execute = async () => {
    let parsed: unknown;
    try {
      parsed = JSON.parse(input);
    } catch (error) {
      toast.error("Input is not valid JSON", {
        description: error instanceof Error ? error.message : "Check the JSON syntax.",
      });
      return;
    }
    setRunning(true);
    setResult(null);
    const started = performance.now();
    try {
      const response = await run(parsed, agentId.trim() || undefined);
      setResult(prettyJson(response));
      setRunTime(Math.round(performance.now() - started));
      toast.success("Execution completed");
    } catch (error) {
      toast.error("Execution failed", {
        description: error instanceof Error ? error.message : "Unknown error",
      });
      setRunTime(Math.round(performance.now() - started));
    } finally {
      setRunning(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Play className="h-4 w-4 text-primary" />
            {title}
          </DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="agent-id">Agent ID (optional, free-form)</Label>
            <Input
              id="agent-id"
              value={agentId}
              onChange={(event) => setAgentId(event.target.value)}
              placeholder="my-agent"
            />
            <p className="text-[10px] text-muted-foreground">
              Calls are cached with and without this ID, then flushed every 5 minutes.
            </p>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="invoke-input" className="flex items-center gap-1.5">
              <Braces className="h-3 w-3" /> JSON input
            </Label>
            <Textarea
              id="invoke-input"
              value={input}
              onChange={(event) => setInput(event.target.value)}
              className="min-h-[170px] font-mono text-[11px]"
              spellCheck={false}
            />
            <p className="text-[10px] text-muted-foreground">
              File fields use <span className="font-mono">{"{ filename, mime_type, content_base64 }"}</span>.
            </p>
          </div>
          {result ? (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <Label>Result</Label>
                {runTime !== null ? (
                  <span className="text-[10px] text-muted-foreground">Round trip {runTime} ms</span>
                ) : null}
              </div>
              <CodeBlock code={result} language="JSON" maxHeight="18rem" />
            </div>
          ) : null}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setResult(null)} disabled={!result || running}>
            <RotateCcw className="h-3.5 w-3.5" /> Clear result
          </Button>
          <Button onClick={execute} disabled={running}>
            {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
            {running ? "Executing…" : "Execute"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
