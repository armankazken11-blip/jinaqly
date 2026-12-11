'use strict';
const $ = id => document.getElementById(id);
const tokenKey = 'jinaqly_token';
let token = sessionStorage.getItem(tokenKey) || '';
let registering = false;
let currentUser = null;
const pages = {
 dashboard:['Главная','',''], accounts:['Счета','▤','Здесь можно будет создавать счета, выбирать валюту и просматривать остатки.'],
 transactions:['Операции','⇄','Здесь появится история доходов, расходов и переводов.'], analytics:['Аналитика','▥','Здесь будут графики доходов и расходов по категориям.'],
 savings:['Накопления','◎','Здесь будут финансовые цели и прогресс накоплений.'], debts:['Долги','≋','Здесь будет учёт долгов.'],
 business:['Бизнес и аналитика','▣','Здесь будет учёт доходов, расходов и прибыли бизнеса.'], employees:['Сотрудники','♙','Здесь будет список сотрудников и расчёт зарплаты.'], profile:['Профиль','','']
};
let refreshPromise = null;

async function refreshAccessToken() {
    if (!refreshPromise) {
        refreshPromise = (async () => {
            const response = await fetch('/refresh', {
                method: 'POST',
                credentials: 'same-origin'
            });

            if (!response.ok) {
                const error = new Error('Не удалось обновить сессию');
                error.status = response.status;
                throw error;
            }

            const data = await response.json();

            token = data.access_token;
            sessionStorage.setItem(tokenKey, token);
        })().finally(() => {
            refreshPromise = null;
        });
    }

    return refreshPromise;
}

