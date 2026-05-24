# TODO Day 15 — APScheduler entry point
# Jobs:
#   every 6h  — scan invoices due within 7 days, send buyer reminder emails
#   every 1h  — check PaymentOracle events for ResolutionExecuted, update local DB
#   every 12h — flag overdue invoices (past due date, status still Funded) for recourse
