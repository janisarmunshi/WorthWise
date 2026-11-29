-- Pre-flight for the reports rebuild (design check 12). Read-only. Run as a role that
-- bypasses row-level security, otherwise it returns nothing.

-- 1. lines posted directly to heading accounts
SELECT a.household_id, a.code, a.name, t.currency, count(*) AS lines,
       sum(CASE WHEN l.direction::text = a.normal_balance::text THEN l.amount ELSE -l.amount END) AS net
FROM transaction_line l
JOIN "transaction" t ON t.id = l.transaction_id AND t.status = 'posted' AND t.deleted_at IS NULL
JOIN account a ON a.id = l.account_id
WHERE EXISTS (SELECT 1 FROM account c WHERE c.parent_account_id = a.id)
GROUP BY a.household_id, a.code, a.name, t.currency
ORDER BY a.household_id, a.code;

-- 2. inactive accounts that still have a balance
SELECT a.household_id, a.code, a.name, t.currency,
       sum(CASE WHEN l.direction::text = a.normal_balance::text THEN l.amount ELSE -l.amount END) AS net
FROM transaction_line l
JOIN "transaction" t ON t.id = l.transaction_id AND t.status = 'posted' AND t.deleted_at IS NULL
JOIN account a ON a.id = l.account_id
WHERE NOT a.is_active
GROUP BY a.household_id, a.code, a.name, t.currency
HAVING sum(CASE WHEN l.direction::text = a.normal_balance::text THEN l.amount ELSE -l.amount END) <> 0
ORDER BY a.household_id, a.code;