async function api(path, method = 'GET', data, retry = true) {
    const usedToken = token;
    const headers = {};

    if (data !== undefined) {
        headers['Content-Type'] = 'application/json';
    }

    if (token) {
        headers.Authorization = 'Bearer ' + token;
    }

    const response = await fetch(path, {
        method,
        headers,
        credentials: 'same-origin',
        ...(data === undefined ? {} : {
            body: JSON.stringify(data)
        })
    });

    if (
        response.status === 401 &&
        retry &&
        !['/login', '/register', '/refresh', '/logout'].includes(path)
    ) {
        try {
            if (!token || token === usedToken) {
                await refreshAccessToken();
            }
        } catch (error) {
            if (error.status === 401) {
                clearToken();
                showAuth();
            }
            throw error;
        }

        return api(path, method, data, false);
    }

    if (response.status === 204) return null;

    let payload;

    try {
        payload = await response.json();
    } catch {
        payload = null;
    }

    if (!response.ok) {
        const detail = payload?.detail;

        const error = new Error(
            typeof detail === 'string'
                ? detail
                : `Ошибка сервера (${response.status}).`
        );

        error.status = response.status;
        throw error;
    }

    return payload;
}
function clearToken(){token='';sessionStorage.removeItem(tokenKey);currentUser=null;}
function showAuth(){ $('loading').hidden=true;$('app').hidden=true;$('auth').hidden=false; }
function showApp(user){currentUser=user;$('loading').hidden=true;$('auth').hidden=true;$('app').hidden=false;const name=user.full_name||'Пользователь';$('sidebarName').textContent=name;$('avatar').textContent=name.trim().charAt(0).toUpperCase()||'J';$('greeting').textContent='Привет, '+name.trim().split(/\s+/)[0]+'!';$('today').textContent=new Intl.DateTimeFormat('ru-KZ',{dateStyle:'full'}).format(new Date());$('profileName').textContent=name;$('profileEmail').textContent=user.email||'—';$('profileId').textContent=user.id??'—';showPage('dashboard');}
function showPage(page){if(!pages[page])return;$('pageTitle').textContent=pages[page][0];document.querySelectorAll('#nav button[data-page]').forEach(b=>b.classList.toggle('active',b.dataset.page===page));$('dashboard').hidden=page!=='dashboard';$('profile').hidden=page!=='profile';$('placeholder').hidden=['dashboard','profile'].includes(page);if(!$('placeholder').hidden){$('placeholderIcon').textContent=pages[page][1];$('placeholderTitle').textContent=pages[page][0];$('placeholderText').textContent=pages[page][2];}}
function setAuthMode(mode){registering=mode;$('nameField').hidden=!mode;$('fullName').required=mode;$('authTitle').textContent=mode?'Регистрация':'Вход в аккаунт';$('authSubtitle').textContent=mode?'Создай свой аккаунт Jinaqly.':'Добро пожаловать!';$('authSubmit').textContent=mode?'Зарегистрироваться':'Войти';$('switchAuth').textContent=mode?'Уже есть аккаунт? Войти':'Нет аккаунта? Зарегистрироваться';$('password').autocomplete=mode?'new-password':'current-password';$('authError').textContent='';}
$('switchAuth').addEventListener('click',()=>setAuthMode(!registering));
$('authForm').addEventListener('submit',async e=>{e.preventDefault();$('authError').textContent='';$('authSubmit').disabled=true;$('switchAuth').disabled=true;try{const data={email:$('email').value.trim().toLowerCase(),password:$('password').value};if(registering){await api('/register','POST',{...data,full_name:$('fullName').value.trim()});setAuthMode(false);$('authSubtitle').textContent='Аккаунт создан. Входим…';}const login=await api('/login','POST',data);if(!login?.access_token)throw new Error('Сервер не вернул токен.');token=login.access_token;const user=await api('/me');sessionStorage.setItem(tokenKey,token);$('password').value='';showApp(user);}catch(error){clearToken();$('authError').textContent=error.message==='Failed to fetch'?'Не удалось подключиться к FastAPI. Проверь, запущен ли сервер.':error.message;}finally{$('authSubmit').disabled=false;$('switchAuth').disabled=false;}});
async function logout(){try{if (refreshPromise) {
    await refreshPromise.catch(() => {});
}
await api('/logout', 'POST');}catch(error){console.warn('Ошибка выхода:',error.message);}finally{clearToken();setAuthMode(false);$('password').value='';showAuth();}}
$('logout').addEventListener('click',logout);$('profileLogout').addEventListener('click',logout);
document.querySelectorAll('[data-page]').forEach(b=>b.addEventListener('click',()=>showPage(b.dataset.page)));document.querySelectorAll('[data-go]').forEach(b=>b.addEventListener('click',()=>showPage(b.dataset.go)));
const dialog=$('operationDialog');function setType(type){document.querySelectorAll('[data-type]').forEach(b=>b.classList.toggle('active',b.dataset.type===type));$('toAccount').hidden=type!=='transfer';$('categoryLabel').hidden=type==='transfer';$('accountLabel').firstChild.textContent=type==='transfer'?'Со счёта':'Счёт';}
$('addOperation').addEventListener('click',()=>{$('operationForm').reset();setType('income');dialog.showModal();});$('closeDialog').addEventListener('click',()=>dialog.close());dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();}});document.querySelectorAll('[data-type]').forEach(b=>b.addEventListener('click',()=>setType(b.dataset.type)));$('operationForm').addEventListener('submit',e=>e.preventDefault());
(async () => {
    try {
        showApp(await api('/me'));
    } catch {
        clearToken();
        showAuth();
    }
})();


const currencyOptions = `
    <option value="KZT">KZT — Тенге</option>
    <option value="USD">USD — Доллар</option>
    <option value="EUR">EUR — Евро</option>
    <option value="TRY">TRY — Лира</option>
`;

