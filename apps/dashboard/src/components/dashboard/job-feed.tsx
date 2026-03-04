"use client";

import { useJobs } from "@/hooks/use-jobs";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Skeleton } from "@/components/ui/skeleton";
import { formatRelativeTime } from "@/lib/utils";
import { Activity } from "lucide-react";
import type { Job } from "@/types";

const statusVariant: Record<string, "default" | "secondary" | "success" | "warning" | "destructive"> = {
  pending: "warning",
  processing: "default",
  completed: "success",
  failed: "destructive",
};

const typeColors: Record<string, string> = {
  clip: "bg-blue-500/20 text-blue-400",
  generate: "bg-purple-500/20 text-purple-400",
  publish: "bg-green-500/20 text-green-400",
  analyze: "bg-orange-500/20 text-orange-400",
};

export function JobFeed() {
  const { jobs, isLoading } = useJobs();
  const recentJobs = jobs.slice(0, 20);

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-sm font-medium">
          <Activity className="h-4 w-4 text-muted-foreground" />
          Recent Jobs
        </CardTitle>
      </CardHeader>
      <CardContent className="p-0">
        <ScrollArea className="h-[300px] px-4 pb-4">
          {isLoading ? (
            <div className="space-y-3">
              {Array.from({ length: 5 }).map((_, i) => (
                <Skeleton key={i} className="h-12 w-full" />
              ))}
            </div>
          ) : recentJobs.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">No jobs yet</p>
          ) : (
            <div className="space-y-2">
              {recentJobs.map((job: Job) => (
                <div key={job.id} className="flex items-center justify-between rounded-md border border-border/50 px-3 py-2">
                  <div className="flex items-center gap-2">
                    <Badge variant={statusVariant[job.status] ?? "secondary"} className={job.status === "processing" ? "animate-pulse" : ""}>
                      {job.status}
                    </Badge>
                    <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${typeColors[job.type] ?? ""}`}>
                      {job.type}
                    </span>
                  </div>
                  <span className="text-xs text-muted-foreground font-mono">
                    {job.created_at ? formatRelativeTime(job.created_at) : "—"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </ScrollArea>
      </CardContent>
    </Card>
  );
}
