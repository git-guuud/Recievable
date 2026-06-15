import { mantleSepolia } from "./chains";

const EXPLORER = mantleSepolia.blockExplorers.default.url.replace(/\/$/, "");

export function txUrl(hash: string): string {
  return `${EXPLORER}/tx/${hash}`;
}

export function addressUrl(addr: string): string {
  return `${EXPLORER}/address/${addr}`;
}

export function tokenUrl(addr: string, tokenId: number | string): string {
  return `${EXPLORER}/token/${addr}/instance/${tokenId}`;
}

/** 0x1234… abcd — middle-elided hex for addresses and tx hashes. */
export function shortHex(hex: string, lead = 6, tail = 4): string {
  if (!hex) return "—";
  if (hex.length <= lead + tail + 2) return hex;
  return `${hex.slice(0, lead)}…${hex.slice(-tail)}`;
}

export const USDC_DECIMALS = 6;

/** Convert USDC minor units (bigint) to a human-readable string. */
export function usdc(v: bigint | undefined, maxFrac = 2): string {
  if (v === undefined) return "—";
  return (Number(v) / 10 ** USDC_DECIMALS).toLocaleString(undefined, {
    maximumFractionDigits: maxFrac,
  });
}

/** Convert a USDC amount (human units) to integer minor units as bigint. */
export function toMinor(usdAmount: number): bigint {
  return BigInt(Math.round(usdAmount * 10 ** USDC_DECIMALS));
}