const financePages = {
    accounts: {
        button: 'Добавить счёт',
        title: 'Новый счёт',
        fields: `
            <label>Название счёта
                <input name="name" maxlength="100" required>
            </label>
            <label>Тип счёта
                <select name="kind">
                    <option value="bank">Банковский</option>
                    <option value="cash">Наличные</option>
                    <option value="savings">Накопительный</option>
                </select>
            </label>
            <label>Валюта
                <select name="currency_code">${currencyOptions}</select>
            </label>
            <label>Начальный баланс
                <input name="opening_balance" type="number"
                    step="0.01" value="0" required>
            </label>
        `
    },

    savings: {
        button: 'Создать цель',
        title: 'Новое накопление',
        fields: `
            <label>Название цели
                <input name="name" maxlength="100"
                    placeholder="Например, ноутбук" required>
            </label>
            <label>Целевая сумма
                <input name="target_amount" type="number"
                    min="0.01" step="0.01" required>
            </label>
            <label>Уже накоплено
                <input name="opening_balance" type="number"
                    min="0" step="0.01" value="0" required>
            </label>
            <label>Валюта
                <select name="currency_code">${currencyOptions}</select>
            </label>
            <label>Срок накопления
                <input name="target_date" type="date">
            </label>
        `
    },

    debts: {
        button: 'Добавить долг',
        title: 'Новый долг',
        fields: `
            <label>Тип долга
                <select name="direction">
                    <option value="receivable">Мне должны</option>
                    <option value="payable">Я должен</option>
                </select>
            </label>
            <label>Имя человека
                <input name="person_name" maxlength="100" required>
            </label>
            <label>Сумма долга
                <input name="original_amount" type="number"
                    min="0.01" step="0.01" required>
            </label>
            <label>Валюта
                <select name="currency_code">${currencyOptions}</select>
            </label>
            <label>Дата возврата
                <input name="due_on" type="date">
            </label>
        `
    },

    employees: {
        button: 'Добавить сотрудника',
        title: 'Новый сотрудник',
        fields: `
            <label>Имя и фамилия
                <input name="full_name" maxlength="100" required>
            </label>
            <label>Должность
                <input name="job_title" maxlength="100" required>
            </label>
            <label>Тип оплаты
                <select name="pay_type">
                    <option value="fixed">Оклад</option>
                    <option value="hourly">Почасовая</option>
                    <option value="per_shift">За смену</option>
                </select>
            </label>
            <label>Зарплата / ставка
                <input name="pay_rate" type="number"
                    min="0.01" step="0.01" required>
            </label>
            <label>Валюта
                <select name="currency_code">${currencyOptions}</select>
            </label>
            <label>Дата трудоустройства
                <input name="hired_on" type="date">
            </label>
        `
    }
};

let financePage = '';
let financeRequest = 0;

const financeSection = document.createElement('section');
financeSection.className = 'page';
financeSection.hidden = true;
$('placeholder').after(financeSection);

const financeButton = document.createElement('button');
financeButton.className = 'primary';
financeButton.type = 'button';
financeButton.hidden = true;
$('addOperation').after(financeButton);

const financeDialog = document.createElement('dialog');
document.body.appendChild(financeDialog);

function formatMoney(amount, currency = 'KZT') {
    return new Intl.NumberFormat('ru-KZ', {
        style: 'currency',
        currency: currency
    }).format(Number(amount || 0));
}

function createFinanceCard(title, description, amount) {
    const card = document.createElement('article');
    card.className = 'panel';
    card.style.marginBottom = '15px';

    const name = document.createElement('h3');
    name.textContent = title;

    const info = document.createElement('p');
    info.className = 'muted';
    info.style.marginTop = '8px';
    info.textContent = description;

    const balance = document.createElement('h2');
    balance.style.marginTop = '15px';
    balance.style.color = 'var(--green)';
    balance.textContent = amount;

    card.append(name, info, balance);

    return card;
}

