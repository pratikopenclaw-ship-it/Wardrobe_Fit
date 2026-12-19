'use client';

// FORK: items that match nothing (spec §9). Nothing changes without a tap.
import { useState } from 'react';
import Image from 'next/image';
import { Recycle } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { ItemDetailDialog } from '@/components/item-detail-dialog';
import { useReuseAction, type ReuseAction, type ReuseCandidate, type ReuseList } from '@/lib/hooks/use-gaps';
import { useTypeLabel } from '@/lib/hooks/use-translated-constants';
import type { Item } from '@/lib/types';
import { useGapName } from './use-gap-name';

function Thumbnail({ item }: { item: Item }) {
  return (
    <span className="relative block h-16 w-16 shrink-0 overflow-hidden rounded bg-muted">
      {item.thumbnail_url && (
        <Image src={item.thumbnail_url} alt="" fill className="object-contain" sizes="64px" />
      )}
    </span>
  );
}

export function ReuseListView({ list }: { list: ReuseList }) {
  const t = useTranslations('laundry.reuse');
  const typeLabel = useTypeLabel();
  const gapName = useGapName();
  const action = useReuseAction();
  const [openId, setOpenId] = useState<string | null>(null);
  const nameOf = (item: Item) => item.name || typeLabel(item.type);

  const run = (item: Item, kind: ReuseAction) =>
    action.mutate(
      { itemId: item.id, action: kind },
      {
        onSuccess: () =>
          toast.success(
            t(`done.${kind}`, { name: nameOf(item), days: list.snooze_days }),
            kind === 'send'
              ? { action: { label: t('undo'), onClick: () => run(item, 'restore') } }
              : undefined,
          ),
        onError: () => toast.error(t('error')),
      },
    );

  const reasons = ({ outfits, idle_days, avoid_color }: ReuseCandidate) => [
    t('outfits', { count: outfits }),
    idle_days === null ? t('neverWorn') : t('idle', { count: idle_days }),
    ...(avoid_color ? [t('avoidColor')] : []),
  ];

  return (
    <div className="space-y-6">
      <p className="text-sm text-muted-foreground">{t('hint')}</p>
      {list.candidates.length === 0 && (
        <div className="py-12 text-center">
          <Recycle className="mx-auto mb-3 h-10 w-10 text-muted-foreground" />
          <p className="font-medium">{t('empty')}</p>
        </div>
      )}
      <div className="space-y-3">
        {list.candidates.map((candidate) => {
          const name = nameOf(candidate.item);
          return (
            <Card key={candidate.item.id} className="space-y-3 p-4">
              <button
                type="button"
                className="flex w-full items-center gap-3 text-left"
                onClick={() => setOpenId(candidate.item.id)}
              >
                <Thumbnail item={candidate.item} />
                <span className="min-w-0">
                  <span className="block truncate font-medium">{name}</span>
                  {reasons(candidate).map((reason) => (
                    <span key={reason} className="block text-sm text-muted-foreground">{reason}</span>
                  ))}
                </span>
              </button>
              {candidate.rescue.length > 0 && (
                <p className="text-sm">
                  {t('rescue')}{' '}
                  {candidate.rescue
                    .map((gap) => t('rescueItem', { name: gapName(gap), count: gap.outfits }))
                    .join(', ')}
                </p>
              )}
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  aria-label={t('keepItem', { name })}
                  disabled={action.isPending}
                  onClick={() => run(candidate.item, 'keep')}
                >
                  {t('keep')}
                </Button>
                <Button
                  size="sm"
                  aria-label={t('sendItem', { name })}
                  disabled={action.isPending}
                  onClick={() => run(candidate.item, 'send')}
                >
                  {t('send')}
                </Button>
              </div>
            </Card>
          );
        })}
      </div>

      {list.sent.length > 0 && (
        <section aria-labelledby="reuse-sent" className="space-y-2">
          <h2 id="reuse-sent" className="text-sm font-medium text-muted-foreground">
            {t('sent')} ({list.sent.length})
          </h2>
          {list.sent.map((item) => (
            <Card key={item.id} className="flex items-center gap-3 p-3">
              <Thumbnail item={item} />
              <span className="min-w-0 flex-1 truncate font-medium">{nameOf(item)}</span>
              <Button
                size="sm"
                variant="outline"
                aria-label={t('restoreItem', { name: nameOf(item) })}
                disabled={action.isPending}
                onClick={() => run(item, 'restore')}
              >
                {t('restore')}
              </Button>
            </Card>
          ))}
        </section>
      )}

      <ItemDetailDialog
        item={list.candidates.find(({ item }) => item.id === openId)?.item ?? null}
        open={list.candidates.some(({ item }) => item.id === openId)}
        onOpenChange={(open) => !open && setOpenId(null)}
      />
    </div>
  );
}
