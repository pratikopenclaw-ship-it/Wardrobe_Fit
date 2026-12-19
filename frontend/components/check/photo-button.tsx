'use client';

// FORK
import type { ReactNode } from 'react';
import { Button, type ButtonProps } from '@/components/ui/button';
import { ACCEPTED_IMAGE_INPUT } from '@/lib/image-types';

interface PhotoButtonProps extends Pick<ButtonProps, 'variant' | 'className'> {
  label: string;
  icon: ReactNode;
  camera?: boolean;
  disabled?: boolean;
  onPick: (file: File) => void;
}

export function PhotoButton({ label, icon, camera, disabled, onPick, ...button }: PhotoButtonProps) {
  return (
    <Button asChild {...button}>
      <label className={disabled ? 'pointer-events-none opacity-50' : 'cursor-pointer'}>
        {icon}
        {label}
        <input
          type="file"
          accept={camera ? 'image/*' : ACCEPTED_IMAGE_INPUT}
          capture={camera ? 'environment' : undefined}
          className="sr-only"
          aria-label={label}
          disabled={disabled}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = '';
            if (file) onPick(file);
          }}
        />
      </label>
    </Button>
  );
}
