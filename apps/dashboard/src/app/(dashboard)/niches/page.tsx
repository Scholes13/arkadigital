"use client";

import { useState } from "react";
import { toast } from "sonner";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { NicheGrid } from "@/components/niches/niche-grid";
import { NicheForm } from "@/components/niches/niche-form";
import { useNiches, deleteNiche } from "@/hooks/use-niches";
import { useAccounts } from "@/hooks/use-accounts";
import type { Niche } from "@/types";

export default function NichesPage() {
  const { niches, isLoading, mutate } = useNiches();
  const { accounts } = useAccounts();
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Niche | null>(null);
  const [deleting, setDeleting] = useState<Niche | null>(null);

  function handleEdit(niche: Niche) {
    setEditing(niche);
    setFormOpen(true);
  }

  function handleAdd() {
    setEditing(null);
    setFormOpen(true);
  }

  async function handleDelete() {
    if (!deleting) return;
    try {
      await deleteNiche(deleting.id);
      toast.success(`Niche "${deleting.name}" deleted`);
      mutate();
    } catch {
      toast.error("Failed to delete niche");
    } finally {
      setDeleting(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-bold">Niches</h1>
          <Badge variant="secondary">{niches.length}</Badge>
        </div>
        <Button onClick={handleAdd}>
          <Plus className="mr-2 h-4 w-4" /> Create Niche
        </Button>
      </div>

      {isLoading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-40 w-full" />)}
        </div>
      ) : (
        <NicheGrid niches={niches} accounts={accounts} onEdit={handleEdit} onDelete={setDeleting} />
      )}

      <NicheForm
        open={formOpen}
        onOpenChange={setFormOpen}
        niche={editing}
        onSuccess={() => mutate()}
      />

      <Dialog open={!!deleting} onOpenChange={() => setDeleting(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete Niche</DialogTitle>
          </DialogHeader>
          <p className="text-sm text-muted-foreground">
            Are you sure you want to delete <strong>{deleting?.name}</strong>?
          </p>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDeleting(null)}>Cancel</Button>
            <Button variant="destructive" onClick={handleDelete}>Delete</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
