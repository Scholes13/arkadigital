"use client";

import { useParams, useRouter } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useAccount } from "@/hooks/use-accounts";
import { useJobs } from "@/hooks/use-jobs";
import { useNiches } from "@/hooks/use-niches";
import { formatDate, formatRelativeTime } from "@/lib/utils";

const platformLabels: Record<string, string> = { tiktok: "TikTok", youtube: "YouTube", instagram: "Instagram", facebook: "Facebook" };

export default function AccountDetailPage() {
  const params = useParams();
  const router = useRouter();
  const id = Number(params.id);
  const { account, isLoading } = useAccount(id);
  const { jobs } = useJobs();
  const { niches } = useNiches();

  const accountJobs = jobs.filter((j) => j.account_id === id).slice(0, 10);
  const niche = niches.find((n) => n.id === account?.niche_id);

  if (isLoading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }

  if (!account) {
    return (
      <div className="flex flex-col items-center gap-4 py-20">
        <p className="text-muted-foreground">Account not found</p>
        <Button variant="ghost" onClick={() => router.back()}>Go Back</Button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="icon" onClick={() => router.back()}>
          <ArrowLeft className="h-4 w-4" />
        </Button>
        <div>
          <h1 className="text-2xl font-bold">{account.username}</h1>
          <p className="text-sm text-muted-foreground">{platformLabels[account.platform] ?? account.platform} Account</p>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-medium">Account Details</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <div>
              <dt className="text-xs text-muted-foreground">Platform</dt>
              <dd className="mt-1 text-sm font-medium">{platformLabels[account.platform] ?? account.platform}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Status</dt>
              <dd className="mt-1"><Badge variant={account.status === "active" ? "success" : "destructive"}>{account.status}</Badge></dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Niche</dt>
              <dd className="mt-1 text-sm font-medium">{niche?.name ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Created</dt>
              <dd className="mt-1 text-sm font-mono">{account.created_at ? formatDate(account.created_at) : "—"}</dd>
            </div>
          </dl>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-medium">Recent Jobs</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {accountJobs.length === 0 ? (
            <p className="px-6 py-8 text-center text-sm text-muted-foreground">No jobs for this account</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Type</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Created</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {accountJobs.map((j) => (
                  <TableRow key={j.id}>
                    <TableCell><Badge variant="outline" className="capitalize">{j.type}</Badge></TableCell>
                    <TableCell><Badge variant={j.status === "completed" ? "success" : j.status === "failed" ? "destructive" : "secondary"}>{j.status}</Badge></TableCell>
                    <TableCell className="text-sm text-muted-foreground">{j.created_at ? formatRelativeTime(j.created_at) : "—"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
