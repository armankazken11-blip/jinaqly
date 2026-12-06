-- Демонстрационные записи откатываются после проверки.
BEGIN;

DO $$
DECLARE
    owner_id bigint;
    other_user_id bigint;
    demo_account_id bigint;
    income_category_id bigint;
    expense_category_id bigint;
    actual_balance numeric;
BEGIN
    INSERT INTO app_users (email, display_name)
    VALUES ('demo-' || txid_current() || '@example.invalid', 'Демо')
    RETURNING id INTO owner_id;

    INSERT INTO app_users (email, display_name)
    VALUES ('other-' || txid_current() || '@example.invalid', 'Другой пользователь')
    RETURNING id INTO other_user_id;

    INSERT INTO accounts (user_id, name, opening_balance)
    VALUES (owner_id, 'Kaspi', 145000)
    RETURNING id INTO demo_account_id;

    SELECT balance INTO STRICT actual_balance
    FROM account_balances WHERE account_id = demo_account_id;
    IF actual_balance <> 145000 THEN
        RAISE EXCEPTION 'Неверный баланс счёта без операций: %', actual_balance;
    END IF;

    INSERT INTO categories (user_id, name, kind)
    VALUES (owner_id, 'Зарплата', 'income')
    RETURNING id INTO income_category_id;

    INSERT INTO categories (user_id, name, kind)
    VALUES (owner_id, 'Покупки', 'expense')
    RETURNING id INTO expense_category_id;

    INSERT INTO transactions (user_id, account_id, category_id, kind, amount)
    VALUES
        (owner_id, demo_account_id, income_category_id, 'income', 180000),
        (owner_id, demo_account_id, expense_category_id, 'expense', 75000);

    SELECT balance INTO STRICT actual_balance
    FROM account_balances WHERE account_id = demo_account_id;
    IF actual_balance <> 250000 THEN
        RAISE EXCEPTION 'Ожидалось 250 000 KZT, получено %', actual_balance;
    END IF;

    BEGIN
        INSERT INTO transactions (user_id, account_id, category_id, kind, amount)
        VALUES (other_user_id, demo_account_id, income_category_id, 'income', 100);
        RAISE EXCEPTION 'Удалось записать операцию на чужой счёт';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;

    BEGIN
        INSERT INTO transactions (user_id, account_id, category_id, kind, amount)
        VALUES (owner_id, demo_account_id, expense_category_id, 'income', 100);
        RAISE EXCEPTION 'Удалось выбрать категорию другого типа';
    EXCEPTION WHEN foreign_key_violation THEN
        NULL;
    END;

    RAISE NOTICE 'Проверка пройдена. Баланс: % KZT', actual_balance;
END
$$;

ROLLBACK;
