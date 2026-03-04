"use client";

import { Card, CardContent, CardFooter, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Pencil, Trash2, Link as LinkIcon, Users } from "lucide-react";
import { formatDate } from "@/lib/utils";
import type { Niche, Account } from "@/types";

interface Props {
  niches: Niche[];
  accounts: Account[];
  onEdit: (niche: Niche) => void;
  onDelete: (niche: Niche) => void;
}

export function NicheGrid({ niches, accounts, onEdit, onDelete }: Props) {
  if (niches.length === 0) {
    return <p className="py-12 text-center text-sm text-muted-foreground">No niches yet. Create your first niche to organize content.</p>;
  }

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
      {niches.map((niche) => {
        const nicheAccounts = accounts.filter((a) => a.niche_id === niche.id);
        return (
          <Card key={niche.id}>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">{niche.name}</CardTitle>
              <CardDescription>{niche.created_at ? `Created ${formatDate(niche.created_at)}` : ""}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-3">
              {niche.keywords.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {niche.keywords.map((k) => (
                    <Badge key={k} variant="secondary" className="text-xs">{k}</Badge>
                  ))}
                </div>
              )}
              <div className="flex items-center gap-4 text-xs text-muted-foreground">
                <span className="flex items-center gap-1">
                  <LinkIcon className="h-3 w-3" /> {niche.watchlist_channels?.length ?? 0} channels
                </span>
                <span className="flex items-center gap-1">
                  <Users className="h-3 w-3" /> {nicheAccounts.length} accounts
                </span>
              </div>
            </CardContent>
            <CardFooter className="gap-2">
              <Button variant="ghost" size="sm" onClick={() => onEdit(niche)}>
                <Pencil className="mr-1 h-3 w-3" /> Edit
              </Button>
              <Button variant="ghost" size="sm" className="text-destructive" onClick={() => onDelete(niche)}>
                <Trash2 className="mr-1 h-3 w-3" /> Delete
              </Button>
            </CardFooter>
          </Card>
        );
      })}
    </div>
  );
}
