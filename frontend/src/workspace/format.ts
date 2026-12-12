// How the screen writes numbers. Pure functions: every value shown comes in as an argument
// (from Settings, a Problem or an event), and none is fixed here (SC-015).
//
// The locale is fixed, not the browser's, so the same value reads the same everywhere and
// in tests.

const LOCALE = "en";

const BYTES_PER_KILOBYTE = 1024;
const BYTES_PER_MEGABYTE = BYTES_PER_KILOBYTE * BYTES_PER_KILOBYTE;
const SECONDS_PER_MINUTE = 60;
const MINUTES_PER_HOUR = 60;

/** Decimals kept for an amount below one unit of its currency, so a small cost stays visible. */
const SMALL_AMOUNT_DECIMALS = 4;

const wholeNumbers = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 });
const oneDecimal = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 });

/** A whole number with thousands separators. */
export function formatNumber(value: number): string {
  return wholeNumbers.format(value);
}

/** A length in pixels, with thousands separators. */
export function formatPixels(pixels: number): string {
  return `${formatNumber(pixels)} px`;
}

/**
 * A size in bytes, written in binary megabytes (BYTES_PER_MEGABYTE) with one decimal at most.
 * A size that would read as nothing in megabytes is written in kilobytes, and one that
 * would read as nothing in those in bytes, so that a file is never shown as "0 MB".
 */
export function formatFileSize(bytes: number): string {
  const megabytes = oneDecimal.format(bytes / BYTES_PER_MEGABYTE);
  if (megabytes !== "0" || !(bytes > 0)) return `${megabytes} MB`;
  const kilobytes = oneDecimal.format(bytes / BYTES_PER_KILOBYTE);
  if (kilobytes !== "0") return `${kilobytes} KB`;
  return `${formatNumber(bytes)} ${bytes === 1 ? "byte" : "bytes"}`;
}

/** How many characters of a file name's own part stay in view before its extension. */
const NAME_ENDING_CHARACTERS = 4;
/** A last part after a dot longer than this, the dot included, is not an extension. */
const LONGEST_EXTENSION = 10;

/**
 * A file name in two parts that together are the name unchanged: a start, which may be cut
 * short where there is no room, and an ending that is kept, holding the last characters of
 * the name and its extension. Characters are never cut in two.
 */
export function fileNameParts(name: string): { readonly start: string; readonly end: string } {
  const characters = Array.from(name);
  const dot = characters.lastIndexOf(".");
  const extension = dot > 0 && characters.length - dot <= LONGEST_EXTENSION ? characters.length - dot : 0;
  const kept = Math.min(characters.length, extension + NAME_ENDING_CHARACTERS);
  return {
    start: characters.slice(0, characters.length - kept).join(""),
    end: characters.slice(characters.length - kept).join(""),
  };
}

/**
 * A length of time in seconds: seconds with one decimal at most below a minute, minutes and
 * whole seconds below an hour, hours and minutes from there.
 */
export function formatDuration(seconds: number): string {
  const elapsed = Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
  // Rounded before choosing the form, so that sixty seconds is never shown.
  const tenths = Math.round(elapsed * 10) / 10;
  if (tenths < SECONDS_PER_MINUTE) return `${oneDecimal.format(tenths)} s`;

  const whole = Math.round(elapsed);
  const minutes = Math.floor(whole / SECONDS_PER_MINUTE);
  if (minutes < MINUTES_PER_HOUR) {
    return `${formatNumber(minutes)} min ${whole % SECONDS_PER_MINUTE} s`;
  }
  return `${formatNumber(Math.floor(minutes / MINUTES_PER_HOUR))} h ${minutes % MINUTES_PER_HOUR} min`;
}

/**
 * An amount in its currency (an ISO 4217 code), with the currency's own number of decimals.
 * An amount below one keeps more decimals, so a small cost is not rounded to nothing.
 */
export function formatMoney(money: { readonly amount: number; readonly currency: string }): string {
  const { amount, currency } = money;
  try {
    const usual = new Intl.NumberFormat(LOCALE, { style: "currency", currency });
    if (Math.abs(amount) >= 1) return usual.format(amount);
    const decimals = Math.max(
      usual.resolvedOptions().maximumFractionDigits ?? 0,
      SMALL_AMOUNT_DECIMALS,
    );
    return new Intl.NumberFormat(LOCALE, {
      style: "currency",
      currency,
      maximumFractionDigits: decimals,
    }).format(amount);
  } catch {
    // Not a code the browser can format: the amount and the code as they came.
    return `${amount} ${currency}`;
  }
}

const eitherOf = new Intl.ListFormat(LOCALE, { style: "long", type: "disjunction" });
const allOf = new Intl.ListFormat(LOCALE, { style: "long", type: "conjunction" });

/**
 * Labels (of the accepted formats, for instance) as part of a sentence, in the order given:
 * "A, B, or C", or with "and".
 */
export function formatList(labels: readonly string[], joinedBy: "or" | "and" = "or"): string {
  return (joinedBy === "or" ? eitherOf : allOf).format(labels);
}

/** A zoom as a whole percentage, where 100 shows one image pixel on one screen pixel. */
export function formatZoom(percent: number): string {
  return `${formatNumber(percent)}%`;
}
