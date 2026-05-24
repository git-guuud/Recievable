# TODO Day 9 — three verification checks
# 1. opencorporates_lookup(payer_name) → entity age, jurisdiction, status, filings
# 2. send_buyer_confirmation_email(buyer_email, invoice_data) → confirmation token
#    MOCK: demo uses a controlled buyer email we own — see design.md §6.1
# 3. double_pledge_check(payer_id, invoice_number, amount) → queries InvoiceNFT.pledgeRegistry on-chain
