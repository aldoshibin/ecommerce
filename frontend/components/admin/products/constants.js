export const STATUS_TONE = { active: "success", draft: "muted", inactive: "warning" };
export const STOCK_TONE = { ok: "success", low: "warning", out: "danger" };
export const STOCK_LABEL = { ok: "In stock", low: "Low stock", out: "Out of stock" };

/** {size: "1 kg"} → [{key: "size", value: "1 kg"}] and back, for the attribute editor. */
export const attrsToRows = (attrs) => Object.entries(attrs ?? {}).map(([key, value]) => ({ key, value }));
export const rowsToAttrs = (rows) =>
  Object.fromEntries((rows ?? []).filter((r) => r.key?.trim() && r.value?.trim()).map((r) => [r.key.trim(), r.value.trim()]));

/** Empty strings → null so optional numbers/text are omitted rather than rejected. */
export const nullify = (v) => (v === "" || v === undefined ? null : v);
