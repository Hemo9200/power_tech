function tg(){document.body.classList.toggle('open')}
function syncThemeBtns(m){
  var d=document.getElementById('th-dark'),l=document.getElementById('th-light');
  if(d) d.classList.toggle('active',m==='dark');
  if(l) l.classList.toggle('active',m==='light');
}
function setTheme(m){
  document.documentElement.setAttribute('data-theme',m);
  try{localStorage.setItem('pt_theme',m);}catch(e){}
  syncThemeBtns(m);
}
function syncAccentBtns(a){
  document.querySelectorAll('[data-acc]').forEach(function(b){
    b.classList.toggle('active',b.getAttribute('data-acc')===a);
  });
}
function setAccent(a){
  document.documentElement.setAttribute('data-accent',a);
  try{localStorage.setItem('pt_accent',a);}catch(e){}
  syncAccentBtns(a);
}
syncThemeBtns(document.documentElement.getAttribute('data-theme')||'dark');
syncAccentBtns(document.documentElement.getAttribute('data-accent')||'neon');
