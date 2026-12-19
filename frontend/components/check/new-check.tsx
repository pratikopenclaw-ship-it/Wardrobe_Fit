'use client';

// FORK: the photo, who is in it, and what it costs.
import { useEffect, useState } from 'react';
import { Camera, ImagePlus, Loader2 } from 'lucide-react';
import { useTranslations } from 'next-intl';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { useDescribeError } from '@/lib/errors';
import { shrinkPhoto, useCreateCheck, type StoreCheck } from '@/lib/hooks/use-store-checks';
import { PhotoButton } from './photo-button';

const PRICE = /^\d{1,7}([.,]\d{1,2})?$/;

export function NewCheck({ onCreated }: { onCreated: (check: StoreCheck) => void }) {
  const t = useTranslations('laundry.check');
  const describeError = useDescribeError();
  const create = useCreateCheck();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [showsMe, setShowsMe] = useState(false);
  const [price, setPrice] = useState('');
  const [size, setSize] = useState('');
  const [sending, setSending] = useState(false);
  const badPrice = price.trim() !== '' && !PRICE.test(price.trim());

  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => {
      URL.revokeObjectURL(url);
      setPreview(null);
    };
  }, [file]);

  const pick = (picked: File) => {
    setFile(picked);
    // Every photo is a new question.
    setShowsMe(false);
  };

  const submit = async () => {
    if (!file) return;
    setSending(true);
    try {
      const check = await create.mutateAsync({
        photo: await shrinkPhoto(file),
        showsMe,
        price: price.trim().replace(',', '.'),
        size: size.trim(),
      });
      setFile(null);
      setPrice('');
      setSize('');
      onCreated(check);
    } catch (error) {
      toast.error(describeError(error, t('error')));
    } finally {
      setSending(false);
    }
  };

  return (
    <Card className="space-y-4 p-4">
      {preview && (
        // eslint-disable-next-line @next/next/no-img-element -- a photo that is only on this device
        <img src={preview} alt={t('yourPhoto')} className="mx-auto max-h-72 rounded object-contain" />
      )}
      <div className="grid grid-cols-2 gap-2">
        <PhotoButton
          camera
          variant={file ? 'outline' : 'default'}
          label={file ? t('retake') : t('take')}
          icon={<Camera className="mr-2 h-4 w-4" />}
          disabled={sending}
          onPick={pick}
        />
        <PhotoButton
          variant="outline"
          label={t('choose')}
          icon={<ImagePlus className="mr-2 h-4 w-4" />}
          disabled={sending}
          onPick={pick}
        />
      </div>
      {file && (
        <>
          <div className="flex items-start justify-between gap-4 rounded-lg border p-3">
            <div className="space-y-1">
              <Label htmlFor="shows-me">{t('showsMe')}</Label>
              <p id="shows-me-hint" className="text-sm text-muted-foreground">
                {t(showsMe ? 'showsMeOn' : 'showsMeOff')}
              </p>
            </div>
            <Switch
              id="shows-me"
              aria-describedby="shows-me-hint"
              checked={showsMe}
              disabled={sending}
              onCheckedChange={setShowsMe}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <Label htmlFor="check-price">{t('price')}</Label>
              <Input
                id="check-price"
                inputMode="decimal"
                value={price}
                aria-invalid={badPrice}
                onChange={(e) => setPrice(e.target.value)}
              />
              {badPrice && <p className="text-xs text-destructive">{t('badPrice')}</p>}
            </div>
            <div className="space-y-2">
              <Label htmlFor="check-size">{t('size')}</Label>
              <Input id="check-size" maxLength={32} value={size} onChange={(e) => setSize(e.target.value)} />
            </div>
          </div>
          <Button className="w-full" disabled={sending || badPrice} onClick={submit}>
            {sending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {t('submit')}
          </Button>
        </>
      )}
    </Card>
  );
}
