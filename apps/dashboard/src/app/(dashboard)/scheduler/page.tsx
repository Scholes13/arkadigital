"use client";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";
import { CalendarClock, Clock, Timer } from "lucide-react";
import { useJobs } from "@/hooks/use-jobs";
import { useCronJobs } from "@/hooks/use-settings";
import { formatRelativeTime } from "@/lib/utils";
import type { Job } from "@/types";

const statusVariant: Record<string, "default" | "warning" | "success" | "destructive"> = {
  pending: "warning", processing: "default", completed: "success", failed: "destructive",
};

const typeColors: Record<string, string> = {
  clip: "bg-blue-500/20 text-blue-400", generate: "bg-purple-500/20 text-purple-400",
  publish: "bg-green-500/20 text-green-400", analyze: "bg-orange-500/20 text-orange-400",
};

function JobRow({ job }: { job: Job }) {
  return (
    <TableRow>
      <TableCell className="font-mono text-xs text-muted-foreground">#{job.id}</TableCell>
      <TableCell><span className={`rounded px-1.5 py-0.5 text-xs font-medium ${typeColors[job.type] ?? ""}`}>{job.type}</span></TableCell>
      <TableCell><Badge variant={statusVariant[job.status]} className={job.status === "processing" ? "animate-pulse" : ""}>{job.status}</Badge></TableCell>
      <TableCell className="text-sm">{job.source_url ? <span className="max-w-[200px] truncate block text-xs text-muted-foreground">{job.source_url}</span> : "—"}</TableCell>
      <TableCell className="text-xs text-muted-foreground">{job.error_message ? <span className="text-destructive">{job.error_message.slice(0, 50)}</span> : "—"}</TableCell>
      <TableCell className="text-xs font-mono text-muted-foreground">{job.created_at ? formatRelativeTime(job.created_at) : "—"}</TableCell>
    </TableRow>
  );
}

export default function SchedulerPage() {
  const { jobs, isLoading: jobsLoading } = useJobs();
  const { cronJobs, isLoading: cronLoading } = useCronJobs();

  const activeJobs = jobs.filter((j) => j.status === "pending" || j.status === "processing");
  const historyJobs = [...jobs].sort((a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? ""));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Jobs & Scheduler</h1>
        <p className="text-sm text-muted-foreground">Monitor jobs and scheduled tasks</p>
      </div>

      <Tabs defaultValue="active">
        <TabsList>
          <TabsTrigger value="active" className="gap-1.5"><CalendarClock className="h-3.5 w-3.5" /> Active ({activeJobs.length})</TabsTrigger>
          <TabsTrigger value="history" className="gap-1.5"><Clock className="h-3.5 w-3.5" /> History</TabsTrigger>
          <TabsTrigger value="scheduled" className="gap-1.5"><Timer className="h-3.5 w-3.5" /> Scheduled</TabsTrigger>
        </TabsList>

        <TabsContent value="active" className="mt-4">
          {jobsLoading ? <Skeleton className="h-40" /> : activeJobs.length === 0 ? (
            <p className="py-12 text-center text-sm text-muted-foreground">No active jobs</p>
          ) : (
            <div className="overflow-x-auto rounded-md border">
              <Table>
                <TableHeader><TableRow><TableHead>ID</TableHead><TableHead>Type</TableHead><TableHead>Status</TableHead><TableHead>Source</TableHead><TableHead>Error</TableHead><TableHead>Created</TableHead></TableRow></TableHeader>
                <TableBody>{activeJobs.map((j) => <JobRow key={j.id} job={j} />)}</TableBody>
              </Table>
            </div>
          )}
        </TabsContent>

        <TabsContent value="history" className="mt-4">
          {jobsLoading ? <Skeleton className="h-40" /> : historyJobs.length === 0 ? (
            <p className="py-12 text-center text-sm text-muted-foreground">No job history</p>
          ) : (
            <div className="overflow-x-auto rounded-md border">
              <Table>
                <TableHeader><TableRow><TableHead>ID</TableHead><TableHead>Type</TableHead><TableHead>Status</TableHead><TableHead>Source</TableHead><TableHead>Error</TableHead><TableHead>Created</TableHead></TableRow></TableHeader>
                <TableBody>{historyJobs.slice(0, 50).map((j) => <JobRow key={j.id} job={j} />)}</TableBody>
              </Table>
            </div>
          )}
        </TabsContent>

        <TabsContent value="scheduled" className="mt-4">
          <Card>
            <CardHeader><CardTitle className="text-sm font-medium">System Scheduled Tasks</CardTitle></CardHeader>
            <CardContent>
              <p className="mb-4 text-xs text-muted-foreground">These are system-managed Celery Beat schedules. They run automatically.</p>
              {cronLoading ? <Skeleton className="h-40" /> : (
                <div className="space-y-3">
                  {cronJobs.map((cj) => (
                    <div key={cj.name} className="flex items-center justify-between rounded-md border px-4 py-3">
                      <div>
                        <p className="text-sm font-medium">{cj.name.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())}</p>
                        <p className="text-xs text-muted-foreground">{cj.description}</p>
                      </div>
                      <div className="flex items-center gap-3">
                        <code className="rounded bg-secondary px-2 py-0.5 text-xs font-mono">{cj.schedule}</code>
                        <Badge variant="success" className="text-[10px]">{cj.status}</Badge>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