async function loadFinancePage(page) {
    const request = ++financeRequest;
    financeSection.textContent = 'Загрузка...';

    try {
        const items = await api('/' + page);

        if (financePage !== page || request !== financeRequest) {
            return;
        }

        financeSection.replaceChildren();

        if (!items.length) {
            const empty = createFinanceCard(
                pages[page][0],
                'Пока здесь ничего нет. Добавь первую запись.',
                ''
            );

            financeSection.appendChild(empty);
            return;
        }

        items.forEach(item => {
            let card;

            if (page === 'accounts') {
                const types = {
                    cash: 'Наличные',
                    bank: 'Банковский счёт',
                    savings: 'Накопительный счёт'
                };

                card = createFinanceCard(
                    item.name,
                    types[item.kind] || item.kind,
                    formatMoney(
                        item.balance ?? item.opening_balance,
                        item.currency_code
                    )
                );
            }

            if (page === 'savings') {
                card = createFinanceCard(
                    item.name,
                    'Цель: ' + formatMoney(
                        item.target_amount,
                        item.currency_code
                    ),
                    formatMoney(
                        item.saved_amount,
                        item.currency_code
                    )
                );

                const percent = Math.max(
                    0,
                    Math.min(100, Number(item.progress_percent || 0))
                );

                const progress = document.createElement('progress');
                progress.max = 100;
                progress.value = percent;
                progress.style.width = '100%';
                progress.style.marginTop = '15px';
                progress.style.accentColor = 'var(--green)';

                const label = document.createElement('p');
                label.className = 'muted';
                label.textContent = 'Выполнено: ' + percent.toFixed(1) + '%';

                card.append(progress, label);
            }

            if (page === 'debts') {
                card = createFinanceCard(
                    item.person_name,
                    item.direction === 'receivable'
                        ? 'Мне должны'
                        : 'Я должен',
                    formatMoney(
                        item.remaining_amount ?? item.original_amount,
                        item.currency_code
                    )
                );

                if (item.direction === 'payable') {
                    card.querySelector('h2').style.color = '#b33232';
                }
            }

            if (page === 'employees') {
                const payTypes = {
                    fixed: 'Оклад',
                    hourly: 'Почасовая',
                    per_shift: 'За смену'
                };

                card = createFinanceCard(
                    item.full_name,
                    item.job_title + ' · ' + payTypes[item.pay_type],
                    formatMoney(
                        item.pay_rate,
                        item.currency_code
                    )
                );
            }
if (page === 'savings' && card) {
    const deposit = document.createElement('button');
    deposit.className = 'primary';
    deposit.textContent = '+ Пополнить';
    deposit.style.marginTop = '15px';
    deposit.style.marginRight = '10px';
    deposit.onclick = () => moveSavings(item, false);

    const withdraw = document.createElement('button');
    withdraw.className = 'secondary';
    withdraw.textContent = 'Снять';
    withdraw.onclick = () => moveSavings(item, true);

    card.append(deposit, withdraw);
}
            if (card) financeSection.appendChild(card);
        });

    } catch (error) {
        if (financePage === page && request === financeRequest) {
            financeSection.textContent = error.message;
        }
    }
}

function openFinanceDialog() {
    const page = financePage;
    const config = financePages[page];

    if (!config) return;

    financeDialog.innerHTML = `
        <form>
            <div class="panel-head">
                <h2>${config.title}</h2>
                <button type="button" class="icon-btn">×</button>
            </div>

            ${config.fields}

            <p class="error" role="alert"></p>

            <button class="primary" type="submit">
                Сохранить
            </button>
        </form>
    `;

    const form = financeDialog.querySelector('form');
    const close = financeDialog.querySelector('.icon-btn');
    const errorText = financeDialog.querySelector('.error');
    const submit = form.querySelector('[type="submit"]');

    close.onclick = () => financeDialog.close();

    form.onsubmit = async event => {
        event.preventDefault();

        const data = Object.fromEntries(new FormData(form));

        Object.keys(data).forEach(key => {
            if (data[key] === '') delete data[key];
        });

        submit.disabled = true;
        errorText.textContent = '';

        try {
            await api('/' + page, 'POST', data);

            financeDialog.close();

            if (financePage === page) {
                await loadFinancePage(page);
            }
        } catch (error) {
            errorText.textContent = error.message;
        } finally {
            submit.disabled = false;
        }
    };

    financeDialog.showModal();
}

