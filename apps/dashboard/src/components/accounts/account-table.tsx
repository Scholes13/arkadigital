"use client";

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { MoreHorizontal, Pencil, Trash2 } from "lucide-react";
import { formatDate } from "@/lib/utils";
import type { Account, Niche } from "@/types";

const platformStyles: Record<string, { bg: string; label: string }> = {
  tiktok: { bg: "bg-black text-white", label: "TikTok" },
  youtube: { bg: "bg-red-600 text-white", label: "YouTube" },
  instagram: { bg: "bg-pink-600 text-white", label: "Instagram" },
  facebook: { bg: "bg-blue-600 text-white", label: "Facebook" },
};

interface Props {
  accounts: Account[];
  niches: Niche[];
  onEdit: (account: Account) => void;
  onDelete: (account: Account) => void;
}

export function AccountTable({ accounts, niches, onEdit, onDelete }: Props) {
  const getNiche = (id: number | null) => niches.find((n) => n.id === id);

  if (accounts.length === 0) {
    return <p className="py-12 text-center text-sm text-muted-foreground">No accounts yet. Add your first account to get started.</p>;
  }

  return (
    <div className="overflow-x-auto rounded-md border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Platform</TableHead>
            <TableHead>Username</TableHead>
            <TableHead>Niche</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Created</TableHead>
            <TableHead className="w-10" />
          </TableRow>
        </TableHeader>
        <TableBody>
          {accounts.map((account) => {
            const ps = platformStyles[account.platform] ?? { bg: "bg-gray-600 text-white", label: account.platform };
            const niche = getNiche(account.niche_id);
            return (
              <TableRow key={account.id}>
                <TableCell>
                  <div className="flex items-center gap-2">
                    <div className={`flex h-7 w-7 items-center justify-center rounded-md text-xs font-bold ${ps.bg}`}>
                      {ps.label[0]}
                    </div>
                    <span className="text-sm font-medium">{ps.label}</span>
                  </div>
                </TableCell>
                <TableCell className="font-mono text-sm">{account.username}</TableCell>
                <TableCell>
                  {niche ? <Badge variant="secondary">{niche.name}</Badge> : <span className="text-muted-foreground">—</span>}
                </TableCell>
                <TableCell>
                  <Badge variant={account.status === "active" ? "success" : "destructive"}>{account.status}</Badge>
                </TableCell>
                <TableCell className="text-sm text-muted-foreground">
                  {account.created_at ? formatDate(account.created_at) : "—"}
                </TableCell>
                <TableCell>
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button variant="ghost" size="icon" className="h-8 w-8">
                        <MoreHorizontal className="h-4 w-4" />
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end">
                      <DropdownMenuItem onClick={() => onEdit(account)}>
                        <Pencil className="mr-2 h-4 w-4" /> Edit
                      </DropdownMenuItem>
                      <DropdownMenuItem className="text-destructive" onClick={() => onDelete(account)}>
                        <Trash2 className="mr-2 h-4 w-4" /> Delete
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
