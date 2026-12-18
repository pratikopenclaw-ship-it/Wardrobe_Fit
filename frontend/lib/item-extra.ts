// FORK: the spec §3 fields of the item dialog that upstream's form does not have.
import type { Item } from '@/lib/types';

export interface ItemExtra {
  category: string;
  occasions: string[];
  care: string;
  purchase_date: string;
  purchase_price: string;
}

export type ItemExtraEdits = Partial<
  Pick<Item, 'category' | 'occasions' | 'care' | 'needs_review'>
> & { purchase_date?: string | null; purchase_price?: number | null };

export function extraFromItem(item: Item | null): ItemExtra {
  return {
    category: item?.category ?? '',
    occasions: [...(item?.occasions ?? [])],
    care: item?.care ?? '',
    purchase_date: item?.purchase_date ?? '',
    purchase_price: item?.purchase_price == null ? '' : String(item.purchase_price),
  };
}

// Only what changed is sent. A review counts as done once the person saves the form.
export function diffExtra(base: Item, draft: ItemExtra): ItemExtraEdits {
  const before = extraFromItem(base);
  const edits: ItemExtraEdits = {};
  if (draft.category && draft.category !== before.category) edits.category = draft.category;
  if ([...draft.occasions].sort().join() !== [...before.occasions].sort().join()) {
    edits.occasions = draft.occasions;
  }
  if (draft.care !== before.care) edits.care = draft.care || null;
  if (draft.purchase_date !== before.purchase_date) edits.purchase_date = draft.purchase_date || null;
  const price = draft.purchase_price.trim() === '' ? null : Number(draft.purchase_price);
  const priceBefore = before.purchase_price === '' ? null : Number(before.purchase_price);
  if (price !== priceBefore && (price === null || (Number.isFinite(price) && price >= 0))) {
    edits.purchase_price = price;
  }
  if (base.needs_review) edits.needs_review = false;
  return edits;
}
