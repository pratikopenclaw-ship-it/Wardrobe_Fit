'use client';

// FORK: "See it on me" (spec §13 phase 6). The Mac puts the garments on the user's own photo.
import { useState } from 'react';
import Link from 'next/link';
import { Loader2, Moon, RotateCcw, Shirt, X } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { translateCode, useDescribeError, type ErrorTranslator } from '@/lib/errors';
import { useBodyProfile } from '@/lib/hooks/use-body-profile';
import { useTryOnEnabled } from '@/lib/hooks/use-features';
import { useStartTryOn, useTryOn, type TryOn, type TryOnRequest } from '@/lib/hooks/use-tryon';

export function SeeItOnMe({ request }: { request: TryOnRequest }) {
  const t = useTranslations('laundry.tryon');
  const te = useTranslations('errors') as unknown as ErrorTranslator;
  const describeError = useDescribeError();
  const enabled = useTryOnEnabled();
  const profile = useBodyProfile();
  const start = useStartTryOn();
  const [first, setFirst] = useState<TryOn | undefined>();
  const [open, setOpen] = useState(false);
  const render = useTryOn(first?.id ?? null, first).data;

  if (!enabled) return null;

  if (profile.data && !profile.data.has_body_photo) {
    return (
      <p className="text-center text-xs text-muted-foreground">
        {t('noPhoto')}{' '}
        <Link href="/dashboard/profile" className="underline">
          {t('addPhoto')}
        </Link>
      </p>
    );
  }

  const ask = () =>
    start.mutate(request, {
      onSuccess: (answer) => {
        setFirst(answer);
        setOpen(true);
      },
    });

  if (!open || !render) {
    return (
      <div className="space-y-2 text-center">
        <Button variant="outline" size="lg" className="gap-2" disabled={start.isPending} onClick={ask}>
          {start.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Shirt className="h-4 w-4" />}
          {t('button')}
        </Button>
        {start.isError && <p className="text-xs text-destructive">{describeError(start.error)}</p>}
      </div>
    );
  }

  const minutes = Math.max(1, Math.round(render.estimate_seconds / 60));
  return (
    <div className="space-y-3 rounded-lg border p-3" role="status">
      <div className="flex items-center justify-between">
        <p className="font-medium">{t('button')}</p>
        <Button variant="ghost" size="icon" aria-label={t('close')} onClick={() => setOpen(false)}>
          <X className="h-4 w-4" />
        </Button>
      </div>
      {render.status === 'queued' && (
        <p className="flex items-center gap-2 text-sm">
          <Loader2 className="h-4 w-4 shrink-0 animate-spin" />
          {t('rendering', { minutes })}
        </p>
      )}
      {render.status === 'waiting' && (
        <p className="flex items-center gap-2 text-sm">
          <Moon className="h-4 w-4 shrink-0" />
          {t('waiting')}
        </p>
      )}
      {render.status === 'failed' && (
        <Alert variant="destructive">
          <AlertDescription className="space-y-2">
            <p>{translateCode(render.error_code, undefined, te) ?? t('failed')}</p>
            <Button variant="outline" size="sm" onClick={ask} disabled={start.isPending}>
              <RotateCcw className="mr-2 h-4 w-4" />
              {t('again')}
            </Button>
          </AlertDescription>
        </Alert>
      )}
      {render.status === 'done' && render.image_url && (
        // A signed link to a picture of the user: not for Next's image optimiser.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={render.image_url} alt={t('alt')} className="mx-auto max-h-[70vh] rounded-md" />
      )}
      {render.not_shown.length > 0 && (
        <p className="text-xs text-muted-foreground">
          {t('notShown', { items: render.not_shown.map((item) => item.name).join(', ') })}
        </p>
      )}
      <p className="text-xs font-medium text-muted-foreground">{t('note')}</p>
    </div>
  );
}
