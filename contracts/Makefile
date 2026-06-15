.PHONY: install build test deploy-testnet

install:
	forge install OpenZeppelin/openzeppelin-contracts@v5.0.2
	forge install foundry-rs/forge-std

build:
	forge build

test:
	forge test -vv

deploy-testnet:
	forge script script/Deploy.s.sol:Deploy \
		--rpc-url $(MANTLE_SEPOLIA_RPC_URL) \
		--broadcast \
		--verify \
		--verifier blockscout \
		--verifier-url https://explorer.testnet.mantle.xyz/api
