'use client';

// FORK
import { cn } from '@/lib/utils';

interface ToggleChipsProps {
  label: string;
  options: readonly { value: string; label: string; hex?: string }[];
  selected: readonly string[];
  onChange: (next: string[]) => void;
}

export function ToggleChips({ label, options, selected, onChange }: ToggleChipsProps) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map(({ value, label: text, hex }) => {
        const on = selected.includes(value);
        return (
          <button
            key={value}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(on ? selected.filter((v) => v !== value) : [...selected, value])}
            className={cn(
              'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs transition-colors',
              on ? 'border-primary bg-primary text-primary-foreground' : 'bg-background hover:bg-muted',
            )}
          >
            {hex && <span className="h-3 w-3 rounded-full border" style={{ backgroundColor: hex }} />}
            {text}
          </button>
        );
      })}
    </div>
  );
}
