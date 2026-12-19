'use client';

// FORK: the two photos and the analysis of them.
import { useEffect, useState } from 'react';
import { Loader2, ScanFace, Trash2, Upload, UserRound } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { translateCode, useDescribeError, type ErrorTranslator } from '@/lib/errors';
import {
  loadPhoto,
  useAnalyseProfile,
  useDeletePhoto,
  useUploadPhoto,
  type BodyProfile,
  type PhotoKind,
} from '@/lib/hooks/use-body-profile';

const ICONS = { face: ScanFace, body: UserRound };

function PhotoSlot({ kind, present }: { kind: PhotoKind; present: boolean }) {
  const t = useTranslations('laundry.profile');
  const describeError = useDescribeError();
  const upload = useUploadPhoto();
  const remove = useDeletePhoto();
  const [version, setVersion] = useState(0);
  const [url, setUrl] = useState<string | null>(null);
  const Icon = ICONS[kind];
  const busy = upload.isPending || remove.isPending;

  useEffect(() => {
    if (!present) return;
    let current: string | null = null;
    let gone = false;
    loadPhoto(kind)
      .then((blob) => {
        if (gone) return;
        current = URL.createObjectURL(blob);
        setUrl(current);
      })
      .catch(() => undefined);
    return () => {
      gone = true;
      if (current) URL.revokeObjectURL(current);
      setUrl(null);
    };
  }, [kind, present, version]);

  return (
    <div className="space-y-2">
      <p className="text-sm font-medium">{t(`photos.${kind}`)}</p>
      <div className="flex aspect-[3/4] items-center justify-center overflow-hidden rounded-lg border bg-muted">
        {url ? (
          // eslint-disable-next-line @next/next/no-img-element -- must not pass through the image cache
          <img src={url} alt={t(`photos.${kind}`)} className="h-full w-full object-contain" />
        ) : (
          <Icon className="h-10 w-10 text-muted-foreground" />
        )}
      </div>
      <p className="text-xs text-muted-foreground">{t(`photos.${kind}Hint`)}</p>
      <div className="flex gap-2">
        <Button asChild variant="outline" size="sm" className="flex-1">
          <label className={busy ? 'pointer-events-none opacity-50' : 'cursor-pointer'}>
            {busy ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Upload className="mr-2 h-4 w-4" />}
            {present ? t('photos.replace') : t('photos.add')}
            <input
              type="file"
              accept="image/*,.heic,.heif"
              className="sr-only"
              aria-label={t(`photos.${kind}`)}
              disabled={busy}
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = '';
                if (!file) return;
                upload.mutate(
                  { kind, file },
                  {
                    onSuccess: () => setVersion((n) => n + 1),
                    onError: (error) => toast.error(describeError(error, t('photos.error'))),
                  },
                );
              }}
            />
          </label>
        </Button>
        {present && (
          <Button
            variant="ghost"
            size="sm"
            disabled={busy}
            aria-label={t('photos.delete', { photo: t(`photos.${kind}`) })}
            onClick={() =>
              remove.mutate(kind, {
                onError: (error) => toast.error(describeError(error, t('photos.error'))),
              })
            }
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        )}
      </div>
    </div>
  );
}

export function PhotosCard({ profile }: { profile: BodyProfile }) {
  const t = useTranslations('laundry.profile');
  const describeError = useDescribeError();
  const te = useTranslations('errors');
  const analyse = useAnalyseProfile();
  const { status } = profile;

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('photos.title')}</CardTitle>
        <CardDescription>{t('photos.description')}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-2 gap-4">
          <PhotoSlot kind="face" present={profile.has_face_photo} />
          <PhotoSlot kind="body" present={profile.has_body_photo} />
        </div>
        <Button
          className="w-full"
          disabled={analyse.isPending || status === 'queued'}
          onClick={() =>
            analyse.mutate(undefined, {
              onError: (error) => toast.error(describeError(error, t('analysis.error'))),
            })
          }
        >
          {(analyse.isPending || status === 'queued') && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          {t(profile.confirmed_at || status === 'done' ? 'analysis.again' : 'analysis.start')}
        </Button>
        <p role="status" className="text-sm text-muted-foreground">
          {status === 'queued' && t('analysis.queued')}
          {status === 'waiting' && t('analysis.waiting')}
          {status === 'failed' && (translateCode(profile.error_code, {}, te as unknown as ErrorTranslator) ?? t('analysis.error'))}
        </p>
      </CardContent>
    </Card>
  );
}
