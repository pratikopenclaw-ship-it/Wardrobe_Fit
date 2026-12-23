'use client';

// FORK: My looks, every outfit already seen on you (spec §13 phase 6).
import { useState } from 'react';
import Link from 'next/link';
import { Loader2, ThumbsUp, Trash2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { LookPicture } from '@/components/tryon/see-it-on-me';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { useDescribeError } from '@/lib/errors';
import { useCreateStudioOutfit } from '@/lib/hooks/use-studio';
import { useDeleteLook, useLooks, type TryOn } from '@/lib/hooks/use-tryon';
import { useTryOnEnabled } from '@/lib/hooks/use-features';
import { useOccasionLabel } from '@/lib/hooks/use-translated-constants';

const DEFAULT_OCCASION = 'casual';

function LookCard({ look }: { look: TryOn }) {
  const t = useTranslations('laundry.tryon');
  const describeError = useDescribeError();
  const occasionLabel = useOccasionLabel();
  const wear = useCreateStudioOutfit();
  const remove = useDeleteLook();
  const [confirming, setConfirming] = useState(false);
  const occasion = look.occasion ?? DEFAULT_OCCASION;
  const everything = [...look.items, ...look.not_shown];

  const wearToday = () =>
    wear.mutate(
      { items: everything.map((item) => item.id), occasion, mark_worn: true },
      {
        onSuccess: () => toast.success(t('worn', { number: look.number })),
        onError: (e) => toast.error(describeError(e)),
      },
    );

  return (
    <Card className="space-y-3 p-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-semibold">{t('look', { number: look.number })}</h2>
        {look.occasion && <span className="text-xs text-muted-foreground">{occasionLabel(look.occasion)}</span>}
      </div>
      <LookPicture look={look} />
      <ul className="flex flex-wrap gap-2" aria-label={t('items')}>
        {everything.map((item) => (
          <li key={item.id} className="flex items-center gap-1.5 rounded-full border py-0.5 pl-0.5 pr-2.5 text-xs">
            {item.thumbnail_url && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={item.thumbnail_url} alt="" className="h-6 w-6 rounded-full object-cover" />
            )}
            {item.name}
          </li>
        ))}
      </ul>
      {look.not_shown.length > 0 && (
        <p className="text-xs text-muted-foreground">
          {t('notShown', { items: look.not_shown.map((item) => item.name).join(', ') })}
        </p>
      )}
      {look.from_check && <p className="text-xs text-muted-foreground">{t('fromCheck')}</p>}
      <p className="text-xs font-medium text-muted-foreground">{t('note')}</p>
      <div className="flex flex-wrap justify-end gap-2">
        {confirming ? (
          <>
            <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>
              {t('keep')}
            </Button>
            <Button
              variant="destructive"
              size="sm"
              disabled={remove.isPending}
              onClick={() => remove.mutate(look.id, { onError: (e) => toast.error(describeError(e)) })}
            >
              {t('confirmDelete')}
            </Button>
          </>
        ) : (
          <Button variant="ghost" size="sm" aria-label={t('delete')} onClick={() => setConfirming(true)}>
            <Trash2 className="h-4 w-4" />
          </Button>
        )}
        {!look.from_check && (
          <Button size="sm" className="gap-1.5" disabled={wear.isPending} onClick={wearToday}>
            <ThumbsUp className="h-3.5 w-3.5" />
            {t('wear')}
          </Button>
        )}
      </div>
    </Card>
  );
}

export default function LooksPage() {
  const t = useTranslations('laundry.tryon');
  const enabled = useTryOnEnabled();
  const looks = useLooks();

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{t('title')}</h1>
        <p className="text-muted-foreground">{t('subtitle')}</p>
      </div>
      {looks.isLoading && <Loader2 className="mx-auto h-6 w-6 animate-spin" />}
      {looks.isError && (
        <Alert variant="destructive">
          <AlertDescription>{t('loadError')}</AlertDescription>
        </Alert>
      )}
      {looks.data?.length === 0 && (
        <p className="text-sm text-muted-foreground">
          {enabled ? t('empty') : t('off')}{' '}
          {enabled && (
            <Link href="/dashboard/suggest" className="underline">
              {t('toSuggest')}
            </Link>
          )}
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        {looks.data?.map((look) => <LookCard key={look.id} look={look} />)}
      </div>
    </div>
  );
}
