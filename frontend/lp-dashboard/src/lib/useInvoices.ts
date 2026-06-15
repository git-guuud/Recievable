"use client";

import { useReadContract, useReadContracts } from "wagmi";
import { CONTRACT_ADDRESSES, INVOICE_NFT_ABI } from "./contracts";

export const GRADES = ["A", "B", "C", "D"] as const;
export const STATUSES = ["Pending", "Funded", "Repaid", "Defaulted"] as const;

// Mirrors InvoiceNFT.Invoice (getMetadata tuple), with derived display fields.
export interface Invoice {
  tokenId: number;
  issuer: string;
  payerId: string;
  faceValue: bigint;
  advanceAmount: bigint;
  reserveAmount: bigint;
  dueDate: bigint;
  riskGrade: number;
  discountBps: number;
  status: number;
  modelRegistryHash: string;
  grade: string;
  statusLabel: string;
}

type RawInvoice = {
  issuer: string;
  payerId: string;
  faceValue: bigint;
  advanceAmount: bigint;
  reserveAmount: bigint;
  dueDate: bigint;
  riskGrade: number;
  discountBps: number;
  status: number;
  modelRegistryHash: string;
  ipfsDocHash: string;
  underwriterSig: string;
};

/** Reads every minted InvoiceNFT's on-chain metadata via a single multicall. */
export function useInvoices() {
  const { data: total } = useReadContract({
    address: CONTRACT_ADDRESSES.invoiceNFT,
    abi: INVOICE_NFT_ABI,
    functionName: "totalMinted",
  });

  const count = total ? Number(total) : 0;
  const { data: metas, isLoading } = useReadContracts({
    contracts: Array.from({ length: count }, (_, i) => ({
      address: CONTRACT_ADDRESSES.invoiceNFT,
      abi: INVOICE_NFT_ABI,
      functionName: "getMetadata",
      args: [BigInt(i)],
    })),
    query: { enabled: count > 0 },
  });

  const invoices: Invoice[] = (metas ?? [])
    .map((r, i): Invoice | null => {
      const inv = r.result as unknown as RawInvoice | undefined;
      if (!inv) return null;
      return {
        tokenId: i,
        issuer: inv.issuer,
        payerId: inv.payerId,
        faceValue: inv.faceValue,
        advanceAmount: inv.advanceAmount,
        reserveAmount: inv.reserveAmount,
        dueDate: inv.dueDate,
        riskGrade: inv.riskGrade,
        discountBps: inv.discountBps,
        status: inv.status,
        modelRegistryHash: inv.modelRegistryHash,
        grade: GRADES[inv.riskGrade] ?? "?",
        statusLabel: STATUSES[inv.status] ?? "Unknown",
      };
    })
    .filter((x): x is Invoice => x !== null);

  return { invoices, count, isLoading };
}
