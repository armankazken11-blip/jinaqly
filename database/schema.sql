BEGIN;

CREATE TABLE app_users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email text NOT NULL CHECK (email = lower(btrim(email)) AND email <> ''),
    display_name text NOT NULL CHECK (btrim(display_name) <> ''),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (email)
);

CREATE TABLE accounts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES app_users (id),
    name text NOT NULL CHECK (btrim(name) <> ''),
    currency_code text NOT NULL DEFAULT 'KZT' CHECK (currency_code ~ '^[A-Z]{3}$'),
    opening_balance numeric(16, 2) NOT NULL DEFAULT 0
        CHECK (opening_balance <> 'NaN'::numeric),
    UNIQUE (user_id, id)
);

CREATE TABLE categories (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES app_users (id),
    name text NOT NULL CHECK (btrim(name) <> ''),
    kind text NOT NULL CHECK (kind IN ('income', 'expense')),
    UNIQUE (user_id, kind, name),
    UNIQUE (user_id, id, kind)
);

CREATE TABLE transactions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL,
    account_id bigint NOT NULL,
    category_id bigint NOT NULL,
    kind text NOT NULL CHECK (kind IN ('income', 'expense')),
    amount numeric(16, 2) NOT NULL CHECK (amount > 0 AND amount <> 'NaN'::numeric),
    occurred_on date NOT NULL DEFAULT current_date,
    note text,
    FOREIGN KEY (user_id, account_id) REFERENCES accounts (user_id, id),
    FOREIGN KEY (user_id, category_id, kind) REFERENCES categories (user_id, id, kind)
);

CREATE INDEX transactions_account_date_idx ON transactions (user_id, account_id, occurred_on);
CREATE INDEX transactions_category_idx ON transactions (user_id, category_id, kind);

CREATE VIEW account_balances AS
SELECT
    a.user_id,
    a.id AS account_id,
    a.name,
    a.currency_code,
    a.opening_balance + COALESCE(SUM(
        CASE t.kind WHEN 'income' THEN t.amount WHEN 'expense' THEN -t.amount END
    ), 0) AS balance
FROM accounts AS a
LEFT JOIN transactions AS t ON t.user_id = a.user_id AND t.account_id = a.id
GROUP BY a.id;

COMMIT;

CREATE TABLE jinaqly.auth_sessions (
    id SERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES jinaqly.users(id) ON DELETE CASCADE,
    refresh_hash TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ NOT NULL
);