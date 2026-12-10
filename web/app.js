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
async function api(path, method='GET', data) {
 const headers = {};
 if(data !== undefined) headers['Content-Type']='application/json';
 if(token) headers.Authorization='Bearer '+token;
 const response=await fetch(path,{method,headers,...(data===undefined?{}:{body:JSON.stringify(data)})});
 if(response.status===204)return null;
 let payload; try{payload=await response.json();}catch{payload=null;}
 if(!response.ok){const detail=payload?.detail;const error=new Error(typeof detail==='string'?detail:Array.isArray(detail)?'Проверь правильность заполнения полей.':`Ошибка сервера (${response.status}).`);error.status=response.status;throw error;}
 return payload;
}
function clearToken(){token='';sessionStorage.removeItem(tokenKey);currentUser=null;}
function showAuth(){ $('loading').hidden=true;$('app').hidden=true;$('auth').hidden=false; }
function showApp(user){currentUser=user;$('loading').hidden=true;$('auth').hidden=true;$('app').hidden=false;const name=user.full_name||'Пользователь';$('sidebarName').textContent=name;$('avatar').textContent=name.trim().charAt(0).toUpperCase()||'J';$('greeting').textContent='Привет, '+name.trim().split(/\s+/)[0]+'!';$('today').textContent=new Intl.DateTimeFormat('ru-KZ',{dateStyle:'full'}).format(new Date());$('profileName').textContent=name;$('profileEmail').textContent=user.email||'—';$('profileId').textContent=user.id??'—';showPage('dashboard');}
function showPage(page){if(!pages[page])return;$('pageTitle').textContent=pages[page][0];document.querySelectorAll('#nav button[data-page]').forEach(b=>b.classList.toggle('active',b.dataset.page===page));$('dashboard').hidden=page!=='dashboard';$('profile').hidden=page!=='profile';$('placeholder').hidden=['dashboard','profile'].includes(page);if(!$('placeholder').hidden){$('placeholderIcon').textContent=pages[page][1];$('placeholderTitle').textContent=pages[page][0];$('placeholderText').textContent=pages[page][2];}}
function setAuthMode(mode){registering=mode;$('nameField').hidden=!mode;$('fullName').required=mode;$('authTitle').textContent=mode?'Регистрация':'Вход в аккаунт';$('authSubtitle').textContent=mode?'Создай свой аккаунт Jinaqly.':'Добро пожаловать!';$('authSubmit').textContent=mode?'Зарегистрироваться':'Войти';$('switchAuth').textContent=mode?'Уже есть аккаунт? Войти':'Нет аккаунта? Зарегистрироваться';$('password').autocomplete=mode?'new-password':'current-password';$('authError').textContent='';}
$('switchAuth').addEventListener('click',()=>setAuthMode(!registering));
$('authForm').addEventListener('submit',async e=>{e.preventDefault();$('authError').textContent='';$('authSubmit').disabled=true;$('switchAuth').disabled=true;try{const data={email:$('email').value.trim().toLowerCase(),password:$('password').value};if(registering){await api('/register','POST',{...data,full_name:$('fullName').value.trim()});setAuthMode(false);$('authSubtitle').textContent='Аккаунт создан. Входим…';}const login=await api('/login','POST',data);if(!login?.access_token)throw new Error('Сервер не вернул токен.');token=login.access_token;const user=await api('/me');sessionStorage.setItem(tokenKey,token);$('password').value='';showApp(user);}catch(error){clearToken();$('authError').textContent=error.message==='Failed to fetch'?'Не удалось подключиться к FastAPI. Проверь, запущен ли сервер.':error.message;}finally{$('authSubmit').disabled=false;$('switchAuth').disabled=false;}});
async function logout(){try{if(token)await api('/logout','POST');}catch(error){console.warn('Ошибка выхода:',error.message);}finally{clearToken();setAuthMode(false);$('password').value='';showAuth();}}
$('logout').addEventListener('click',logout);$('profileLogout').addEventListener('click',logout);
document.querySelectorAll('[data-page]').forEach(b=>b.addEventListener('click',()=>showPage(b.dataset.page)));document.querySelectorAll('[data-go]').forEach(b=>b.addEventListener('click',()=>showPage(b.dataset.go)));
const dialog=$('operationDialog');function setType(type){document.querySelectorAll('[data-type]').forEach(b=>b.classList.toggle('active',b.dataset.type===type));$('toAccount').hidden=type!=='transfer';$('categoryLabel').hidden=type==='transfer';$('accountLabel').firstChild.textContent=type==='transfer'?'Со счёта':'Счёт';}
$('addOperation').addEventListener('click',()=>{$('operationForm').reset();setType('income');dialog.showModal();});$('closeDialog').addEventListener('click',()=>dialog.close());dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();}});document.querySelectorAll('[data-type]').forEach(b=>b.addEventListener('click',()=>setType(b.dataset.type)));$('operationForm').addEventListener('submit',e=>e.preventDefault());
(async()=>{if(token){try{showApp(await api('/me'));return;}catch(error){clearToken();if(error.status!==401)$('authError').textContent='Не удалось восстановить сеанс. Войди снова.';}}showAuth();})();
