"use client";

import { useVideoGenAccounts } from "@/hooks/use-videogen";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatCurrency } from "@/lib/utils";
import { Wallet } from "lucide-react";
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from "recharts";

const PROVIDER_COLORS: Record<string, string> = {
  kling: "#00D4AA",
  sora: "#8B5CF6",
  veo: "#4285F4",
  runway: "#F97316",
  pika: "#FF6B35",
  luma: "#7C3AED",
  seedance: "#06B6D4",
  wan: "#EF4444",
  hailuo: "#F59E0B",
};

export function CreditChart() {
  const { accounts, isLoading } = useVideoGenAccounts();

  const grouped = accounts.reduce<Record<string, number>>((acc, a) => {
    acc[a.provider] = (acc[a.provider] ?? 0) + a.credit_balance;
    return acc;
  }, {});

  const data = Object.entries(grouped)
    .filter(([, v]) => v > 0)
    .map(([name, value]) => ({ name, value: Math.round(value * 100) / 100 }));

  const total = data.reduce((s, d) => s + d.value, 0);

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-sm font-medium">
          <Wallet className="h-4 w-4 text-muted-foreground" />
          Credit Balance
        </CardTitle>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <Skeleton className="mx-auto h-[200px] w-[200px] rounded-full" />
        ) : data.length === 0 ? (
          <p className="py-12 text-center text-sm text-muted-foreground">No credits configured</p>
        ) : (
          <div className="flex flex-col items-center">
            <div className="relative h-[200px] w-[200px]">
              <ResponsiveContainer>
                <PieChart>
                  <Pie data={data} cx="50%" cy="50%" innerRadius={60} outerRadius={85} paddingAngle={2} dataKey="value">
                    {data.map((entry) => (
                      <Cell key={entry.name} fill={PROVIDER_COLORS[entry.name] ?? "#6B7280"} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{ background: "hsl(240 10% 3.9%)", border: "1px solid hsl(240 3.7% 15.9%)", borderRadius: "8px", color: "#fafafa" }}
                    formatter={(value: number) => formatCurrency(value)}
                  />
                </PieChart>
              </ResponsiveContainer>
              <div className="absolute inset-0 flex flex-col items-center justify-center">
                <span className="text-xs text-muted-foreground">Total</span>
                <span className="text-lg font-bold font-mono">{formatCurrency(total)}</span>
              </div>
            </div>
            <div className="mt-3 flex flex-wrap justify-center gap-3">
              {data.map((d) => (
                <div key={d.name} className="flex items-center gap-1.5 text-xs">
                  <div className="h-2.5 w-2.5 rounded-full" style={{ background: PROVIDER_COLORS[d.name] ?? "#6B7280" }} />
                  <span className="capitalize text-muted-foreground">{d.name}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