financeButton.addEventListener('click', openFinanceDialog);

const originalShowPage = showPage;

showPage = function(page) {
    originalShowPage(page);

    financePage = page;

    const config = financePages[page];

    financeSection.hidden = !config;
    financeButton.hidden = !config;
    $('addOperation').hidden = Boolean(config);

    if (config) {
        $('placeholder').hidden = true;
        financeButton.textContent = '+ ' + config.button;
        loadFinancePage(page);
    }
};


const operationForm = $('operationForm');
const operationAccount = $('accountLabel').querySelector('select');
const operationDestination = $('toAccount').querySelector('select');
const operationCategory = $('categoryLabel').querySelector('select');
const operationAmount = operationForm.querySelector('input[type="number"]');
const operationNote = operationForm.querySelector('input[maxlength="200"]');
const operationSubmit = operationForm.querySelector('[type="submit"]');
const operationMessage = operationForm.querySelector('.development');

let operationAccounts = [];
let operationCategories = [];
let operationLoadId = 0;
let operationSaving = false;

function getOperationType() {
    return document.querySelector('[data-type].active').dataset.type;
}

function fillOptions(select, items, placeholder) {
    select.replaceChildren(new Option(placeholder, ''));

    items.forEach(item => {
        select.add(new Option(item.name, item.id));
    });
}

function updateDestinationAccounts() {
    const selected = operationAccounts.find(
        a => String(a.id) === operationAccount.value
    );

    const available = operationAccounts.filter(a =>
        selected &&
        a.id !== selected.id &&
        a.currency_code === selected.currency_code
    );

    fillOptions(
        operationDestination,
        available,
        'Выберите счёт'
    );

    operationAmount.parentElement.firstChild.textContent =
        'Сумма, ' + (selected?.currency_code || 'KZT');
}

async function loadOperationFields() {
    const request = ++operationLoadId;
    const kind = getOperationType();

    operationSubmit.disabled = true;
    operationAccount.disabled = true;
    operationCategory.disabled = true;
    operationDestination.disabled = true;
    operationMessage.textContent = 'Загрузка...';

    try {
        await api('/categories/defaults', 'POST');

        const [accounts, categories] = await Promise.all([
            api('/accounts'),
            api('/categories')
        ]);

        if (request !== operationLoadId || !dialog.open) return;

        operationAccounts = accounts;
        operationCategories = categories;

        fillOptions(
            operationAccount,
            accounts,
            'Выберите счёт'
        );

        fillOptions(
            operationCategory,
            categories.filter(c => c.kind === kind),
            'Выберите категорию'
        );

        operationAccount.disabled = !accounts.length;
        operationAccount.required = true;

        operationCategory.disabled = kind === 'transfer';
        operationCategory.required = kind !== 'transfer';

        operationDestination.disabled = kind !== 'transfer';
        operationDestination.required = kind === 'transfer';

        updateDestinationAccounts();

        operationSubmit.disabled =
            !accounts.length ||
            operationSaving ||
            (kind === 'transfer' && accounts.length < 2);

        operationMessage.textContent = !accounts.length
            ? 'Сначала создайте счёт'
            : kind === 'transfer' && accounts.length < 2
                ? 'Для перевода нужны два счёта'
                : '';

    } catch (error) {
        if (request === operationLoadId) {
            operationMessage.textContent = error.message;
        }
    }
}

operationAccount.addEventListener(
    'change',
    updateDestinationAccounts
);

$('addOperation').addEventListener(
    'click',
    loadOperationFields
);

document.querySelectorAll('[data-type]').forEach(button => {
    button.addEventListener('click', loadOperationFields);
});

