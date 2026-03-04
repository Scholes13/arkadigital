"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Plus, Video } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Progress } from "@/components/ui/progress";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { MoreHorizontal, Pencil, Trash2 } from "lucide-react";
import { useVideoGenAccounts, createVideoGenAccount, deleteVideoGenAccount } from "@/hooks/use-videogen";
import { formatCurrency } from "@/lib/utils";
import type { VideoGenAccount } from "@/types";

const PROVIDERS = ["kling", "sora", "veo", "pika", "runway", "luma", "seedance", "wan", "hailuo"] as const;
const ACCESS_LAYERS = ["api", "oauth", "playwright"] as const;
const ACCOUNT_TYPES = ["api_key", "api_ppu", "api_byoa", "oauth_sub", "playwright_free", "playwright_paid"] as const;
const QUALITY_TIERS = ["premium", "standard", "budget"] as const;

const PROVIDER_COLORS: Record<string, string> = {
  kling: "bg-teal-500/20 text-teal-400", sora: "bg-violet-500/20 text-violet-400",
  veo: "bg-blue-500/20 text-blue-400", runway: "bg-orange-500/20 text-orange-400",
  pika: "bg-rose-500/20 text-rose-400", luma: "bg-purple-500/20 text-purple-400",
  seedance: "bg-cyan-500/20 text-cyan-400", wan: "bg-red-500/20 text-red-400",
  hailuo: "bg-amber-500/20 text-amber-400",
};

const layerBadge: Record<string, "default" | "secondary" | "warning"> = {
  api: "default", oauth: "secondary", playwright: "warning",
};

