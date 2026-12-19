'use client';

// FORK
import { useEffect, useState } from 'react';
import { Shirt } from 'lucide-react';
import { loadCheckPhoto } from '@/lib/hooks/use-store-checks';
import { cn } from '@/lib/utils';

export function CheckPhoto({ id, alt, className }: { id: string; alt: string; className?: string }) {
  const [url, setUrl] = useState<string | null>(null);

  useEffect(() => {
    let current: string | null = null;
    let gone = false;
    loadCheckPhoto(id)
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
  }, [id]);

  return (
    <span className={cn('flex shrink-0 items-center justify-center overflow-hidden rounded bg-muted', className)}>
      {url ? (
        // eslint-disable-next-line @next/next/no-img-element -- must not pass through the image cache
        <img src={url} alt={alt} className="h-full w-full object-contain" />
      ) : (
        <Shirt className="h-6 w-6 text-muted-foreground" aria-hidden="true" />
      )}
    </span>
  );
}
