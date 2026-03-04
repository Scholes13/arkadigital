"use client";

import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { toast } from "sonner";
import { Loader2 } from "lucide-react";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { createAccount, updateAccount } from "@/hooks/use-accounts";
import { useNiches } from "@/hooks/use-niches";
import type { Account } from "@/types";

const schema = z.object({
  platform: z.enum(["tiktok", "youtube", "instagram", "facebook"]),
  username: z.string().min(1, "Username is required"),
  credentials: z.string().min(1, "Credentials are required"),
  niche_id: z.number().nullable().optional(),
  status: z.string(),
});

type FormData = z.infer<typeof schema>;

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  account?: Account | null;
  onSuccess: () => void;
}

export function AccountForm({ open, onOpenChange, account, onSuccess }: Props) {
  const { niches } = useNiches();
  const isEdit = !!account;

  const { register, handleSubmit, reset, setValue, watch, formState: { errors, isSubmitting } } = useForm<FormData>({
    resolver: zodResolver(schema),
    defaultValues: { platform: "tiktok", username: "", credentials: "", niche_id: null, status: "active" },
  });

  useEffect(() => {
    if (account) {
      reset({
        platform: account.platform,
        username: account.username,
        credentials: "",
        niche_id: account.niche_id,
        status: account.status,
      });
    } else {
      reset({ platform: "tiktok", username: "", credentials: "", niche_id: null, status: "active" });
    }
  }, [account, reset]);

  async function onSubmit(data: FormData) {
    try {
      if (isEdit && account) {
        const payload: Record<string, unknown> = { ...data };
        if (!data.credentials) delete payload.credentials;
        await updateAccount(account.id, payload);
        toast.success("Account updated");
      } else {
        await createAccount(data);
        toast.success("Account created");
      }
      onOpenChange(false);
      onSuccess();
    } catch {
      toast.error(isEdit ? "Failed to update account" : "Failed to create account");
    }
  }

  const status = watch("status");

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent>
        <SheetHeader>
          <SheetTitle>{isEdit ? "Edit Account" : "Add Account"}</SheetTitle>
        </SheetHeader>
        <form onSubmit={handleSubmit(onSubmit)} className="mt-6 space-y-5">
          <div className="space-y-2">
            <Label>Platform</Label>
            <Select value={watch("platform")} onValueChange={(v) => setValue("platform", v as FormData["platform"])}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="tiktok">TikTok</SelectItem>
                <SelectItem value="youtube">YouTube</SelectItem>
                <SelectItem value="instagram">Instagram</SelectItem>
                <SelectItem value="facebook">Facebook</SelectItem>
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-2">
            <Label>Username</Label>
            <Input {...register("username")} placeholder="@username" />
            {errors.username && <p className="text-xs text-destructive">{errors.username.message}</p>}
          </div>

          <div className="space-y-2">
            <Label>Credentials</Label>
            <Input {...register("credentials")} type="password" placeholder={isEdit ? "Leave empty to keep current" : "API key or token"} />
            {errors.credentials && !isEdit && <p className="text-xs text-destructive">{errors.credentials.message}</p>}
          </div>

          <div className="space-y-2">
            <Label>Niche</Label>
            <Select
              value={watch("niche_id")?.toString() ?? "none"}
              onValueChange={(v) => setValue("niche_id", v === "none" ? null : Number(v))}
            >
              <SelectTrigger><SelectValue placeholder="Select niche" /></SelectTrigger>
              <SelectContent>
                <SelectItem value="none">No niche</SelectItem>
                {niches.map((n) => (
                  <SelectItem key={n.id} value={n.id.toString()}>{n.name}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="flex items-center justify-between">
            <Label>Active</Label>
            <Switch checked={status === "active"} onCheckedChange={(c) => setValue("status", c ? "active" : "inactive")} />
          </div>

          <Button type="submit" className="w-full" disabled={isSubmitting}>
            {isSubmitting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {isEdit ? "Update Account" : "Add Account"}
          </Button>
        </form>
      </SheetContent>
    </Sheet>
  );
}
