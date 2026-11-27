"use client";

import { CURRENCY_CATALOG, getCurrencyInfo } from "@/lib/currency";

export function BudgetCurrencyInput({
  id = "budget-amount",
  label = "Budget (optional)",
  amount,
  currency,
  onAmountChange,
  onCurrencyChange,
  showPromptNote = false,
  error,
  disabled = false,
}: {
  id?: string;
  label?: string;
  amount: string;
  currency: string;
  onAmountChange: (value: string) => void;
  onCurrencyChange?: (nextCurrency: string) => void;
  showPromptNote?: boolean;
  error?: string | null;
  disabled?: boolean;
}) {
  const info = getCurrencyInfo(currency);

  return (
    <div className="min-w-0">
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <label htmlFor={id} className="field-label mb-0">
          {label}
        </label>
        <span className="text-muted-foreground text-[11px] font-medium">
          {info.code} — {info.name}
        </span>
      </div>

      <div className="border-input bg-card focus-within:border-ring focus-within:ring-ring/25 flex h-11 w-full items-stretch overflow-hidden rounded-xl border shadow-xs transition focus-within:ring-2">
        <span
          aria-hidden
          className="border-border bg-surface text-foreground flex shrink-0 items-center border-r px-3 text-sm font-bold"
        >
          {info.symbol}
        </span>
        <input
          id={id}
          type="number"
          min="0"
          step={info.decimals === 0 ? "100" : "1"}
          value={amount}
          disabled={disabled}
          onChange={(e) => onAmountChange(e.target.value)}
          placeholder={info.code === "INR" ? "e.g. 25000" : "e.g. 1200"}
          className="text-foreground placeholder:text-muted-foreground min-w-0 flex-1 bg-transparent px-3 text-sm font-medium outline-none disabled:opacity-55"
        />
        {onCurrencyChange ? (
          <select
            aria-label="Budget currency"
            value={info.code}
            disabled={disabled}
            onChange={(e) => onCurrencyChange(e.target.value)}
            className="border-border bg-surface text-foreground shrink-0 border-l px-2.5 text-xs font-bold outline-none"
          >
            {CURRENCY_CATALOG.map((item) => (
              <option key={item.code} value={item.code}>
                {item.code} ({item.symbol})
              </option>
            ))}
          </select>
        ) : (
          <span className="border-border bg-surface text-muted-foreground flex shrink-0 items-center border-l px-3 text-xs font-bold">
            {info.code}
          </span>
        )}
      </div>

      {showPromptNote ? (
        <p className="text-warning mt-1 text-[11px] font-medium">
          Choose your preferred currency above (resolved from location/locale
          when available).
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="text-destructive mt-1 text-xs">
          {error}
        </p>
      ) : null}
    </div>
  );
}
