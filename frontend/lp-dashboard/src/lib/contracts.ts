import {
  INVOICE_NFT_ABI,
  FACTORING_POOL_ABI,
  MODEL_REGISTRY_ABI,
  ERC20_ABI,
} from "./abis";

export const CONTRACT_ADDRESSES = {
  invoiceNFT: process.env.NEXT_PUBLIC_INVOICE_NFT_ADDRESS as `0x${string}`,
  factoringPool: process.env.NEXT_PUBLIC_FACTORING_POOL_ADDRESS as `0x${string}`,
  modelRegistry: process.env.NEXT_PUBLIC_MODEL_REGISTRY_ADDRESS as `0x${string}`,
  usdc: process.env.NEXT_PUBLIC_USDC_ADDRESS as `0x${string}`,
} as const;

export { INVOICE_NFT_ABI, FACTORING_POOL_ABI, MODEL_REGISTRY_ABI, ERC20_ABI };
