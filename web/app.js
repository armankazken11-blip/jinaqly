"use strict";

const welcome = document.querySelector("#welcome");
const dashboard = document.querySelector("#dashboard");
const loginForm = document.querySelector("#login-form");
const registerForm = document.querySelector("#register-form");
const loginTab = document.querySelector("#show-login");
const registerTab = document.querySelector("#show-register");
const logoutButton = document.querySelector("#logout");
const tokenKey = "jinaqly.accessToken";

function showNotice(form, message = "", success = false) {
    const notice = form.querySelector(".notice");
    notice.textContent = message;
    notice.classList.toggle("success", success);
}

function showForm(register) {
    loginForm.hidden = register;
    registerForm.hidden = !register;
    loginTab.setAttribute("aria-pressed", String(!register));
    registerTab.setAttribute("aria-pressed", String(register));
    showNotice(loginForm);
    showNotice(registerForm);
}

function showProfile(user) {
    document.querySelector("#profile-name").textContent = user.full_name;
    document.querySelector("#profile-email").textContent = user.email;
    welcome.hidden = true;
    dashboard.hidden = false;
    logoutButton.hidden = false;
}

function showLogin() {
    welcome.hidden = false;
    dashboard.hidden = true;
    logoutButton.hidden = true;
    showForm(false);
}

async function request(path, { body, token, method = "GET" } = {}) {
    const headers = {};
    if (body) headers["Content-Type"] = "application/json";
    if (token) headers.Authorization = `Bearer ${token}`;

    let response;
    try {
        response = await fetch(path, {
            method,
            headers,
            body: body ? JSON.stringify(body) : undefined,
        });
    } catch {
        throw new Error("Не удалось связаться с сервером. Проверь, запущен ли Jinaqly.");
    }

    if (response.status === 204) return;
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
        let message = "Не удалось выполнить запрос. Попробуй ещё раз.";
        if (typeof result.detail === "string") message = result.detail;
        if (response.status === 422 && Array.isArray(result.detail)) {
            message = "Проверь имя, адрес электронной почты и пароль.";
        }
        if (response.status >= 500) message = "Ошибка сервера. Проверь подключение к базе данных.";
        const error = new Error(message);
        error.status = response.status;
        throw error;
    }
    return result;
}

function onSubmit(form, action) {
    form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const button = form.querySelector('button[type="submit"]');
        const label = button.textContent;
        button.disabled = true;
        button.textContent = "Подождите…";
        showNotice(form);

        try {
            const values = Object.fromEntries(new FormData(form));
            await action(values);
        } catch (error) {
            showNotice(form, error.message);
        } finally {
            button.disabled = false;
            button.textContent = label;
        }
    });
}

loginTab.addEventListener("click", () => showForm(false));
registerTab.addEventListener("click", () => showForm(true));

onSubmit(registerForm, async (values) => {
    const user = await request("/register", { method: "POST", body: values });
    registerForm.reset();
    showForm(false);
    loginForm.elements.email.value = user.email;
    showNotice(loginForm, "Аккаунт создан. Введи пароль, чтобы войти.", true);
    loginForm.elements.password.focus();
});

onSubmit(loginForm, async (values) => {
    const result = await request("/login", { method: "POST", body: values });
    const user = await request("/me", { token: result.access_token });
    sessionStorage.setItem(tokenKey, result.access_token);
    loginForm.reset();
    showProfile(user);
});

logoutButton.addEventListener("click", async () => {
    const token = sessionStorage.getItem(tokenKey);
    sessionStorage.removeItem(tokenKey);
    showLogin();
    loginForm.elements.email.focus();

    if (token) {
        try {
            await request("/logout", { method: "POST", token });
        } catch (error) {
            if (!loginForm.hidden) showNotice(loginForm, error.message);
        }
    }
});

async function restoreSession() {
    const token = sessionStorage.getItem(tokenKey);
    if (!token) return;

    try {
        const user = await request("/me", { token });
        if (sessionStorage.getItem(tokenKey) === token) showProfile(user);
    } catch (error) {
        if (sessionStorage.getItem(tokenKey) !== token) return;
        if (error.status === 401) {
            sessionStorage.removeItem(tokenKey);
            if (!loginForm.hidden) showNotice(loginForm, "Сеанс закончился. Войди снова.");
        } else if (!loginForm.hidden) {
            showNotice(loginForm, error.message);
        }
    }
}

restoreSession();
