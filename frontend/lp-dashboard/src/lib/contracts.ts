// TODO: import ABIs from contracts/out/ after `forge build`

export const CONTRACT_ADDRESSES = {
  invoiceNFT:    process.env.NEXT_PUBLIC_INVOICE_NFT_ADDRESS    as `0x${string}`,
  factoringPool: process.env.NEXT_PUBLIC_FACTORING_POOL_ADDRESS as `0x${string}`,
  usdc:          process.env.NEXT_PUBLIC_USDC_ADDRESS           as `0x${string}`,
} as const;

export const INVOICE_NFT_ABI = [] as const;
export const FACTORING_POOL_ABI = [] as const;
