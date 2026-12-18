'use client';

// FORK: the laundry basket (spec §7).
import { useState } from 'react';
import Image from 'next/image';
import { Check, Loader2, WashingMachine } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { ItemDetailDialog } from '@/components/item-detail-dialog';
import { useLaundry, useWashItems } from '@/lib/hooks/use-laundry';
import { useTypeLabel } from '@/lib/hooks/use-translated-constants';
import type { Item } from '@/lib/types';

export default function LaundryPage() {
  const t = useTranslations('laundry.page');
  const typeLabel = useTypeLabel();
  const { data, isLoading, isError } = useLaundry();
  const wash = useWashItems();
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [openId, setOpenId] = useState<string | null>(null);

  const groups: [string, Item[]][] = [
    [t('washing'), data?.laundry ?? []],
    [t('dryClean'), data?.dry_clean ?? []],
  ];
  const all = groups.flatMap(([, items]) => items);
  // Only what is still in the basket counts, so an item washed elsewhere drops out.
  const selected = all.filter((item) => picked.has(item.id)).map((item) => item.id);

  const toggle = (ids: string[], on: boolean) =>
    setPicked((previous) => {
      const next = new Set(previous);
      for (const id of ids) {
        if (on) next.add(id);
        else next.delete(id);
      }
      return next;
    });

  const markWashed = (ids: string[]) =>
    wash.mutate(ids, {
      onSuccess: ({ updated }) => {
        toggle(ids, false);
        toast.success(t('washed', { count: updated }));
      },
      onError: () => toast.error(t('washError')),
    });

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{t('title')}</h1>
        <p className="text-muted-foreground">{t('subtitle')}</p>
      </div>

      {isError && (
        <Alert variant="destructive">
          <AlertDescription>{t('loadError')}</AlertDescription>
        </Alert>
      )}
      {isLoading && <Loader2 className="mx-auto h-6 w-6 animate-spin" />}
      {data && all.length === 0 && (
        <div className="py-16 text-center">
          <WashingMachine className="mx-auto mb-3 h-10 w-10 text-muted-foreground" />
          <p className="font-medium">{t('empty')}</p>
          <p className="text-sm text-muted-foreground">{t('emptyHint')}</p>
        </div>
      )}

      {all.length > 0 && (
        <div className="sticky top-16 z-10 flex items-center justify-between gap-3 rounded-lg border bg-background p-3">
          <label className="flex items-center gap-2 text-sm">
            <Checkbox
              checked={selected.length === all.length}
              onCheckedChange={(on) => toggle(all.map((item) => item.id), on === true)}
            />
            {t('selectAll')}
          </label>
          <Button
            size="sm"
            disabled={selected.length === 0 || wash.isPending}
            onClick={() => markWashed(selected)}
          >
            {wash.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {t('washSelected', { count: selected.length })}
          </Button>
        </div>
      )}

      {groups.map(([title, items]) =>
        items.length === 0 ? null : (
          <section key={title} aria-label={title} className="space-y-2">
            <h2 className="text-sm font-medium text-muted-foreground">
              {title} ({items.length})
            </h2>
            {items.map((item) => {
              const name = item.name || typeLabel(item.type);
              return (
                <Card key={item.id} className="flex items-center gap-3 p-3">
                  <Checkbox
                    aria-label={t('selectItem', { name })}
                    checked={picked.has(item.id)}
                    onCheckedChange={(on) => toggle([item.id], on === true)}
                  />
                  <button
                    type="button"
                    className="flex min-w-0 flex-1 items-center gap-3 text-left"
                    onClick={() => setOpenId(item.id)}
                  >
                    <span className="relative h-14 w-14 shrink-0 overflow-hidden rounded bg-muted">
                      {item.thumbnail_url && (
                        <Image src={item.thumbnail_url} alt="" fill className="object-contain" sizes="56px" />
                      )}
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate font-medium">{name}</span>
                      <span className="block text-xs text-muted-foreground">
                        {item.sent_to_laundry ? t('sentByHand') : t('wears', { count: item.wears_since_wash })}
                      </span>
                    </span>
                  </button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={wash.isPending}
                    onClick={() => markWashed([item.id])}
                  >
                    <Check className="mr-1 h-4 w-4" />
                    {t('washOne')}
                  </Button>
                </Card>
              );
            })}
          </section>
        ),
      )}

      <ItemDetailDialog
        item={all.find((item) => item.id === openId) ?? null}
        open={all.some((item) => item.id === openId)}
        onOpenChange={(open) => !open && setOpenId(null)}
      />
    </div>
  );
}
