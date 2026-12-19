import { useMemo, useRef, useState } from "react";
import { FileArchive, FileText, Loader2, Plus, UploadCloud } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import type { SkillSummary } from "@/lib/types";
import { cn } from "@/lib/utils";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { CodeBlock } from "@/components/CodeBlock";

export function RegisterSkillDialog({
  onCreated,
  trigger,
}: {
  onCreated?: (skill: SkillSummary) => void;
  trigger?: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState("compose");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [version, setVersion] = useState("1.0.0");
  const [tags, setTags] = useState("");
  const [author, setAuthor] = useState("");
  const [content, setContent] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const nameValid = /^[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?$/.test(name);
  const canSubmit = nameValid && description.trim().length > 0 && content.trim().length > 0;

  const skillMd = useMemo(() => {
    const parsedTags = tags
      .split(",")
      .map((tag) => tag.trim().toLowerCase())
      .filter(Boolean);
    return [
      "---",
      `name: ${JSON.stringify(name)}`,
      `description: ${JSON.stringify(description)}`,
      `version: ${JSON.stringify(version || "1.0.0")}`,
      `tags: ${JSON.stringify(parsedTags)}`,
      ...(author.trim() ? [`author: ${JSON.stringify(author.trim())}`] : []),
      "---",
      "",
      content.trim(),
      "",
    ].join("\n");
  }, [name, description, version, tags, author, content]);

  const reset = () => {
    setName("");
    setDescription("");
    setVersion("1.0.0");
    setTags("");
    setAuthor("");
    setContent("");
    setFile(null);
    setTab("compose");
  };

  const submitCompose = async () => {
    if (!canSubmit) return;
    setSubmitting(true);
    try {
      const result = await api.registerSkill(skillMd);
      toast.success(result.created ? "Skill registered" : "Skill updated", {
        description: `${result.skill.name} v${result.skill.version} is ready for hybrid search.`,
      });
      onCreated?.(result.skill);
      setOpen(false);
      reset();
    } catch (error) {
      toast.error("Registration failed", {
        description: error instanceof Error ? error.message : "Unknown error",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const submitUpload = async () => {
    if (!file) return;
    setSubmitting(true);
    try {
      const result = await api.uploadSkill(file);
      toast.success(result.created ? "Bundle registered" : "Skill updated", {
        description: `${result.skill.name} v${result.skill.version} is ready.`,
      });
      onCreated?.(result.skill);
      setOpen(false);
      reset();
    } catch (error) {
      toast.error("Upload failed", {
        description: error instanceof Error ? error.message : "Unknown error",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const pickFile = (selected: File | null) => {
    if (!selected) return;
    const lower = selected.name.toLowerCase();
    if (!lower.endsWith(".md") && !lower.endsWith(".zip")) {
      toast.error("Unsupported file", { description: "Upload SKILL.md or a ZIP bundle." });
      return;
    }
    setFile(selected);
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        setOpen(value);
        if (!value) reset();
      }}
    >
      <DialogTrigger asChild>
        {trigger ?? (
          <Button size="sm">
            <Plus className="h-3.5 w-3.5" />
            Register skill
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Register a skill</DialogTitle>
          <DialogDescription>
            Every skill follows the SKILL.md pattern: YAML frontmatter plus instructions. Pure
            deterministic skills can be compiled into tools.
          </DialogDescription>
        </DialogHeader>

        <Tabs value={tab} onValueChange={setTab}>
          <TabsList className="w-full">
            <TabsTrigger value="compose" className="flex-1">
              Compose
            </TabsTrigger>
            <TabsTrigger value="upload" className="flex-1">
              Upload bundle
            </TabsTrigger>
          </TabsList>

          <TabsContent value="compose" className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="skill-name">Name</Label>
                <Input
                  id="skill-name"
                  placeholder="invoice-reconciler"
                  value={name}
                  onChange={(event) => setName(event.target.value.toLowerCase().replace(/\s+/g, "-"))}
                />
                <p className={cn("text-[10px]", name && !nameValid ? "text-rose-500" : "text-muted-foreground")}>
                  Lowercase letters, numbers and hyphens.
                </p>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="skill-version">Version</Label>
                <Input
                  id="skill-version"
                  placeholder="1.0.0"
                  value={version}
                  onChange={(event) => setVersion(event.target.value)}
                />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="skill-description">Description</Label>
              <Input
                id="skill-description"
                placeholder="What the skill does and when an agent should use it."
                value={description}
                onChange={(event) => setDescription(event.target.value)}
              />
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="skill-tags">Tags</Label>
                <Input
                  id="skill-tags"
                  placeholder="finance, invoices, extraction"
                  value={tags}
                  onChange={(event) => setTags(event.target.value)}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="skill-author">Author (optional)</Label>
                <Input
                  id="skill-author"
                  placeholder="Your name or team"
                  value={author}
                  onChange={(event) => setAuthor(event.target.value)}
                />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="skill-content">Instructions</Label>
              <Textarea
                id="skill-content"
                className="min-h-[150px] font-mono text-xs"
                placeholder={"# Purpose\n\nExplain the steps, rules and edge cases.\n\nReturn a JSON object with ..."}
                value={content}
                onChange={(event) => setContent(event.target.value)}
              />
              <p className="text-[10px] text-muted-foreground">
                Markdown instructions. Include exact rules and output shape—they improve script generation.
              </p>
            </div>
            {name && content ? (
              <div className="space-y-1.5">
                <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">Preview</p>
                <CodeBlock code={skillMd} language="SKILL.md" maxHeight="10rem" />
              </div>
            ) : null}
            <DialogFooter>
              <Button variant="outline" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button disabled={!canSubmit || submitting} onClick={submitCompose}>
                {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
                Register skill
              </Button>
            </DialogFooter>
          </TabsContent>

          <TabsContent value="upload" className="space-y-4">
            <div
              role="button"
              tabIndex={0}
              onClick={() => fileInput.current?.click()}
              onKeyDown={(event) => event.key === "Enter" && fileInput.current?.click()}
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => {
                event.preventDefault();
                setDragging(false);
                pickFile(event.dataTransfer.files?.[0] ?? null);
              }}
              className={cn(
                "flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-12 text-center transition-colors",
                dragging ? "border-primary bg-primary/5" : "border-border hover:border-violet-300 hover:bg-muted/30",
              )}
            >
              <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-xl border border-border bg-card shadow-sm">
                <UploadCloud className="h-5 w-5 text-muted-foreground" />
              </div>
              <p className="text-sm font-medium">Drop SKILL.md or a ZIP bundle</p>
              <p className="mt-1 text-xs text-muted-foreground">Maximum 10 MB. Supporting files must be UTF-8 text.</p>
              <Input
                ref={fileInput}
                type="file"
                accept=".md,.zip,text/markdown,application/zip"
                className="hidden"
                onChange={(event) => pickFile(event.target.files?.[0] ?? null)}
              />
            </div>
            {file ? (
              <div className="flex items-center gap-3 rounded-lg border border-border bg-muted/30 p-3">
                {file.name.toLowerCase().endsWith(".zip") ? (
                  <FileArchive className="h-5 w-5 text-violet-500" />
                ) : (
                  <FileText className="h-5 w-5 text-violet-500" />
                )}
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium">{file.name}</p>
                  <p className="text-[10px] text-muted-foreground">{(file.size / 1024).toFixed(1)} KB</p>
                </div>
                <Button variant="ghost" size="sm" onClick={() => setFile(null)}>
                  Remove
                </Button>
              </div>
            ) : null}
            <div className="rounded-lg border border-border bg-muted/30 p-3 text-[11px] leading-relaxed text-muted-foreground">
              <p className="font-medium text-foreground">Bundle pattern</p>
              <p className="mt-1">
                A ZIP may contain <span className="font-mono">SKILL.md</span> plus folders such as{" "}
                <span className="font-mono">scripts/</span>, <span className="font-mono">references/</span> and{" "}
                <span className="font-mono">templates/</span>. The archive hash becomes the skill version hash.
              </p>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button disabled={!file || submitting} onClick={submitUpload}>
                {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <UploadCloud className="h-3.5 w-3.5" />}
                Register bundle
              </Button>
            </DialogFooter>
          </TabsContent>
        </Tabs>
      </DialogContent>
    </Dialog>
  );
}