operationForm.addEventListener('submit', async event => {
    event.preventDefault();

    if (operationSaving) return;

    const kind = getOperationType();

    const data = {
        kind: kind,
        account_id: Number(operationAccount.value),
        amount: operationAmount.value,
        note: operationNote.value.trim()
    };

    if (kind === 'transfer') {
        data.destination_account_id =
            Number(operationDestination.value);
    } else {
        data.category_id =
            Number(operationCategory.value);
    }

    operationSaving = true;
    operationSubmit.disabled = true;
    operationMessage.textContent = '';

    const tabs = document.querySelectorAll('[data-type]');
    tabs.forEach(button => button.disabled = true);

    try {
        await api('/operations', 'POST', data);

        dialog.close();

        const activePage =
            document.querySelector('#nav button.active');

        showPage(activePage?.dataset.page || 'dashboard');

    } catch (error) {
        operationMessage.textContent = error.message;
    } finally {
        operationSaving = false;
        operationSubmit.disabled = false;
        tabs.forEach(button => button.disabled = false);
    }
});

async function loadOperationHistory() {
    financeSection.textContent = 'Загрузка...';

    try {
        const operations = await api('/operations');

        if (financePage !== 'transactions') return;

        financeSection.replaceChildren();

        if (!operations.length) {
            financeSection.textContent = 'Операций пока нет';
            return;
        }

        operations.forEach(item => {
            const names = {
                income: 'Доход',
                expense: 'Расход',
                transfer: 'Перевод'
            };

            const sign = item.kind === 'income'
                ? '+'
                : item.kind === 'expense' ? '−' : '';

            const description = item.kind === 'transfer'
                ? item.account_name + ' → ' + item.destination_name
                : item.account_name + ' · ' + item.category_name;

            const card = createFinanceCard(
                names[item.kind],
                description + ' · ' + item.occurred_on,
                sign + formatMoney(item.amount, item.currency_code)
            );

            if (item.kind === 'expense') {
                card.querySelector('h2').style.color = '#b33232';
            }

            if (item.note) {
                const note = document.createElement('p');
                note.textContent = item.note;
                card.appendChild(note);
            }

            financeSection.appendChild(card);
        });

    } catch (error) {
        if (financePage === 'transactions') {
            financeSection.textContent = error.message;
        }
    }
}

function sumByCurrency(items, field) {
    const totals = {};

    items.forEach(item => {
        const currency = item.currency_code;

        totals[currency] =
            (totals[currency] || 0) + Number(item[field] || 0);
    });

    return Object.entries(totals).map(([currency, amount]) =>
        formatMoney(amount, currency)
    ).join(' / ') || '0 ₸';
}

async function loadDashboardBalance() {
    try {
        const [accounts, operations] = await Promise.all([
            api('/accounts'),
            api('/operations')
        ]);

        if (financePage !== 'dashboard') return;

        const balance = $('dashboard').querySelector('.balance');

        balance.querySelector('h2').textContent =
            sumByCurrency(accounts, 'balance');

        balance.querySelector('small').textContent =
            'По всем счетам';

        const today = new Date();

        const month = today.getFullYear() + '-' +
            String(today.getMonth() + 1).padStart(2, '0');

        const monthly = operations.filter(o =>
            o.occurred_on.startsWith(month)
        );

        const metrics = $('dashboard').querySelectorAll('.metric h3');

        metrics[0].textContent = sumByCurrency(
            monthly.filter(o => o.kind === 'income'),
            'amount'
        );

        metrics[1].textContent = sumByCurrency(
            monthly.filter(o => o.kind === 'expense'),
            'amount'
        );

        metrics[2].textContent = sumByCurrency(
            accounts.filter(a => a.kind === 'savings'),
            'balance'
        );

    } catch (error) {
        console.error(error.message);
    }
}

const previousShowPage = showPage;

showPage = function(page) {
    previousShowPage(page);

    if (page === 'transactions') {
        $('placeholder').hidden = true;
        financeSection.hidden = false;
        loadOperationHistory();
    }

    if (page === 'dashboard') {
        loadDashboardBalance();
    }
};