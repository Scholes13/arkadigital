"use client";

import { useTrending } from "@/hooks/use-analytics";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { TrendingUp } from "lucide-react";
import { formatRelativeTime } from "@/lib/utils";

export function TrendingList() {
  const { trending, isLoading } = useTrending();
  const sorted = [...trending].sort((a, b) => b.velocity_score - a.velocity_score).slice(0, 10);
  const maxVelocity = sorted[0]?.velocity_score || 1;

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-sm font-medium">
          <TrendingUp className="h-4 w-4 text-muted-foreground" />
          Trending Hashtags
        </CardTitle>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <div className="space-y-3">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-8 w-full" />
            ))}
          </div>
        ) : sorted.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted-foreground">No trending data</p>
        ) : (
          <div className="space-y-2.5">
            {sorted.map((t) => (
              <div key={t.id} className="flex items-center gap-3">
                <span className="w-28 truncate text-sm font-medium">#{t.hashtag}</span>
                <Badge variant="outline" className="shrink-0 text-[10px] capitalize">{t.platform}</Badge>
                <div className="flex-1">
                  <Progress value={(t.velocity_score / maxVelocity) * 100} className="h-1.5" />
                </div>
                <span className="w-12 text-right text-xs font-mono text-muted-foreground">
                  {t.velocity_score.toFixed(1)}
                </span>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