export default function VideoGenPage() {
  const { accounts, isLoading, mutate } = useVideoGenAccounts();
  const [formOpen, setFormOpen] = useState(false);
  const [deleting, setDeleting] = useState<VideoGenAccount | null>(null);
  const [form, setForm] = useState({ provider: "kling" as string, access_layer: "api", account_type: "api_key", account_name: "", credentials: "", quality_tier: "standard", daily_limit: "", monthly_limit: "" });

  const grouped = accounts.reduce<Record<string, VideoGenAccount[]>>((acc, a) => {
    (acc[a.provider] ??= []).push(a);
    return acc;
  }, {});

  async function handleCreate() {
    try {
      await createVideoGenAccount({
        ...form,
        provider: form.provider as any,
        access_layer: form.access_layer as any,
        account_type: form.account_type as any,
        quality_tier: form.quality_tier as any,
        daily_limit: form.daily_limit ? Number(form.daily_limit) : undefined,
        monthly_limit: form.monthly_limit ? Number(form.monthly_limit) : undefined,
      });
      toast.success("Account created");
      setFormOpen(false);
      setForm({ provider: "kling", access_layer: "api", account_type: "api_key", account_name: "", credentials: "", quality_tier: "standard", daily_limit: "", monthly_limit: "" });
      mutate();
    } catch { toast.error("Failed to create account"); }
  }

  async function handleDelete() {
    if (!deleting) return;
    try { await deleteVideoGenAccount(deleting.id); toast.success("Account deleted"); mutate(); }
    catch { toast.error("Failed to delete"); }
    finally { setDeleting(null); }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-bold">Video Generation</h1>
          <Badge variant="secondary">{accounts.length} accounts</Badge>
        </div>
        <Button onClick={() => setFormOpen(true)}><Plus className="mr-2 h-4 w-4" /> Add Account</Button>
      </div>

      <Tabs defaultValue="overview">
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="accounts">Accounts</TabsTrigger>
        </TabsList>

        <TabsContent value="overview" className="mt-4">
          {isLoading ? (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-32" />)}
            </div>
          ) : Object.keys(grouped).length === 0 ? (
            <p className="py-12 text-center text-sm text-muted-foreground">No providers configured</p>
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {Object.entries(grouped).map(([provider, accts]) => {
                const totalCredits = accts.reduce((s, a) => s + a.credit_balance, 0);
                const activeCount = accts.filter((a) => a.status === "active").length;
                return (
                  <Card key={provider}>
                    <CardHeader className="pb-2">
                      <CardTitle className="flex items-center justify-between text-base">
                        <span className="flex items-center gap-2 capitalize">
                          <Video className="h-4 w-4" /> {provider}
                        </span>
                        {activeCount > 0 && <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse-dot" />}
                      </CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-2">
                      <div className="flex justify-between text-sm">
                        <span className="text-muted-foreground">{accts.length} accounts</span>
                        <span className="font-mono">{formatCurrency(totalCredits)}</span>
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {Array.from(new Set(accts.map((a) => a.access_layer))).map((l) => (
                          <Badge key={l} variant="outline" className="text-[10px] capitalize">{l}</Badge>
                        ))}
                      </div>
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )}
        </TabsContent>

        <TabsContent value="accounts" className="mt-4">
          {isLoading ? (
            <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-14" />)}</div>
          ) : accounts.length === 0 ? (
            <p className="py-12 text-center text-sm text-muted-foreground">No accounts yet</p>
          ) : (
            <div className="overflow-x-auto rounded-md border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Provider</TableHead>
                    <TableHead>Account</TableHead>
                    <TableHead>Layer</TableHead>
                    <TableHead>Tier</TableHead>
                    <TableHead>Credits</TableHead>
                    <TableHead>Daily</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="w-10" />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {accounts.map((a) => (
                    <TableRow key={a.id}>
                      <TableCell><Badge className={PROVIDER_COLORS[a.provider] ?? ""} variant="outline">{a.provider}</Badge></TableCell>
                      <TableCell className="font-medium">{a.account_name}</TableCell>
                      <TableCell><Badge variant={layerBadge[a.access_layer] ?? "secondary"} className="capitalize text-xs">{a.access_layer}</Badge></TableCell>
                      <TableCell className="capitalize text-sm">{a.quality_tier}</TableCell>
                      <TableCell className="font-mono text-sm">{formatCurrency(a.credit_balance)}</TableCell>
                      <TableCell>
                        {a.daily_limit ? (
                          <div className="space-y-1">
                            <Progress value={(a.daily_used / a.daily_limit) * 100} className="h-1.5 w-20" />
                            <span className="text-[10px] text-muted-foreground">{a.daily_used.toFixed(1)}/{a.daily_limit}</span>
                          </div>
                        ) : <span className="text-xs text-muted-foreground">—</span>}
                      </TableCell>
                      <TableCell><Badge variant={a.status === "active" ? "success" : "destructive"}>{a.status}</Badge></TableCell>
                      <TableCell>
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild><Button variant="ghost" size="icon" className="h-8 w-8"><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
                          <DropdownMenuContent align="end">
                            <DropdownMenuItem className="text-destructive" onClick={() => setDeleting(a)}><Trash2 className="mr-2 h-4 w-4" /> Delete</DropdownMenuItem>
                          </DropdownMenuContent>
                        </DropdownMenu>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </TabsContent>
      </Tabs>

      {/* Add Account Sheet */}
      <Sheet open={formOpen} onOpenChange={setFormOpen}>
        <SheetContent>
          <SheetHeader><SheetTitle>Add Video Gen Account</SheetTitle></SheetHeader>
          <div className="mt-6 space-y-4">
            <div className="space-y-2">
              <Label>Provider</Label>
              <Select value={form.provider} onValueChange={(v) => setForm({ ...form, provider: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>{PROVIDERS.map((p) => <SelectItem key={p} value={p} className="capitalize">{p}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label>Access Layer</Label>
              <Select value={form.access_layer} onValueChange={(v) => setForm({ ...form, access_layer: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>{ACCESS_LAYERS.map((l) => <SelectItem key={l} value={l} className="capitalize">{l}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label>Account Type</Label>
              <Select value={form.account_type} onValueChange={(v) => setForm({ ...form, account_type: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>{ACCOUNT_TYPES.map((t) => <SelectItem key={t} value={t}>{t.replace(/_/g, " ").toUpperCase()}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="space-y-2"><Label>Account Name</Label><Input value={form.account_name} onChange={(e) => setForm({ ...form, account_name: e.target.value })} placeholder="e.g. Main API" /></div>
            <div className="space-y-2"><Label>Credentials</Label><Input type="password" value={form.credentials} onChange={(e) => setForm({ ...form, credentials: e.target.value })} placeholder="API key or token" /></div>
            <div className="space-y-2">
              <Label>Quality Tier</Label>
              <Select value={form.quality_tier} onValueChange={(v) => setForm({ ...form, quality_tier: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>{QUALITY_TIERS.map((t) => <SelectItem key={t} value={t} className="capitalize">{t}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-2"><Label>Daily Limit</Label><Input type="number" value={form.daily_limit} onChange={(e) => setForm({ ...form, daily_limit: e.target.value })} placeholder="$" /></div>
              <div className="space-y-2"><Label>Monthly Limit</Label><Input type="number" value={form.monthly_limit} onChange={(e) => setForm({ ...form, monthly_limit: e.target.value })} placeholder="$" /></div>
            </div>
            <Button className="w-full" onClick={handleCreate}>Add Account</Button>
          </div>
        </SheetContent>
      </Sheet>

      <Dialog open={!!deleting} onOpenChange={() => setDeleting(null)}>
        <DialogContent>
          <DialogHeader><DialogTitle>Delete Account</DialogTitle></DialogHeader>
          <p className="text-sm text-muted-foreground">Delete <strong>{deleting?.account_name}</strong>?</p>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDeleting(null)}>Cancel</Button>
            <Button variant="destructive" onClick={handleDelete}>Delete</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
