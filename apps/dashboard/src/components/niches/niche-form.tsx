"use client";

import { useEffect, useState, type KeyboardEvent } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Loader2, X } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { createNiche, updateNiche } from "@/hooks/use-niches";
import type { Niche } from "@/types";

const schema = z.object({
  name: z.string().min(1, "Name is required"),
});

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  niche?: Niche | null;
  onSuccess: () => void;
}

export function NicheForm({ open, onOpenChange, niche, onSuccess }: Props) {
  const isEdit = !!niche;
  const [keywords, setKeywords] = useState<string[]>([]);
  const [keywordInput, setKeywordInput] = useState("");
  const [watchlist, setWatchlist] = useState("");

  const { register, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm({
    resolver: zodResolver(schema),
    defaultValues: { name: "" },
  });

  useEffect(() => {
    if (niche) {
      reset({ name: niche.name });
      setKeywords(niche.keywords ?? []);
      setWatchlist((niche.watchlist_channels ?? []).join("\n"));
    } else {
      reset({ name: "" });
      setKeywords([]);
      setWatchlist("");
    }
  }, [niche, reset]);

  function handleKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") {
      e.preventDefault();
      const val = keywordInput.trim();
      if (val && !keywords.includes(val)) {
        setKeywords((prev) => [...prev, val]);
        setKeywordInput("");
      }
    }
  }

  function removeKeyword(kw: string) {
    setKeywords((prev) => prev.filter((k) => k !== kw));
  }

  async function onSubmit(data: { name: string }) {
    const channels = watchlist.split("\n").map((s) => s.trim()).filter(Boolean);
    const payload = { ...data, keywords, watchlist_channels: channels };

    try {
      if (isEdit && niche) {
        await updateNiche(niche.id, payload);
        toast.success("Niche updated");
      } else {
        await createNiche(payload);
        toast.success("Niche created");
      }
      onOpenChange(false);
      onSuccess();
    } catch {
      toast.error(isEdit ? "Failed to update niche" : "Failed to create niche");
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{isEdit ? "Edit Niche" : "Create Niche"}</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
          <div className="space-y-2">
            <Label>Name</Label>
            <Input {...register("name")} placeholder="e.g. Gaming Highlights" />
            {errors.name && <p className="text-xs text-destructive">{errors.name.message}</p>}
          </div>

          <div className="space-y-2">
            <Label>Keywords</Label>
            <Input
              value={keywordInput}
              onChange={(e) => setKeywordInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Type and press Enter"
            />
            {keywords.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {keywords.map((kw) => (
                  <Badge key={kw} variant="secondary" className="gap-1">
                    {kw}
                    <button type="button" onClick={() => removeKeyword(kw)} className="ml-0.5 hover:text-destructive">
                      <X className="h-3 w-3" />
                    </button>
                  </Badge>
                ))}
              </div>
            )}
          </div>

          <div className="space-y-2">
            <Label>Watchlist Channels</Label>
            <Textarea
              value={watchlist}
              onChange={(e) => setWatchlist(e.target.value)}
              placeholder="One channel URL per line"
              rows={3}
            />
          </div>

          <Button type="submit" className="w-full" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {isEdit ? "Update Niche" : "Create Niche"}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
